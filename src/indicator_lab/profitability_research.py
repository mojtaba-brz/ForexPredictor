"""Exploratory execution scenarios, matched benchmarks and full-grid uncertainty."""
from dataclasses import dataclass,asdict,replace
from importlib.metadata import version
from pathlib import Path
import math

import numpy as np
import pandas as pd
from arch.bootstrap import MovingBlockBootstrap

from .domain import canonical_json,digest
from .profitability import ExecutionSpec,execution_recipe,registered_execution,export_execution
from .statistics import (ReliabilitySpec,stable_mean,finite,hac_interval,wilson_interval,
    adjust_family,complete_informative_blocks,ordinary_variation_reason)
from .research_audit import ResearchAudit

RESEARCH_SOURCE_SHA256=digest(Path(__file__).read_bytes()+Path(__file__).with_name('statistics.py').read_bytes())
METRICS=('mean_net_pct','mean_excess_pct','win_rate','expectancy_account','median_trade_account','profit_factor','total_return_pct')
PRIMARY=('mean_net_pct','mean_excess_pct')


@dataclass(frozen=True)
class ProfitResearchSpec:
    reliability:ReliabilitySpec=ReliabilitySpec(block_lengths=(20,40))
    cost_values:tuple=(0.,5.,10.,20.,40.)
    benchmark:str='long_opportunities'
    annualization_periods:float|None=None
    annual_risk_free:float=0.
    cost_grid_mode:str='add_spread_points'

    def __post_init__(self):
        if not isinstance(self.reliability,ReliabilitySpec):raise ValueError('Declare reliability settings')
        if (type(self.cost_values) is not tuple or not 1<=len(self.cost_values)<=8 or len(set(self.cost_values))!=len(self.cost_values)
            or any(type(v) not in (int,float) or not math.isfinite(v) or v<0 for v in self.cost_values)):raise ValueError('Declare 1–8 unique nonnegative finite cost factors')
        if self.benchmark not in ('long_opportunities','short_opportunities','cash_zero'):raise ValueError('Unsupported matched benchmark')
        if self.cost_grid_mode not in ('multiplier','add_spread_points'):raise ValueError('Choose explicit cost-grid units')
        if self.annualization_periods is not None and (type(self.annualization_periods) not in (int,float) or not math.isfinite(self.annualization_periods) or self.annualization_periods<=0):raise ValueError('Annualization requires a positive declared periods/year')
        if type(self.annual_risk_free) not in (int,float) or not math.isfinite(self.annual_risk_free) or self.annual_risk_free<=-1:raise ValueError('Declare annual reference return greater than -100%')

    @classmethod
    def from_dict(cls,value):
        try:
            if not isinstance(value,dict) or set(value)!=set(cls.__dataclass_fields__):raise ValueError('Unexpected profitability research fields')
            reliability=dict(value['reliability']);reliability['block_lengths']=tuple(reliability['block_lengths'])
            return cls(**{**value,'reliability':ReliabilitySpec(**reliability),'cost_values':tuple(value['cost_values'])})
        except (TypeError,KeyError) as error:raise ValueError('Invalid profitability research settings: '+str(error)) from error


