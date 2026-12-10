"""Bounded read-only historical FX retrieval for declared valuation times."""
from dataclasses import dataclass
import pandas as pd
from .fx_rates import ValuationQuoteCollector,MAX_FX_VALUATIONS

MAX_FX_HISTORY_SECONDS=5*366*86400
MAX_FX_LOOKBACK_SECONDS=366*86400
MAX_FX_REQUESTS=20000


def history_bounds(bars,max_age_seconds):
    if type(max_age_seconds) is not int or not 0<=max_age_seconds<=MAX_FX_LOOKBACK_SECONDS:
        raise ValueError('Historical FX interval exceeds the supported quote lookback limit')
    if bars.empty:raise ValueError('Historical FX requires a nonempty valuation timeline')
    targets=pd.concat([bars.bar_open_timestamp,bars.decision_timestamp])
    if not pd.api.types.is_integer_dtype(targets.dtype) or targets.isna().any() or (targets<=0).any():
        raise ValueError('Historical FX requires positive integer valuation timestamps')
    if targets.nunique()>MAX_FX_VALUATIONS:
        raise ValueError(f'Historical FX exceeds the {MAX_FX_VALUATIONS} valuation-time limit')
    start=max(1,int(targets.min())-max_age_seconds-1);end=int(targets.max())
    if not 0<start<end or end-start>MAX_FX_HISTORY_SECONDS:
        raise ValueError('Historical FX interval exceeds the five-year retrieval limit')
    return start,end


def history_chunks(executable,data_path,symbol,start,end,*,cancelled=lambda:False):
    """Retain the successful chunk width after dense history forces bisection."""
    from .profitability_contracts import read_fx_subprocess
    cursor=start;width=86400;attempts=0
    while cursor<end:
        if cancelled():raise RuntimeError('Historical FX loading cancelled')
        stop=min(end,cursor+width)
        attempts+=1
        if attempts>MAX_FX_REQUESTS:
            raise ValueError('Historical FX request budget exhausted; choose a shorter period')
        try:
            part=read_fx_subprocess(executable,data_path,symbol=symbol,start=cursor,end=stop)
        except ValueError as error:
            if 'FX tick result exceeds 100000 ticks' not in str(error) or stop-cursor<=1:raise
            width=(stop-cursor)//2
            continue
        if cancelled():raise RuntimeError('Historical FX loading cancelled')
        yield cursor,stop,part
        cursor=stop



@dataclass(frozen=True)
class FXHistorySource:
    executable: str
    data_path: str
    symbol: str
    base_currency: str
    quote_currency: str
    clock_semantics: str
    max_age_seconds: int = 86400

    def __post_init__(self):
        if any(not isinstance(value,str) or not value.strip() for value in
               (self.executable,self.data_path,self.symbol,self.base_currency,self.quote_currency,self.clock_semantics)):
            raise ValueError('Historical FX source fields must be declared')
        if self.base_currency==self.quote_currency or type(self.max_age_seconds) is not int or self.max_age_seconds<0:
            raise ValueError('Invalid historical FX pair or quote age')

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,dict) or set(value)!=set(cls.__dataclass_fields__):
            raise ValueError('Invalid historical FX source fields')
        return cls(**value)


def load_fx_history(source,dataset,*,cancelled=lambda:False):
    """Fetch only after authorization; no access to account or trading APIs."""
    if not isinstance(source,FXHistorySource):raise ValueError('Declare a historical FX source')
    manifest=dataset.manifest
    if manifest.get('provenance',{}).get('utc_mapping_verified') is not True:
        raise ValueError('Historical FX requires verified UTC alignment for this dataset')
    if manifest['clock_semantics']!=source.clock_semantics:raise ValueError('FX and source clocks must match')
    start,end=history_bounds(dataset.bars,source.max_age_seconds)
    collector=ValuationQuoteCollector(pd.concat([dataset.bars.bar_open_timestamp,dataset.bars.decision_timestamp]),
        base_currency=source.base_currency,quote_currency=source.quote_currency,
        source_id=manifest['source_id']+':'+source.symbol,clock_semantics=source.clock_semantics,max_age_seconds=source.max_age_seconds)
    for cursor,stop,part in history_chunks(source.executable,source.data_path,source.symbol,start,end,cancelled=cancelled):
        if part.get('symbol')!=source.symbol:raise ValueError('FX symbol identity changed during retrieval')
        if (part['base_currency'],part['quote_currency'])!=(source.base_currency,source.quote_currency):
            raise ValueError('FX symbol metadata no longer matches the declared currencies')
        ticks=pd.DataFrame(part['ticks'])
        if len(ticks) and ('time' not in ticks or not ticks.time.between(cursor,stop).all()):
            raise ValueError('FX tick result lies outside its requested interval')
        collector.add(stop,ticks)
    return collector.finish()
