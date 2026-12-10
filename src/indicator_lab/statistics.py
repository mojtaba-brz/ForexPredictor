"""Full-grid ratio influence functions, dependence-aware intervals and reference tests."""
from dataclasses import dataclass,asdict
import hashlib
import json

import numpy as np
import pandas as pd
from scipy import stats

from .domain import canonical_json,digest
from .research import describe_outcomes


METRICS=('p_up','baseline_p_up','lift_up_pp','relative_lift_up','mean_return_pct',
         'baseline_mean_return_pct','mean_excess_return_pct','median_return_pct','correlation')
NULLS={'lift_up_pp':0.,'relative_lift_up':1.,'mean_return_pct':0.,'mean_excess_return_pct':0.,'correlation':0.}
ORDINARY_REFERENCE_POLICY='ordinary-t.v2-explicit-precision-guard'
BOUNDS={'p_up':(0.,1.),'baseline_p_up':(0.,1.),'lift_up_pp':(-100.,100.),'relative_lift_up':(0.,None),'correlation':(-1.,1.)}
BOUNDS.update(conditional_up_gap_pp=(-100.,100.),paired_accuracy_gap_pp=(-100.,100.))
UNITS={name:('probability' if name in ('p_up','baseline_p_up') else 'percentage points' if name=='lift_up_pp' else
             'ratio' if name=='relative_lift_up' else 'coefficient' if name=='correlation' else '%') for name in METRICS}


@dataclass(frozen=True)
class ReliabilitySpec:
    confidence:float=.95
    alpha:float=.05
    correction:str='fdr_by'
    minimum_support:int=20
    minimum_blocks:int=5
    hac_lags:int=12
    hac_correction:bool=True
    block_lengths:tuple=(20,)
    replicates:int=499
    seed:int=1729
    correlation:str='pearson'

    def __post_init__(self):
        if type(self.confidence) not in (int,float) or self.confidence not in (.9,.95,.99):raise ValueError('Choose confidence 90%, 95% or 99%')
        if type(self.alpha) not in (int,float) or not np.isfinite(self.alpha) or not 0<self.alpha<1:raise ValueError('Significance alpha must be between 0 and 1')
        if self.correction not in ('holm','fdr_bh','fdr_by') or self.correlation not in ('pearson','spearman','kendall'):raise ValueError('Declare a supported correction and correlation estimator')
        for value,lower,upper in [(self.minimum_support,2,100000),(self.minimum_blocks,2,100),(self.hac_lags,0,100000),
                (self.replicates,99,10000),(self.seed,0,2**32-1)]:
            if type(value) is not int or not lower<=value<=upper:raise ValueError('Support, block, lag, replicate or seed setting is invalid')
        if type(self.hac_correction) is not bool:raise ValueError('Declare the HAC finite-sample correction policy')
        if (type(self.block_lengths) is not tuple or not 1<=len(self.block_lengths)<=8 or len(set(self.block_lengths))!=len(self.block_lengths)
                or any(type(v) is not int or not 1<=v<=100000 for v in self.block_lengths)):raise ValueError('Declare 1-8 unique actual-bar block lengths')
    def to_dict(self):return asdict(self)


