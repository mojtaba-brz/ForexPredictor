"""Joint-mask conditional contrasts and aligned forecast differences; no execution model."""
from dataclasses import dataclass
from importlib.metadata import version
import hashlib
import json

import numpy as np
import pandas as pd

from .domain import canonical_json,digest
from .research import describe_outcomes
from .statistics import (ReliabilitySpec,stable_mean,finite,hac_interval,ordinary_paired_reference,ORDINARY_REFERENCE_POLICY,
    adjust_family,complete_informative_blocks)


LABELS={'conditional_mean_gap_pct':'Conditional mean gap (%)',
    'conditional_up_gap_pp':'Conditional P(up) gap (percentage points)',
    'paired_accuracy_gap_pp':'Paired accuracy gap (percentage points)',
    'paired_signed_event_gap_pct':'Paired signed event-return gap (%)'}
METRICS=tuple(LABELS)
NUMERIC=('outcome','direction','correct_selection','correct_reference','event_selection','event_reference')
MASKS=('base','condition_selection','condition_reference','paired_prediction','paired_event')


@dataclass(frozen=True)
class ContrastSample:
    timestamps:np.ndarray
    numeric:np.ndarray
    masks:np.ndarray
    definition_json:str

    @classmethod
    def from_frame(cls,frame,definition):
        keys=['decision_timestamp',*NUMERIC,*MASKS]
        if not set(keys).issubset(frame):raise ValueError('Contrast requires a complete chronological grid and explicit paired masks')
        data=frame[keys].copy(deep=True).reset_index(drop=True);times=data.decision_timestamp.to_numpy()
        if (not len(data) or not np.isfinite(times).all() or np.any(times<0) or np.any(times%1)
                or not data.decision_timestamp.is_monotonic_increasing or data.decision_timestamp.duplicated().any()):
            raise ValueError('Contrast timestamps must be ascending unique integer source-clock values')
        data['decision_timestamp']=times.astype(np.int64)
        if any(data[key].dtype!=bool for key in MASKS):raise ValueError('Declare boolean contrast masks without coercion')
        for key in NUMERIC:data[key]=data[key].astype(float)
        base=data.base.to_numpy();paired=data.paired_prediction.to_numpy();event=data.paired_event.to_numpy()
        if not np.isfinite(data.loc[base,'outcome']).all() or not np.isin(data.loc[base,'direction'],[-1,0,1]).all():
            raise ValueError('Common eligible rows require finite outcomes and -1/0/+1 labels')
        if (paired&~(base&data.condition_selection&data.condition_reference)).any() or (event&~paired).any():
            raise ValueError('Paired forecasts require both conditions and common eligibility')
        if not np.isin(data.loc[paired,['correct_selection','correct_reference']], [0.,1.]).all():
            raise ValueError('Paired correctness requires explicit binary outcomes for both forecasts')
        if not np.isfinite(data.loc[event,['event_selection','event_reference']]).all().all():
            raise ValueError('Paired event returns require complete finite pairs')
        if (not isinstance(definition.get('cohort_id'),str) or not definition['cohort_id'] or
                type(definition.get('horizon')) is not int or definition['horizon']<=0):
            raise ValueError('Declare the contrast cohort and positive actual-bar horizon')
        if (any(not isinstance(definition.get(key),str) or not definition[key] for key in ('selection_id','reference_id','group'))
                or definition['selection_id']==definition['reference_id']):raise ValueError('Declare two distinct selections and a contrast label')
        arrays=[data.decision_timestamp.to_numpy(copy=True),data[list(NUMERIC)].to_numpy(copy=True),data[list(MASKS)].to_numpy(copy=True)]
        for array in arrays:array.setflags(write=False)
        return cls(*arrays,canonical_json(definition).decode())

    @property
    def definition(self):return json.loads(self.definition_json)
    @property
    def frame(self):return pd.DataFrame({'decision_timestamp':self.timestamps.copy(),
        **{key:self.numeric[:,i].copy() for i,key in enumerate(NUMERIC)},**{key:self.masks[:,i].copy() for i,key in enumerate(MASKS)}})
    @property
    def sample_id(self):return digest(self.definition_json.encode()+self.frame.to_csv(index=False,float_format='%.17g',na_rep='NA').encode())