def annualized_risk(result,periods=None,risk_free=0.):
    answer={'sharpe':None,'sortino':None,'periods_per_year':periods,'annual_risk_free':risk_free,'reason':None}
    if periods is None:answer['reason']='No annualization declared';return answer
    if not result['metadata'].get('portfolio_curve',True):answer['reason']='Independent events are not portfolio returns';return answer
    curve=result['equity'];bars=result['input_bars'];warm=bars.is_warmup.to_numpy(dtype=bool) if 'is_warmup' in bars else np.zeros(len(bars),bool)
    indices=np.flatnonzero(~warm)
    if not len(indices):answer['reason']='No research marks after warm-up';return answer
    first=int(indices[0]);values=curve.liquidation_equity.iloc[first:].to_numpy(dtype=float)
    times=np.r_[int(bars.bar_open_timestamp.iloc[first]),curve.decision_timestamp.iloc[first:].to_numpy()]
    if len(values)<2 or np.any(np.diff(times)<=0) or not np.all(np.diff(times)==np.diff(times)[0]):answer['reason']='Portfolio marks are not equally spaced; no gap filling or event annualization';return answer
    equity=np.r_[result['summary']['initial_equity'],values]
    if not np.isfinite(equity).all() or np.any(equity<=0):answer['reason']='Nonfinite/nonpositive equity or unresolved outcomes';return answer
    returns=equity[1:]/equity[:-1]-1;reference=math.expm1(math.log1p(risk_free)/periods);excess=returns-reference
    scale=float(np.max(np.abs(excess))) or 1.;reason=ordinary_variation_reason(excess/scale,'Constant portfolio excess returns')
    if reason:answer['reason']=reason;return answer
    mean=stable_mean(excess);sd=float(np.std(excess/scale,ddof=1)*scale)
    downside=float(np.sqrt(np.mean(np.minimum(excess/scale,0.)**2))*scale)
    if sd>0:answer['sharpe']=finite(math.sqrt(periods)*mean/sd)
    if downside>0:answer['sortino']=finite(math.sqrt(periods)*mean/downside)
    if downside<=0:answer['sortino_reason']='No negative excess observations; downside semideviation is zero'
    answer['spacing_source_seconds']=int(np.diff(times)[0]);return answer


def scaled_costs(spec,factor,mode='multiplier'):
    if mode=='add_spread_points':
        if factor==0:return spec
        return replace(spec,costs=replace(spec.costs,spread_points=spec.costs.spread_points+factor,mode='declared_cost_scenario',
            declaration=spec.costs.declaration+f'; explicit additional-spread scenario +{factor} points; other assumptions unchanged'))
    fields=('spread_points','slippage_points_per_side','commission_account_per_lot_per_side',
        'financing_long_account_per_lot_per_day','financing_short_account_per_lot_per_day')
    return replace(spec,costs=replace(spec.costs,**{key:getattr(spec.costs,key)*factor for key in fields}))


def benchmark_signals(signals,kind):
    trace,summary=signals;copy=trace.copy(deep=True);opportunities=copy.signal_eligible&copy.signal_action.isin([-1,1])
    copy.loc[opportunities,'signal_action']=1 if kind=='long_opportunities' else -1
    definition={'benchmark':kind,'source_opportunity_signals':summary}
    metadata={'dataset_id':summary['dataset_id'],'configuration_id':summary['configuration_id'],
        'signal_id':digest(canonical_json(definition)),**definition}
    return copy,metadata


def trade_arrays(result):
    bars=result['input_bars'];n=len(bars);values=np.full(n,np.nan);roi=values.copy();eligible=np.zeros(n,bool)
    if result['summary'].get('unresolved_trades',0):return values,roi,eligible,'Unresolved intrabar outcomes; do not select them away'
    spec=result['metadata']['specification'];extra=0 if spec['exit_policy']=='horizon_bar_close' else 1
    for row in result['trades'].to_dict('records'):
        # Complete maximum holding coverage is predeclared, even if an early
        # stop happened to reveal a near-end outcome. Avoid that selection bias.
        if row['status']=='closed' and row['entry_index']+spec['horizon']-1+extra<n:
            origin=int(row['origin_index']);values[origin]=row['net_pnl'];roi[origin]=row['net_return_pct_notional'];eligible[origin]=True
    return values,roi,eligible,None


def return_arrays(result):
    if not result['metadata'].get('portfolio_curve',True):
        _,roi,eligible,reason=trade_arrays(result);return roi,eligible,reason
    bars=result['input_bars'];equity=result['equity'].liquidation_equity.to_numpy(dtype=float)
    if not np.isfinite(equity).all() or np.any(equity<=0):return np.full(len(bars),np.nan),np.zeros(len(bars),bool),'Portfolio returns require positive finite equity and resolved outcomes'
    before=np.r_[result['summary']['initial_equity'],equity[:-1]]
    warm=bars.is_warmup.to_numpy(dtype=bool) if 'is_warmup' in bars else np.zeros(len(bars),bool)
    known=np.flatnonzero(~warm);mask=np.ones(len(bars),bool)
    mask[:int(known[0]) if len(known) else len(bars)]=False
    return 100*(equity/before-1),mask,None


