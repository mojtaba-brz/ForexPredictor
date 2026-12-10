"""Matched horizon/regime descriptions and historically available rolling effects."""
import numpy as np
import pandas as pd
from importlib.metadata import version

from .domain import canonical_json,digest
from .regimes import RegimeSpec,fit_regimes,regime_frame,regime_categories,regime_mask
from .targets import TargetPolicy,research_targets
from .research import describe_outcomes as _describe


GROUPS=('All eligible','Long','Short','Neutral','Ambiguous')


def horizon_trial_plan(horizons,spec,has_signals):
    if not horizons or any(type(h) is not int or h<=0 for h in horizons):raise ValueError('horizons must be positive integer bar counts')
    if len(set(horizons))!=len(horizons):raise ValueError('duplicate horizons are not allowed')
    groups=GROUPS if has_signals else GROUPS[:1]
    plan=[{'horizon':h,'axis':axis,'category':category,'category_label':label,'group':group}
          for h in horizons for axis,category,label in regime_categories(spec) for group in groups]
    if len(plan)>20000:raise ValueError('Regime plan exceeds 20000 slices; reduce horizons or session windows')
    return [{**row,'trial_id':digest(canonical_json(row))} for row in plan]




def horizon_regime_results(dataset,horizons,spec=RegimeSpec(),*,discovery_rows,scope='post_discovery',
        target='close',target_policy=TargetPolicy(),buffer_column=None,signals=None,baseline_mode='within_regime',
        rolling_window=100,rolling_minimum=10,cancelled=lambda:False):
    if scope not in ('discovery','post_discovery','all') or baseline_mode not in ('within_regime','all_eligible'):
        raise ValueError('Declare discovery/post-discovery/all scope and within-regime/all-eligible baseline')
    if target not in ('close','body'):raise ValueError('Choose close-to-close or future candle body')
    if (type(rolling_window) is not int or type(rolling_minimum) is not int
            or not 1<=rolling_minimum<=rolling_window<=100000):raise ValueError('Require 1 <= rolling minimum <= rolling window <= 100000')
    bars=dataset.feature_frame();n=len(bars)
    groups=GROUPS if signals is not None else GROUPS[:1]
    # Account for raw targets, paired grids, regimes, and every exported rolling group.
    plan=horizon_trial_plan(horizons,spec,signals is not None)
    if n*(50+(40+11*len(groups))*len(horizons))+len(plan)*55>8000000:
        raise ValueError('Horizon research exceeds the cell budget; reduce range/horizons')
    column=buffer_column or dataset.buffer_columns[0]
    if column not in dataset.buffer_columns:raise ValueError('Select a buffer of this configuration')
    if signals is not None:
        trace,summary=signals
        if (summary['dataset_id']!=dataset.dataset_id or summary['configuration_id']!=dataset.configuration_id
                or not trace.index.equals(bars.index) or not trace.bar_open_timestamp.equals(bars.bar_open_timestamp)):
            raise ValueError('Signals belong to a different dataset/configuration/bar grid')
        known=trace.signal_eligible&~bars.is_warmup
        conditions={'All eligible':pd.Series(True,index=bars.index),'Long':trace.signal_action.eq(1),
            'Short':trace.signal_action.eq(-1),'Neutral':trace.signal_action.eq(0)&~trace.signal_ambiguous,'Ambiguous':trace.signal_ambiguous}
    else:
        known=bars[column].notna()&np.isfinite(bars[column])&~bars.is_warmup
        conditions={'All eligible':pd.Series(True,index=bars.index)}
    if cancelled():raise RuntimeError('Horizon research cancelled')
    fitted=fit_regimes(bars,spec,discovery_rows);regimes=regime_frame(bars,fitted)
    targets=research_targets(bars,horizons,target_policy,cancelled=cancelled)
    cutoff=int(bars.decision_timestamp.iloc[discovery_rows-1]);positions=np.arange(n)
    results=[];paired=[];rolling=[]
    categories=regime_categories(spec)
    for h in horizons:
        if cancelled():raise RuntimeError('Horizon research cancelled')
        y=targets[f'return_pct_h{h}' if target=='close' else f'future_body_pct_h{h}'];direction=targets[f'{target}_direction_h{h}']
        endpoint=bars.decision_timestamp.shift(-min(h,n))
        selected=pd.Series(True,index=bars.index)
        if scope=='discovery':selected=(positions<discovery_rows)&(positions+min(h,n)<discovery_rows)&endpoint.le(cutoff)
        elif scope=='post_discovery':selected=pd.Series(positions>=discovery_rows,index=bars.index)
        base=selected&known&y.notna()&direction.notna()
        grid=pd.DataFrame({'bar_open_timestamp':bars.bar_open_timestamp,'decision_timestamp':bars.decision_timestamp,
            'horizon':h,'forward_return_pct':y,'direction':direction,'endpoint_decision_timestamp':endpoint,
            'in_scope':selected,'eligible':base,'is_warmup':bars.is_warmup,'known_input':known,
            'neutral_excluded':targets[f'{target}_neutral_h{h}'].fillna(False)&(target_policy.neutral_mode=='conditional_binary')})
        for group,mask in conditions.items():grid['group_'+group]=mask
        paired.append(grid)
        for axis,category,label in categories:
            if cancelled():raise RuntimeError('Horizon research cancelled')
            membership=regime_mask(regimes,axis,category)
            available=regimes.trend_regime.notna() if axis=='trend' else regimes.volatility_regime.notna() if axis=='volatility' else pd.Series(True,index=bars.index)
            category_base=base&membership
            baseline=category_base if baseline_mode=='within_regime' else base&available
            baseline_stats=_describe(y[baseline],direction[baseline])
            for group,condition in conditions.items():
                mask=category_base&condition;stats=_describe(y[mask],direction[mask]);count=stats['n'];base_n=baseline_stats['n']
                excess=stats['mean_return_pct']-baseline_stats['mean_return_pct'] if count and base_n else None
                if excess is not None and not np.isfinite(excess):excess=None
                standardized=excess/baseline_stats['std_return_pct'] if excess is not None and baseline_stats['std_return_pct'] else None
                if standardized is not None and not np.isfinite(standardized):standardized=None
                row={'horizon':h,'axis':axis,'category':category,'category_label':label,'group':group,**stats,
                    'category_eligible_n':int(category_base.sum()),'axis_eligible_n':int((base&available).sum()),'baseline_n':base_n,
                    'baseline_mean_return_pct':baseline_stats['mean_return_pct'],'mean_excess_return_pct':excess,
                    'standardized_mean_excess':standardized,
                    'coverage':count/base_n if base_n else None,'unknown_regime_rows':int((selected&~available).sum()),
                    'missing_target_rows':int((selected&y.isna()).sum()),'unknown_input_rows':int((selected&~known&~bars.is_warmup).sum()),
                    'warmup_rows':int((selected&bars.is_warmup).sum()),
                    'neutral_excluded':int((selected&known&membership&grid.neutral_excluded).sum()),
                    'status':'valid' if count else 'empty','reason':None if count else 'No eligible observations in this requested slice'}
                for name in ('up','down','flat'):
                    p=stats['p_'+name];reference=baseline_stats['p_'+name]
                    row.update({f'baseline_p_{name}':reference,f'lift_{name}_pp':100*(p-reference) if p is not None and reference is not None else None,
                        f'relative_lift_{name}':p/reference if p is not None and reference else None})
                identity={key:row[key] for key in ('horizon','axis','category','category_label','group')}
                row['trial_id']=digest(canonical_json(identity));results.append(row)
        # Move each realized label to its actual endpoint close before rolling.
        # Missing bars/conditions remain on the full timeline rather than compressing event rows.
        shift=min(h,n)
        base_returns=y.where(base).shift(shift);base_up=direction.eq(1).astype(float).where(base).shift(shift)
        base_count=base_returns.rolling(rolling_window,min_periods=1).count()
        base_mean=base_returns.rolling(rolling_window,min_periods=1).mean().where(base_count>=rolling_minimum).where(lambda values:np.isfinite(values))
        base_probability=base_up.rolling(rolling_window,min_periods=1).mean().where(base_count>=rolling_minimum)
        for group,condition in conditions.items():
            values=y.where(base&condition).shift(shift);success=direction.eq(1).astype(float).where(base&condition).shift(shift)
            count=values.rolling(rolling_window,min_periods=1).count()
            mean=values.rolling(rolling_window,min_periods=1).mean().where(count>=rolling_minimum).where(lambda values:np.isfinite(values))
            probability=success.rolling(rolling_window,min_periods=1).mean().where(count>=rolling_minimum)
            rolling.append(pd.DataFrame({'asof_decision_timestamp':bars.decision_timestamp,'horizon':h,'group':group,
                'n':count.astype(int),'baseline_n':base_count.astype(int),'mean_return_pct':mean,'p_up':probability,
                'baseline_mean_return_pct':base_mean,'baseline_p_up':base_probability,
                'mean_excess_return_pct':(mean-base_mean).where(lambda values:np.isfinite(values)),'lift_up_pp':100*(probability-base_probability)}))
    table=pd.DataFrame(results)
    recipe={'schema_version':1,'engine':'horizons.v1','dataset_id':dataset.dataset_id,'configuration_id':dataset.configuration_id,
        'source_id':dataset.manifest['source_id'],'symbol':dataset.manifest['symbol'],'timeframe':dataset.manifest['timeframe'],
        'horizons':list(horizons),'discovery_rows':discovery_rows,'scope':scope,'target':target,'target_policy':target_policy.to_dict(),
        'buffer_column':column,'regime_fit':fitted.to_dict(),'regime_fit_id':fitted.fit_id,'baseline_mode':baseline_mode,
        'rolling_window':rolling_window,'rolling_minimum':rolling_minimum,
        'signals':{k:v for k,v in signals[1].items() if k in ('feature_id','signal_id','mode','conflict_policy','feature_definition','signal_definition')} if signals else None}
    metadata={**recipe,'preview_id':digest(canonical_json(recipe)),'planned_slices':len(plan),'valid_slices':int(table.n.gt(0).sum()),
        'dataset_manifest':dataset.manifest,'data_diagnostics':dataset.diagnostics,
        'libraries':{name:version(name) for name in ('numpy','pandas','matplotlib')},
        'numeric_policy':'Nonfinite descriptive statistics remain missing without trimming; eligible counts are preserved',
        'empty_slices':int(table.n.eq(0).sum()),'groups':list(conditions),'categories':[{'axis':a,'category':c,'label':l} for a,c,l in categories],
        'formulas':{'trend_efficiency':'abs(close[t]-close[t-W])/sum(abs(diff(close)), t-W+1..t); a constant complete window has efficiency zero',
            'trend_labels':'efficiency > discovery quantile and signed net change => up/down trend; otherwise range; ties remain range',
            'volatility':'population std (ddof=0) of trailing W one-bar simple percentage returns; full window required',
            'volatility_labels':'<= lower discovery quantile: low; <= upper: middle; > upper: high; ties/empty categories retained',
            'session':'decision timestamp in declared source-clock [start,end); wrapping/overlap allowed; outside sessions retained',
            'standardized_mean_excess':'(conditional mean - baseline mean) / baseline sample std; descriptive, not an independent-groups effect test',
            'rolling':'overall regimes only; shift each event outcome to endpoint decision time, then roll on W full actual bars; minimum counts for each mean/probability',
            'returns':targets.attrs['formulas']},
        'session_overlap_rows':int(regimes.session_memberships.gt(1).sum()),'clock_semantics':dataset.manifest['clock_semantics'],
        'scope_note':'Discovery/all views are exploratory in-sample for regime thresholds; post-discovery uses fixed discovery definitions',
        'sample_definition':'Same configuration/source, availability, scope, neutral policy and actual-bar horizon; baseline within regime or across the same axis availability',
        'slice_policy':'All planned slices retained, including empty categories and ambiguous actions; sessions and priority conflict groups may overlap; slices are not independent',
        'inference':'Descriptive preview only. CI/p/q, dependence-aware inference, frozen families and locked holdouts remain Phase 4; no profitability claim.'}
    return {'summary':table,'input_bars':dataset.bars,'paired':pd.concat(paired,ignore_index=True),'regimes':pd.concat([bars[['bar_open_timestamp','decision_timestamp']],regimes],axis=1),
            'rolling':pd.concat(rolling,ignore_index=True),'metadata':metadata}