def prepare_contrasts(comparison,*,cancelled=lambda:False):
    metadata=comparison['metadata'];spec=metadata['specification'];samples=comparison['samples'];joint=comparison['paired_predictions']
    if comparison['pairs'].empty:raise ValueError('No within-market reference pairs; pin at least two selections in the same cohort')
    timelines={}
    for cohort,rows in samples.groupby('cohort_id',sort=False):
        times=np.sort(rows.decision_timestamp.unique()).astype(np.int64)
        starts=[group.loc[~group.is_warmup,'decision_timestamp'].min() for _,group in rows.groupby('selection_id',sort=False)]
        # All pair/common masks are false before this declared warm-up prefix.
        if starts and all(pd.notna(v) for v in starts):times=times[times>=max(starts)]
        if spec['start_timestamp'] is not None:times=times[times>=spec['start_timestamp']]
        if spec['stop_timestamp'] is not None:times=times[times<=spec['stop_timestamp']]
        if spec['scope']=='discovery':times=times[times<=spec['split_timestamp']]
        elif spec['scope']=='post_discovery':times=times[times>spec['split_timestamp']]
        if not len(times):raise ValueError('No chronological rows in the requested comparison scope')
        timelines[cohort]=times
    result=[]
    for (cohort,selection,reference,horizon),rows in joint.groupby(['cohort_id','selection_id','reference_id','horizon'],sort=False):
        if cancelled():raise RuntimeError('Comparison uncertainty cancelled')
        if rows.decision_timestamp.duplicated().any():raise ValueError('Duplicate paired decision timestamps')
        frame=rows.set_index('decision_timestamp').reindex(timelines[cohort]).rename_axis('decision_timestamp').reset_index()
        base=frame.common_base.eq(True);paired=frame.paired_prediction.eq(True)
        if (frame.loc[base,'forward_return_pct_selection'].ne(frame.loc[base,'forward_return_pct_reference']).any()
                or frame.loc[base,'direction_selection'].ne(frame.loc[base,'direction_reference']).any()):
            raise ValueError('Common comparison outcomes disagree; uncertainty cannot silently pool them')
        with np.errstate(over='ignore',invalid='ignore'):
            event_a=frame.action_selection*frame.forward_return_pct_selection
            event_b=frame.action_reference*frame.forward_return_pct_reference
            event=paired&np.isfinite(event_a)&np.isfinite(event_b)&np.isfinite(event_a-event_b)
        data=pd.DataFrame({'decision_timestamp':frame.decision_timestamp,'outcome':frame.forward_return_pct_selection,
            'direction':frame.direction_selection,'correct_selection':frame.correct_selection,'correct_reference':frame.correct_reference,
            'event_selection':event_a,'event_reference':event_b,'base':base,
            'condition_selection':frame.condition_selection.eq(True),'condition_reference':frame.condition_reference.eq(True),
            'paired_prediction':paired,'paired_event':event})
        descriptor=comparison['pairs'].loc[lambda values:values.selection_id.eq(selection)&values.reference_id.eq(reference)&values.horizon.eq(horizon)].iloc[0]
        definition={'cohort_id':cohort,'selection_id':selection,'reference_id':reference,'horizon':int(horizon),
            'label':descriptor.label,'reference_label':descriptor.reference_label,
            'group':f"{descriptor.label} [{selection[:8]}] minus {descriptor.reference_label} [{reference[:8]}]",
            'comparison_preview_id':metadata['preview_id']}
        result.append(ContrastSample.from_frame(data,definition))
    return result


def contrast_masks(data,metric):
    if metric.startswith('conditional_'):
        return [data['base']&data['condition_selection'],data['base']&data['condition_reference']]
    return [data['paired_prediction'] if metric=='paired_accuracy_gap_pp' else data['paired_event']]


