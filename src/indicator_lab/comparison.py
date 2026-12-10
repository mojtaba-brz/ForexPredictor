"""Independent selections, explicit common-market samples and paired forecasts."""
from dataclasses import dataclass,asdict
from importlib.metadata import version
import json
import warnings

import numpy as np
import pandas as pd

from .domain import canonical_json,digest
from .features import FeatureDefinition,ExpressionEngine
from .signals import SignalDefinition,evaluate_signals
from .targets import TargetPolicy,research_targets
from .research import describe_outcomes
from .horizons import GROUPS


RANK_METRICS=('lift_up_pp','mean_excess_return_pct','mean_return_pct','p_up','pearson','spearman','direction_accuracy')
KEY=['bar_open_timestamp','decision_timestamp','endpoint_open_timestamp','endpoint_decision_timestamp']


@dataclass(frozen=True)
class ComparisonSelection:
    dataset:object
    label:str
    buffer_column:str='buffer_0'
    feature:FeatureDefinition|None=None
    signal:SignalDefinition|None=None
    group:str='All eligible'
    source_path:str|None=None

    def __post_init__(self):
        if not isinstance(self.label,str) or not self.label.strip() or len(self.label)>160:raise ValueError('Give the selection a label of 1-160 characters')
        if self.buffer_column not in self.dataset.buffer_columns:raise ValueError('Select a buffer of this dataset')
        if self.feature is not None and self.signal is not None:raise ValueError('Pin features and signal rules separately')
        for definition in (self.feature,self.signal):
            if definition is not None and definition.configuration_id!=self.dataset.configuration_id:raise ValueError('Definitions must belong to this configuration')
        if self.group not in GROUPS or (self.signal is None and self.group!='All eligible'):raise ValueError('Condition groups require an explicit signal definition')

    @property
    def cohort(self):
        m=self.dataset.manifest
        return {key:m[key] for key in ('source_id','symbol','timeframe','clock_semantics','synthetic')}
    @property
    def cohort_id(self):return digest(canonical_json(self.cohort))
    @property
    def kind(self):return 'rules' if self.signal is not None else 'feature' if self.feature is not None else 'buffer'
    def definition(self):
        return {'dataset_id':self.dataset.dataset_id,'configuration_id':self.dataset.configuration_id,'buffer_column':self.buffer_column,
            'feature':self.feature.to_dict() if self.feature else None,'signal':self.signal.to_dict() if self.signal else None,
            'group':self.group,'kind':self.kind}
    @property
    def selection_id(self):return digest(canonical_json(self.definition()))
    def to_dict(self):return {**self.definition(),'selection_id':self.selection_id,'label':self.label,'cohort_id':self.cohort_id,
        'cohort':self.cohort,'source_path':self.source_path}


@dataclass(frozen=True)
class ComparisonSpec:
    scope:str='all'
    split_timestamp:int|None=None
    start_timestamp:int|None=None
    stop_timestamp:int|None=None
    target:str='close'
    target_policy:TargetPolicy=TargetPolicy()
    rank_metric:str='lift_up_pp'
    minimum_support:int=20
    stability_window:int=100
    stability_stride:int=50

    def __post_init__(self):
        if self.scope not in ('all','discovery','post_discovery') or self.target not in ('close','body') or not isinstance(self.target_policy,TargetPolicy):raise ValueError('Declare the comparison scope, target and neutral policy')
        for value in (self.split_timestamp,self.start_timestamp,self.stop_timestamp):
            if value is not None and (type(value) is not int or value<=0):raise ValueError('Date bounds must be positive source-clock integer timestamps')
        if self.scope!='all' and self.split_timestamp is None:raise ValueError('A source-clock split is required for discovery/post-discovery')
        if self.start_timestamp is not None and self.stop_timestamp is not None and self.start_timestamp>=self.stop_timestamp:
            raise ValueError('Start must precede stop')
        if (self.rank_metric not in RANK_METRICS or type(self.minimum_support) is not int or not 2<=self.minimum_support<=100000
                or type(self.stability_window) is not int or not 2<=self.stability_window<=100000
                or type(self.stability_stride) is not int or not 1<=self.stability_stride<=100000):raise ValueError('Declare a supported ranking metric and bounded support/window/stride')
    def to_dict(self):return asdict(self)


