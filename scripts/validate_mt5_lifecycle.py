"""Bounded real-terminal acceptance: missing/zero values, failures and cancellation.

Run only on the normal Windows desktop with the compiled ReferenceMissing and
one lab worker. Retains every job, including expected failures. No orders.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time
import uuid

import numpy as np
import MetaTrader5 as mt5

from diagnose_mt5 import desktop_name
from indicator_lab.bridge import cancel, submit, terminal_identity, terminal_mailbox, wait_for_job
from indicator_lab.domain import ExtractionRequest, canonical_json, digest
from indicator_lab.storage import import_bundle, load_bundle


def observe(job: Path, states: set[str], timeout: float = 15) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        path = job / "status.json"
        if path.exists():
            value = json.loads(path.read_text(encoding="utf-8"))
            if value["state"] in states:
                return value
            if value["state"] in {"complete", "failed", "cancelled"}:
                raise RuntimeError(f"Unexpected terminal state: {value}")
        time.sleep(.1)
    raise TimeoutError(f"Job {job.name} did not reach {sorted(states)}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--terminal-data", type=Path, required=True)
    parser.add_argument("--symbol", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if desktop_name() != "Default":
        raise RuntimeError("Live MT5 checks require the normal Default desktop")
    data = args.terminal_data.resolve(strict=True)
    root = terminal_mailbox(data)
    if (root / "request.csv").exists():
        raise RuntimeError("Mailbox busy; no test submitted")
    relative = "Shared Projects\\ForexPredictor\\mt5\\ReferenceMissing"
    binary = data / "MQL5" / "Indicators" / (relative + ".ex5")
    expected_hash = digest(binary.read_bytes())
    try:
        if not mt5.initialize(timeout=60000):
            raise RuntimeError(f"MT5 initialization failed: {mt5.last_error()}")
        info = mt5.terminal_info()
        if info is None or Path(info.data_path).resolve() != data:
            raise RuntimeError("Connected terminal does not match selected data folder")
        rates = mt5.copy_rates_from_pos(args.symbol, mt5.TIMEFRAME_H1, 1, 80)
        if rates is None or len(rates) != 80:
            raise RuntimeError("Need 80 closed H1 reference bars")
        build = info.build
    finally:
        mt5.shutdown()
    common = dict(terminal_id=terminal_identity(data), symbol=args.symbol,
                  timeframe="H1", start=int(rates[0]["time"]), stop=int(rates[-1]["time"]),
                  kind="custom_default", indicator_path=relative,
                  indicator_sha256=expected_hash, warmup_rows=0, max_attempts=3)
    report = {"timestamp_utc": datetime.now(timezone.utc).isoformat(),
              "terminal_build": build, "symbol": args.symbol, "timeframe": "H1",
              "reference_binary_sha256": expected_hash, "jobs": [], "success": False}
    active = None

    def enqueue(case, **overrides):
        nonlocal active
        request = ExtractionRequest(job_id=uuid.uuid4().hex, **(common | overrides))
        active = submit(root, request)
        entry = {"case": case, "request": request.to_dict()}
        report["jobs"].append(entry)
        return active, entry

    try:
        job, entry = enqueue("missing_zero_negative_custom_sentinel")
        wait_for_job(root, job.name, timeout=20)
        result = load_bundle(job)
        bars = result.bars
        np.testing.assert_array_equal(bars.bar_open_timestamp, rates["time"])
        for column in ("open", "high", "low", "close", "tick_volume", "real_volume"):
            np.testing.assert_array_equal(bars[column], rates[column])
        np.testing.assert_array_equal(bars.spread_points, rates["spread"])
        code = (rates["time"] // 3600) % 5
        expected = np.select([code == 0, code == 1, code == 2, code == 3],
                             [np.nan, 0., -999., rates["close"]], default=-rates["close"])
        np.testing.assert_allclose(bars.buffer_0, expected, rtol=0, atol=0, equal_nan=True)
        assert all((code == value).any() for value in range(5)), "Fixture lacks a required case"
        assert int(result.manifest["provenance"]["missing_buffer_rows"]) == int((code == 0).sum())
        _, stored = import_bundle(job, Path("data"))
        entry.update(status=observe(job, {"complete"}), rows=len(bars),
                     missing_rows=int((code == 0).sum()), valid_zero_rows=int((code == 1).sum()),
                     preserved_custom_sentinel_rows=int((code == 2).sum()),
                     positive_close_rows=int((code == 3).sum()), negative_close_rows=int((code == 4).sum()),
                     exact_rates_and_values=True, imported_dataset=str(stored))
        for case, overrides in [
            ("known_invalid_buffer", {"buffer_index": 1, "max_attempts": 2}),
            ("unavailable_symbol", {"symbol": "IndicatorLab_NONEXISTENT_" + uuid.uuid4().hex[:8], "max_attempts": 2}),
        ]:
            job, entry = enqueue(case, **overrides)
            status = observe(job, {"failed"})
            assert status["attempt"] == 2
            assert not (job / "COMPLETE").exists()
            entry.update(status=status, usable_partial_bundle=False)
        job, entry = enqueue("timeout_retention_and_active_cancellation", buffer_index=1, max_attempts=30)
        try:
            wait_for_job(root, job.name, timeout=.01)
        except TimeoutError:
            entry["observation_timeout_retained_original_job"] = True
        else:
            raise AssertionError("Expected the deliberately short observation timeout")
        waiting = observe(job, {"waiting_history"})
        assert (root / "request.csv").exists()
        entry["live_waiting_status"] = waiting
        cancel(root, job.name)
        entry["status"] = observe(job, {"cancelled"})
        assert not (job / "COMPLETE").exists()
        entry["usable_partial_bundle"] = False
        # A terminal status is committed immediately before mailbox deletion.
        deadline = time.monotonic() + 3
        while (root / "request.csv").exists() and time.monotonic() < deadline:
            time.sleep(.1)
        assert not (root / "request.csv").exists()
        assert digest(binary.read_bytes()) == expected_hash
        report["success"] = True
        report["settings_changed"] = False
        report["utc_mapping_verified"] = False
        report["manual_data_window_confirmed"] = False
    except Exception as error:
        report["error"] = str(error)
        raise
    finally:
        if not report["success"] and active is not None and (root / "request.csv").exists():
            # Only cancel our retained request; never remove another job's mailbox.
            import csv
            with (root / "request.csv").open(encoding="utf-8", newline="") as stream:
                pending = next(csv.DictReader(stream))
            if pending["job_id"] == active.name:
                cancel(root, active.name)
                report["cleanup_status"] = observe(active, {"cancelled", "failed", "complete"})
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(canonical_json(report))
        print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
