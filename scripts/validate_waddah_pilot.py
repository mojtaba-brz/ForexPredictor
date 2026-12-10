"""Verify the source-backed Waddah Attar pilot against independent price maths.

Offline verification of retained jobs; never places orders or creates MT5 jobs.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from indicator_lab.domain import canonical_json
from indicator_lab.storage import import_bundle, load_bundle
from indicator_lab.targets import analysis_summary

DEFAULT_INPUTS = [
    ("Fast_MA", "int", 20), ("BBDeviation", "double", 2.0),
    ("Sensetive", "int", 150), ("DeadZonePip", "int", 400),
    ("ExplosionPower", "int", 15), ("TrendPower", "int", 150),
    ("AlertWindow", "bool", False), ("AlertCount", "int", 2),
    ("AlertLong", "bool", False), ("AlertShort", "bool", False),
    ("AlertExitLong", "bool", False), ("AlertExitShort", "bool", False),
]


def independent_buffers(close: pd.Series) -> pd.DataFrame:
    """Source defaults: negative population BB width and negative MACD change magnitude."""
    close = close.astype(float)
    if not np.isfinite(close).all() or (close == 0).any():
        raise ValueError("Reference prices must be finite and nonzero")
    fast = close.ewm(span=20, adjust=False).mean()
    slow = close.ewm(span=40, adjust=False).mean()
    trend = (fast - slow).diff() * 150
    color = pd.Series(np.nan, index=close.index)
    color.loc[trend > 0] = 1.
    color.loc[trend < 0] = 2.
    return pd.DataFrame({
        "signal_line": -4.0 * close.rolling(20, min_periods=20).std(ddof=0),
        "negative_trend_magnitude": -trend.abs(),
        "color_index": color,
        "signed_macd_change": trend,
    })


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--store", type=Path, default=Path("data"))
    args = parser.parse_args(argv)
    state = json.loads((args.run / "state.json").read_text())
    root = Path(state["root"])
    snapshot = pd.read_parquet(args.run / "reference-rates.parquet")
    closed = snapshot.iloc[:-1].reset_index(drop=True)
    expected_prices = closed.tail(state["output_rows"]).reset_index(drop=True)
    reference = independent_buffers(closed.close).tail(state["output_rows"]).reset_index(drop=True)
    expected_decisions = snapshot.time.iloc[-state["output_rows"]:].to_numpy()
    expected_names = {"0": "signal_line", "1": "negative_trend_magnitude", "2": "color_index"}
    aligned = expected_prices.rename(columns={"time": "bar_open_timestamp", "spread": "spread_points"})
    comparisons = {}
    stores = {}
    datasets = {}
    zero_sentinel_counts = {}
    parameters = None
    tolerance = 1e-10
    for index, name in expected_names.items():
        job_id = state["successful_buffers"][index]
        bundle = root / "jobs" / job_id
        dataset = load_bundle(bundle)
        datasets[index] = dataset
        bars = dataset.bars
        np.testing.assert_array_equal(bars.bar_open_timestamp, expected_prices.time)
        np.testing.assert_array_equal(bars.decision_timestamp, expected_decisions)
        for column in ("open", "high", "low", "close", "tick_volume", "real_volume", "spread_points"):
            np.testing.assert_array_equal(bars[column], aligned[column])
        assert int(snapshot.time.iloc[-1]) not in set(bars.bar_open_timestamp)
        actual_parameters = dataset.manifest["indicator"]["typed_parameters"]
        if parameters is None:
            parameters = actual_parameters
        assert actual_parameters == parameters, "Inputs differ across buffer jobs"
        assert len(parameters) == len(DEFAULT_INPUTS) + 1 and parameters[0]["mql_type"] == 14
        for returned, (_, _, expected_value) in zip(parameters[1:], DEFAULT_INPUTS):
            assert returned["value"] == expected_value, "Returned defaults differ from source"
        assert dataset.manifest["indicator"]["sha256"] == state["binary_sha256"]
        actual = bars.buffer_0
        valid = reference[name].notna()
        if index == "2":
            # Floating point ties near zero cannot be assigned a reliable color
            # by an independently seeded EMA. No invented neutral class.
            valid &= reference.signed_macd_change.abs() > tolerance
            np.testing.assert_array_equal(actual[valid], reference.loc[valid, name])
        else:
            np.testing.assert_allclose(actual, reference[name], rtol=0, atol=tolerance)
            assert (actual <= 0).all()
        comparisons[index] = {
            "job_id": job_id, "rows": len(bars),
            "comparison_rows": int(valid.sum()),
            "max_absolute_error": float((actual[valid] - reference.loc[valid, name]).abs().max()),
            "absolute_tolerance": 0.0 if index == "2" else tolerance,
            "missing_rows": int(actual.isna().sum()),
            "raw_zero_rows": int((actual == 0).sum()),
            "unassigned_or_near_zero_color_reference_rows": int((~valid).sum()) if index == "2" else 0,
            "exact_rate_and_timestamp_match": True,
            "forming_bar_excluded": True,
        }
        aligned[name] = actual
        _, destination = import_bundle(bundle, args.store)
        stores[index] = str(destination)
        if index in ("0", "1"):
            # Preserve raw bytes and make source-declared plot emptiness explicit
            # only in this derived analysis view. Do not globally discard zeros.
            analysis_bars = bars.copy()
            zero = analysis_bars.buffer_0 == 0
            zero_sentinel_counts[index] = int(zero.sum())
            analysis_bars.loc[zero, "buffer_0"] = np.nan
            targets, summary = analysis_summary(analysis_bars, [1, 2, 3, 5, 10])
            output = args.run / ("analysis-buffer-" + index)
            output.mkdir(exist_ok=True)
            targets.to_parquet(output / "targets.parquet", index=False)
            (output / "summary.json").write_bytes(canonical_json({
                "dataset_id": dataset.dataset_id, "buffer_index": int(index),
                "sentinel_policy": "exclude source-declared numeric plot-empty zero in derived view",
                "zero_rows_excluded": int(zero.sum()), "results": summary,
            }))
    aligned.to_parquet(args.run / "aligned-buffers.parquet", index=False)
    ledger = []
    for request in state["requests"]:
        job = root / "jobs" / request["job_id"]
        ledger.append({
            "job_id": request["job_id"], "buffer_index": request["buffer_index"],
            "indicator_path": request["indicator_path"],
            "status": json.loads((job / "status.json").read_text()),
            "complete": (job / "COMPLETE").exists(),
        })
    unused = [entry for entry in ledger if entry["buffer_index"] == 3]
    assert len(unused) == 1 and unused[0]["status"]["state"] == "failed"
    assert not unused[0]["complete"]
    samples = []
    for row_index in (100, len(aligned) // 2, len(aligned) - 1):
        row = aligned.iloc[row_index]
        samples.append({
            "raw_source_timestamp": int(row.bar_open_timestamp),
            "source_clock_label": pd.to_datetime(int(row.bar_open_timestamp), unit="s").strftime("%Y.%m.%d %H:%M"),
            "close": float(row.close), "signal_line": float(row.signal_line),
            "negative_trend_magnitude": float(row.negative_trend_magnitude),
            "color_index": int(row.color_index),
        })
    report = {
        "indicator": "waddah_attar_explosion", "symbol": "EURUSD_o", "timeframe": "H1",
        "terminal_build": state["terminal_build"], "source_sha256": state["source_sha256"],
        "binary_sha256": state["binary_sha256"], "indicator_relative_path": state["indicator_path"],
        "default_inputs": [{"name": n, "type": t, "value": v} for n, t, v in DEFAULT_INPUTS],
        "returned_typed_parameters": parameters,
        "reference_history_rows": len(closed), "prehistory_before_output": len(closed) - len(aligned),
        "warmup_rows_per_numeric_bundle": 100, "formula_comparisons": comparisons,
        "source_declared_numeric_zero_sentinel_counts": zero_sentinel_counts,
        "gap_count": datasets["0"].diagnostics["gap_count"],
        "unused_buffer_3": "declared but never assigned in source; bounded CopyBuffer failure; excluded",
        "job_ledger": ledger, "store_locations": stores, "manual_data_window_samples": samples,
        "manual_data_window_confirmed": False, "utc_mapping_verified": False,
        "inference": "extraction/formula validation only, no predictive significance or profitability claim",
    }
    (args.run / "verification.json").write_bytes(canonical_json(report))
    print(json.dumps({"verification": str(args.run / "verification.json"),
                      "formula_comparisons": comparisons, "unused_buffer": report["unused_buffer_3"],
                      "manual_samples": samples}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
