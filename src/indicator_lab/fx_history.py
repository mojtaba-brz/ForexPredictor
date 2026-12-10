"""Bounded read-only historical FX retrieval for declared valuation times."""
from dataclasses import dataclass
import pandas as pd
from .fx_rates import ValuationQuoteCollector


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
    from .profitability_contracts import read_fx_subprocess
    if not isinstance(source,FXHistorySource):raise ValueError('Declare a historical FX source')
    manifest=dataset.manifest
    if manifest.get('provenance',{}).get('utc_mapping_verified') is not True:
        raise ValueError('Historical FX requires verified UTC alignment for this dataset')
    if manifest['clock_semantics']!=source.clock_semantics:raise ValueError('FX and source clocks must match')
    start=max(1,int(dataset.bars.bar_open_timestamp.iloc[0])-source.max_age_seconds-1)
    end=int(dataset.bars.decision_timestamp.iloc[-1])
    if end-start>366*86400:raise ValueError('Historical FX retrieval supports at most one year per request')
    collector=ValuationQuoteCollector(pd.concat([dataset.bars.bar_open_timestamp,dataset.bars.decision_timestamp]),
        base_currency=source.base_currency,quote_currency=source.quote_currency,
        source_id=manifest['source_id']+':'+source.symbol,clock_semantics=source.clock_semantics,max_age_seconds=source.max_age_seconds)
    cursor=start
    while cursor<end:
        if cancelled():raise RuntimeError('Historical FX loading cancelled')
        stop=min(end,cursor+86400)
        while True:
            try:
                part=read_fx_subprocess(source.executable,source.data_path,symbol=source.symbol,start=cursor,end=stop)
                break
            except ValueError as error:
                if 'FX tick result exceeds 100000 ticks' not in str(error) or stop-cursor<=1:raise
                stop=cursor+(stop-cursor)//2
            if cancelled():raise RuntimeError('Historical FX loading cancelled')
        if cancelled():raise RuntimeError('Historical FX loading cancelled')
        if part.get('symbol')!=source.symbol:raise ValueError('FX symbol identity changed during retrieval')
        if (part['base_currency'],part['quote_currency'])!=(source.base_currency,source.quote_currency):
            raise ValueError('FX symbol metadata no longer matches the declared currencies')
        ticks=pd.DataFrame(part['ticks'])
        if len(ticks) and ('time' not in ticks or not ticks.time.between(cursor,stop).all()):
            raise ValueError('FX tick result lies outside its requested interval')
        collector.add(stop,ticks);cursor=stop
    return collector.finish()
