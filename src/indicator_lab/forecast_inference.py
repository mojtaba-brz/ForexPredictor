"""Aligned Brier/log-loss differences on full forecast timelines, with honest units."""
from dataclasses import dataclass
from importlib.metadata import version
import hashlib
import json

import numpy as np
import pandas as pd

from .domain import canonical_json,digest
from .statistics import (ReliabilitySpec,stable_mean,finite,hac_interval,ordinary_paired_reference,ORDINARY_REFERENCE_POLICY,
    adjust_family,complete_informative_blocks)
from .walk_forward import probability_losses


LOSS_LABELS={'brier_improvement':'Brier improvement (baseline - model)',
    'log_loss_improvement':'Log-loss improvement (baseline - model)'}
LOSS_METRICS=tuple(LOSS_LABELS)


@dataclass(frozen=True)
class LossSample:
    timestamps:np.ndarray
    model:np.ndarray
    baseline:np.ndarray
    eligible:np.ndarray
    definition_json:str

    @classmethod
    def from_frame(cls,frame,definition):
        if not {'decision_timestamp','model_loss','baseline_loss','eligible'}.issubset(frame):raise ValueError('Loss inference requires a complete chronological paired-loss grid')
        times=frame.decision_timestamp.to_numpy()
        if (not len(times) or not np.isfinite(times).all() or np.any(times<0) or np.any(times%1)
                or not frame.decision_timestamp.is_monotonic_increasing or frame.decision_timestamp.duplicated().any()):raise ValueError('Loss timestamps must be ascending unique integer source-clock values')
        if frame.eligible.dtype!=bool:raise ValueError('Declare a boolean paired-loss eligibility mask without coercion')
        if (definition.get('metric') not in LOSS_METRICS or definition.get('class_count') not in (2,3)
                or type(definition.get('horizon')) is not int or definition['horizon']<=0
                or any(not isinstance(definition.get(key),str) or not definition[key] for key in ('cohort_id','candidate_id','group'))):raise ValueError('Declare the loss metric, class count, cohort, candidate and actual-bar horizon')
        arrays=[np.array(times,dtype=np.int64,copy=True),frame.model_loss.to_numpy(dtype=float,copy=True),
            frame.baseline_loss.to_numpy(dtype=float,copy=True),frame.eligible.to_numpy(copy=True)]
        upper=(1. if definition['class_count']==2 else 2.) if definition['metric']=='brier_improvement' else -np.log(np.finfo(float).eps)
        for values in arrays[1:3]:
            selected=values[arrays[3]]
            if not np.isfinite(selected).all() or np.any(selected<0) or np.any(selected>upper+1e-12):raise ValueError('Eligible proper scoring losses must be finite and within their declared range')
        for array in arrays:array.setflags(write=False)
        return cls(*arrays,canonical_json(definition).decode())
    @property
    def definition(self):return json.loads(self.definition_json)
    def to_frame(self):return pd.DataFrame({'decision_timestamp':self.timestamps,'model_loss':self.model,'baseline_loss':self.baseline,'eligible':self.eligible})
    @property
    def sample_id(self):return digest(self.definition_json.encode()+self.to_frame().to_csv(index=False,float_format='%.17g',na_rep='NA').encode())


