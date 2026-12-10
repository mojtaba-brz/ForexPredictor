"""Research-only, bid-OHLC linear-contract execution approximation.

First slice: fixed lots, one position, entry after signal availability, exit at
the next available open after h actual holding bars. No MT5/trading API imports.
"""
from dataclasses import dataclass,asdict
import math
from pathlib import Path
from importlib.metadata import version

import numpy as np
import pandas as pd

from .domain import canonical_json,digest

EXECUTION_SOURCE_SHA256=digest(Path(__file__).read_bytes())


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
            finite_number(self.conversion_rate,'Profit-to-account conversion',positive=True)
            if not self.conversion_assumption.strip():raise ValueError('Declare the constant FX conversion assumption; current FX is not historical evidence')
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

    def __post_init__(self):
        for key in ('spread_points','slippage_points_per_side','commission_account_per_lot_per_side'):
            finite_number(getattr(self,key),key,nonnegative=True)
        for key in ('financing_long_account_per_lot_per_day','financing_short_account_per_lot_per_day'):finite_number(getattr(self,key),key)
        if not isinstance(self.declaration,str) or not self.declaration.strip():raise ValueError('Declare the cost assumptions explicitly')
        if self.mode not in ('declared_cost_scenario','explicit_zero_cost_gross'):raise ValueError('Unsupported cost mode')
        if self.mode=='explicit_zero_cost_gross' and any(getattr(self,k)!=0 for k in asdict(self) if k not in ('mode','declaration')):
            raise ValueError('Gross-only scenario requires explicit zero costs')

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

    def __post_init__(self):
        if not isinstance(self.contract,ContractAssumptions) or not isinstance(self.costs,CostAssumptions):raise ValueError('Explicit contract and cost assumptions required')
        if type(self.horizon) is not int or not 1<=self.horizon<=100000:raise ValueError('Choose a holding horizon of 1–100000 actual bars')
        finite_number(self.lots,'Lots',positive=True);finite_number(self.initial_equity,'Initial equity',positive=True)
        c=self.contract
        if not c.volume_min<=self.lots<=c.volume_max or not math.isclose((self.lots-c.volume_min)/c.volume_step,round((self.lots-c.volume_min)/c.volume_step),abs_tol=1e-8,rel_tol=0.):raise ValueError('Lots violate the declared contract volume grid')
        if self.overlap_policy!='one_position' or self.exit_policy!='next_open_after_holding_bars':raise ValueError('Only one-position fixed-holding next-open execution is implemented in this slice')

    @classmethod
    def from_dict(cls,value):
        try:
            if not isinstance(value,dict) or set(value)!=set(cls.__dataclass_fields__):raise ValueError('Unexpected execution specification fields')
            return cls(**{**value,'contract':ContractAssumptions(**value['contract']),'costs':CostAssumptions(**value['costs'])})
        except (TypeError,KeyError) as error:raise ValueError('Invalid execution specification: '+str(error)) from error


def execution_recipe(dataset,signals,spec):
    return {'engine':'execution.fixed-horizon.v1','dataset_id':dataset.dataset_id,'configuration_id':dataset.configuration_id,
        'engine_source_sha256':EXECUTION_SOURCE_SHA256,'libraries':{name:version(name) for name in ('numpy','pandas')},
        'input_bars_sha256':digest(dataset.bars.to_csv(index=True,float_format='%.17g',na_rep='NA').encode()),
        'input_signals_sha256':digest(signals[0][['bar_open_timestamp','signal_action','signal_eligible']].to_csv(index=True,float_format='%.17g',na_rep='NA').encode()),
        'signals':signals[1],'specification':asdict(spec)}


