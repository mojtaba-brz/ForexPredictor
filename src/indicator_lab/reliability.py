"""Single-configuration reliability adapters; no implicit holdout or family lock."""
from importlib.metadata import version

import numpy as np
import pandas as pd

from .domain import canonical_json,digest
from .statistics import InferenceSample,ReliabilitySpec,descriptor_plan,analyse_samples,ORDINARY_REFERENCE_POLICY
from .targets import TargetPolicy,research_targets


def prepare_reliability(dataset,horizons,*,buffer_column=None,signals=None,target='close',target_policy=TargetPolicy(),
                        start_timestamp=None,stop_timestamp=None,cancelled=lambda:False):
    if target not in ('close','body'):raise ValueError('Choose close-to-close or future candle body')
    for bound in (start_timestamp,stop_timestamp):
        if bound is not None and (type(bound) is not int or bound<=0):raise ValueError('Date bounds use positive integer source-clock timestamps')
    if start_timestamp is not None and stop_timestamp is not None and start_timestamp>=stop_timestamp:raise ValueError('Start must precede stop')
    bars=dataset.feature_frame();column=buffer_column or dataset.buffer_columns[0]
    if column not in dataset.buffer_columns:raise ValueError('Select a buffer of this configuration')
    if len(bars)*(20*len(horizons)+32)>8000000:raise ValueError('Reliability input exceeds the cell budget')
    inside=pd.Series(True,index=bars.index)
    if start_timestamp is not None:inside &= bars.decision_timestamp.ge(start_timestamp)
    if stop_timestamp is not None:inside &= bars.decision_timestamp.le(stop_timestamp)
    starts=np.flatnonzero((inside&~bars.is_warmup).to_numpy());ends=np.flatnonzero(inside.to_numpy())
    if not len(starts):raise ValueError('No research rows remain after source-clock bounds and leading warm-up')
    lo,hi=int(starts[0]),int(ends[-1]);span=slice(lo,hi+1)
    if signals is not None:
        trace,summary=signals
        if (summary['dataset_id']!=dataset.dataset_id or summary['configuration_id']!=dataset.configuration_id
                or not trace.index.equals(bars.index) or not trace.bar_open_timestamp.equals(bars.bar_open_timestamp)):
            raise ValueError('Signals must match this dataset/configuration and complete bar grid')
        known=trace.signal_eligible&~bars.is_warmup;feature=trace.feature_value
        groups={'All eligible':pd.Series(True,index=bars.index),'Long':trace.signal_action.eq(1),'Short':trace.signal_action.eq(-1),
            'Neutral':trace.signal_action.eq(0)&~trace.signal_ambiguous,'Ambiguous':trace.signal_ambiguous}
    else:known=np.isfinite(bars[column])&~bars.is_warmup;feature=bars[column];groups={'All eligible':pd.Series(True,index=bars.index)}
    targets=research_targets(bars,horizons,target_policy,cancelled=cancelled);samples=[]
    cohort={key:dataset.manifest[key] for key in ('source_id','symbol','timeframe','clock_semantics','synthetic')}
    recipe={'schema_version':1,'engine':'reliability.v1','dataset_id':dataset.dataset_id,'configuration_id':dataset.configuration_id,
        'cohort':cohort,'cohort_id':digest(canonical_json(cohort)),'buffer_column':column,'horizons':list(horizons),'target':target,
        'target_policy':target_policy.to_dict(),'start_timestamp':start_timestamp,'stop_timestamp':stop_timestamp,
        'analysis_first_decision_timestamp':int(bars.decision_timestamp.iloc[lo]),'analysis_last_decision_timestamp':int(bars.decision_timestamp.iloc[hi]),
        'source_rows':len(bars),'analysis_timeline_rows':hi-lo+1,'leading_rows_before_analysis':lo,
        'signals':{k:v for k,v in signals[1].items() if k in ('feature_id','signal_id','mode','conflict_policy','feature_definition','signal_definition')} if signals else None}
    for h in horizons:
        if cancelled():raise RuntimeError('Reliability preparation cancelled')
        outcome=targets[f'return_pct_h{h}' if target=='close' else f'future_body_pct_h{h}'];direction=targets[f'{target}_direction_h{h}']
        endpoint=bars.decision_timestamp.shift(-min(h,len(bars)));eligible=inside&known&outcome.notna()&direction.notna()
        if stop_timestamp is not None:eligible &= endpoint.le(stop_timestamp)
        for group,condition in groups.items():
            frame=pd.DataFrame({'decision_timestamp':bars.decision_timestamp,'outcome':outcome,'direction':direction,'feature':feature,
                'eligible':eligible.astype(bool),'condition':condition.fillna(False).astype(bool)}).iloc[span].reset_index(drop=True)
            definition={'dataset_id':dataset.dataset_id,'configuration_id':dataset.configuration_id,'cohort_id':recipe['cohort_id'],
                'horizon':h,'group':group,'target':target,'target_policy':target_policy.to_dict(),
                'source_recipe':{key:value for key,value in recipe.items() if key!='horizons'}}
            samples.append(InferenceSample.from_frame(frame,definition))
    return samples,recipe


def finish_reliability(dataset,samples,recipe,spec=ReliabilitySpec(),*,cancelled=lambda:False,progress=lambda done,total:None):
    result=analyse_samples(samples,spec,cancelled=cancelled,progress=progress)
    identity={**recipe,'ordinary_reference_policy':ORDINARY_REFERENCE_POLICY,'specification':spec.to_dict(),'sample_ids':[s.sample_id for s in samples]}
    result['metadata'].update(source=recipe,preview_id=digest(canonical_json(identity)),engine='reliability.v1',
        dataset_manifest=dataset.manifest,data_diagnostics=dataset.diagnostics,
        libraries={name:version(name) for name in ('numpy','pandas','scipy','statsmodels','arch','matplotlib')},
        timeline_policy='Trim only the leading declared warm-up/out-of-window prefix. Preserve every row inside the configured research span, including unknown inputs, missing labels and no-signal rows. Stop purges labels ending later.')
    result['input_bars']=dataset.bars
    return result


def reliability_results(dataset,horizons,spec=ReliabilitySpec(),*,cancelled=lambda:False,progress=lambda done,total:None,**options):
    samples,recipe=prepare_reliability(dataset,horizons,cancelled=cancelled,**options)
    return finish_reliability(dataset,samples,recipe,spec,cancelled=cancelled,progress=progress)