@dataclass(frozen=True)
class InferenceSample:
    timestamps:np.ndarray
    outcome:np.ndarray
    direction:np.ndarray
    feature:np.ndarray
    eligible:np.ndarray
    condition:np.ndarray
    definition_json:str

    @classmethod
    def from_frame(cls,frame,definition):
        required=['decision_timestamp','outcome','direction','feature','eligible','condition']
        if not set(required).issubset(frame):raise ValueError('Inference requires full chronological outcomes, feature, eligibility and condition masks')
        timestamps=frame.decision_timestamp.to_numpy()
        if (not len(frame) or not np.isfinite(timestamps).all() or np.any(timestamps<0) or np.any(timestamps%1)
                or not frame.decision_timestamp.is_monotonic_increasing or frame.decision_timestamp.duplicated().any()):raise ValueError('Inference timestamps must be ascending unique integer source-clock values')
        if frame.eligible.dtype!=bool or frame.condition.dtype!=bool:raise ValueError('Declare boolean masks without coercion')
        arrays=[np.array(timestamps,dtype=np.int64,copy=True)]+[frame[key].to_numpy(dtype=float,copy=True) for key in ['outcome','direction','feature']]+[frame[key].to_numpy(copy=True) for key in ['eligible','condition']]
        if not np.isfinite(arrays[1][arrays[4]]).all() or not np.isin(arrays[2][arrays[4]],[-1,0,1]).all():raise ValueError('Eligible rows must have finite outcomes and declared -1/0/+1 labels')
        if (not isinstance(definition,dict) or not isinstance(definition.get('cohort_id'),str) or not definition['cohort_id']
                or type(definition.get('horizon')) is not int or definition['horizon']<=0):raise ValueError('Declare a source cohort and positive actual-bar horizon')
        for array in arrays:array.setflags(write=False)
        return cls(*arrays,canonical_json(definition).decode())
    @property
    def definition(self):return json.loads(self.definition_json)
    def to_frame(self):return pd.DataFrame({'decision_timestamp':self.timestamps,'outcome':self.outcome,'direction':self.direction,
        'feature':self.feature,'eligible':self.eligible,'condition':self.condition})
    @property
    def sample_id(self):return digest(self.definition_json.encode()+self.to_frame().to_csv(index=False,float_format='%.17g',na_rep='NA').encode())


def finite(value):return float(value) if value is not None and np.isfinite(value) else None


def stable_mean(values):
    if not len(values):return np.nan
    scale=float(np.max(np.abs(values))) or 1.
    return float(np.mean(values/scale)*scale)


def correlation_value(x,y,method):
    if len(x)<2:return np.nan
    if method=='spearman':x=stats.rankdata(x);y=stats.rankdata(y)
    if method=='kendall':return float(stats.kendalltau(x,y,variant='b',method='asymptotic').statistic)
    x=x/(np.max(np.abs(x)) or 1.);y=y/(np.max(np.abs(y)) or 1.)
    x=x-x.mean();y=y-y.mean();denominator=np.linalg.norm(x)*np.linalg.norm(y)
    return float(np.clip(np.dot(x,y)/denominator,-1,1)) if denominator else np.nan


def statistic_vector(outcome,direction,feature,eligible,condition,correlation='pearson'):
    selected=eligible&condition;values=outcome[selected];baseline=outcome[eligible]
    probability=float(np.mean(direction[selected]==1)) if len(values) else np.nan
    base_probability=float(np.mean(direction[eligible]==1)) if len(baseline) else np.nan
    mean=stable_mean(values);base_mean=stable_mean(baseline);pair=selected&np.isfinite(feature)
    median=float(np.median(values/(np.max(np.abs(values)) or 1.))*(np.max(np.abs(values)) or 1.)) if len(values) else np.nan
    with np.errstate(over='ignore',invalid='ignore'):
        result=np.array([probability,base_probability,100*(probability-base_probability),probability/base_probability if base_probability>0 else np.nan,
            mean,base_mean,mean-base_mean,median,correlation_value(feature[pair],outcome[pair],correlation)])
    return np.where(np.isfinite(result),result,np.nan)


def metric_mask(sample,metric):
    mask=sample.eligible if metric in ('baseline_p_up','baseline_mean_return_pct') else sample.eligible&sample.condition
    return mask&np.isfinite(sample.feature) if metric=='correlation' else mask


def probability_support_reason(sample,metric):
    if metric not in ('p_up','baseline_p_up','lift_up_pp','relative_lift_up'):return None
    base=sample.eligible;selected=base&sample.condition
    masks=[base] if metric=='baseline_p_up' else [selected] if metric=='p_up' else [selected,base]
    for mask in masks:
        n=int(mask.sum());up=int(np.sum(sample.direction[mask]==1))
        if n and up in (0,n):return 'No empirical success/failure variation in a probability component; Wilson remains an independence reference'
    return None