def contrast_value(data,metric):
    masks=contrast_masks(data,metric)
    if any(not mask.any() for mask in masks):return np.nan
    with np.errstate(over='ignore',invalid='ignore'):
        if metric=='conditional_mean_gap_pct':return stable_mean(data['outcome'][masks[0]])-stable_mean(data['outcome'][masks[1]])
        if metric=='conditional_up_gap_pp':return 100*(np.mean(data['direction'][masks[0]]==1)-np.mean(data['direction'][masks[1]]==1))
        if metric=='paired_accuracy_gap_pp':return 100*stable_mean(data['correct_selection'][masks[0]]-data['correct_reference'][masks[0]])
        return stable_mean(data['event_selection'][masks[0]]-data['event_reference'][masks[0]])


def contrast_influence(data,metric):
    masks=contrast_masks(data,metric);n=len(data['outcome'])
    if any(not mask.any() for mask in masks):return None,'Empty contrast component'
    if len(masks)==2 and np.array_equal(*masks):return None,'Identical condition masks; no nontrivial contrast'
    if metric=='conditional_up_gap_pp':
        for mask in masks:
            successes=int(np.sum(data['direction'][mask]==1))
            if successes in (0,int(mask.sum())):return None,'No empirical success/failure variation in a probability component'
    def ratio(values,mask):
        with np.errstate(over='ignore',invalid='ignore'):return np.where(mask,values-stable_mean(values[mask]),0.)*(n/int(mask.sum()))
    with np.errstate(over='ignore',invalid='ignore'):
        if metric=='conditional_mean_gap_pct':phi=ratio(data['outcome'],masks[0])-ratio(data['outcome'],masks[1])
        elif metric=='conditional_up_gap_pp':phi=100*(ratio((data['direction']==1).astype(float),masks[0])-ratio((data['direction']==1).astype(float),masks[1]))
        elif metric=='paired_accuracy_gap_pp':phi=100*ratio(data['correct_selection']-data['correct_reference'],masks[0])
        else:phi=ratio(data['event_selection']-data['event_reference'],masks[0])
    return (phi,None) if np.isfinite(phi).all() else (None,'Nonfinite contrast influence')


def contrast_plan(samples):
    plan=[]
    for sample in samples:
        definition=sample.definition
        for metric in METRICS:
            row={'sample_id':sample.sample_id,'cohort_id':definition['cohort_id'],'horizon':definition['horizon'],
                'group':definition['group'],'metric':metric,'selection_id':definition['selection_id'],'reference_id':definition['reference_id']}
            plan.append({**row,'trial_id':digest(canonical_json(row))})
    if not plan or len(plan)>20000 or len({row['trial_id'] for row in plan})!=len(plan):raise ValueError('Declare a bounded, nonempty, unique contrast plan')
    return plan


def contrast_family_plan(plan,spec):
    definition={'tests':[{**row,'null':0.} for row in plan],
        'scope':'One pooled exploratory comparison preview; repeated or preselected previews are not globally controlled',
        'specification':spec.to_dict(),'correction':spec.correction,'alpha':spec.alpha}
    return {**definition,'family_id':digest(canonical_json(definition))}