def _layout(selections,horizons,spec,references):
    if not 2<=len(selections)<=16 or len({s.selection_id for s in selections})!=len(selections):raise ValueError('Choose 2-16 distinct independent selections')
    if not horizons or any(type(h) is not int or h<=0 for h in horizons) or len(set(horizons))!=len(horizons):raise ValueError('Use unique positive integer horizons')
    if not isinstance(spec,ComparisonSpec):raise ValueError('Declare the comparison specification')
    cohorts={}
    for selection in selections:cohorts.setdefault(selection.cohort_id,[]).append(selection)
    refs=dict(references or {})
    if set(refs)-set(cohorts):raise ValueError('Reference belongs to an unselected cohort')
    anchors={};timelines={}
    for cohort,members in cohorts.items():
        refs.setdefault(cohort,members[0].selection_id)
        if refs[cohort] not in {s.selection_id for s in members}:raise ValueError('Reference must belong to the same selected feed/symbol/timeframe/clock')
        data={s.dataset.dataset_id:s.dataset for s in members}
        timeline=np.unique(np.concatenate([d.bars.decision_timestamp.to_numpy(dtype=np.int64) for d in data.values()]))
        timelines[cohort]=timeline;points=sorted(set(range(0,len(timeline),spec.stability_stride))|{len(timeline)-1})
        anchors[cohort]=[{'asof_timestamp':int(timeline[i]),'window_start_timestamp':int(timeline[max(0,i-spec.stability_window+1)])} for i in points
            if (spec.start_timestamp is None or timeline[i]>=spec.start_timestamp) and (spec.stop_timestamp is None or timeline[i]<=spec.stop_timestamp)
            and (spec.scope=='all' or (timeline[i]<=spec.split_timestamp if spec.scope=='discovery' else timeline[i]>spec.split_timestamp))]
    return cohorts,refs,anchors,timelines


def _identity(kind,selection,horizon,**extra):
    row={'kind':kind,'selection_id':selection.selection_id,'cohort_id':selection.cohort_id,'horizon':horizon,**extra}
    return {**row,'trial_id':digest(canonical_json(row))}


def comparison_trial_plan(selections,horizons,spec,references=None):
    cohorts,refs,anchors,timelines=_layout(selections,horizons,spec,references);plan=[]
    size=sum(len(horizons)*(2+(s.selection_id!=refs[s.cohort_id])+len(anchors[s.cohort_id])) for s in selections)
    if size>20000:raise ValueError('Comparison exceeds 20000 planned slices; increase stability stride or reduce dates/selections/horizons')
    for s in selections:
        for h in horizons:
            plan.extend(_identity('estimate',s,h,sample=sample) for sample in ('own','common'))
            if s.selection_id!=refs[s.cohort_id]:plan.append(_identity('pair',s,h,reference_id=refs[s.cohort_id]))
            plan.extend(_identity('stability',s,h,**point) for point in anchors[s.cohort_id])
    if len(plan)>20000:raise ValueError('Comparison exceeds 20000 planned slices; increase stability stride or reduce dates/selections/horizons')
    return plan


def _finite(value):return float(value) if value is not None and np.isfinite(value) else None


def _mean(values):
    if not len(values):return None
    scale=float(values.abs().max()) or 1.
    return _finite(np.mean(values.to_numpy()/scale)*scale)


def _correlation(x,y,method):
    from scipy import stats
    if len(x)<2:return None,'Fewer than two paired observations'
    if x.nunique()<2 or y.nunique()<2:return None,'Constant feature or target'
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        value=stats.pearsonr(x,y).statistic if method=='pearson' else stats.spearmanr(x,y).statistic
    return _finite(value),'; '.join(str(v.message) for v in caught) or None


def _stats(grid,base,condition,selection):
    mask=base&condition;y=grid.forward_return_pct;direction=grid.direction
    values=describe_outcomes(y[mask],direction[mask]);baseline=describe_outcomes(y[base],direction[base]);n=values['n'];bn=baseline['n']
    action=mask&grid.action.isin([-1,1])
    values.update(baseline_n=bn,baseline_mean_return_pct=baseline['mean_return_pct'],coverage=n/bn if bn else None,
        mean_excess_return_pct=_finite(values['mean_return_pct']-baseline['mean_return_pct']) if n and bn else None,
        accuracy_n=int(action.sum()),direction_accuracy=float(grid.loc[action,'action'].eq(direction[action]).mean()) if action.any() else None)
    for label in ('up','down','flat'):
        p=values['p_'+label];b=baseline['p_'+label]
        values.update({f'baseline_p_{label}':b,f'lift_{label}_pp':_finite(100*(p-b)) if n and bn else None,
            f'relative_lift_{label}':p/b if n and b else None})
    for method in ('pearson','spearman'):
        value,reason=(None,'Rule selection; pin a feature separately for feature/return diagnostics') if selection.kind=='rules' else _correlation(grid.loc[mask,'feature_value'],y[mask],method)
        values[method]=value;values[method+'_reason']=reason
    return values