def influence(sample,metric,correlation='pearson',*,point=None):
    """Ratio-estimator influence on the COMPLETE time grid, zero outside each mask."""
    n=len(sample.timestamps);base=sample.eligible;selected=base&sample.condition;y=sample.outcome
    if point is None:point=statistic_vector(y,sample.direction,sample.feature,base,sample.condition,correlation)[METRICS.index(metric)]
    if not np.isfinite(point):return None,'Undefined point estimate or denominator'
    if metric in ('lift_up_pp','relative_lift_up','mean_excess_return_pct') and np.array_equal(base,selected):
        return np.zeros(n),'Condition and baseline masks are identical; no nontrivial contrast'
    support_reason=probability_support_reason(sample,metric)
    if support_reason:return None,support_reason
    def ratio(values,mask):
        count=int(mask.sum())
        if not count:return None
        mean=stable_mean(values[mask])
        with np.errstate(over='ignore',invalid='ignore'):return np.where(mask,values-mean,0.)*(n/count)
    up=(sample.direction==1).astype(float)
    if metric=='p_up':result=ratio(up,selected)
    elif metric=='baseline_p_up':result=ratio(up,base)
    elif metric=='lift_up_pp':result=100*(ratio(up,selected)-ratio(up,base))
    elif metric=='relative_lift_up':
        p=float(up[selected].mean());b=float(up[base].mean());result=ratio(up,selected)/b-(p/b**2)*ratio(up,base)
    elif metric=='mean_return_pct':result=ratio(y,selected)
    elif metric=='baseline_mean_return_pct':result=ratio(y,base)
    elif metric=='mean_excess_return_pct':result=ratio(y,selected)-ratio(y,base)
    elif metric=='median_return_pct':return None,'Median uses block bootstrap; no density-based HAC substitution'
    elif correlation!='pearson':return None,'Rank-correlation uncertainty uses block bootstrap; no Pearson influence substitution'
    else:
        if abs(point)>=1-64*np.finfo(float).eps:return None,'Perfect empirical correlation; first-order HAC variation is degenerate'
        mask=metric_mask(sample,metric);x=sample.feature;xscale=np.max(np.abs(x[mask])) or 1.;yscale=np.max(np.abs(y[mask])) or 1.
        xc=np.where(mask,x/xscale-stable_mean(x[mask]/xscale),0.);yc=np.where(mask,y/yscale-stable_mean(y[mask]/yscale),0.)
        vx=float(np.mean(xc[mask]**2));vy=float(np.mean(yc[mask]**2))
        if vx<=0 or vy<=0:return None,'Constant feature or outcome'
        result=(n/int(mask.sum()))*np.where(mask,xc*yc/np.sqrt(vx*vy)-.5*point*(xc**2/vx+yc**2/vy),0.)
    return (result,None) if result is not None and np.isfinite(result).all() else (None,'Nonfinite influence values')


def wilson_interval(successes,count,confidence=.95):
    from statsmodels.stats.proportion import proportion_confint
    if type(successes) is not int or type(count) is not int or count<0 or not 0<=successes<=count:raise ValueError('Wilson requires integer successes out of a valid trial count')
    if confidence not in (.9,.95,.99):raise ValueError('Choose confidence 90%, 95% or 99%')
    if not count:return None,None
    low,high=proportion_confint(successes,count,alpha=1-confidence,method='wilson');return float(low),float(high)


def bounded_interval(point,se,confidence,metric):
    z=float(stats.norm.ppf((1+confidence)/2));low=point-z*se;high=point+z*se
    if not np.isfinite([low,high]).all():return None,None
    lower,upper=BOUNDS.get(metric,(None,None))
    return max(low,lower) if lower is not None else low,min(high,upper) if upper is not None else high


def hac_interval(point,scores,lags,confidence=.95,*,correction=True,metric='mean_return_pct',null=None):
    from statsmodels.regression.linear_model import OLS
    from statsmodels.stats.sandwich_covariance import cov_hac
    result={'low':None,'high':None,'standard_error':None,'p_value':None,'reason':None}
    if scores is None or point is None or not np.isfinite(point):result['reason']='No finite point/influence';return result
    scores=np.asarray(scores,dtype=float);n=len(scores)
    if scores.ndim!=1 or n<2 or type(lags) is not int or not 0<=lags<n-1 or not np.isfinite(scores).all():
        result['reason']='Insufficient full-grid rows or invalid HAC lag/influence';return result
    with np.errstate(over='ignore',invalid='ignore'):
        fitted=OLS(scores,np.ones((n,1))).fit();variance=float(cov_hac(fitted,nlags=lags,use_correction=correction)[0,0])
    if not np.isfinite(variance) or variance<=0:result['reason']='Degenerate or nonfinite empirical HAC variance';return result
    se=float(np.sqrt(variance));low,high=bounded_interval(point,se,confidence,metric)
    result.update(low=low,high=high,standard_error=se,p_value=float(2*stats.norm.sf(abs((point-null)/se))) if null is not None else None)
    if low is None:result['reason']='Nonfinite confidence limits'
    return result


