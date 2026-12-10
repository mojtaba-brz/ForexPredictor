"""Past-only feature transforms and discovery-only fitted boundaries."""
from __future__ import annotations

from dataclasses import asdict,dataclass
import json

import numpy as np
import pandas as pd

from .domain import canonical_json,digest

METHODS=('raw','fixed_range','discovery_minmax','rolling_zscore','rolling_minmax',
         'rolling_percentile','price_distance_pct','atr_scale','discrete_one_hot')


@dataclass(frozen=True)
class NormalizationSpec:
    method:str='raw'
    window:int=20
    min_periods:int=20
    low:float=-1.
    high:float=1.
    zero_variance:str='missing'

    def __post_init__(self):
        if self.method not in METHODS:raise ValueError('Unknown normalization method')
        if (type(self.window) is not int or not 1<=self.window<=100000 or type(self.min_periods) is not int
                or not 1<=self.min_periods<=self.window):raise ValueError('Use 1 <= minimum periods <= window <= 100000')
        if (type(self.low) not in (int,float) or type(self.high) not in (int,float)
                or not np.isfinite(self.low) or not np.isfinite(self.high) or self.low>=self.high):
            raise ValueError('Fixed range requires finite lower < upper bounds')
        if self.zero_variance not in ('missing','zero'):raise ValueError('Declare zero variance as missing or zero')
        object.__setattr__(self,'low',float(self.low));object.__setattr__(self,'high',float(self.high))

    def to_dict(self):return asdict(self)


@dataclass(frozen=True)
class NormalizationFit:
    specification:NormalizationSpec
    state_json:str

    @property
    def fit_id(self):return digest(canonical_json(self.to_dict()))
    def to_dict(self):return {'schema_version':1,'engine':'normalization.v1','specification':self.specification.to_dict(),'state':json.loads(self.state_json)}


def discovery_values(bars,values,discovery_rows,*,start_row=0):
    if (type(discovery_rows) is not int or not 1<=discovery_rows<len(bars)
            or not values.index.equals(bars.index)):raise ValueError('Declare a proper discovery prefix before the remaining observations')
    timestamps=bars.bar_open_timestamp
    if type(start_row) is not int or not 0<=start_row<discovery_rows:raise ValueError('Fitted feature window must precede validation and be nonempty')
    if not timestamps.is_monotonic_increasing or timestamps.duplicated().any():raise ValueError('Discovery requires ascending unique bar timestamps')
    selected=(np.arange(len(bars))>=start_row)&(np.arange(len(bars))<discovery_rows)&~bars.is_warmup&np.isfinite(values)
    return values[selected].astype(float)


def fit_normalization(bars,values,spec,discovery_rows,*,start_row=0):
    if not isinstance(spec,NormalizationSpec):raise ValueError('Declare the normalization specification')
    selected=discovery_values(bars,values,discovery_rows,start_row=start_row)
    parameters={}
    if spec.method=='discovery_minmax':
        if selected.empty:raise ValueError('No valid discovery values remain for fitted scaling')
        parameters={'low':float(selected.min()),'high':float(selected.max())}
    if spec.method=='discrete_one_hot':
        categories=sorted(float(v) for v in selected.unique())
        if not categories:raise ValueError('No valid discovery categories')
        if len(categories)>256 or len(bars)*len(categories)>8000000:raise ValueError('One-hot encoding exceeds the explicit category/cell budget')
        parameters={'categories':categories}
    fit_rows=pd.DataFrame({'time':bars.loc[selected.index,'bar_open_timestamp'],'value':selected})
    state={'discovery_rows':discovery_rows,'last_discovery_timestamp':int(bars.bar_open_timestamp.iloc[discovery_rows-1]),
           'fit_count':len(selected),'fit_data_sha256':digest(fit_rows.to_csv(index=False,float_format='%.17g').encode()),'parameters':parameters}
    if start_row:state.update(fit_start_row=start_row,first_fit_window_timestamp=int(bars.bar_open_timestamp.iloc[start_row]))
    return NormalizationFit(spec,canonical_json(state).decode())


