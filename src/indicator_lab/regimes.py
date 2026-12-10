"""Discovery-fitted market regimes using only closed current/past price bars."""
from dataclasses import asdict,dataclass
import json

import numpy as np
import pandas as pd

from .domain import canonical_json,digest


@dataclass(frozen=True)
class SessionWindow:
    name:str
    start_minute:int
    end_minute:int

    def __post_init__(self):
        if not isinstance(self.name,str) or not self.name.strip() or len(self.name)>60:
            raise ValueError('Session names must contain 1-60 characters')
        if (type(self.start_minute) is not int or type(self.end_minute) is not int
                or not 0<=self.start_minute<1440 or not 0<=self.end_minute<=1440
                or self.start_minute==self.end_minute):raise ValueError('Use distinct session boundaries in source-clock minutes; end may be 1440')


DEFAULT_SESSIONS=(SessionWindow('00:00-08:00 source',0,480),SessionWindow('08:00-16:00 source',480,960),
                  SessionWindow('16:00-24:00 source',960,1440))


def parse_sessions(text):
    def minute(value):
        parts=value.strip().split(':')
        if len(parts)!=2 or not all(v.isdigit() for v in parts):raise ValueError('Session times use HH:MM')
        hour,minutes=map(int,parts)
        if not 0<=hour<=24 or not 0<=minutes<60 or (hour==24 and minutes):raise ValueError('Session times must be between 00:00 and 24:00')
        return hour*60+minutes
    windows=[]
    try:
        for item in text.split(';'):
            name,times=item.split('=',1);start,end=times.split('-',1)
            windows.append(SessionWindow(name.strip(),minute(start),minute(end)))
    except ValueError as error:raise ValueError('Use session windows such as Early=00:00-08:00; Late=08:00-24:00. '+str(error)) from error
    return tuple(windows)


@dataclass(frozen=True)
class RegimeSpec:
    trend_window:int=20
    trend_quantile:float=.6
    volatility_window:int=20
    volatility_quantiles:tuple=(1/3,2/3)
    sessions:tuple=DEFAULT_SESSIONS

    def __post_init__(self):
        if any(type(v) is not int or not 1<=v<=100000 for v in (self.trend_window,self.volatility_window)):
            raise ValueError('Regime windows must be actual-bar counts from 1 to 100000')
        if type(self.trend_quantile) not in (int,float) or not np.isfinite(self.trend_quantile) or not 0<self.trend_quantile<1:
            raise ValueError('Trend discovery quantile must be between 0 and 1')
        q=self.volatility_quantiles
        if (type(q) is not tuple or len(q)!=2 or any(type(v) not in (int,float) or not np.isfinite(v) for v in q)
                or not 0<q[0]<q[1]<1):raise ValueError('Use two ordered volatility quantiles strictly between 0 and 1')
        if (type(self.sessions) is not tuple or not 1<=len(self.sessions)<=16
                or any(not isinstance(v,SessionWindow) for v in self.sessions)
                or len({v.name for v in self.sessions})!=len(self.sessions)):raise ValueError('Declare 1-16 uniquely named session windows')

    def to_dict(self):return asdict(self)


@dataclass(frozen=True)
class RegimeFit:
    specification:RegimeSpec
    state_json:str

    def to_dict(self):return {'schema_version':1,'engine':'regimes.v1','specification':self.specification.to_dict(),'state':json.loads(self.state_json)}
    @property
    def fit_id(self):return digest(canonical_json(self.to_dict()))


def trailing_regime_features(bars,spec):
    close=bars.close.astype(float).where(lambda values:np.isfinite(values)&values.ne(0))
    with np.errstate(over='ignore',invalid='ignore',divide='ignore'):
        step=(close-close.shift()).where(lambda values:np.isfinite(values))
        net=(close-close.shift(spec.trend_window)).where(lambda values:np.isfinite(values))
        path=step.abs().rolling(spec.trend_window,min_periods=spec.trend_window).sum()
        efficiency=(net.abs()/path).where(np.isfinite(path))
        efficiency=efficiency.mask(path.eq(0)&net.eq(0),0.).where(lambda values:np.isfinite(values))
        returns=(100*(close/close.shift()-1)).where(lambda values:np.isfinite(values))
        volatility=returns.rolling(spec.volatility_window,min_periods=spec.volatility_window).std(ddof=0)
    return pd.DataFrame({'trend_efficiency':efficiency,'trend_net_change':net,
                         'volatility_pct':volatility.where(np.isfinite(volatility))},index=bars.index)