def ordinary_variation_reason(values,degenerate_reason):
    """Detect exact constancy before rounding a mean can create fake variation.

    For near-constant samples retain SciPy 1.15's 10-epsilon relative-deviation
    diagnostic as an explicit unavailable reason, rather than suppressing it.
    Inputs here are finite and scaled, with at least two observations.
    """
    if np.ptp(values)==0:return degenerate_reason
    mean=float(np.mean(values))
    if np.max(np.abs(values-mean)) < 10*np.finfo(float).eps*abs(mean):
        return 'Ordinary-reference variation is below the floating-point precision diagnostic; interval and p-value unavailable'
    return None


def ordinary_mean_reference(values,confidence=.95):
    values=np.asarray(values,dtype=float)
    result={'low':None,'high':None,'standard_error':None,'p_value':None,'reason':None}
    if len(values)<2 or not np.isfinite(values).all():result['reason']='Fewer than two finite observations';return result
    scale=float(np.max(np.abs(values))) or 1.;scaled=values/scale
    result['reason']=ordinary_variation_reason(scaled,'Degenerate or nonfinite ordinary mean variation')
    if result['reason']:return result
    se=float(np.std(scaled,ddof=1)/np.sqrt(len(values))*scale)
    if not np.isfinite(se) or se<=0:result['reason']='Degenerate or nonfinite ordinary mean variation';return result
    point=stable_mean(values);critical=float(stats.t.ppf((1+confidence)/2,len(values)-1))
    test=stats.ttest_1samp(scaled,0.)
    result.update(low=finite(point-critical*se),high=finite(point+critical*se),standard_error=se,p_value=finite(test.pvalue));return result


def ordinary_paired_reference(selection,reference,confidence=.95):
    """Paired observations; independence is assumed between pairs, not within pairs."""
    a=np.asarray(selection,dtype=float);b=np.asarray(reference,dtype=float)
    if a.ndim!=1 or a.shape!=b.shape:raise ValueError('Paired observations require equal one-dimensional arrays')
    if confidence not in (.9,.95,.99):raise ValueError('Choose confidence 90%, 95% or 99%')
    result={'low':None,'high':None,'standard_error':None,'p_value':None,'reason':None}
    if len(a)<2 or not np.isfinite(a).all() or not np.isfinite(b).all():
        result['reason']='Fewer than two complete finite pairs';return result
    scale=max(float(np.max(np.abs(a))),float(np.max(np.abs(b)))) or 1.
    delta=a/scale-b/scale
    result['reason']=ordinary_variation_reason(delta,'Degenerate paired differences')
    if result['reason']:return result
    if np.std(delta,ddof=1)<=0:result['reason']='Degenerate paired differences';return result
    test=stats.ttest_rel(a/scale,b/scale);ci=test.confidence_interval(confidence_level=confidence)
    result.update(low=finite(ci.low*scale),high=finite(ci.high*scale),
        standard_error=finite(np.std(delta,ddof=1)/np.sqrt(len(a))*scale),p_value=finite(test.pvalue))
    if result['low'] is None or result['high'] is None:result['reason']='Nonfinite paired reference interval'
    return result


def adjust_family(pvalues,method='fdr_by',alpha=.05):
    """Unestimable predeclared tests retain their place, conservatively padded by 1."""
    from statsmodels.stats.multitest import multipletests
    if method not in ('holm','fdr_bh','fdr_by') or not 0<alpha<1:raise ValueError('Declare Holm/BH/BY and a valid significance alpha')
    values=np.array([np.nan if v is None else v for v in pvalues],dtype=float);valid=np.isfinite(values)
    if np.any((values[valid]<0)|(values[valid]>1)):raise ValueError('Raw p-values must lie in [0,1]')
    adjusted=np.full(len(values),np.nan)
    if len(values):adjusted[valid]=multipletests(np.where(valid,values,1.),alpha=alpha,method=method)[1][valid]
    return adjusted,{'planned':len(values),'run':len(values),'valid':int(valid.sum()),'excluded':int((~valid).sum()),'method':method,
        'unavailable_policy':'Retain planned denominator with p=1 for correction only; raw/adjusted unavailable tests remain N/A'}