def normalize_feature(bars,values,fit):
    spec=fit.specification;state=json.loads(fit.state_json);parameters=state['parameters']
    values=values.astype(float).where(np.isfinite(values));method=spec.method
    def divide(numerator,denominator):
        with np.errstate(over='ignore',invalid='ignore',divide='ignore'):result=numerator/denominator
        if spec.zero_variance=='zero':result=result.mask(denominator.eq(0)&numerator.notna(),0.) if isinstance(denominator,pd.Series) else result.mask(numerator.notna(),0.) if denominator==0 else result
        return result.where(np.isfinite(result)&np.isfinite(denominator))
    if method=='raw':result=values.copy()
    elif method in ('fixed_range','discovery_minmax'):
        lo,hi=(spec.low,spec.high) if method=='fixed_range' else (parameters['low'],parameters['high'])
        result=divide(values-lo,hi-lo)
    elif method in ('rolling_zscore','rolling_minmax'):
        rolling=values.rolling(spec.window,min_periods=spec.min_periods)
        center=rolling.mean() if method=='rolling_zscore' else rolling.min()
        denominator=rolling.std(ddof=0) if method=='rolling_zscore' else rolling.max()-rolling.min()
        result=divide(values-center,denominator)
    elif method=='rolling_percentile':
        rolling=values.rolling(spec.window,min_periods=spec.min_periods)
        result=rolling.rank(method='average',pct=True)-.5/rolling.count()
    elif method=='price_distance_pct':
        denominator=bars.close.astype(float).abs().replace(0,np.nan)
        with np.errstate(over='ignore',invalid='ignore',divide='ignore'):result=100*(values-bars.close)/denominator
    elif method=='atr_scale':
        previous=bars.close.shift(1)
        valid=(np.isfinite(bars[['high','low','close']]).all(axis=1)&bars[['high','low','close']].ne(0).all(axis=1)
               &bars.high.ge(bars.low)&np.isfinite(previous)&previous.ne(0))
        true_range=pd.concat([bars.high-bars.low,(bars.high-previous).abs(),(bars.low-previous).abs()],axis=1).max(axis=1).where(valid)
        atr=true_range.rolling(spec.window,min_periods=spec.min_periods).mean()
        result=divide(values,atr).where(valid)
    else:
        categories=parameters['categories'];known=values.isin(categories)
        result=pd.DataFrame({f'category_{i}':values.eq(value).astype(float).where(known) for i,value in enumerate(categories)})
        result.attrs['categories']=categories
        return result
    return pd.DataFrame({'normalized_feature':result.where(np.isfinite(result)&values.notna())})


@dataclass(frozen=True)
class BinningSpec:
    method:str='quantile'
    count:int=5
    boundaries:tuple[float,...]=()

    def __post_init__(self):
        if self.method not in ('quantile','fixed_width','manual') or type(self.count) is not int or not 1<=self.count<=100:
            raise ValueError('Choose manual/fixed-width/quantile bins and a count 1–100')
        if self.method=='manual':
            if (type(self.boundaries) is not tuple or not 2<=len(self.boundaries)<=101
                    or any(type(v) not in (int,float) or not np.isfinite(v) for v in self.boundaries)
                    or any(a>b for a,b in zip(self.boundaries,self.boundaries[1:]))):
                raise ValueError('Manual boundaries must be finite and nondecreasing (2–101 entries)')


@dataclass(frozen=True)
class BinFit:
    method:str
    edges:tuple[float,...]
    discovery_rows:int
    fit_data_sha256:str

    def __post_init__(self):
        if (self.method not in ('manual','fixed_width','quantile') or type(self.edges) is not tuple
                or not 2<=len(self.edges)<=101 or any(not np.isfinite(v) for v in self.edges)
                or any(a>b for a,b in zip(self.edges,self.edges[1:]))):
            raise ValueError('Fitted bin boundaries must be finite and nondecreasing; choose a different declared scale if necessary')

    def to_dict(self):return {'schema_version':1,'engine':'bins.v1',**asdict(self),'closure':'[left,right), final interval right-inclusive; explicit under/overflow'}
    @property
    def fit_id(self):return digest(canonical_json(self.to_dict()))


def fit_bins(bars,values,spec,discovery_rows):
    if not isinstance(spec,BinningSpec):raise ValueError('Declare binning settings')
    selected=discovery_values(bars,values,discovery_rows)
    if spec.method=='manual':edges=spec.boundaries
    else:
        if selected.empty:raise ValueError('No valid discovery values to fit bin boundaries')
        if spec.method=='quantile':edges=tuple(float(v) for v in np.quantile(selected,np.linspace(0,1,spec.count+1)))
        else:edges=tuple(float(v) for v in np.linspace(selected.min(),selected.max(),spec.count+1))
    return BinFit(spec.method,edges,discovery_rows,digest(selected.to_csv(float_format='%.17g').encode()))


def assign_bins(values,fit):
    edges=np.asarray(fit.edges,dtype=float);count=len(edges)-1
    result=np.searchsorted(edges,values.to_numpy(dtype=float),side='right')-1
    result[values.eq(edges[-1]).to_numpy()]=count-1
    return pd.Series(result,index=values.index,dtype='Int64').where(np.isfinite(values))


def bin_label(index,fit):
    edges=fit.edges;count=len(edges)-1
    if index==-1:return f'< {edges[0]:.6g}'
    if index==count:return f'> {edges[-1]:.6g}'
    return f'[{edges[index]:.6g}, {edges[index+1]:.6g}'+(']' if index==count-1 else ')')