def research_execution(dataset,signals,spec,plan,audit_path,*,base=None,cancelled=lambda:False,progress=lambda done,total:None,audit_changed=lambda:None):
    if not isinstance(plan,ProfitResearchSpec):raise ValueError('Declare profitability research settings')
    n=len(dataset.bars);options=plan.reliability;case_count=len(plan.cost_values)+1
    if n*options.replicates*len(options.block_lengths)*len(METRICS)>150000000:raise ValueError('Profitability resampling exceeds the work budget')
    if n*(case_count+len(METRICS))*8+options.replicates*len(options.block_lengths)*len(METRICS)>8000000:raise ValueError('Profitability research exceeds the memory budget')
    recipe=execution_recipe(dataset,signals,spec);base_id=digest(canonical_json(recipe))
    if base is not None and base['metadata']['simulation_id']!=base_id:raise ValueError('Base inputs/engine/settings changed; explicitly rerun the simulation')
    identity={'engine':'profitability-research.v1','source_sha256':RESEARCH_SOURCE_SHA256,'base_simulation_id':base_id,'specification':asdict(plan),
        'libraries':{name:version(name) for name in ('numpy','pandas','scipy','statsmodels','arch')}}
    rid=digest(canonical_json(identity));descriptors=[]
    for factor in plan.cost_values:descriptors.append({'trial_id':digest(canonical_json([rid,'cost',factor])),'kind':'cost_scenario','factor':factor})
    descriptors.append({'trial_id':digest(canonical_json([rid,'benchmark'])),'kind':'benchmark','benchmark':plan.benchmark})
    for metric in METRICS:descriptors.append({'trial_id':digest(canonical_json([rid,metric])),'kind':'uncertainty','metric':metric,'primary':metric in PRIMARY})
    audit=ResearchAudit(audit_path);run=audit.begin(identity,descriptors);audit_changed();cache={};rows=[];cases=[]
    def execute(candidate,source):
        key=digest(canonical_json(execution_recipe(dataset,source,candidate)))
        if key in cache:return cache[key],True
        value=registered_execution(dataset,source,candidate,audit_path,cancelled=cancelled,audit_changed=audit_changed)
        cache[key]=value;return value,False
    try:
        if base is None:base,_=execute(spec,signals)
        else:cache[base_id]=base
        for descriptor in descriptors[:len(plan.cost_values)]:
            if cancelled():raise RuntimeError('Profitability research cancelled')
            try:
                result,cached=execute(scaled_costs(spec,descriptor['factor'],plan.cost_grid_mode),signals)
                row={**descriptor,**result['summary'],'n':result['summary']['closed_trades'],'cached':cached,'simulation_id':result['metadata']['simulation_id'],
                    'trial_status':'excluded' if result['summary'].get('unresolved_trades',0) else 'valid' if result['summary']['closed_trades'] else 'empty','error':None}
            except Exception as error:
                if cancelled():raise
                row={**descriptor,'n':0,'trial_status':'excluded','error':str(error),'net_closed_pnl':None,'cached':False}
            rows.append(row);cases.append(row);progress(len(rows),len(descriptors)+options.replicates*len(options.block_lengths))
        benchmark=None;benchmark_error=None;descriptor=descriptors[len(plan.cost_values)]
        try:
            if plan.benchmark!='cash_zero':benchmark,cached=execute(spec,benchmark_signals(signals,plan.benchmark))
            else:cached=True
            count=benchmark['summary']['closed_trades'] if benchmark is not None else len(dataset.bars)
            rows.append({**descriptor,'n':count,'trial_status':'excluded' if benchmark is not None and benchmark['summary'].get('unresolved_trades',0) else 'valid',
                'cached':cached,'simulation_id':benchmark['metadata']['simulation_id'] if benchmark else None})
        except Exception as error:
            if cancelled():raise
            benchmark_error=str(error);rows.append({**descriptor,'n':0,'trial_status':'excluded','error':benchmark_error})
        result=_inference(base,benchmark,benchmark_error,plan,descriptors[len(plan.cost_values)+1:],cancelled,progress)
        rows.extend(result['summary'].to_dict('records'));table=pd.DataFrame(rows)
        result.update(scenarios=pd.DataFrame(cases),benchmark_summary=benchmark['summary'] if benchmark else {'kind':plan.benchmark,'error':benchmark_error},
            base=base,benchmark=benchmark,annualized_risk=annualized_risk(base,plan.annualization_periods,plan.annual_risk_free))
        closed=base['trades'].loc[base['trades'].status.eq('closed')]
        lot_sum=float(closed.lots.sum()) if len(closed) else 0.
        result['break_even']={'additional_roundtrip_fee_account_per_closed_lot':base['summary']['net_closed_pnl']/lot_sum if lot_sum and base['summary']['net_closed_pnl'] is not None else None,
            'scope':'Fixed recorded trade ledger only; negative allowance means cost reduction/rebate needed. Sizing/exits may change when costs change; this is not a strategy fee limit.'}
        result['metadata'].update(**identity,preview_id=rid,audit_run_id=run,source_manifest=dataset.manifest,
            cost_grid_note='Multipliers of zero cost/carry assumptions do not test unknown nonzero costs; use additional spread or enter explicit base costs.' if plan.cost_grid_mode=='multiplier' and all(getattr(spec.costs,k)==0 for k in ('spread_points','slippage_points_per_side','commission_account_per_lot_per_side','financing_long_account_per_lot_per_day','financing_short_account_per_lot_per_day')) else 'Re-simulated declared scenarios, not observed historical broker charges.',
            role='Exploratory preview: base scenario uncertainty only; cost grid descriptive. Repeated/selected searches are not globally controlled.',
            definitions={'benchmark':'Buy/sell on the same directional signal opportunities, applying the same execution policy on one common bar grid; trade counts/exits may differ. Cash is an explicit zero-return scenario.',
                'inference':'Full chronological grid, joint nonwrapping blocks and masks. Portfolio bar returns or complete-maximum-window independent event ROI; no IID trade resampling or future-end selection.',
                'conditioning':'Conditional on exported signals, sizing, fills and return process. Resamples do not refit/replay the entire adaptive strategy; stationarity and sufficient dependence support remain assumptions.',
                'timing':'OHLC ordering/cost/FX scenarios, not tick-consistent actual broker fills. Confidence intervals cannot repair unobserved intrabar paths or unknown costs.',
                'multiplicity':'Only the two requested base-scenario HAC mean tests are primary, corrected together; missing tests retain denominator with correction-only p=1. Other intervals are pointwise diagnostics.'})
        audit.finish(run,result={'summary':table,'metadata':result['metadata']});return result
    except Exception as error:audit.finish(run,error=str(error),cancelled=cancelled());raise
    finally:audit_changed()


