"""Research-only, bid-OHLC linear-contract execution approximation.

Explicit execution, position, sizing and financing scenarios. No MT5/trading
API imports. Ambiguous intrabar paths remain declared or unavailable.
"""
from dataclasses import dataclass,asdict
import math
from pathlib import Path
from importlib.metadata import version

import numpy as np
import pandas as pd

from .domain import canonical_json,digest

EXECUTION_SOURCE_SHA256=digest(Path(__file__).read_bytes()+Path(__file__).with_name('execution_engine.py').read_bytes()+Path(__file__).with_name('fx_rates.py').read_bytes())


def finite_number(value,name,*,positive=False,nonnegative=False):
    if type(value) not in (int,float) or not math.isfinite(value):raise ValueError(name+' must be explicitly finite')
    if positive and value<=0 or nonnegative and value<0:raise ValueError(name+' is outside its permitted range')


@dataclass(frozen=True)
class ContractAssumptions:
    symbol:str
    point:float
    multiplier:float
    profit_currency:str
    account_currency:str
    volume_min:float
    volume_max:float
    volume_step:float
    provenance:str
    conversion_rate:float|None=None
    conversion_assumption:str=''
    price_basis:str='bid_ohlc'
    calculation:str='explicit_linear_scenario'

    def __post_init__(self):
        for key in ('symbol','profit_currency','account_currency','provenance'):
            if not isinstance(getattr(self,key),str) or not getattr(self,key).strip():raise ValueError('Declare '+key)
        for key in ('point','multiplier','volume_min','volume_max','volume_step'):finite_number(getattr(self,key),key,positive=True)
        if self.volume_max<self.volume_min:raise ValueError('Maximum volume precedes minimum')
        if self.price_basis!='bid_ohlc' or self.calculation!='explicit_linear_scenario':raise ValueError('This slice supports explicitly declared linear bid-OHLC scenarios only')
        if self.conversion_rate is not None:finite_number(self.conversion_rate,'Profit-to-account conversion',positive=True)
        if not isinstance(self.conversion_assumption,str):raise ValueError('Conversion assumption must be text')
        if self.profit_currency!=self.account_currency:
            if self.conversion_rate is not None and not self.conversion_assumption.strip():raise ValueError('Declare the constant FX conversion assumption; current FX is not historical evidence')
        elif self.conversion_rate not in (None,1.):raise ValueError('Same-currency conversion must be one')

    @property
    def fx(self):return 1. if self.profit_currency==self.account_currency else self.conversion_rate


@dataclass(frozen=True)
class CostAssumptions:
    spread_points:float
    slippage_points_per_side:float
    commission_account_per_lot_per_side:float
    financing_long_account_per_lot_per_day:float
    financing_short_account_per_lot_per_day:float
    declaration:str
    mode:str='declared_cost_scenario'
    financing_policy:str='elapsed_source_days'
    rollover_hour:int=0
    rollover_weekday_weights:tuple=(1.,1.,3.,1.,1.,0.,0.)

    def __post_init__(self):
        for key in ('spread_points','slippage_points_per_side','commission_account_per_lot_per_side'):
            finite_number(getattr(self,key),key,nonnegative=True)
        for key in ('financing_long_account_per_lot_per_day','financing_short_account_per_lot_per_day'):finite_number(getattr(self,key),key)
        if not isinstance(self.declaration,str) or not self.declaration.strip():raise ValueError('Declare the cost assumptions explicitly')
        if self.mode not in ('declared_cost_scenario','explicit_zero_cost_gross'):raise ValueError('Unsupported cost mode')
        if self.mode=='explicit_zero_cost_gross' and any(getattr(self,k)!=0 for k in ('spread_points','slippage_points_per_side','commission_account_per_lot_per_side','financing_long_account_per_lot_per_day','financing_short_account_per_lot_per_day')):
            raise ValueError('Gross-only scenario requires explicit zero costs')
        if self.financing_policy not in ('elapsed_source_days','calendar_rollover'):raise ValueError('Unsupported financing policy')
        if type(self.rollover_hour) is not int or not 0<=self.rollover_hour<=23:raise ValueError('Declare a source-clock rollover hour from 0 to 23')
        if type(self.rollover_weekday_weights) is not tuple or len(self.rollover_weekday_weights)!=7:raise ValueError('Declare seven Monday-to-Sunday rollover weights')
        for value in self.rollover_weekday_weights:finite_number(value,'Rollover weight',nonnegative=True)

    @classmethod
    def gross_only(cls):return cls(0.,0.,0.,0.,0.,'Explicit zero-cost gross scenario; actual trading costs are unknown','explicit_zero_cost_gross')