def _rank_value(grid,base,selection,spec):
    mask=base&grid.condition;n=int(mask.sum());metric=spec.rank_metric
    if metric=='direction_accuracy':
        mask=mask&grid.action.isin([-1,1]);n=int(mask.sum())
        value=float(grid.loc[mask,'action'].eq(grid.loc[mask,'direction']).mean()) if n else None
    elif metric in ('pearson','spearman'):
        value=None if selection.kind=='rules' else _correlation(grid.loc[mask,'feature_value'],grid.loc[mask,'forward_return_pct'],metric)[0]
    else:
        y=grid.forward_return_pct
        if metric in ('p_up','lift_up_pp'):
            value=float(grid.loc[mask,'direction'].eq(1).mean()) if n else None
            if metric=='lift_up_pp':value=100*(value-float(grid.loc[base,'direction'].eq(1).mean())) if n and base.any() else None
        else:
            value=_finite(np.mean(y[mask].to_numpy()/max(1.,float(y[mask].abs().max())))*max(1.,float(y[mask].abs().max()))) if n else None
            if metric=='mean_excess_return_pct':
                scale=max(1.,float(y[base].abs().max())) if base.any() else 1.
                value=_finite(value-np.mean(y[base].to_numpy()/scale)*scale) if value is not None and base.any() else None
    if n<spec.minimum_support:return None,n,'Below declared minimum support'
    return _finite(value),n,None if value is not None else 'Metric undefined for this selection/window'


def _ranks(frame,by,value_column,support_column,minimum):
    frame['rank']=np.nan
    for _,rows in frame.groupby(by,sort=False):
        eligible=rows[value_column].notna()&rows[support_column].ge(minimum)
        if int(eligible.sum())>=2:frame.loc[rows.index[eligible],'rank']=rows.loc[eligible,value_column].rank(method='average',ascending=False)
    return frame