def analyse_contrasts(samples,spec=ReliabilitySpec(),*,cancelled=lambda:False,progress=lambda done,total:None):
    """All comparisons/horizons within each cohort share every full-grid block draw."""
    from arch.bootstrap import MovingBlockBootstrap
    if not isinstance(spec,ReliabilitySpec):raise ValueError('Declare reliability settings')
    plan=contrast_plan(samples);cohorts={};data={};by_id={};cohort_ids={}
    for sample in samples:
        sid=sample.sample_id;definition=sample.definition;cohort=definition['cohort_id']
        if cohort in cohorts and not np.array_equal(sample.timestamps,cohorts[cohort][0].timestamps):
            raise ValueError('Every contrast/horizon in a cohort must use exactly the same complete timeline')
        cohorts.setdefault(cohort,[]).append(sample);cohort_ids.setdefault(cohort,[]).append(sid);by_id[sid]=sample
        data[sid]={key:sample.frame[key].to_numpy(copy=True) for key in [*NUMERIC,*MASKS]}
    cells=sum(len(s.frame)*(len(NUMERIC)+len(MASKS)+len(METRICS)*2) for s in samples)+len(plan)*spec.replicates*len(spec.block_lengths)
    work=sum(len(s.frame) for s in samples)*spec.replicates*len(spec.block_lengths)
    if cells>8000000 or work>150000000:raise ValueError('Comparison uncertainty exceeds memory/work budget; reduce dates, pairs, horizons, blocks or replicates')
    descriptions={}
    for sid,values in data.items():
        description={}
        for prefix,mask in [('selected',values['base']&values['condition_selection']),
                ('reference_selected',values['base']&values['condition_reference']),('baseline',values['base'])]:
            stats=describe_outcomes(pd.Series(values['outcome'][mask]),pd.Series(values['direction'][mask]))
            description.update({prefix+'_'+key:value for key,value in stats.items()})
        descriptions[sid]=description
    records=[];intervals=[];influences=[]
    for descriptor in plan:
        if cancelled():raise RuntimeError('Comparison uncertainty cancelled')
        sid=descriptor['sample_id'];values=data[sid];metric=descriptor['metric'];masks=contrast_masks(values,metric)
        n=len(values['outcome']);support=min(int(mask.sum()) for mask in masks);point=finite(contrast_value(values,metric))
        phi,reason=contrast_influence(values,metric);lag=max(spec.hac_lags,descriptor['horizon']-1)
        if support<spec.minimum_support:reason='Below declared minimum support in a contrast component'
        elif n//(lag+1)<spec.minimum_blocks or any(complete_informative_blocks(mask,lag+1)<spec.minimum_blocks for mask in masks):
            reason='Insufficient informative lag windows for a contrast component'
        row={**descriptor,'estimate':point,'n':support,'timeline_n':n,'selected_n':int((values['base']&values['condition_selection']).sum()),
            'reference_selected_n':int((values['base']&values['condition_reference']).sum()),'baseline_n':int(values['base'].sum()),
            'paired_prediction_n':int(values['paired_prediction'].sum()),'paired_event_n':int(values['paired_event'].sum()),
            'unavailable_common_rows':int((~values['base']).sum()),
            'nonfinite_paired_event_rows':int((values['paired_prediction']&~values['paired_event']).sum()),
            'units':'percentage points' if metric.endswith('_pp') else '%','hac_lags':lag,'raw_p':None,'adjusted_p':None}
        row.update(descriptions[sid])
        result=hac_interval(point,phi,lag,spec.confidence,correction=spec.hac_correction,metric=metric,null=0.) if reason is None else {
            'low':None,'high':None,'standard_error':None,'p_value':None,'reason':reason}
        row.update(hac_low=result['low'],hac_high=result['high'],hac_reason=result['reason'],raw_p=result['p_value'])
        records.append(row);intervals.append({**descriptor,'method':'HAC (Bartlett, normal approximation)','block_length':None,
            'estimate':point,'n':support,'confidence':spec.confidence,**result})
        if phi is not None:
            influences.append(pd.DataFrame({'decision_timestamp':by_id[sid].frame.decision_timestamp,'cohort_id':descriptor['cohort_id'],
                'sample_id':sid,'trial_id':descriptor['trial_id'],'influence':phi}))
        if metric.startswith('paired_'):
            mask=masks[0];a,b=('correct_selection','correct_reference') if metric=='paired_accuracy_gap_pp' else ('event_selection','event_reference')
            scale=100 if metric=='paired_accuracy_gap_pp' else 1
            reference=ordinary_paired_reference(values[a][mask]*scale,values[b][mask]*scale,spec.confidence)
            intervals.append({**descriptor,'method':'Paired t (independence between pairs reference)','block_length':None,
                'estimate':point,'n':support,'confidence':spec.confidence,**reference})
    draws=[];bootstrap_meta=[];done=0;total=spec.replicates*len(spec.block_lengths)*len(cohorts)
    for cohort,members in cohorts.items():
        cohort_records=[row for row in records if row['cohort_id']==cohort];n=len(members[0].frame)
        for length in spec.block_lengths:
            if cancelled():raise RuntimeError('Comparison uncertainty cancelled')
            reasons=[]
            for row in cohort_records:
                values=data[row['sample_id']];masks=contrast_masks(values,row['metric']);_,structural=contrast_influence(values,row['metric'])
                reason=structural if structural and ('Identical' in structural or 'success/failure' in structural) else None
                if row['estimate'] is None:reason='Undefined contrast point estimate'
                elif row['n']<spec.minimum_support:reason='Below declared minimum support in a contrast component'
                elif length<row['horizon']:reason='Block length is shorter than the overlapping label horizon'
                elif n//length<spec.minimum_blocks or any(complete_informative_blocks(mask,length)<spec.minimum_blocks for mask in masks):
                    reason='Insufficient complete informative blocks for a contrast component'
                reasons.append(reason)
            matrix=np.full((spec.replicates,len(cohort_records)),np.nan);index_hash=hashlib.sha256();executed=0
            if any(reason is None for reason in reasons):
                generator=MovingBlockBootstrap(length,np.arange(n,dtype=np.int64),seed=spec.seed)
                for replicate in range(spec.replicates):
                    if cancelled():raise RuntimeError('Comparison uncertainty cancelled')
                    indices=generator.update_indices();index_hash.update(indices.astype('<i8',copy=False).tobytes())
                    resampled={sid:{key:value[indices] for key,value in data[sid].items()} for sid in cohort_ids[cohort]}
                    for j,row in enumerate(cohort_records):
                        if reasons[j] is None:matrix[replicate,j]=contrast_value(resampled[row['sample_id']],row['metric'])
                    executed+=1;done+=1
                    if replicate%10==0:progress(done,total)
            else:done+=spec.replicates
            for j,row in enumerate(cohort_records):
                values=matrix[:,j];valid=np.isfinite(values);low=high=None;reason=reasons[j]
                if reason is None:
                    if not valid.all():reason='At least one bootstrap replicate is undefined; strict interval withheld'
                    elif np.max(values)-np.min(values)<=64*np.finfo(float).eps*max(float(np.max(np.abs(values))),np.finfo(float).tiny):
                        reason='Degenerate bootstrap distribution; interval withheld'
                    else:
                        scale=float(np.max(np.abs(values))) or 1.
                        low,high=[finite(v*scale) for v in np.quantile(values/scale,[(1-spec.confidence)/2,(1+spec.confidence)/2],method='linear')]
                        if low is None or high is None:reason='Nonfinite bootstrap confidence limits'
                masks=contrast_masks(data[row['sample_id']],row['metric'])
                intervals.append({**{key:row[key] for key in plan[0]},'method':'Moving-block percentile','block_length':length,
                    'estimate':row['estimate'],'n':row['n'],'confidence':spec.confidence,'low':low,'high':high,'standard_error':None,'p_value':None,
                    'valid_replicates':int(valid.sum()),'requested_replicates':spec.replicates,'executed_replicates':executed,
                    'informative_blocks':min(complete_informative_blocks(mask,length) for mask in masks),'reason':reason})
            frame=pd.DataFrame(matrix,columns=[row['trial_id'] for row in cohort_records]);frame.insert(0,'replicate',np.arange(spec.replicates));frame.insert(0,'block_length',length);frame.insert(0,'cohort_id',cohort);draws.append(frame)
            bootstrap_meta.append({'cohort_id':cohort,'block_length':length,'requested_replicates':spec.replicates,'executed_replicates':executed,
                'index_sha256':index_hash.hexdigest() if executed else None})
    progress(total,total);table=pd.DataFrame(records);ci=pd.DataFrame(intervals)
    table['adjusted_p'],family=adjust_family(table.raw_p.tolist(),spec.correction,spec.alpha);family.update(contrast_family_plan(plan,spec))
    ci['adjusted_p']=np.nan
    for row in table.itertuples():ci.loc[ci.trial_id.eq(row.trial_id)&ci.method.str.startswith('HAC'),'adjusted_p']=row.adjusted_p
    supported=ci.groupby('trial_id').low.apply(lambda values:values.notna().any())
    table['trial_status']=['valid' if supported.get(row.trial_id,False) else 'empty' if row.n==0 else 'excluded' for row in table.itertuples()]
    metadata={'engine':'comparison-inference.v1','ordinary_reference_policy':ORDINARY_REFERENCE_POLICY,'specification':spec.to_dict(),'family':family,'bootstrap':bootstrap_meta,
        'samples':[{'sample_id':s.sample_id,**s.definition} for s in samples],
        'warnings':['Nominal pointwise coverage is approximate; finite-sample error and block/lag sensitivity can be material.']+
            (['Fewer than 10 expected bootstrap replicates in each confidence tail'] if spec.replicates*(1-spec.confidence)/2<10 else []),
        'definitions':{'conditional':'Difference of two masked ratio estimates on common availability; masks may select different dates, so no paired or independent t-test is substituted',
            'paired':'Simultaneous usable +/-1 forecasts under the original conflict/condition policies; signed event returns are predictive contrasts, not executable P&L',
            'HAC':'Difference of full-grid ratio influences; zeros outside component masks, Bartlett cov_hac; lag >= h-1',
            'bootstrap':'Nonwrapping full-grid MovingBlockBootstrap; identical indices across every pair/horizon in a cohort; all masks and denominators re-estimated jointly',
            'timeline':'Full cohort union decision grid within requested source-clock scope; trim only declared leading warm-up; internal missing/no-event dates retained',
            'multiplicity':'All four requested HAC contrasts pooled before estimation; missing tests padded with 1 for adjustment only, remaining N/A; paired references excluded from primary family',
            'intervals':'Pointwise confidence, distinct from alpha; no simultaneous interval or probability of hypothesis truth'},
        'limitations':['Stationarity and sufficient dependence support are assumptions; no universal coverage guarantee',
            'Repeated/preselected previews are exploratory; no frozen multi-run family or locked final holdout yet',
            'No independent-groups Welch test is inferred for shared market observations; no cross-indicator combination or profitability claim'],
        'libraries':{name:version(name) for name in ('numpy','pandas','scipy','statsmodels','arch')}}
    metadata['preview_id']=digest(canonical_json({'samples':[s.sample_id for s in samples],'family':family['family_id'],'engine':metadata['engine'],'ordinary_reference_policy':ORDINARY_REFERENCE_POLICY}))
    return {'summary':table,'intervals':ci,'draws':pd.concat(draws,ignore_index=True),'influences':pd.concat(influences,ignore_index=True) if influences else
        pd.DataFrame(columns=['decision_timestamp','cohort_id','sample_id','trial_id','influence']),
        'samples':pd.concat([s.frame.assign(sample_id=s.sample_id) for s in samples],ignore_index=True),'metadata':metadata}


def finish_contrasts(comparison,samples,spec,**kwargs):
    result=analyse_contrasts(samples,spec,**kwargs)
    result['metadata']['source']={'comparison':comparison['metadata'],'horizons':comparison['metadata']['horizons']}
    result['metadata']['input_sources']={key:{'manifest':value['manifest'],'diagnostics':value['diagnostics']} for key,value in comparison['inputs'].items()}
    result['input_bars']=pd.concat([value['bars'].assign(source_dataset_id=key) for key,value in comparison['inputs'].items()],ignore_index=True)
    return result
