"""Exact primary targets only. Statistical inference belongs to Phase 4."""
from __future__ import annotations

import numpy as np
import pandas as pd
from dataclasses import asdict,dataclass


@dataclass(frozen=True)
class TargetPolicy:
    neutral_threshold_pct:float=0.
    neutral_mode:str='three_way'
    schema_version:int=1

    def __post_init__(self):
        if (type(self.neutral_threshold_pct) not in (int,float) or not np.isfinite(self.neutral_threshold_pct)
                or self.neutral_threshold_pct<0 or self.neutral_mode not in ('three_way','conditional_binary')
                or type(self.schema_version) is not int or self.schema_version!=1):
            raise ValueError('Declare a finite nonnegative percentage threshold and three-way/conditional-binary policy')

    def to_dict(self):return asdict(self)


def research_targets(bars:pd.DataFrame,horizons:list[int],policy:TargetPolicy=TargetPolicy(),*,cancelled=lambda:False):
    """All price targets; windows count actual future bars, excluding bar t."""
    if not isinstance(policy,TargetPolicy):raise ValueError('An explicit target policy is required')
    if len(bars)*len(horizons)*16 > 8000000:
        raise ValueError('Research targets exceed the 8 million cell work budget; reduce the number of bars or horizons')
    required={'open','high','low','close','bar_open_timestamp'}
    if not required.issubset(bars):raise ValueError('Research targets require timestamped OHLC bars')
    result=close_targets(bars,horizons)
    close=bars.close.astype(float);opening=bars.open.astype(float)
    high=bars.high.astype(float);low=bars.low.astype(float)
    close_ok=np.isfinite(close)&close.ne(0)
    price_ok=(np.isfinite(bars[['open','high','low','close']]).all(axis=1)
              &bars[['open','high','low','close']].ne(0).all(axis=1))
    high=high.where(price_ok);low=low.where(price_ok)
    with np.errstate(over='ignore',invalid='ignore',divide='ignore'):
        one_return=100*(close/close.shift(1)-1)
    one_return=one_return.where(close_ok&close_ok.shift(1,fill_value=False)&np.isfinite(one_return))
    def finite(value):return value.where(np.isfinite(value))
    def classify(raw,pct,reference):
        valid=raw.notna()&pct.notna()
        # Compare in price units to avoid division rounding at an exactly
        # declared percentage boundary (e.g. 100 -> 110 at a 10% threshold).
        with np.errstate(over='ignore',invalid='ignore'):
            threshold=reference.abs()*(policy.neutral_threshold_pct/100.)
        neutral=(raw.eq(0)|raw.abs().le(threshold)).where(valid)
        direction=pd.Series(np.sign(raw),index=bars.index).mask(neutral.eq(True),0.).where(valid)
        if policy.neutral_mode=='conditional_binary':direction=direction.mask(neutral.eq(True))
        return direction,neutral
    for h in horizons:
        if cancelled():raise RuntimeError('Research calculation cancelled')
        offset=min(h,len(bars));future_close=close.shift(-offset);future_open=opening.shift(-offset)
        body_ok=close_ok&np.isfinite(future_open)&future_open.ne(0)&np.isfinite(future_close)&future_close.ne(0)
        with np.errstate(over='ignore',divide='ignore',invalid='ignore'):
            body=finite((future_close-future_open).where(body_ok))
            body_pct=finite((100*(future_close/future_open-1)).where(body_ok))
        result[f'future_body_h{h}']=body;result[f'future_body_pct_h{h}']=body_pct
        for kind,raw,pct in [('close',result[f'raw_change_h{h}'],result[f'return_pct_h{h}']),('body',body,body_pct)]:
            direction,neutral=classify(raw,pct,close if kind=='close' else future_open)
            result[f'{kind}_direction_h{h}']=direction
            result[f'{kind}_neutral_h{h}']=neutral.astype('boolean')
        # Existing direction is the raw close-to-close sign, retained separately
        # from policy-dependent classification and future candle-body direction.
        if h>=len(bars):
            maximum=minimum=volatility=pd.Series(np.nan,index=bars.index)
        else:
            maximum=high.rolling(h,min_periods=h).max().shift(-h).where(close_ok)
            minimum=low.rolling(h,min_periods=h).min().shift(-h).where(close_ok)
            volatility=one_return.rolling(h,min_periods=h).std(ddof=0).shift(-h).where(close_ok)
        result[f'future_high_minus_close_h{h}']=finite(maximum-close)
        result[f'close_minus_future_low_h{h}']=finite(close-minimum)
        result[f'future_range_h{h}']=finite(maximum-minimum)
        with np.errstate(over='ignore',divide='ignore',invalid='ignore'):
            result[f'future_range_pct_h{h}']=finite(100*(maximum-minimum)/close.abs())
        result[f'future_volatility_pct_h{h}']=finite(volatility)
    result.attrs['target_policy']=policy.to_dict()
    result.attrs['formulas']={'primary_return':'100*(close[t+h]/close[t]-1)',
        'future_body_pct':'100*(close[t+h]/open[t+h]-1)',
        'future_range_pct':'100*(max(high[t+1:t+h])-min(low[t+1:t+h]))/abs(close[t])',
        'future_volatility_pct':'population std (ddof=0) of h successive simple one-bar percentage returns t+1..t+h',
        'extremes':'price changes relative to current close; not trade-entry MFE/MAE',
        'neutral':'abs(raw movement) <= abs(reference price)*(threshold_pct/100); current close or future candle open respectively; raw/% targets preserved'}
    return result


def close_targets(bars: pd.DataFrame, horizons: list[int]) -> pd.DataFrame:
    if not horizons or any(type(h) is not int or h <= 0 for h in horizons):
        raise ValueError("horizons must be positive integer bar counts")
    if len(set(horizons)) != len(horizons):
        raise ValueError("duplicate horizons are not allowed")
    if len(bars)*len(horizons)*4 > 8000000:
        raise ValueError("Close targets exceed the 8 million cell work budget; reduce the number of bars or horizons")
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


def analysis_summary(bars: pd.DataFrame, horizons: list[int], buffer_column: str = "buffer_0") -> tuple[pd.DataFrame, dict]:
    targets = close_targets(bars, horizons)
    combined = pd.concat([bars, targets], axis=1)
    summaries = {}
    for horizon in horizons:
        target_ok = targets[f"return_pct_h{horizon}"].notna()
        feature_ok = bars[buffer_column].notna()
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
