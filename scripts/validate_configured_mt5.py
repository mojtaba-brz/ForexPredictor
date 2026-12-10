"""Actual protocol-2 typed input and same-handle multi-buffer acceptance."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys
import uuid

import numpy as np
import pandas as pd
import MetaTrader5 as mt5

from diagnose_mt5 import desktop_name
from indicator_lab.bridge import submit, wait_for_job, terminal_identity, terminal_mailbox, cancel
from indicator_lab.configurations import TypedParameter, IndicatorConfiguration, BufferDefinition, ConfiguredExtractionRequest, TYPE_NAMES
from indicator_lab.domain import canonical_json
from indicator_lab.library import LibraryStore, IndicatorDefinition
from indicator_lab.storage import load_bundle, import_bundle
from validate_mt5_lifecycle import observe


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--terminal-data", type=Path, required=True)
    parser.add_argument("--waddah-run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-bridge", default="0.14")
    args = parser.parse_args(argv)
    if desktop_name() != "Default":
        raise RuntimeError("Live validation requires the normal desktop")
    root = terminal_mailbox(args.terminal_data)
    store = LibraryStore(Path("data/library.sqlite3"))
    inventory = store.refresh(args.terminal_data / "MQL5/Indicators")
    def definition(path):
        row = next(r for r in inventory["records"] if r["relative_path"] == path)
        return IndicatorDefinition(**{k: row[k] for k in ("schema_version", "scope_id", "relative_path", "binary_sha256")})
    try:
        if not mt5.initialize(timeout=60000):
            raise RuntimeError(str(mt5.last_error()))
        info = mt5.terminal_info()
        assert Path(info.data_path).resolve() == args.terminal_data.resolve()
        rates = mt5.copy_rates_from_pos("EURUSD_o", mt5.TIMEFRAME_H1, 1, 80)
        assert rates is not None and len(rates) == 80
    finally:
        mt5.shutdown()
    report = {"terminal_build": info.build, "bridge": args.expected_bridge, "jobs": [], "success": False}
    active = None
    def run(configuration, indices, start, stop, alias, attempts=5):
        nonlocal active
        store.save_configuration(configuration, alias)
        assert store.load_configuration(alias) == configuration
        buffers = tuple(BufferDefinition(configuration.configuration_id, i, name=f"Buffer {i}") for i in indices)
        request = ConfiguredExtractionRequest(uuid.uuid4().hex, terminal_identity(args.terminal_data), "EURUSD_o", "H1",
                                             int(start), int(stop), configuration, buffers, warmup_rows=0, max_attempts=attempts)
        active = submit(root, request)
        entry = {"job_id": request.job_id, "configuration_id": configuration.configuration_id, "alias": alias, "indices": list(indices)}
        report["jobs"].append(entry)
        wait_for_job(root, request.job_id, timeout=20)
        dataset = load_bundle(active)
        assert dataset.manifest["provenance"]["bridge_version"] == args.expected_bridge
        entry.update(rows=len(dataset.bars), status="complete", columns=dataset.buffer_columns)
        import_bundle(active, Path("data"))
        return dataset, entry
    try:
        text = 'comma, quote" slash\\\n\t\b \u03a9 \u0641'
        values = [True, -128, 255, -32768, 65535, 0xFFFFFF, -7, 2**32-1, 1796790000,
                  -2**63, 2**64-1, 1.1, 1.75, text, 5]
        types = list(range(1, 15)) + [7]
        typed = IndicatorConfiguration(definition("Shared Projects/ForexPredictor/mt5/ReferenceTyped.ex5"),
                                       tuple(TypedParameter(t, v, f"Input {i}") for i, (t, v) in enumerate(zip(types, values))))
        result, entry = run(typed, (1, 0), rates[0]["time"], rates[-1]["time"], "Typed reference extremes")
        np.testing.assert_array_equal(result.bars.bar_open_timestamp, rates["time"])
        np.testing.assert_allclose(result.bars.buffer_0, rates["close"] * 1.75 - 6, rtol=0, atol=1e-14)
        assert (result.bars.buffer_1 == len(text.encode("utf-16-le")) // 2).all()
        entry["all_primitive_types_verified"] = True
        empty = replace(typed, parameters=tuple(replace(p, value="") if p.mql_type == 14 else p for p in typed.parameters))
        result, entry = run(empty, (0, 1), rates[0]["time"], rates[-1]["time"], "Typed reference empty string")
        assert (result.bars.buffer_1 == 0).all()
        entry["empty_string_and_valid_zero_verified"] = True
        missing_config = IndicatorConfiguration(definition("Shared Projects/ForexPredictor/mt5/ReferenceMissing.ex5"), ())
        bindings = (BufferDefinition(missing_config.configuration_id, 0, "Declared custom sentinel", "numeric_line", (-999.,)),)
        missing_request = ConfiguredExtractionRequest(uuid.uuid4().hex, terminal_identity(args.terminal_data), "EURUSD_o", "H1",
            int(rates[0]["time"]), int(rates[-1]["time"]), missing_config, bindings, warmup_rows=0, max_attempts=3)
        active = submit(root, missing_request)
        report["jobs"].append({"job_id": missing_request.job_id, "case": "explicit_sentinel_derived_policy"})
        wait_for_job(root, missing_request.job_id, timeout=15)
        missing_dataset = load_bundle(active)
        codes = (rates['time'] // 3600) % 5
        zeros, sentinels, empty = (int((codes == code).sum()) for code in (1, 2, 0))
        assert int((missing_dataset.bars.buffer_0 == 0).sum()) == zeros
        assert int((missing_dataset.bars.buffer_0 == -999).sum()) == sentinels
        assert int(missing_dataset.analysis_bars("buffer_0").buffer_0.isna().sum()) == empty + sentinels
        report["jobs"][-1].update(status="complete", rows=len(rates), valid_raw_zeros=zeros,
                                   raw_sentinels_preserved=sentinels, derived_missing=empty + sentinels)
        profile = json.loads(Path("examples/profiles/waddah_attar_explosion.default.json").read_text())
        type_ids = {name: key for key, name in TYPE_NAMES.items()}
        waddah = IndicatorConfiguration(definition(profile["binary_relative_path"].replace("\\", "/") + ".ex5"),
            tuple(TypedParameter(type_ids[p["type"]], p["value"], p["name"]) for p in profile["inputs"]))
        snapshot = pd.read_parquet(args.waddah_run / "reference-rates.parquet").iloc[:-1]
        state = json.loads((args.waddah_run / "state.json").read_text())
        start, stop = state["requests"][0]["start"], state["requests"][0]["stop"]
        result, entry = run(waddah, (0, 1, 2), start, stop, "Waddah defaults")
        old = pd.read_parquet(args.waddah_run / "aligned-buffers.parquet")
        for column, old_column in [("buffer_0", "signal_line"), ("buffer_1", "negative_trend_magnitude"), ("buffer_2", "color_index")]:
            np.testing.assert_array_equal(result.bars[column], old[old_column])
        entry["exact_default_three_buffer_match"] = True
        changed = replace(waddah, parameters=tuple(replace(p, value={"Fast_MA": 10, "BBDeviation": 2.5, "Sensetive": 100}.get(p.name, p.value)) for p in waddah.parameters))
        result, entry = run(changed, (0, 1, 2), start, stop, "Waddah fast 10")
        close = snapshot.close
        macd = close.ewm(span=10, adjust=False).mean() - close.ewm(span=20, adjust=False).mean()
        trend = macd.diff() * 100
        expected = [-5*close.rolling(10).std(ddof=0), -trend.abs(), pd.Series(np.where(trend>0, 1., 2.))]
        errors = []
        for i in range(3):
            desired = expected[i].tail(500).reset_index(drop=True)
            np.testing.assert_allclose(result.bars[f"buffer_{i}"], desired, rtol=0, atol=1e-10)
            errors.append(float((result.bars[f"buffer_{i}"] - desired).abs().max()))
        entry["independent_changed_parameter_max_errors"] = errors
        # A bad buffer must fail the whole extraction; no partial success.
        request = ConfiguredExtractionRequest(uuid.uuid4().hex, terminal_identity(args.terminal_data), "EURUSD_o", "H1",
            start, stop, waddah, tuple(BufferDefinition(waddah.configuration_id, i) for i in (0, 3)), warmup_rows=0, max_attempts=2)
        active = submit(root, request)
        failed = observe(active, {"failed"}, timeout=15)
        assert not (active / "COMPLETE").exists()
        report["jobs"].append({"job_id": request.job_id, "case": "bad_buffer_no_partial_success", "status": failed})
        # Publish a deliberately inconsistent sidecar in an owned negative test.
        corrupt_request = replace(request, job_id=uuid.uuid4().hex)
        class CorruptSidecar:
            protocol_version = 2
            job_id = corrupt_request.job_id
            def to_dict(self):
                return corrupt_request.to_dict()
            def wire_values(self):
                return corrupt_request.wire_values()
            def sidecars(self):
                return {**corrupt_request.sidecars(), "parameters.csv": b"tampered\n"}
        active = submit(root, CorruptSidecar())
        failed = observe(active, {"failed"}, timeout=10)
        assert failed["attempt"] == 0 and not (active / "COMPLETE").exists()
        report["jobs"].append({"job_id": corrupt_request.job_id, "case": "sidecar_hash_mismatch", "status": failed})
        cancelled_request = replace(request, job_id=uuid.uuid4().hex, max_attempts=30)
        active = submit(root, cancelled_request)
        observe(active, {"waiting_history"})
        cancel(root, cancelled_request.job_id)
        cancelled = observe(active, {"cancelled"})
        assert not (active / "COMPLETE").exists()
        report["jobs"].append({"job_id": cancelled_request.job_id, "case": "protocol2_active_cancellation", "status": cancelled})
        report["success"] = True
    except Exception as error:
        report["error"] = str(error) or repr(error)
        raise
    finally:
        if not report["success"] and active is not None and (root / "request.csv").exists():
            cancel(root, active.name)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(canonical_json(report))
        print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