@dataclass(frozen=True)
class ExecutionSpec:
    contract:ContractAssumptions
    costs:CostAssumptions
    horizon:int=1
    lots:float=.01
    initial_equity:float=10000.
    overlap_policy:str='one_position'
    exit_policy:str='next_open_after_holding_bars'
    stop_loss_points:float|None=None
    take_profit_points:float|None=None
    ambiguous_exit_policy:str='stop_first'
    sizing_policy:str='fixed_lots'
    equity_fraction:float=.1
    risk_fraction:float=.01
    fx_quotes:object|None=None

    def __post_init__(self):
        if not isinstance(self.contract,ContractAssumptions) or not isinstance(self.costs,CostAssumptions):raise ValueError('Explicit contract and cost assumptions required')
        if self.fx_quotes is not None:
            from .fx_rates import FXQuotes
            if not isinstance(self.fx_quotes,FXQuotes):raise ValueError('Historical FX requires validated quotes')
            if self.contract.profit_currency==self.contract.account_currency:raise ValueError('Historical FX is unnecessary for equal currencies')
            if {self.fx_quotes.base_currency,self.fx_quotes.quote_currency}!={self.contract.profit_currency,self.contract.account_currency}:
                raise ValueError('Historical FX currencies must match profit and account currencies')
        if type(self.horizon) is not int or not 1<=self.horizon<=100000:raise ValueError('Choose a holding horizon of 1–100000 actual bars')
        finite_number(self.lots,'Lots',positive=True);finite_number(self.initial_equity,'Initial equity',positive=True)
        c=self.contract
        if c.profit_currency!=c.account_currency and c.conversion_rate is None and self.fx_quotes is None:raise ValueError('Declare constant conversion or historical FX quotes')
        if self.sizing_policy=='fixed_lots' and (not c.volume_min<=self.lots<=c.volume_max or not math.isclose((self.lots-c.volume_min)/c.volume_step,round((self.lots-c.volume_min)/c.volume_step),abs_tol=1e-8,rel_tol=0.)):raise ValueError('Lots violate the declared contract volume grid')
        if self.overlap_policy not in ('one_position','reverse','independent'):raise ValueError('Unsupported position policy')
        if self.exit_policy not in ('next_open_after_holding_bars','horizon_bar_close'):raise ValueError('Unsupported exit policy')
        if self.ambiguous_exit_policy not in ('stop_first','take_first','require_ticks'):raise ValueError('Declare the ambiguous intrabar ordering policy')
        if self.sizing_policy not in ('fixed_lots','equity_notional','stop_risk'):raise ValueError('Unsupported sizing policy')
        for key in ('equity_fraction','risk_fraction'):
            finite_number(getattr(self,key),key,positive=True)
            if getattr(self,key)>1:raise ValueError('Sizing fractions cannot exceed one')
        for key in ('stop_loss_points','take_profit_points'):
            if getattr(self,key) is not None:finite_number(getattr(self,key),key,positive=True)
        if self.sizing_policy=='stop_risk' and self.stop_loss_points is None:raise ValueError('Stop-risk sizing requires a declared stop')

    @classmethod
    def from_dict(cls,value):
        try:
            if not isinstance(value,dict) or set(value)-set(cls.__dataclass_fields__) or not {'contract','costs','horizon','lots','initial_equity','overlap_policy','exit_policy'}.issubset(value):raise ValueError('Unexpected execution specification fields')
            costs=dict(value['costs'])
            if 'rollover_weekday_weights' in costs:costs['rollover_weekday_weights']=tuple(costs['rollover_weekday_weights'])
            options={**value,'contract':ContractAssumptions(**value['contract']),'costs':CostAssumptions(**costs)}
            if options.get('fx_quotes') is not None:
                from .fx_rates import FXQuotes
                options['fx_quotes']=FXQuotes.from_dict(options['fx_quotes'])
            return cls(**options)
        except (TypeError,KeyError) as error:raise ValueError('Invalid execution specification: '+str(error)) from error