def comparison_results(selections,horizons,spec=ComparisonSpec(),*,references=None,cancelled=lambda:False):
    plan=comparison_trial_plan(selections,horizons,spec,references);cohorts,refs,anchors,timelines=_layout(selections,horizons,spec,references)
    unique={s.dataset.dataset_id:s.dataset for s in selections};rows=sum(len(s.dataset.bars) for s in selections)
    if rows*len(horizons)*48+sum(len(d.bars) for d in unique.values())*len(horizons)*20+len(plan)*40>8000000:
        raise ValueError('Comparison exceeds the cell budget; reduce dates/selections/horizons or increase stability stride')
    if cancelled():raise RuntimeError('Comparison cancelled')
    conflicts={};features={};targets={}
    for cohort,members in cohorts.items():
        data={s.dataset.dataset_id:s.dataset for s in members}
        ledger=pd.concat([d.bars[['bar_open_timestamp','open','high','low','close']] for d in data.values()],ignore_index=True)
        conflicts[cohort]=ledger.groupby('bar_open_timestamp')[['open','high','low','close']].nunique(dropna=False).gt(1).any(axis=1).loc[lambda values:values].index
    grids={}
    for s in selections:
        if cancelled():raise RuntimeError('Comparison cancelled')
        data=s.dataset;sid=s.selection_id
        if data.dataset_id not in features:
            features[data.dataset_id]=data.feature_frame();targets[data.dataset_id]=research_targets(features[data.dataset_id],horizons,spec.target_policy,cancelled=cancelled)
        bars=features[data.dataset_id];t=targets[data.dataset_id]
        action=pd.Series(np.nan,index=bars.index);ambiguous=pd.Series(False,index=bars.index);condition=pd.Series(True,index=bars.index)
        if s.signal is not None:
            dummy=FeatureDefinition.from_expression(data.configuration_id,{'op':'column','name':s.buffer_column})
            trace,_=evaluate_signals(data,dummy,s.signal,cancelled=cancelled)
            known=trace.signal_eligible;values=pd.Series(np.nan,index=bars.index);action=trace.signal_action;ambiguous=trace.signal_ambiguous
            condition={'All eligible':condition,'Long':action.eq(1),'Short':action.eq(-1),
                'Neutral':action.eq(0)&~ambiguous,'Ambiguous':ambiguous}[s.group]
        else:
            values=ExpressionEngine(bars,cancelled=cancelled).evaluate(json.loads(s.feature.expression_json)) if s.feature else bars[s.buffer_column]
            known=np.isfinite(values)&~bars.is_warmup
        for h in horizons:
            y=t[f'return_pct_h{h}' if spec.target=='close' else f'future_body_pct_h{h}'];direction=t[f'{spec.target}_direction_h{h}']
            endpoint=bars.decision_timestamp.shift(-min(h,len(bars)));endpoint_open=bars.bar_open_timestamp.shift(-min(h,len(bars)))
            scope=pd.Series(True,index=bars.index)
            if spec.start_timestamp is not None:scope &= bars.decision_timestamp.ge(spec.start_timestamp)
            if spec.stop_timestamp is not None:scope &= endpoint.le(spec.stop_timestamp)&bars.decision_timestamp.le(spec.stop_timestamp)
            if spec.scope=='discovery':scope &= bars.decision_timestamp.le(spec.split_timestamp)&endpoint.le(spec.split_timestamp)
            elif spec.scope=='post_discovery':scope &= bars.decision_timestamp.gt(spec.split_timestamp)
            conflict=bars.bar_open_timestamp.isin(conflicts[s.cohort_id])|endpoint_open.isin(conflicts[s.cohort_id])
            grid=pd.DataFrame({'selection_id':sid,'cohort_id':s.cohort_id,'horizon':h,'bar_open_timestamp':bars.bar_open_timestamp,
                'decision_timestamp':bars.decision_timestamp,'endpoint_open_timestamp':endpoint_open,'endpoint_decision_timestamp':endpoint,
                'forward_return_pct':y,'direction':direction,'feature_value':values,'action':action,'ambiguous':ambiguous,'condition':condition,
                'in_scope':scope,'known_input':known,'is_warmup':bars.is_warmup,'price_history_conflict':conflict,
                'neutral_excluded':t[f'{spec.target}_neutral_h{h}'].fillna(False)&(spec.target_policy.neutral_mode=='conditional_binary')})
            grid['eligible_own']=scope&known&~bars.is_warmup&direction.notna()&y.notna();grid['eligible_common']=False;grids[sid,h]=grid
    for cohort,members in cohorts.items():
        for h in horizons:
            common=None
            for s in members:
                grid=grids[s.selection_id,h];index=pd.MultiIndex.from_frame(grid.loc[grid.eligible_own&~grid.price_history_conflict,KEY])
                common=index if common is None else common.intersection(index,sort=False)
            for s in members:
                grid=grids[s.selection_id,h];grid['eligible_common']=grid.eligible_own&~grid.price_history_conflict&pd.MultiIndex.from_frame(grid[KEY]).isin(common)
    estimates=[];pairs=[];joint=[];stability=[]
    for s in selections:
        for h in horizons:
            if cancelled():raise RuntimeError('Comparison cancelled')
            grid=grids[s.selection_id,h]
            for sample in ('own','common'):
                base=grid['eligible_'+sample];stats=_stats(grid,base,grid.condition,s)
                estimate={**_identity('estimate',s,h,sample=sample),'label':s.label,**stats,'own_base_n':int(grid.eligible_own.sum()),
                    'symbol':s.cohort['symbol'],'timeframe':s.cohort['timeframe'],'source':s.cohort['source_id'][:10],'selection_kind':s.kind,'condition_group':s.group,
                    'common_base_n':int(grid.eligible_common.sum()),'common_base_coverage':float(grid.eligible_common.sum()/grid.eligible_own.sum()) if grid.eligible_own.any() else None,
                    'price_conflict_rows':int(grid.price_history_conflict.sum()),'missing_target_rows':int(grid.forward_return_pct.isna().sum()),
                    'warmup_rows':int(grid.is_warmup.sum()),'unknown_input_rows':int((~grid.known_input&~grid.is_warmup).sum()),
                    'neutral_excluded':int((grid.in_scope&grid.known_input&grid.neutral_excluded).sum()),
                    'status':'valid' if stats['n'] else 'empty','reason':None if stats['n'] else 'No eligible observations in this requested sample'}
                estimate['rank_support_n']=stats['accuracy_n'] if spec.rank_metric=='direction_accuracy' else stats['n'];estimates.append(estimate)
            for point in anchors[s.cohort_id]:
                if cancelled():raise RuntimeError('Comparison cancelled')
                base=grid.eligible_common&grid.endpoint_decision_timestamp.between(point['window_start_timestamp'],point['asof_timestamp'])
                value,support,reason=_rank_value(grid,base,s,spec)
                stability.append({**_identity('stability',s,h,**point),'label':s.label,'n':int((base&grid.condition).sum()),
                    'symbol':s.cohort['symbol'],'timeframe':s.cohort['timeframe'],
                    'baseline_n':int(base.sum()),'metric_n':support,'metric_value':value,'reason':reason})
    estimates=pd.DataFrame(estimates);_ranks(estimates,['cohort_id','horizon','sample'],spec.rank_metric,'rank_support_n',spec.minimum_support)
    by_id={s.selection_id:s for s in selections}
    for s in selections:
        ref_id=refs[s.cohort_id]
        if ref_id==s.selection_id:continue
        for h in horizons:
            if cancelled():raise RuntimeError('Comparison cancelled')
            columns=KEY+['eligible_common','condition','action','ambiguous','forward_return_pct','direction']
            pair=grids[s.selection_id,h][columns].merge(grids[ref_id,h][columns],on=KEY[:2],how='outer',suffixes=('_selection','_reference'),validate='one_to_one').sort_values(KEY[:2]).reset_index(drop=True)
            base=pair.eligible_common_selection.eq(True)&pair.eligible_common_reference.eq(True)&pair.endpoint_open_timestamp_selection.eq(pair.endpoint_open_timestamp_reference)&pair.endpoint_decision_timestamp_selection.eq(pair.endpoint_decision_timestamp_reference)
            predicted=base&pair.condition_selection.eq(True)&pair.condition_reference.eq(True)&pair.action_selection.isin([-1,1])&pair.action_reference.isin([-1,1])
            pair['common_base']=base;pair['paired_prediction']=predicted
            pair['correct_selection']=pair.action_selection.eq(pair.direction_selection).astype(float).where(predicted)
            pair['correct_reference']=pair.action_reference.eq(pair.direction_reference).astype(float).where(predicted)
            pair['correctness_difference']=pair.correct_selection-pair.correct_reference
            with np.errstate(over='ignore',invalid='ignore'):
                contrast=(pair.action_selection*pair.forward_return_pct_selection-pair.action_reference*pair.forward_return_pct_reference).where(predicted)
            pair['signed_event_return_difference_pct']=contrast.where(np.isfinite(contrast))
            pair['selection_id']=s.selection_id;pair['reference_id']=ref_id;pair['cohort_id']=s.cohort_id;pair['horizon']=h;joint.append(pair)
            own=estimates.loc[estimates.selection_id.eq(s.selection_id)&estimates.horizon.eq(h)&estimates['sample'].eq('common')].iloc[0]
            reference=estimates.loc[estimates.selection_id.eq(ref_id)&estimates.horizon.eq(h)&estimates['sample'].eq('common')].iloc[0]
            def gap(name):return _finite(own[name]-reference[name]) if pd.notna(own[name]) and pd.notna(reference[name]) else None
            pairs.append({**_identity('pair',s,h,reference_id=ref_id),'label':s.label,'reference_label':by_id[ref_id].label,'n':int(base.sum()),
                'symbol':s.cohort['symbol'],'timeframe':s.cohort['timeframe'],
                'selected_n':int(own['n']),'reference_selected_n':int(reference['n']),'conditional_mean_gap_pct':gap('mean_return_pct'),
                'conditional_up_gap_pp':100*gap('p_up') if gap('p_up') is not None else None,
                'paired_prediction_n':int(predicted.sum()),'paired_accuracy_gap_pp':_finite(100*pair.correctness_difference.mean()) if predicted.any() else None,
                'paired_signed_event_gap_pct':_mean(pair.signed_event_return_difference_pct.dropna()),
                'paired_event_return_n':int(pair.signed_event_return_difference_pct.notna().sum()),
                'paired_event_reason':'Nonfinite signed event-return contrasts remain missing; prediction counts are retained' if int(pair.signed_event_return_difference_pct.notna().sum())<int(predicted.sum()) else None,
                'paired_reason':None if predicted.any() else 'No simultaneous usable directional forecasts under the declared conflict policies',
                'reason':None if base.any() else 'No common eligible dates and matching endpoints in this cohort'})
    stability=pd.DataFrame(stability,columns=['kind','selection_id','cohort_id','horizon','asof_timestamp','window_start_timestamp','trial_id','label','symbol','timeframe','n','baseline_n','metric_n','metric_value','reason'])
    _ranks(stability,['cohort_id','horizon','asof_timestamp'],'metric_value','metric_n',spec.minimum_support)
    rank_summary=[]
    for s in selections:
        for h in horizons:
            ranks=stability.loc[stability.selection_id.eq(s.selection_id)&stability.horizon.eq(h),'rank'].dropna()
            rank_summary.append({'selection_id':s.selection_id,'cohort_id':s.cohort_id,'label':s.label,'horizon':h,'supported_windows':len(ranks),
                'symbol':s.cohort['symbol'],'timeframe':s.cohort['timeframe'],
                'total_windows':len(anchors[s.cohort_id]),'mean_rank':_finite(ranks.mean()) if len(ranks) else None,
                'std_rank':_finite(ranks.std(ddof=1)) if len(ranks)>1 else None,'minimum_rank':_finite(ranks.min()) if len(ranks) else None,
                'maximum_rank':_finite(ranks.max()) if len(ranks) else None,'last_supported_rank':_finite(ranks.iloc[-1]) if len(ranks) else None})
    pairs=pd.DataFrame(pairs,columns=list(pairs[0]) if pairs else ['kind','selection_id','cohort_id','horizon','reference_id','trial_id','label','reference_label','n','conditional_mean_gap_pct','conditional_up_gap_pp','paired_prediction_n','paired_accuracy_gap_pp','paired_signed_event_gap_pct','paired_event_return_n','paired_event_reason','paired_reason','reason'])
    trial_summary=pd.concat([estimates,pairs,stability],ignore_index=True,sort=False)
    recipe={'schema_version':1,'engine':'comparison.v1','selections':[s.to_dict() for s in selections],'horizons':list(horizons),'specification':spec.to_dict(),'references':refs}
    metadata={**recipe,'preview_id':digest(canonical_json(recipe)),'planned_slices':len(plan),'valid_slices':int(trial_summary.n.gt(0).sum()),'empty_slices':int(trial_summary.n.eq(0).sum()),
        'cohorts':{key:{**members[0].cohort,'selection_ids':[s.selection_id for s in members],'price_conflict_timestamps':[int(v) for v in conflicts[key]]} for key,members in cohorts.items()},
        'sample_policy':'Own: each selection availability. Common: intersection within feed/symbol/timeframe/source-clock cohort, matching start/decision/actual endpoint timestamps and consistent OHLC. Conditions do not define the availability intersection.',
        'price_revision_policy':'Own results retained; any conflicting shared start/endpoint OHLC bar is excluded from all common/paired results and reported',
        'paired_policy':'Paired correctness and signed predictive event returns require both selections to issue selected +/-1 forecast actions on the same common date. Actions honor the declared conflict priority; unresolved conflicts and neutral actions abstain. No execution costs/fills/equity are inferred.',
        'conditional_gap_policy':'A difference of conditional means/probabilities may involve different condition-event subsets. It is not a paired t-test; joint masks/full timeline are retained for later dependence-aware ratio inference.',
        'ranking_policy':'Descending declared metric, average exact ties; require minimum support and two supported selections in the same cohort. Rank stability uses full union decision timeline windows, only labels realized by each anchor; not a locked test.',
        'scope_policy':'Start/stop refer to source-clock decisions, inclusive; labels ending after stop/discovery split are purged; post-discovery origins follow the split',
        'feature_policy':'Each buffer/feature is compared independently with its future target; rule selections use their original eligibility/condition and have no implicit auxiliary feature filter. No cross-indicator features/correlations are computed.',
        'inference':'Descriptive preview only. Dependence-aware CI/tests, inferential families, multiplicity and locked holdouts remain Phase 4. No profitability claim.',
        'libraries':{name:version(name) for name in ('numpy','pandas','scipy','matplotlib')}}
    return {'summary':trial_summary,'estimates':estimates,'pairs':pairs,'samples':pd.concat(grids.values(),ignore_index=True),
        'paired_predictions':pd.concat(joint,ignore_index=True) if joint else pd.DataFrame(columns=['selection_id','reference_id','cohort_id','horizon']),
        'stability':stability,'rank_summary':pd.DataFrame(rank_summary),'metadata':metadata,
        'inputs':{key:{'bars':data.bars,'manifest':data.manifest,'diagnostics':data.diagnostics} for key,data in unique.items()}}