def descriptor_plan(samples):
    plan=[]
    for sample in samples:
        sid=sample.sample_id;definition=sample.definition
        for metric in METRICS:
            row={'sample_id':sid,'horizon':definition['horizon'],'group':definition.get('group','All eligible'),'metric':metric}
            plan.append({**row,'trial_id':digest(canonical_json(row))})
    if len(plan)>20000:raise ValueError('Reliability plan exceeds 20000 descriptors')
    return plan


def complete_informative_blocks(mask,length):
    count=len(mask)//length
    return int(mask[:count*length].reshape(count,length).any(axis=1).sum()) if count else 0


def preview_family_plan(plan,spec):
    definition={'tests':[{**{key:row[key] for key in ('trial_id','metric','horizon','group')},'null':NULLS[row['metric']]}
                         for row in plan if row['metric'] in NULLS],
        'nulls':NULLS,'scope':'One predeclared exploratory preview; not globally controlled across repeated previews',
        'specification':spec.to_dict(),'correction':spec.correction,'alpha':spec.alpha}
    return {**definition,'family_id':digest(canonical_json(definition))}


def analyse_samples(samples,spec=ReliabilitySpec(),*,cancelled=lambda:False,progress=lambda done,total:None):
    from arch.bootstrap import MovingBlockBootstrap
    if not samples or not isinstance(spec,ReliabilitySpec):raise ValueError('Declare chronological samples and reliability settings')
    first=samples[0]
    if any(not np.array_equal(s.timestamps,first.timestamps) or s.definition['cohort_id']!=first.definition['cohort_id'] for s in samples):
        raise ValueError('Joint resampling requires one cohort and exactly the same complete chronological grid')
    plan=descriptor_plan(samples);n=len(first.timestamps);count=len(plan)
    sample_ids=[sample.sample_id for sample in samples]
    if len(set(sample_ids))!=len(samples):raise ValueError('Use distinct chronological samples')
    planned={(row['sample_id'],row['metric']):row for row in plan}
    if n*count+count*spec.replicates*len(spec.block_lengths)+n*len(samples)*8>8000000 or n*spec.replicates*len(spec.block_lengths)*len(samples)>150000000:
        raise ValueError('Reliability exceeds memory/work budget; reduce dates, horizons, groups, blocks or replicates')
    family_definition=preview_family_plan(plan,spec)
    records=[];intervals=[];scores={};lookup=dict(zip(sample_ids,samples))
    for sid,sample in zip(sample_ids,samples):
        if cancelled():raise RuntimeError('Reliability calculation cancelled')
        point=statistic_vector(sample.outcome,sample.direction,sample.feature,sample.eligible,sample.condition,spec.correlation)
        for j,metric in enumerate(METRICS):
            descriptor=planned[sid,metric]
            mask=metric_mask(sample,metric);support=int(mask.sum());selected=sample.eligible&sample.condition
            phi,reason=influence(sample,metric,spec.correlation,point=point[j]);lag=max(spec.hac_lags,sample.definition['horizon']-1)
            record={**descriptor,'estimate':finite(point[j]),'n':support,'timeline_n':n,'selected_n':int(selected.sum()),'baseline_n':int(sample.eligible.sum()),
                'up':int(np.sum(sample.direction[mask]==1)),'down':int(np.sum(sample.direction[mask]==-1)),'flat':int(np.sum(sample.direction[mask]==0)),
                'baseline_up':int(np.sum(sample.direction[sample.eligible]==1)),'baseline_down':int(np.sum(sample.direction[sample.eligible]==-1)),
                'baseline_flat':int(np.sum(sample.direction[sample.eligible]==0)),
                'units':UNITS[metric],'hac_lags':lag,'hac_low':None,'hac_high':None,'raw_p':None,'adjusted_p':None,'hac_reason':None}
            descriptive=describe_outcomes(pd.Series(sample.outcome[mask]),pd.Series(sample.direction[mask]))
            record.update({key:descriptive[key] for key in ('mean_return_pct','median_return_pct','std_return_pct','q05_return_pct','q25_return_pct','q75_return_pct','q95_return_pct')})
            if phi is not None:scores[descriptor['trial_id']]=phi
            if support<spec.minimum_support:reason='Below declared minimum support'
            elif n//(lag+1)<spec.minimum_blocks or complete_informative_blocks(mask,lag+1)<spec.minimum_blocks:reason='Insufficient informative lag windows for HAC'
            result=hac_interval(record['estimate'],phi,lag,spec.confidence,correction=spec.hac_correction,metric=metric,null=NULLS.get(metric)) if reason is None else {'low':None,'high':None,'standard_error':None,'p_value':None,'reason':reason}
            record.update(hac_low=result['low'],hac_high=result['high'],raw_p=result['p_value'],hac_reason=result['reason'])
            intervals.append({**descriptor,'method':'HAC (Bartlett, normal approximation)','block_length':None,'estimate':record['estimate'],'n':support,**result,'confidence':spec.confidence})
            if metric in ('p_up','baseline_p_up'):
                successes=int(np.sum(sample.direction[mask]==1));lo,hi=wilson_interval(successes,support,spec.confidence)
                intervals.append({**descriptor,'method':'Wilson (independence reference)','block_length':None,'estimate':record['estimate'],'n':support,'low':lo,'high':hi,
                    'standard_error':None,'p_value':None,'confidence':spec.confidence,'reason':None if support else 'No eligible trials'})
            if metric=='mean_return_pct':
                reference=ordinary_mean_reference(sample.outcome[mask],spec.confidence)
                intervals.append({**descriptor,'method':'Ordinary t (independence reference)','block_length':None,'estimate':record['estimate'],'n':support,**reference,'confidence':spec.confidence})
            records.append(record)
    matrix=[];bootstrap_meta=[];performed=0;total=spec.replicates*len(spec.block_lengths)
    for length in spec.block_lengths:
        if cancelled():raise RuntimeError('Reliability calculation cancelled')
        available=[];reasons=[]
        for row in records:
            sample=lookup[row['sample_id']];mask=metric_mask(sample,row['metric']);reason=None
            if row['estimate'] is None:reason='Undefined point estimate'
            elif probability_support_reason(sample,row['metric']):reason=probability_support_reason(sample,row['metric'])
            elif row['n']<spec.minimum_support:reason='Below declared minimum support'
            elif length<row['horizon']:reason='Block length is shorter than the overlapping label horizon'
            elif n//length<spec.minimum_blocks or complete_informative_blocks(mask,length)<spec.minimum_blocks:reason='Insufficient complete informative blocks'
            available.append(reason is None);reasons.append(reason)
        draws=np.full((spec.replicates,count),np.nan);index_hash=hashlib.sha256();executed=0
        if any(available):
            generator=MovingBlockBootstrap(length,np.arange(n,dtype=np.int64),seed=spec.seed)
            for b in range(spec.replicates):
                if cancelled():raise RuntimeError('Reliability calculation cancelled')
                indices=generator.update_indices();index_hash.update(indices.astype('<i8',copy=False).tobytes())
                for i,sample in enumerate(samples):
                    if any(available[i*len(METRICS):(i+1)*len(METRICS)]):
                        draws[b,i*len(METRICS):(i+1)*len(METRICS)]=statistic_vector(sample.outcome[indices],sample.direction[indices],sample.feature[indices],sample.eligible[indices],sample.condition[indices],spec.correlation)
                executed+=1;performed+=1
                if b%10==0:progress(performed,total)
        for column,row in enumerate(records):
            values=draws[:,column];valid=np.isfinite(values);low=high=None;reason=reasons[column]
            if reason is None:
                if not valid.all():reason='At least one bootstrap replicate is undefined; strict interval withheld'
                elif np.max(values)-np.min(values)<=64*np.finfo(float).eps*max(float(np.max(np.abs(values))),np.finfo(float).tiny):reason='Degenerate bootstrap distribution; interval withheld'
                else:
                    scale=float(np.max(np.abs(values))) or 1.
                    low,high=[finite(v*scale) for v in np.quantile(values/scale,[(1-spec.confidence)/2,(1+spec.confidence)/2],method='linear')]
                    if low is None or high is None:reason='Nonfinite bootstrap confidence limits'
            if not available[column]:draws[:,column]=np.nan
            intervals.append({**{key:row[key] for key in ('sample_id','horizon','group','metric','trial_id')},'method':'Moving-block percentile','block_length':length,
                'estimate':row['estimate'],'n':row['n'],'low':low,'high':high,'standard_error':None,'p_value':None,'confidence':spec.confidence,
                'valid_replicates':int(valid.sum()) if available[column] else 0,'requested_replicates':spec.replicates,'executed_replicates':executed,
                'informative_blocks':complete_informative_blocks(metric_mask(lookup[row['sample_id']],row['metric']),length),'reason':reason})
        frame=pd.DataFrame(draws,columns=[row['trial_id'] for row in records]);frame.insert(0,'replicate',np.arange(spec.replicates));frame.insert(0,'block_length',length);matrix.append(frame)
        bootstrap_meta.append({'block_length':length,'requested_replicates':spec.replicates,'executed_replicates':executed,
            'index_sha256':index_hash.hexdigest() if executed else None,'strict_validity_policy':'Every planned replicate must be finite; degenerate intervals are withheld'})
    progress(total,total);table=pd.DataFrame(records);ci=pd.DataFrame(intervals)
    primary=table.metric.isin(NULLS);adjusted,family=adjust_family(table.loc[primary,'raw_p'].tolist(),spec.correction,spec.alpha);table.loc[primary,'adjusted_p']=adjusted
    family.update(family_definition)
    ci['adjusted_p']=np.nan
    for row in table.itertuples():
        ci.loc[ci.trial_id.eq(row.trial_id)&ci.method.str.startswith('HAC'),'adjusted_p']=row.adjusted_p
    available_ci=ci.groupby('trial_id').low.apply(lambda values:values.notna().any())
    table['trial_status']=['valid' if available_ci.get(row.trial_id,False) else 'empty' if row.n==0 else 'excluded' for row in table.itertuples()]
    return {'summary':table,'intervals':ci,'draws':pd.concat(matrix,ignore_index=True),'influences':pd.DataFrame({'decision_timestamp':first.timestamps,**scores}),
        'samples':pd.concat([sample.to_frame().assign(sample_id=sid) for sid,sample in zip(sample_ids,samples)],ignore_index=True),
        'metadata':{'ordinary_reference_policy':ORDINARY_REFERENCE_POLICY,'family':family,'bootstrap':bootstrap_meta,'specification':spec.to_dict(),'samples':[{'sample_id':sid,**s.definition} for sid,s in zip(sample_ids,samples)],
            'warnings':['Nominal coverage is approximate; finite-sample error and block/lag sensitivity can be material.']+
                (['Fewer than 10 expected bootstrap replicates in each confidence tail; increase replicates for tail resolution'] if spec.replicates*(1-spec.confidence)/2<10 else []),
            'definitions':{'HAC':'Ratio/delta influence on full grid, zero outside masks; intercept-only OLS cov_hac, Bartlett weights, normal Wald CI; lag >= h-1',
                'block_bootstrap':'arch MovingBlockBootstrap, nonwrapping blocks of full rows; same indices for every outcome/mask/feature and horizon; ratios re-estimated each draw',
                'degeneracy':'Empty/undersupported/nonfinite/degenerate uncertainty remains N/A with reasons; Wilson remains an independence-based reference',
                'confidence':'Pointwise confidence interval level, distinct from hypothesis alpha; p adjustment does not make intervals simultaneous',
                'multiplicity':'Pooled requested HAC tests only; unavailable planned tests padded by 1 for correction while remaining N/A; repeated/selected previews are exploratory',
                'bounds':'HAC Wald limits intersect known probability/correlation/ratio parameter bounds; no data trimming'},
            'limitations':['Stationarity and sufficient dependence/block support remain assumptions, not facts established by these estimates',
                'Paired-comparison uncertainty adapters and two-sample reference tests are not yet integrated',
                'No locked holdout, frozen multi-run family, walk-forward validation, power/MDE or profitability claim in this preview']}}
