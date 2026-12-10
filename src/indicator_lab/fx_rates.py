"""Explicit point-in-time FX quotes; never infer currencies from symbol names."""
from dataclasses import dataclass
from dataclasses import asdict
from bisect import bisect_right
import math
import numpy as np
from .domain import canonical_json,digest

# Retained point-in-time quotes are distinct from bounded raw tick chunks.
MAX_FX_VALUATIONS=200000
MAX_FX_TICKS_PER_CHUNK=100000


@dataclass(frozen=True)
class FXQuotes:
    base_currency: str
    quote_currency: str
    timestamps: tuple
    bid: tuple
    ask: tuple
    source_id: str
    clock_semantics: str
    max_age_seconds: int

    def __post_init__(self):
        if not all(isinstance(v,str) and v.strip() for v in (self.base_currency,self.quote_currency,self.source_id,self.clock_semantics)):
            raise ValueError('Declare both currencies, source identity and clock semantics')
        if self.base_currency == self.quote_currency:
            raise ValueError('FX quote currencies must differ')
        if any(type(value) is not tuple for value in (self.timestamps,self.bid,self.ask)):
            raise ValueError('FX observations must be immutable tuples')
        n=len(self.timestamps)
        if not 1<=n<=MAX_FX_VALUATIONS or len(self.bid)!=n or len(self.ask)!=n:
            raise ValueError(f'FX quotes require 1-{MAX_FX_VALUATIONS} aligned observations')
        if type(self.max_age_seconds) is not int or self.max_age_seconds<0:
            raise ValueError('Declare a nonnegative maximum quote age')
        if any(type(t) is not int or t<=0 for t in self.timestamps) or any(b<=a for a,b in zip(self.timestamps,self.timestamps[1:])):
            raise ValueError('FX availability timestamps must be strictly increasing positive integers')
        if any(type(x) not in (int,float) or not math.isfinite(x) or x<=0 for x in self.bid+self.ask):
            raise ValueError('FX bid and ask must be positive finite values')
        if any(a<b for a,b in zip(self.ask,self.bid)):
            raise ValueError('FX ask cannot be below bid')

    def rate(self, timestamp, from_currency, to_currency, amount):
        if type(timestamp) is not int or not math.isfinite(amount):
            raise ValueError('Declare finite amount and integer valuation time')
        i=bisect_right(self.timestamps,timestamp)-1
        if i<0 or timestamp-self.timestamps[i]>self.max_age_seconds:
            raise ValueError('No sufficiently recent FX quote available at valuation time')
        if (from_currency,to_currency)==(self.base_currency,self.quote_currency):
            return self.bid[i] if amount>=0 else self.ask[i]
        if (from_currency,to_currency)==(self.quote_currency,self.base_currency):
            return 1/self.ask[i] if amount>=0 else 1/self.bid[i]
        raise ValueError('FX quote does not match the declared currency conversion')

    def require_clock(self, source_clock):
        if source_clock != self.clock_semantics:
            raise ValueError('FX and traded source clock semantics must match')

    def require_coverage(self, timestamps):
        values=np.asarray(timestamps,dtype=np.int64)
        indices=np.searchsorted(self.timestamps,values,side='right')-1
        if np.any(indices<0):raise ValueError('FX quotes do not cover the requested valuation times')
        available=np.asarray(self.timestamps,dtype=np.int64)[indices]
        if np.any(values-available>self.max_age_seconds):raise ValueError('FX quotes are stale at one or more valuation times')

    def convert(self, timestamp, from_currency, to_currency, amount):
        return amount*self.rate(timestamp,from_currency,to_currency,amount)

    @property
    def quote_id(self):
        return digest(canonical_json(asdict(self)))

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value,dict) or set(value)!=set(cls.__dataclass_fields__):
            raise ValueError('Unexpected FX quote fields')
        try:
            return cls(**{**value,'timestamps':tuple(value['timestamps']),
                          'bid':tuple(value['bid']),'ask':tuple(value['ask'])})
        except (TypeError,KeyError) as error:
            raise ValueError('Invalid FX quote input') from error


