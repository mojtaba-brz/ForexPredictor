"""Exact primary targets only. Statistical inference belongs to Phase 4."""
from __future__ import annotations

import numpy as np
import pandas as pd


def close_targets(bars: pd.DataFrame, horizons: list[int]) -> pd.DataFrame:
    if not horizons or any(type(h) is not int or h <= 0 for h in horizons):
        raise ValueError("horizons must be positive integer bar counts")
    if len(set(horizons)) != len(horizons):
        raise ValueError("duplicate horizons are not allowed")
    close = bars["close"].astype(float)
    valid = np.isfinite(close) & (close != 0)
    result = pd.DataFrame(index=bars.index)
    for horizon in horizons:
        offset = min(horizon, len(bars))
        future = close.shift(-offset)
        usable = valid & valid.shift(-offset, fill_value=False)
        with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
            raw = (future - close).where(usable)
            pct = (100.0 * (future / close - 1.0)).where(usable)
        raw = raw.where(np.isfinite(raw))
        pct = pct.where(np.isfinite(pct))
        result[f"raw_change_h{horizon}"] = raw
        result[f"return_pct_h{horizon}"] = pct
        direction = pd.Series(np.where(future > close, 1., np.where(future < close, -1., 0.)),
                              index=bars.index)
        result[f"direction_h{horizon}"] = direction.where(usable)
        result[f"endpoint_time_h{horizon}"] = bars["bar_open_timestamp"].shift(-offset)
    return result


def analysis_summary(bars: pd.DataFrame, horizons: list[int]) -> tuple[pd.DataFrame, dict]:
    targets = close_targets(bars, horizons)
    combined = pd.concat([bars, targets], axis=1)
    summaries = {}
    for horizon in horizons:
        target_ok = targets[f"return_pct_h{horizon}"].notna()
        feature_ok = bars["buffer_0"].notna()
        eligible = target_ok & feature_ok & ~bars["is_warmup"]
        baseline = target_ok & ~bars["is_warmup"]
        combined[f"eligible_h{horizon}"] = eligible
        d = targets.loc[eligible, f"direction_h{horizon}"]
        summaries[str(horizon)] = {
            "n_total": len(bars), "n_eligible": int(eligible.sum()),
            "n_missing_endpoint_or_price": int((~target_ok).sum()),
            "n_missing_buffer": int((target_ok & ~feature_ok).sum()),
            "n_warmup": int(bars["is_warmup"].sum()),
            "exclusion_counts_overlap": True,
            "up": int((d > 0).sum()), "down": int((d < 0).sum()), "flat": int((d == 0).sum()),
            "baseline_n_own_available": int(baseline.sum()),
            "baseline_n_matched_available": int(eligible.sum()),
            "baseline_up_frequency_matched_available": float((d > 0).mean()) if len(d) else None,
            "baseline_down_frequency_matched_available": float((d < 0).mean()) if len(d) else None,
            "baseline_flat_frequency_matched_available": float((d == 0).mean()) if len(d) else None,
            "baseline_up_frequency_own_available": (
                float((targets.loc[baseline, f"direction_h{horizon}"] > 0).mean())
                if baseline.any() else None),
            "sample_definition": "valid target and buffer, warmup excluded; three-way direction",
            "inference": "not implemented in this milestone; no significance or profitability claim",
        }
    return combined, summaries