def execution_recipe(dataset,signals,spec):
    return {'engine':'execution.ohlc.v2','dataset_id':dataset.dataset_id,'configuration_id':dataset.configuration_id,
        'engine_source_sha256':EXECUTION_SOURCE_SHA256,'libraries':{name:version(name) for name in ('numpy','pandas')},
        'input_bars_sha256':digest(dataset.bars.to_csv(index=True,float_format='%.17g',na_rep='NA').encode()),
        'input_signals_sha256':digest(signals[0][['bar_open_timestamp','signal_action','signal_eligible']].to_csv(index=True,float_format='%.17g',na_rep='NA').encode()),
        'signals':signals[1],'specification':asdict(spec)}


class Financing:
    def __init__(self,costs,first,last):
        self.costs=costs;self.times=self.prefix=None
        if costs.financing_policy=='calendar_rollover':
            # Raw source-clock calendar arithmetic; no timezone/UTC attestation.
            first_day=int(first)//86400;last_day=int(last)//86400
            if last_day-first_day>2000000:raise ValueError('Calendar financing exceeds its date budget')
            self.times=np.arange(first_day,last_day+1,dtype=np.int64)*86400+costs.rollover_hour*3600
            weights=np.asarray(costs.rollover_weekday_weights)[(self.times//86400+3)%7]
            self.prefix=np.r_[0.,np.cumsum(weights)]
    def rate(self,direction):
        return self.costs.financing_long_account_per_lot_per_day if direction==1 else self.costs.financing_short_account_per_lot_per_day
    def amount(self,position,end):
        start=position['entry_timestamp']
        days=(end-start)/86400 if self.times is None else self.prefix[np.searchsorted(self.times,end,side='right')]-self.prefix[np.searchsorted(self.times,start,side='right')]
        return self.rate(position['direction'])*position['lots']*days


def simulate_execution(dataset,signals,spec,*,cancelled=lambda:False,progress=lambda done,total:None):
    if not isinstance(spec,ExecutionSpec):raise ValueError('Declare an immutable execution specification')
    if spec.fx_quotes is not None:
        spec.fx_quotes.require_clock(dataset.manifest.get('clock_semantics'))
        spec.fx_quotes.require_coverage(np.r_[dataset.bars.bar_open_timestamp.to_numpy(),dataset.bars.decision_timestamp.to_numpy()])
    trace,summary=signals;bars=dataset.bars
    if summary.get('dataset_id')!=dataset.dataset_id or summary.get('configuration_id')!=dataset.configuration_id:
        raise ValueError('Signals must belong to this exact dataset and configuration')
    if (not trace.index.equals(bars.index) or not {'bar_open_timestamp','signal_action','signal_eligible'}.issubset(trace)
        or not trace.bar_open_timestamp.equals(bars.bar_open_timestamp)):
        raise ValueError('Signals require the complete matching bar grid')
    if trace.signal_eligible.dtype!=bool:raise ValueError('Explicit boolean signal eligibility required')
    if not trace.signal_action[trace.signal_eligible].dropna().isin([-1,0,1]).all():raise ValueError('Unsupported signal action')
    if dataset.manifest['symbol']!=spec.contract.symbol:raise ValueError('Contract symbol does not match the dataset')
    if not 1<=len(bars)<=100000:raise ValueError('Execution simulation is bounded to 100000 bars')
    opens=bars.bar_open_timestamp.to_numpy();decisions=bars.decision_timestamp.to_numpy()
    if (not np.isfinite(opens).all() or not np.isfinite(decisions).all() or np.any(np.diff(opens)<=0)
        or np.any(np.diff(decisions)<=0) or np.any(decisions<=opens) or np.any(opens%1) or np.any(decisions%1)):
        raise ValueError('Execution requires unique ordered integer bar/availability timestamps')
    prices=bars[['open','high','low','close']].to_numpy(dtype=float)
    if (not np.isfinite(prices).all() or np.any(prices<=0) or np.any(prices[:,1]<prices[:,2])
        or np.any(prices[:,1]<prices[:,[0,3]].max(axis=1)) or np.any(prices[:,2]>prices[:,[0,3]].min(axis=1))):
        raise ValueError('Finite positive coherent OHLC prices required')
    eligible=trace.signal_eligible.to_numpy()&trace.signal_action.isin([-1,1]).to_numpy()
    if 'is_warmup' in bars:eligible &= ~bars.is_warmup.to_numpy(dtype=bool)
    entries=np.searchsorted(opens,decisions,side='left');schedule={};events=[]
    for origin in np.flatnonzero(eligible):
        entry=int(entries[origin]);event={'origin_index':int(origin),'decision_timestamp':int(decisions[origin]),'action':int(trace.signal_action.iloc[origin]),'entry_index':entry if entry<len(bars) else None,'status':'no_feasible_entry'}
        events.append(event)
        if entry<len(bars):schedule.setdefault(entry,[]).append(event)
    from .execution_engine import simulate_policy
    return simulate_policy(dataset,trace,summary,spec,bars,opens,decisions,prices,schedule,events,cancelled,progress)



def registered_execution(dataset,signals,spec,audit_path,*,cancelled=lambda:False,progress=lambda done,total:None,audit_changed=lambda:None):
    from .research_audit import ResearchAudit
    audit=ResearchAudit(audit_path);settings=execution_recipe(dataset,signals,spec);trial=digest(canonical_json(settings))
    run=audit.begin(settings,[{'trial_id':trial,'metric':'execution_scenario','horizon':spec.horizon}]);audit_changed()
    try:
        result=simulate_execution(dataset,signals,spec,cancelled=cancelled,progress=progress)
        if cancelled():raise RuntimeError('Execution simulation cancelled')
        status='excluded' if result['summary'].get('unresolved_trades',0) else 'valid' if result['summary']['closed_trades'] else 'empty'
        audit.finish(run,result={'summary':pd.DataFrame([{'trial_id':trial,'n':result['summary']['closed_trades'],'trial_status':status,**result['summary']}]),
            'metadata':{'preview_id':result['metadata']['simulation_id']}})
        result['metadata']['audit_run_id']=run;return result
    except Exception as error:
        audit.finish(run,error=str(error),cancelled=cancelled());raise
    finally:audit_changed()


def export_execution(result,destination):
    path=Path(destination);path.mkdir(parents=True,exist_ok=False);names=[]
    for name in ('trades','events','equity','input_bars','input_signals'):
        result[name].to_parquet(path/(name+'.parquet'),index=False);result[name].to_csv(path/(name+'.csv'),index=False,float_format='%.17g')
        names.extend([name+'.parquet',name+'.csv'])
    (path/'result.json').write_bytes(canonical_json({'metadata':result['metadata'],'summary':result['summary']}));names.append('result.json')
    (path/'COMPLETE').write_bytes(canonical_json({'simulation_id':result['metadata']['simulation_id'],'members':{n:digest((path/n).read_bytes()) for n in names}}))