def quotes_from_ticks(ticks, *, base_currency, quote_currency, source_id, clock_semantics, max_age_seconds):
    """Use the final quote per source-clock second without moving it earlier."""
    required={'time','bid','ask'}
    if not required.issubset(ticks.columns) or not 1<=len(ticks)<=MAX_FX_TICKS_PER_CHUNK:
        raise ValueError('FX ticks require bounded time, bid and ask columns')
    frame=ticks.loc[:,['time','bid','ask']].copy()
    if frame.time.isna().any() or any(type(value) not in (int,np.int64,np.int32) for value in frame.time):
        raise ValueError('FX tick timestamps must be integer source-clock seconds')
    if not frame.time.is_monotonic_increasing:
        raise ValueError('FX ticks must arrive in chronological order')
    try:
        bid=np.asarray(frame.bid,dtype=float);ask=np.asarray(frame.ask,dtype=float)
    except (TypeError,ValueError) as error:
        raise ValueError('FX ticks require valid bid and ask values') from error
    if not np.all(np.isfinite(bid)&np.isfinite(ask)&(bid>0)&(ask>=bid)):
        raise ValueError('FX ticks require valid bid and ask values')
    # A same-second quote cannot be safely used at the beginning of that second.
    # Shift availability to the next second to avoid revealing later ticks early.
    frame=frame.groupby('time',sort=True,as_index=False).last()
    return FXQuotes(base_currency,quote_currency,tuple(int(t)+1 for t in frame.time),
                    tuple(float(v) for v in frame.bid),tuple(float(v) for v in frame.ask),
                    source_id,clock_semantics,max_age_seconds)


class ValuationQuoteCollector:
    """Keep the most recent available quote for each declared valuation time."""
    def __init__(self, timestamps, *, base_currency, quote_currency, source_id, clock_semantics, max_age_seconds):
        self.targets=sorted(set(int(value) for value in timestamps))
        if not self.targets or len(self.targets)>MAX_FX_VALUATIONS:
            raise ValueError(f'Historical FX requires 1-{MAX_FX_VALUATIONS} distinct valuation times')
        self.base_currency=base_currency;self.quote_currency=quote_currency
        self.source_id=source_id;self.clock_semantics=clock_semantics;self.max_age_seconds=max_age_seconds
        self.next_target=0;self.carry=None;self.selected={};self.missing=False;self.previous_stop=None

    def add(self, stop, ticks):
        if type(stop) is not int or (self.previous_stop is not None and stop<=self.previous_stop):
            raise ValueError('FX chunk endpoints must be strictly increasing')
        rows={}
        if self.carry is not None:rows[self.carry[0]]=self.carry
        if len(ticks):
            quotes=quotes_from_ticks(ticks,base_currency=self.base_currency,quote_currency=self.quote_currency,
                source_id=self.source_id,clock_semantics=self.clock_semantics,max_age_seconds=self.max_age_seconds)
            if quotes.timestamps[-1]>stop+1:raise ValueError('FX chunk contains a tick after its endpoint')
            for row in zip(quotes.timestamps,quotes.bid,quotes.ask):rows[row[0]]=row
        ordered=sorted(rows.values());times=[row[0] for row in ordered]
        while self.next_target<len(self.targets) and self.targets[self.next_target]<=stop:
            target=self.targets[self.next_target];index=bisect_right(times,target)-1
            if index<0 or target-times[index]>self.max_age_seconds:self.missing=True
            else:self.selected[times[index]]=ordered[index]
            self.next_target+=1
        if ordered:self.carry=ordered[-1]
        self.previous_stop=stop

    def finish(self):
        if self.next_target!=len(self.targets) or self.missing or not self.selected:
            raise ValueError('Historical FX quotes do not cover all valuation times')
        rows=sorted(self.selected.values())
        return FXQuotes(self.base_currency,self.quote_currency,tuple(row[0] for row in rows),
                        tuple(row[1] for row in rows),tuple(row[2] for row in rows),
                        self.source_id,self.clock_semantics,self.max_age_seconds)


def matching_symbols(symbols, from_currency, to_currency):
    """Return exact broker symbols whose reported currencies form the pair."""
    if not from_currency or not to_currency or from_currency==to_currency:
        raise ValueError('Declare two distinct currencies')
    if len(symbols)>100000:
        raise ValueError('Symbol list exceeds discovery budget')
    matches=[]
    for symbol in symbols:
        base=getattr(symbol,'currency_base',None);quote=getattr(symbol,'currency_profit',None)
        if {base,quote}=={from_currency,to_currency} and getattr(symbol,'name',None):
            matches.append(symbol.name)
    return sorted(set(matches))


def mt5_ticks_to_quotes(snapshot, *, source_id, source_clock, utc_mapping_verified, max_age_seconds):
    if utc_mapping_verified is not True:
        raise ValueError('MT5 tick UTC alignment with the research source must be verified')
    return quotes_from_ticks(snapshot['ticks'],base_currency=snapshot['base_currency'],
                             quote_currency=snapshot['quote_currency'],source_id=source_id,
                             clock_semantics=source_clock,max_age_seconds=max_age_seconds)


def mt5_ticks_for_dataset(snapshot, dataset, *, max_age_seconds):
    manifest=dataset.manifest
    return mt5_ticks_to_quotes(snapshot,source_id=manifest['source_id']+':'+snapshot['symbol'],
                               source_clock=manifest['clock_semantics'],
                               utc_mapping_verified=manifest.get('provenance',{}).get('utc_mapping_verified',False),
                               max_age_seconds=max_age_seconds)