def _inference(base,benchmark,benchmark_error,plan,descriptors,cancelled,progress):
    spec=plan.reliability;values,mask,reason=return_arrays(base);n=len(values)
    other,other_mask,other_reason=return_arrays(benchmark) if benchmark is not None else (np.full(n,np.nan),np.zeros(n,bool),benchmark_error) if benchmark_error else (np.zeros(n),mask.copy(),None)
    cash,trade_roi,trades,trade_reason=trade_arrays(base)
    bars=base['input_bars'];warm=bars.is_warmup.to_numpy(dtype=bool) if 'is_warmup' in bars else np.zeros(n,bool)
    known=np.flatnonzero(~warm);start=int(known[0]) if len(known) else n
    timestamps=bars.decision_timestamp.iloc[start:].reset_index(drop=True)
    values,mask,other,other_mask,cash,trade_roi,trades=[a[start:] for a in (values,mask,other,other_mask,cash,trade_roi,trades)];n=len(values)
    paired=mask&other_mask;excess=values-other;points={};scores={};reasons={};records=[];intervals=[]
    independent=not base['metadata'].get('portfolio_curve',True)
    units={'mean_net_pct':'% per complete event' if independent else '% per observed portfolio marking interval','mean_excess_pct':'percentage points vs matched benchmark',
        'win_rate':'probability','expectancy_account':base['metadata']['specification']['contract']['account_currency'],
        'median_trade_account':base['metadata']['specification']['contract']['account_currency'],'profit_factor':'ratio','total_return_pct':'% modeled portfolio return'}
    def estimate(metric,indices=None):
        index=np.arange(n) if indices is None else indices
        if metric in ('mean_net_pct','mean_excess_pct'):
            a,b=(values,mask) if metric=='mean_net_pct' else (excess,paired)
            selected=a[index][b[index]];return finite(stable_mean(selected)) if len(selected) else None
        selected=cash[index][trades[index]]
        if metric=='total_return_pct':
            if independent or reason:return None
            r=values[index][mask[index]]/100
            with np.errstate(over='ignore',invalid='ignore'):return finite(100*np.expm1(np.log1p(r).sum())) if len(r) and np.all(r>-1) else None
        if not len(selected):return None
        if metric=='win_rate':return float(np.mean(selected>0))
        if metric=='expectancy_account':return finite(stable_mean(selected))
        if metric=='median_trade_account':return float(np.median(selected))
        denominator=-selected[selected<0].sum()
        return finite(selected[selected>0].sum()/denominator) if denominator>0 else None
    for descriptor in descriptors:
        metric=descriptor['metric'];point=estimate(metric);points[metric]=point
        eligible=mask if metric in ('mean_net_pct','total_return_pct') else paired if metric=='mean_excess_pct' else trades
        support=int(eligible.sum());why=reason if metric in ('mean_net_pct','total_return_pct') else reason or other_reason if metric=='mean_excess_pct' else trade_reason
        if point is None:why=why or 'Undefined denominator or no complete observations'
        if support<spec.minimum_support:why=why or 'Below declared minimum support'
        lag=max(spec.hac_lags,base['metadata']['specification']['horizon']-1)
        phi=None
        if point is not None and support:
            if metric in ('mean_net_pct','mean_excess_pct','win_rate','expectancy_account'):
                observations=values if metric=='mean_net_pct' else excess if metric=='mean_excess_pct' else (cash>0).astype(float) if metric=='win_rate' else cash
                phi=np.where(eligible,observations-point,0.)*(n/support)
            elif metric=='profit_factor':
                positive=np.where(trades,np.maximum(cash,0),0);negative=np.where(trades,np.maximum(-cash,0),0);denominator=float(negative.mean())
                if denominator>0:phi=(positive-point*negative)/denominator
        if n//(lag+1)<spec.minimum_blocks or complete_informative_blocks(eligible,lag+1)<spec.minimum_blocks:why=why or 'Insufficient informative lag windows'
        interval=hac_interval(point,phi,lag,spec.confidence,correction=spec.hac_correction,metric='p_up' if metric=='win_rate' else metric,null=0. if metric in PRIMARY else None) if why is None and phi is not None else {
            'low':None,'high':None,'standard_error':None,'p_value':None,'reason':why or 'No HAC substitution for median or compounded total return'}
        if metric=='profit_factor' and interval['low'] is not None:interval['low']=max(0.,interval['low'])
        intervals.append({**descriptor,'method':'HAC (Bartlett, normal approximation)','confidence':spec.confidence,'block_length':None,**interval})
        if metric=='win_rate' and support:
            lo,hi=wilson_interval(int(np.sum(cash[trades]>0)),support,spec.confidence)
            intervals.append({**descriptor,'method':'Wilson (independence reference only)','confidence':spec.confidence,'block_length':None,'low':lo,'high':hi,'reason':'Does not account for trade dependence'})
        row={**descriptor,'estimate':point,'n':support,'timeline_n':n,'units':units[metric],'raw_p':interval['p_value'] if metric in PRIMARY else None,
            'adjusted_p':None,'hac_lags':lag,'hac_reason':interval['reason'],'trial_status':'valid' if interval['low'] is not None else 'empty' if not support else 'excluded'}
        records.append(row);scores[metric]=phi;reasons[metric]=why
    draws=[];meta=[];done=0;total=spec.replicates*len(spec.block_lengths)
    for length in spec.block_lengths:
        invalid={}
        for row in records:
            metric=row['metric'];eligible=mask if metric in ('mean_net_pct','total_return_pct') else paired if metric=='mean_excess_pct' else trades
            why=reasons[metric]
            if length<base['metadata']['specification']['horizon']:why=why or 'Block shorter than maximum holding horizon'
            if n//length<spec.minimum_blocks or complete_informative_blocks(eligible,length)<spec.minimum_blocks:why=why or 'Insufficient informative blocks'
            if metric=='total_return_pct' and independent:why='Independent events have no compounded portfolio return'
            invalid[metric]=why
        matrix=np.full((spec.replicates,len(METRICS)),np.nan);executed=0
        if any(value is None for value in invalid.values()):
            generator=MovingBlockBootstrap(length,np.arange(n),seed=spec.seed)
            for replicate in range(spec.replicates):
                if cancelled():raise RuntimeError('Profitability uncertainty cancelled')
                indices=generator.update_indices()
                for column,metric in enumerate(METRICS):
                    if invalid[metric] is None:matrix[replicate,column]=estimate(metric,indices)
                executed+=1;done+=1;progress(done,total)
        for column,row in enumerate(records):
            metric=row['metric'];sample=matrix[:,column];why=invalid[metric];lo=hi=None
            if why is None:
                if not np.isfinite(sample).all():why='At least one undefined replicate; strict interval withheld'
                elif np.ptp(sample)<=64*np.finfo(float).eps*max(float(np.max(np.abs(sample))),np.finfo(float).tiny):why='Degenerate bootstrap variation'
                else:lo,hi=map(float,np.quantile(sample,[(1-spec.confidence)/2,(1+spec.confidence)/2]))
            intervals.append({**{k:row[k] for k in ('trial_id','metric')},'method':'Moving-block percentile','confidence':spec.confidence,'block_length':length,'low':lo,'high':hi,'reason':why})
            if lo is not None:row['trial_status']='valid'
        draws.append(pd.DataFrame(matrix,columns=METRICS).assign(block_length=length,replicate=np.arange(spec.replicates)))
        meta.append({'block_length':length,'planned_replicates':spec.replicates,'executed_replicates':executed,'reasons':invalid})
    primary=[r for r in records if r['metric'] in PRIMARY];adjusted,family=adjust_family([r['raw_p'] for r in primary],spec.correction,spec.alpha)
    for row,value in zip(primary,adjusted):row['adjusted_p']=finite(value)
    family.update(tests=[{'trial_id':r['trial_id'],'metric':r['metric'],'null':0.} for r in primary])
    sample=pd.DataFrame({'decision_timestamp':timestamps,'strategy_return_pct':values,'strategy_eligible':mask,
        'benchmark_return_pct':other,'paired_eligible':paired,'trade_pnl_account':cash,'trade_roi_pct':trade_roi,'complete_trade_window':trades})
    return {'summary':pd.DataFrame(records),'intervals':pd.DataFrame(intervals),'draws':pd.concat(draws,ignore_index=True),'samples':sample,
        'influences':pd.DataFrame({'decision_timestamp':timestamps,**{k:v for k,v in scores.items() if v is not None}}),
        'metadata':{'family':family,'bootstrap':meta,'analysis_timeline_rows':n,'leading_warmup_rows_excluded':start,'warnings':['Finite-sample dependent coverage is approximate; preserve lag/block sensitivity and known undercoverage.',
            'Intervals are pointwise and conditional on exported decisions; not full-strategy refit uncertainty or market profitability validation.']+
            (['Fewer than ten expected bootstrap replicates in each confidence tail'] if spec.replicates*(1-spec.confidence)/2<10 else [])}}


def export_profit_research(result,destination):
    path=Path(destination);path.mkdir(parents=True,exist_ok=False)
    export_execution(result['base'],path/'base')
    if result['benchmark'] is not None:export_execution(result['benchmark'],path/'benchmark')
    for name in ('summary','intervals','draws','samples','influences','scenarios'):
        result[name].to_parquet(path/(name+'.parquet'),index=False);result[name].to_csv(path/(name+'.csv'),index=False,float_format='%.17g')
    (path/'research.json').write_bytes(canonical_json({key:result[key] for key in ('metadata','benchmark_summary','annualized_risk','break_even')}))
    members={str(p.relative_to(path)).replace('\\','/'):digest(p.read_bytes()) for p in path.rglob('*') if p.is_file()}
    (path/'COMPLETE').write_bytes(canonical_json({'preview_id':result['metadata']['preview_id'],'members':members}))