def prepare_loss_samples(forecast,*,candidate_id=None,label='Model vs training-frequency baseline',cancelled=lambda:False):
    metadata=forecast['metadata'];manifest=metadata['source_manifest'];predictions=forecast['predictions'];bars=forecast['input_bars']
    cohort={key:manifest[key] for key in ('source_id','symbol','timeframe','clock_semantics','synthetic')}
    if predictions.duplicated(['horizon','decision_timestamp']).any():raise ValueError('Loss inference cannot pool duplicate test-origin forecasts')
    if predictions.matched_score.dtype!=bool:raise ValueError('Declare the original boolean matched scoring mask')
    first=int(forecast['folds'].test_start_row.min());last=int(forecast['folds'].test_stop_row.max())
    grid=bars.decision_timestamp.iloc[first:last].to_numpy(dtype=np.int64);classes=metadata['class_order'];samples=[]
    for h in metadata['horizons']:
        if cancelled():raise RuntimeError('Forecast-loss inference cancelled')
        rows=predictions.loc[predictions.horizon.eq(h)].sort_values('decision_timestamp').reset_index(drop=True)
        if not np.array_equal(rows.decision_timestamp,grid):raise ValueError('Load the complete forecast timeline, including missing and pending-label origins; do not concatenate only scored rows')
        model=rows[[f'model_p_{value}' for value in classes]].to_numpy(dtype=float);baseline=rows[[f'baseline_p_{value}' for value in classes]].to_numpy(dtype=float)
        expected=np.isfinite(model).all(axis=1)&np.isfinite(baseline).all(axis=1)&rows.target_direction.isin(classes).to_numpy()
        if not np.array_equal(expected,rows.matched_score):raise ValueError('Forecast masks disagree with their paired probabilities/targets')
        mask=expected
        for values in [model[mask],baseline[mask]]:
            if np.any((values<0)|(values>1)) or not np.allclose(values.sum(axis=1),1,atol=1e-12,rtol=0):raise ValueError('Matched forecasts require valid class probabilities')
        if not np.isin(rows.loc[mask,'target_direction'],classes).all():raise ValueError('Forecast truth differs from the declared class order')
        model_losses=probability_losses(rows.loc[mask,'target_direction'],model[mask],classes)
        base_losses=probability_losses(rows.loc[mask,'target_direction'],baseline[mask],classes)
        for metric,model_loss,base_loss in zip(LOSS_METRICS,model_losses,base_losses):
            a=np.full(len(rows),np.nan);b=np.full(len(rows),np.nan);a[mask]=model_loss;b[mask]=base_loss
            sample_frame=pd.DataFrame({'decision_timestamp':grid,'model_loss':a,'baseline_loss':b,'eligible':mask})
            definition={'cohort_id':digest(canonical_json(cohort)),'cohort':cohort,'candidate_id':candidate_id or metadata['preview_id'],
                'source_preview_id':metadata['preview_id'],'metric':metric,'class_count':len(classes),'horizon':h,
                'group':label,'units':'Brier score difference' if metric=='brier_improvement' else 'natural-log score difference (nats)',
                'pending_target_rows':int(rows.target_pending.sum()),'neutral_excluded_rows':int(rows.neutral_excluded.sum()),
                'source_kind':metadata['engine'],'baseline':'Eligible purged past-training class frequencies, on exactly matched forecast origins'}
            samples.append(LossSample.from_frame(sample_frame,definition))
    return samples


def loss_plan(samples):
    plan=[]
    for sample in samples:
        definition=sample.definition;row={'sample_id':sample.sample_id,**{key:definition[key] for key in ('candidate_id','cohort_id','metric','horizon','group')}}
        plan.append({**row,'trial_id':digest(canonical_json(row))})
    if not plan or len(plan)>20000 or len({row['trial_id'] for row in plan})!=len(plan):raise ValueError('Declare bounded, nonempty, unique forecast-loss tests')
    return plan


def loss_family_plan(plan,spec):
    family={'tests':[{**row,'null':0.} for row in plan],'specification':spec.to_dict(),'method':spec.correction,'alpha':spec.alpha,
        'scope':'One predeclared forecast-loss preview; repeated/preselected model searches are not globally controlled'}
    return {**family,'family_id':digest(canonical_json(family))}


def loss_influence(sample):
    mask=sample.eligible;n=len(mask);count=int(mask.sum())
    if not count:return None
    difference=sample.baseline-sample.model;point=stable_mean(difference[mask])
    return np.where(mask,difference-point,0.)*(n/count)