def fit_regimes(bars,spec,discovery_rows):
    if not isinstance(spec,RegimeSpec):raise ValueError('Declare the regime specification')
    if type(discovery_rows) is not int or not 1<=discovery_rows<len(bars):raise ValueError('Use a proper discovery prefix before later data')
    if not bars.bar_open_timestamp.is_monotonic_increasing or bars.bar_open_timestamp.duplicated().any():
        raise ValueError('Regimes require the complete ascending unique bar grid')
    features=trailing_regime_features(bars,spec)
    prefix=(np.arange(len(bars))<discovery_rows)&~bars.is_warmup
    trend=features.loc[prefix,'trend_efficiency'].dropna();vol=features.loc[prefix,'volatility_pct'].dropna()
    state={'discovery_rows':discovery_rows,'last_discovery_decision_timestamp':int(bars.decision_timestamp.iloc[discovery_rows-1]),
        'trend_fit_n':len(trend),'volatility_fit_n':len(vol),
        'trend_threshold':float(trend.quantile(spec.trend_quantile)) if len(trend) else None,
        'volatility_thresholds':[float(vol.quantile(q)) for q in spec.volatility_quantiles] if len(vol) else None,
        'fit_data_sha256':digest(pd.concat([bars[['bar_open_timestamp']],features],axis=1).loc[prefix].to_csv(index=False,float_format='%.17g',na_rep='NA').encode()),
        'warnings':(['No finite discovery trend windows; trend labels are unknown'] if not len(trend) else [])
            +(['No finite discovery volatility windows; volatility labels are unknown'] if not len(vol) else [])}
    return RegimeFit(spec,canonical_json(state).decode())


def regime_frame(bars,fit):
    spec=fit.specification;state=json.loads(fit.state_json);frame=trailing_regime_features(bars,spec)
    trend=pd.Series(pd.NA,index=bars.index,dtype='string');vol=trend.copy()
    if state['trend_threshold'] is not None:
        valid=frame.trend_efficiency.notna()&frame.trend_net_change.notna();strong=frame.trend_efficiency.gt(state['trend_threshold'])
        trend.loc[valid]='range';trend.loc[valid&strong&frame.trend_net_change.gt(0)]='up_trend'
        trend.loc[valid&strong&frame.trend_net_change.lt(0)]='down_trend'
    if state['volatility_thresholds'] is not None:
        lower,upper=state['volatility_thresholds'];valid=frame.volatility_pct.notna()
        vol.loc[valid]='low';vol.loc[valid&frame.volatility_pct.gt(lower)]='middle';vol.loc[valid&frame.volatility_pct.gt(upper)]='high'
    frame['trend_regime']=trend;frame['volatility_regime']=vol
    # Decode the numeric fields in the documented source clock; do not convert it to geographical sessions/UTC.
    times=pd.to_datetime(bars.decision_timestamp,unit='s',utc=True)
    minute=times.dt.hour*60+times.dt.minute;frame['source_hour']=times.dt.hour
    memberships=[]
    for i,window in enumerate(spec.sessions):
        start,end=window.start_minute,window.end_minute
        mask=(minute.ge(start)&minute.lt(end)) if start<end else (minute.ge(start)|minute.lt(end))
        frame[f'session_{i}']=mask;memberships.append(mask)
    frame['session_memberships']=pd.concat(memberships,axis=1).sum(axis=1)
    frame['session_outside']=frame.session_memberships.eq(0)
    return frame


def regime_categories(spec):
    return [('overall','all','All regimes'),('trend','up_trend','Up trend'),('trend','down_trend','Down trend'),('trend','range','Range')
        ,('volatility','low','Low volatility'),('volatility','middle','Middle volatility'),('volatility','high','High volatility')
        ,*[('session',f'session_{i}',window.name) for i,window in enumerate(spec.sessions)]
        ,('session','session_outside','Outside declared sessions')
        ,*[('hour',str(hour),f'{hour:02d}:00-{hour+1:02d}:00 source') for hour in range(24)]]


def regime_mask(frame,axis,category):
    if axis=='overall':return pd.Series(True,index=frame.index)
    if axis=='trend':return frame.trend_regime.eq(category).fillna(False)
    if axis=='volatility':return frame.volatility_regime.eq(category).fillna(False)
    if axis=='session':return frame[category]
    return frame.source_hour.eq(int(category))