def simulate_execution(dataset,signals,spec,*,cancelled=lambda:False,progress=lambda done,total:None):
    if not isinstance(spec,ExecutionSpec):raise ValueError('Declare an immutable execution specification')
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
    contract=spec.contract;costs=spec.costs;units=spec.lots*contract.multiplier*contract.fx
    finite_number(units,'Account-currency contract multiplier',positive=True)
    commission=costs.commission_account_per_lot_per_side*spec.lots
    spread=costs.spread_points*contract.point;slippage=costs.slippage_points_per_side*contract.point
    balance=spec.initial_equity;position=None;trades=[];equity=[]
    def mark(position,price,timestamp):
        direction=position['direction'];liquidation=float(price)+(spread if direction==-1 else 0)-direction*slippage
        financing=(costs.financing_long_account_per_lot_per_day if direction==1 else costs.financing_short_account_per_lot_per_day)*spec.lots*(timestamp-position['entry_timestamp'])/86400
        pnl=direction*(liquidation-position['entry_price'])*units
        if not all(math.isfinite(v) for v in (pnl,financing,liquidation)) or liquidation<=0:raise ValueError('Nonfinite or nonpositive execution valuation; revise numeric assumptions')
        return pnl,financing,liquidation
    for i in range(len(bars)):
        if cancelled():raise RuntimeError('Execution simulation cancelled')
        if position is not None and i==position['planned_exit_index']:
            pnl,financing,fill=mark(position,prices[i,0],int(opens[i]))
            gross=position['direction']*(float(prices[i,0])-position['reference_entry_bid'])*units
            spread_cost=spread*units;slippage_cost=2*slippage*units
            net=pnl+financing-2*commission;balance+=pnl+financing-commission
            position.update(status='closed',exit_index=i,exit_timestamp=int(opens[i]),exit_price=fill,
                reference_exit_bid=float(prices[i,0]),gross_pnl=gross,spread_cost=spread_cost,
                slippage_cost=slippage_cost,commission=2*commission,exit_commission=commission,financing=financing,net_pnl=net)
            position=None
        for event in schedule.get(i,[]):
            if position is not None:event['status']='skipped_open_position';continue
            direction=event['action'];fill=float(prices[i,0])+(spread if direction==1 else 0)+direction*slippage
            if fill<=0:raise ValueError('Cost assumptions produce a nonpositive entry fill')
            position={'trade_number':len(trades)+1,'origin_index':event['origin_index'],'decision_timestamp':event['decision_timestamp'],
                'entry_index':i,'entry_timestamp':int(opens[i]),'direction':direction,'lots':spec.lots,
                'entry_price':float(fill),'reference_entry_bid':float(prices[i,0]),'planned_exit_index':i+spec.horizon,
                'status':'open_at_end','exit_index':None,'exit_timestamp':None,'exit_price':None,
                'reference_exit_bid':None,
                'gross_pnl':None,'net_pnl':None,'commission':commission,'entry_commission':commission,'exit_commission':None,
                'financing':None,'spread_cost':None,'slippage_cost':None}
            trades.append(position);event['status']='entered';balance-=commission
        unrealized=financing=0.
        if position is not None:
            unrealized,financing,fill=mark(position,prices[i,3],int(decisions[i]))
            if fill<=0:raise ValueError('Cost assumptions produce a nonpositive liquidation fill')
        value=balance+unrealized+financing-(commission if position is not None else 0.)
        if not math.isfinite(value) or not math.isfinite(balance):raise ValueError('Nonfinite portfolio valuation')
        equity.append({'bar_open_timestamp':int(opens[i]),'decision_timestamp':int(decisions[i]),'balance':balance,
            'liquidation_equity':value,'unrealized_price_pnl':unrealized,'accrued_financing':financing,
            'estimated_exit_commission':commission if position is not None else 0.,'position':position['direction'] if position else 0})
        if i%100==0:progress(i+1,len(bars))
    curve=pd.DataFrame(equity);peaks=np.maximum.accumulate(np.r_[spec.initial_equity,curve.liquidation_equity])[1:]
    curve['drawdown_account']=curve.liquidation_equity-peaks;curve['drawdown_pct']=100*(curve.liquidation_equity/peaks-1)
    closed=[t for t in trades if t['status']=='closed'];net=np.array([t['net_pnl'] for t in closed]);gains=net[net>0].sum();loss=-net[net<0].sum()
    metrics={'signals':len(events),'entries':len(trades),'closed_trades':len(closed),'open_trades':int(position is not None),
        'skipped_open_position':sum(e['status']=='skipped_open_position' for e in events),'initial_equity':spec.initial_equity,
        'final_liquidation_equity':float(curve.liquidation_equity.iloc[-1]),'gross_closed_pnl':sum(t['gross_pnl'] for t in closed),
        'realized_balance':balance,'entry_commission_open_positions':commission if position is not None else 0.,
        'net_closed_pnl':float(net.sum()),'win_rate':float(np.mean(net>0)) if len(net) else None,
        'expectancy_account':float(net.mean()) if len(net) else None,'profit_factor':float(gains/loss) if loss else None,
        'profit_factor_reason':None if loss else 'No closed losing trades; ratio undefined',
        'max_drawdown_account':float(-curve.drawdown_account.min()),'max_drawdown_pct':float(-curve.drawdown_pct.min()),
        'sharpe':None,'sortino':None,'annualization_reason':'Irregular source-clock bar returns; no declared annualization in this slice'}
    recipe=execution_recipe(dataset,signals,spec)
    metadata={**recipe,'simulation_id':digest(canonical_json(recipe)),'source_manifest':dataset.manifest,
        'assumptions':['Research-only bid-OHLC linear-contract scenario; no orders or tick-level fill evidence',
            'Entry at first observed bar open at/after signal availability; exit at next available open after h actual holding bars; gaps are retained',
            'Spread applied once through bid/ask fills, adverse slippage on both sides; no extra spread deduction',
            'Financing prorated over elapsed source-clock days; not broker rollover/triple-swap reconstruction',
            'Liquidation equity includes estimated exit commission; unfinished trades remain open, not retrospectively excluded',
            'Constant profit-to-account conversion is a declared scenario, not historical FX evidence; no margin/liquidation model',
            'Drawdown uses bar-close liquidation marks, not intrabar/tick equity extrema',
            'One-position fixed-lot slice; SL/TP, reversals, independent overlap, sizing variants, robust uncertainty and OOS comparisons remain to implement']}
    progress(len(bars),len(bars))
    trade_fields=['trade_number','origin_index','decision_timestamp','entry_index','entry_timestamp','direction','lots','entry_price','reference_entry_bid',
        'planned_exit_index','status','exit_index','exit_timestamp','exit_price','reference_exit_bid','gross_pnl','net_pnl','commission','entry_commission','exit_commission','financing','spread_cost','slippage_cost']
    return {'trades':pd.DataFrame(trades,columns=trade_fields),'events':pd.DataFrame(events,columns=['origin_index','decision_timestamp','action','entry_index','status']),'equity':curve,'summary':metrics,'metadata':metadata,
        'input_bars':bars.copy(deep=True),'input_signals':trace[['bar_open_timestamp','signal_action','signal_eligible']].copy(deep=True)}


def registered_execution(dataset,signals,spec,audit_path,*,cancelled=lambda:False,progress=lambda done,total:None,audit_changed=lambda:None):
    from .research_audit import ResearchAudit
    audit=ResearchAudit(audit_path);settings=execution_recipe(dataset,signals,spec);trial=digest(canonical_json(settings))
    run=audit.begin(settings,[{'trial_id':trial,'metric':'execution_scenario','horizon':spec.horizon}]);audit_changed()
    try:
        result=simulate_execution(dataset,signals,spec,cancelled=cancelled,progress=progress)
        if cancelled():raise RuntimeError('Execution simulation cancelled')
        audit.finish(run,result={'summary':pd.DataFrame([{'trial_id':trial,'n':result['summary']['closed_trades'],**result['summary']}]),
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