def analyse_loss_samples(samples,spec=ReliabilitySpec(),*,cancelled=lambda:False,progress=lambda done,total:None):
    from arch.bootstrap import MovingBlockBootstrap
    if not isinstance(spec,ReliabilitySpec):raise ValueError('Declare immutable forecast-loss inference settings')
    plan=loss_plan(samples);first=samples[0]
    if any(not np.array_equal(sample.timestamps,first.timestamps) or sample.definition['cohort_id']!=first.definition['cohort_id'] for sample in samples):raise ValueError('Joint loss resampling requires one cohort and exactly the same complete grid')
    n=len(first.timestamps);count=len(samples)
    if n*count*8+count*spec.replicates*len(spec.block_lengths)>8000000 or n*count*spec.replicates*len(spec.block_lengths)>150000000:
        raise ValueError('Forecast-loss inference exceeds its work/memory budget; reduce dates, horizons, blocks or replicates')
    records=[];intervals=[];scores={};deltas=[]
    for sample,descriptor in zip(samples,plan):
        if cancelled():raise RuntimeError('Forecast-loss inference cancelled')
        definition=sample.definition;mask=sample.eligible;support=int(mask.sum());difference=sample.baseline-sample.model;deltas.append(difference)
        selected=difference[mask];point=finite(stable_mean(selected));phi=loss_influence(sample);lag=max(spec.hac_lags,definition['horizon']-1);reason=None
        upper=(1. if definition['class_count']==2 else 2.) if definition['metric']=='brier_improvement' else -np.log(np.finfo(float).eps)
        if support<spec.minimum_support:reason='Below declared minimum paired support'
        elif n//(lag+1)<spec.minimum_blocks or complete_informative_blocks(mask,lag+1)<spec.minimum_blocks:reason='Insufficient informative lag windows'
        result=hac_interval(point,phi,lag,spec.confidence,correction=spec.hac_correction,metric=definition['metric'],null=0.) if reason is None else {
            'low':None,'high':None,'standard_error':None,'p_value':None,'reason':reason}
        if result['low'] is not None:result['low']=max(-upper,result['low']);result['high']=min(upper,result['high'])
        row={**descriptor,'estimate':point,'n':support,'timeline_n':n,'units':definition['units'],'hac_lags':lag,
            'model_mean_loss':finite(stable_mean(sample.model[mask])),'baseline_mean_loss':finite(stable_mean(sample.baseline[mask])),
            'improved_observations':int(np.sum(selected>0)),'tied_observations':int(np.sum(selected==0)),'worse_observations':int(np.sum(selected<0)),
            'median_difference':float(np.median(selected)) if support else None,'std_difference':float(np.std(selected,ddof=1)) if support>1 else None,
            'raw_p':result['p_value'],'adjusted_p':None,'hac_low':result['low'],'hac_high':result['high'],'hac_reason':result['reason'],
            **{f'q{int(q*100):02}_difference':float(np.quantile(selected,q)) if support else None for q in [.05,.25,.75,.95]}}
        records.append(row)
        intervals.append({**descriptor,'estimate':point,'n':support,'confidence':spec.confidence,'block_length':None,'method':'HAC (Bartlett, normal approximation)',**result})
        reference=ordinary_paired_reference(sample.baseline[mask],sample.model[mask],spec.confidence)
        intervals.append({**descriptor,'estimate':point,'n':support,'confidence':spec.confidence,'block_length':None,'method':'Paired t (independence between pairs reference)',**reference})
        if phi is not None:scores[descriptor['trial_id']]=phi
    frames=[];bootstrap_meta=[];done=0;total=spec.replicates*len(spec.block_lengths)
    for length in spec.block_lengths:
        reasons=[]
        for sample,row in zip(samples,records):
            reason=None
            if row['estimate'] is None:reason='No finite paired loss estimate'
            elif row['n']<spec.minimum_support:reason='Below declared minimum paired support'
            elif length<row['horizon']:reason='Block length shorter than overlapping target horizon'
            elif n//length<spec.minimum_blocks or complete_informative_blocks(sample.eligible,length)<spec.minimum_blocks:reason='Insufficient complete informative paired blocks'
            reasons.append(reason)
        matrix=np.full((spec.replicates,count),np.nan);index_hash=hashlib.sha256();executed=0
        if any(reason is None for reason in reasons):
            generator=MovingBlockBootstrap(length,np.arange(n,dtype=np.int64),seed=spec.seed)
            for replicate in range(spec.replicates):
                if cancelled():raise RuntimeError('Forecast-loss inference cancelled')
                indices=generator.update_indices();index_hash.update(indices.astype('<i8',copy=False).tobytes())
                for j,sample in enumerate(samples):
                    if reasons[j] is None:matrix[replicate,j]=stable_mean(deltas[j][indices][sample.eligible[indices]])
                done+=1;executed+=1
                if replicate%10==0:progress(done,total)
        else:done+=spec.replicates
        for j,(sample,row) in enumerate(zip(samples,records)):
            values=matrix[:,j];valid=np.isfinite(values);low=high=None;reason=reasons[j]
            if reason is None:
                if not valid.all():reason='At least one bootstrap replicate is undefined; strict interval withheld'
                elif np.ptp(values)<=64*np.finfo(float).eps*max(float(np.max(np.abs(values))),np.finfo(float).tiny):reason='Degenerate bootstrap distribution; interval withheld'
                else:low,high=[float(value) for value in np.quantile(values,[(1-spec.confidence)/2,(1+spec.confidence)/2],method='linear')]
            intervals.append({**plan[j],'estimate':row['estimate'],'n':row['n'],'confidence':spec.confidence,'block_length':length,'method':'Moving-block percentile',
                'low':low,'high':high,'standard_error':None,'p_value':None,'reason':reason,'valid_replicates':int(valid.sum()),
                'requested_replicates':spec.replicates,'executed_replicates':executed,'informative_blocks':complete_informative_blocks(sample.eligible,length)})
        frame=pd.DataFrame(matrix,columns=[row['trial_id'] for row in records]);frame.insert(0,'replicate',np.arange(spec.replicates));frame.insert(0,'block_length',length);frames.append(frame)
        bootstrap_meta.append({'block_length':length,'requested_replicates':spec.replicates,'executed_replicates':executed,'index_sha256':index_hash.hexdigest() if executed else None})
    progress(total,total);table=pd.DataFrame(records);ci=pd.DataFrame(intervals)
    table['adjusted_p'],family=adjust_family(table.raw_p.tolist(),spec.correction,spec.alpha);family.update(loss_family_plan(plan,spec));ci['adjusted_p']=np.nan
    for row in table.itertuples():ci.loc[ci.trial_id.eq(row.trial_id)&ci.method.str.startswith('HAC'),'adjusted_p']=row.adjusted_p
    supported=ci.groupby('trial_id').low.apply(lambda values:values.notna().any())
    table['trial_status']=['valid' if supported.get(row.trial_id,False) else 'empty' if row.n==0 else 'excluded' for row in table.itertuples()]
    metadata={'engine':'forecast-loss-inference.v1','ordinary_reference_policy':ORDINARY_REFERENCE_POLICY,'specification':spec.to_dict(),'family':family,'bootstrap':bootstrap_meta,
        'samples':[{'sample_id':sample.sample_id,**sample.definition} for sample in samples],
        'warnings':['Approximate pointwise intervals require a sufficiently stable loss process; changing fitted models/folds do not establish stationarity.']+
            (['Fewer than 10 expected bootstrap replicates in each confidence tail'] if spec.replicates*(1-spec.confidence)/2<10 else []),
        'definitions':{'effect':'Mean baseline loss minus model loss on matched origins; positive is better. Brier/log losses are dimensionless scoring quantities, never percentage returns.',
            'HAC':'Full-grid masked mean influence, zero outside eligible pairs; Bartlett cov_hac; lag >= h-1 is a minimum, not proof it covers model-learning dependence',
            'bootstrap':'Joint nonwrapping blocks of full chronological loss pairs/masks, common indices across requested candidates/horizons/losses; paired means re-estimated each draw',
            'conditioning':'Inference describes the observed forecast-loss process conditional on the exported forecasts. Models are not refitted in these resamples; model-selection/training uncertainty is not fully represented.',
            'references':'Paired t assumes independence between pairs. HAC limits intersect the known proper-loss gap range; ordinary t limits remain the unbounded library reference.',
            'multiplicity':'All requested HAC loss contrasts pooled before estimation; unavailable tests padded with 1 for adjustment only, remaining N/A; repeated/preselected previews remain exploratory'},
        'limitations':['No guarantee of nominal finite-sample coverage or stationarity; preserve lag/block sensitivity and sufficient support checks',
            'No independent-fold t-test, full-procedure refit bootstrap, globally corrected adaptive search or economic/profitability claim'],
        'libraries':{name:version(name) for name in ['numpy','pandas','scipy','statsmodels','arch']}}
    metadata['preview_id']=digest(canonical_json({'engine':metadata['engine'],'ordinary_reference_policy':ORDINARY_REFERENCE_POLICY,'family':family['family_id'],'samples':[row['sample_id'] for row in plan]}))
    return {'summary':table,'intervals':ci,'draws':pd.concat(frames,ignore_index=True),'influences':pd.DataFrame({'decision_timestamp':first.timestamps,**scores}),
        'samples':pd.concat([sample.to_frame().assign(sample_id=sample.sample_id) for sample in samples],ignore_index=True),'metadata':metadata}


def finish_loss_inference(forecast,samples,spec,**kwargs):
    result=analyse_loss_samples(samples,spec,**kwargs);source=forecast['metadata']
    result['metadata']['source']={'forecast':source,'horizons':source['horizons']};result['input_bars']=forecast['input_bars']
    result['forecast_predictions']=forecast['predictions'];result['forecast_fold_inputs']=forecast['fold_inputs'];return result
