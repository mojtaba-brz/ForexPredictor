"""Predeclared dependent-null study of the actual comparison inference engine."""
import argparse
import json
from pathlib import Path
import time

import numpy as np
import pandas as pd

from indicator_lab.calibration_reporting import planned_failure_summary
from indicator_lab.comparison_inference import ContrastSample,analyse_contrasts
from indicator_lab.statistics import ReliabilitySpec,adjust_family,wilson_interval


def run(output,trials=100,rows=800,replicates=199,seed=52901,design='stationary',mask_threshold=.6):
    if not isinstance(mask_threshold,(int,float)) or not np.isfinite(mask_threshold) or not 0 <= mask_threshold <= 5:
        raise ValueError('Invalid predeclared signal mask threshold')
    if design not in ('stationary','variance_break'):
        raise ValueError('Choose a predeclared null design')
    if type(trials) is not int or not 1<=trials<=5000 or type(rows) is not int or not 100<=rows<=10000:
        raise ValueError('Null study exceeds trial/row budget')
    if type(replicates) is not int or not 99<=replicates<=10000 or type(seed) is not int or not 0<=seed<=2**32-1-trials:
        raise ValueError('Invalid replicate or seed budget')
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    plan={'schema_version':1,'trials':trials,'rows':rows,'replicates':replicates,'seed':seed,'burn_in':300,
        'horizons':[1,5],'cases':[{'hac_lags':12,'block_length':10},{'hac_lags':24,'block_length':20}],
        'confidence':.95,'alpha':.05,'return_ar':.5,'signal_ar':.6,'innovation_std_pct':.05,
        'signal_innovation_cross_correlation':.3,'condition':f'abs(exogenous AR signal) > {mask_threshold} for each forecast',
        'mask_threshold':float(mask_threshold),
        'forecast':'sign(exogenous AR signal), independent of every price innovation',
        'target':'100*(close[t+h]/close[t]-1); compounded one-bar percentage returns; last h targets missing',
        'nulls':'Both condition masks are independent of all prices, so conditional mean/up gaps are zero. Exchangeable symmetric action processes make paired accuracy/signed-return gaps zero on their joint masks.',
        'multiplicity':'All 8 HAC contrasts pooled per trial before estimation; report probability of any adjusted rejection under the complete null for BY/Holm/BH',
        'mc_intervals':'Pointwise Wilson 95% on independent simulation-trial event counts; sensitivity cases share trials; no simultaneous grid guarantee',
        'purpose':'Finite-sample diagnostic only; not a universal or exact nominal coverage acceptance test'}
    if design!='stationary':
        plan.update(design=design,variance_break={'position':'midpoint after burn-in',
            'return_innovation_multiplier':3.0,'signal_innovation_multiplier':0.5},
            nulls='Exogenous sign-symmetric exchangeable signal processes are independent of all price innovations. '
                  'Conditional mask selection can change time weights under the variance break, so the conditional mean/up nulls are not asserted; '
                  'paired accuracy and signed-return differences remain zero by exchangeability on their shared mask.',
            multiplicity='Pool all four paired HAC contrasts per trial; conditional gap rates are excluded from null rejection reports.')
    (output/'plan.json').write_text(json.dumps(plan,indent=2),encoding='utf-8')
    rng=np.random.default_rng(seed);observations=[];family=[];started=time.perf_counter()
    for trial in range(trials):
        size=rows+plan['burn_in'];innovations=rng.normal(size=(size,3));values=np.zeros((size,3))
        innovations[:,2]=.3*innovations[:,1]+np.sqrt(1-.3**2)*innovations[:,2]
        innovations[:,0]*=.05
        if design=='variance_break':
            split=plan['burn_in']+rows//2
            innovations[split:,0]*=3
            innovations[split:,1:]*=.5
        for i in range(1,size):values[i]=np.array([.5,.6,.6])*values[i-1]+innovations[i]
        values=values[plan['burn_in']:];close=100*np.cumprod(1+values[:,0]/100)
        action_a=np.sign(values[:,1]);action_b=np.sign(values[:,2]);condition_a=np.abs(values[:,1])>mask_threshold;condition_b=np.abs(values[:,2])>mask_threshold
        prepared=[]
        for horizon in plan['horizons']:
            outcome=np.full(rows,np.nan);direction=np.full(rows,np.nan)
            outcome[:-horizon]=100*(close[horizon:]/close[:-horizon]-1);direction[:-horizon]=np.sign(close[horizon:]-close[:-horizon])
            base=np.isfinite(outcome);base[120:123]=False
            paired=base&condition_a&condition_b
            frame=pd.DataFrame({'decision_timestamp':10000+np.arange(rows)*3600,'outcome':outcome,'direction':direction,
                'correct_selection':(action_a==direction).astype(float),'correct_reference':(action_b==direction).astype(float),
                'event_selection':action_a*outcome,'event_reference':action_b*outcome,'base':base,
                'condition_selection':condition_a,'condition_reference':condition_b,'paired_prediction':paired,'paired_event':paired})
            prepared.append(ContrastSample.from_frame(frame,{'cohort_id':'explicit-dependent-null','selection_id':'synthetic-a',
                'reference_id':'synthetic-b','horizon':horizon,'group':'Exogenous symmetric masks'}))
        for case in plan['cases']:
            spec=ReliabilitySpec(minimum_support=20,minimum_blocks=5,hac_lags=case['hac_lags'],
                block_lengths=(case['block_length'],),replicates=replicates,seed=seed+trial)
            result=analyse_contrasts(prepared,spec)
            for record in result['intervals'].to_dict('records'):
                if design=='variance_break' and record['metric'] not in ('paired_accuracy_gap_pp','paired_signed_event_gap_pct'):
                    continue
                valid=pd.notna(record['low']) and pd.notna(record['high'])
                observations.append({'trial':trial,**case,'horizon':record['horizon'],'metric':record['metric'],
                    'method':record['method'],'valid':valid,'rejects_zero':bool(valid and not record['low']<=0<=record['high']),
                    'estimate':record['estimate'],'standard_error':record['standard_error']})
            for method in ['fdr_by','holm','fdr_bh']:
                summary=result['summary']
                if design=='variance_break':
                    summary=summary[summary.metric.isin(('paired_accuracy_gap_pp','paired_signed_event_gap_pct'))]
                adjusted,counts=adjust_family(summary.raw_p.tolist(),method,.05)
                family.append({'trial':trial,**case,'method':method,'planned_tests':counts['planned'],'valid_tests':counts['valid'],
                    'any_rejection':bool(np.any(adjusted<.05))})
        if (trial+1)%10==0:print(f'Completed {trial+1}/{trials} independent comparison-null trials',flush=True)
    table=pd.DataFrame(observations);families=pd.DataFrame(family);rates=[]
    for keys,group in table.groupby(['hac_lags','block_length','horizon','metric','method'],sort=False):
        valid=int(group.valid.sum());rejected=int(group.rejects_zero.sum());lo,hi=wilson_interval(rejected,valid)
        rates.append({**dict(zip(['hac_lags','block_length','horizon','metric','method'],[value.item() if isinstance(value,np.generic) else value for value in keys])),
            'planned_trials':trials,'valid_trials':valid,'unavailable_trials':trials-valid,'rejections':rejected,
            'rejection_rate':rejected/valid if valid else None,'mc95_low':lo,'mc95_high':hi,
            **planned_failure_summary(trials,valid,rejected)})
    family_rates=[]
    for keys,group in families.groupby(['hac_lags','block_length','method'],sort=False):
        rejected=int(group.any_rejection.sum());lo,hi=wilson_interval(rejected,len(group))
        family_rates.append({**dict(zip(['hac_lags','block_length','method'],[value.item() if isinstance(value,np.generic) else value for value in keys])),'trials':len(group),
            'family_rejections':rejected,'family_rejection_rate':rejected/len(group),'mc95_low':lo,'mc95_high':hi,
            'all_tests_valid_trials':int(group.valid_tests.eq(8 if design=='stationary' else 4).sum()),
            **planned_failure_summary(len(group),int(group.valid_tests.eq(group.planned_tests).sum()),
                int(group.loc[group.valid_tests.eq(group.planned_tests),'any_rejection'].sum()))})
    pd.DataFrame(rates).to_csv(output/'rates.csv',index=False,float_format='%.17g')
    pd.DataFrame(family_rates).to_csv(output/'family-rates.csv',index=False,float_format='%.17g')
    table.to_parquet(output/'trial-intervals.parquet',index=False);families.to_parquet(output/'trial-families.parquet',index=False)
    report={'execution_complete':True,'nominal_coverage_validated':False,'plan':plan,'elapsed_seconds':round(time.perf_counter()-started,3),
        'libraries':result['metadata']['libraries'],'rates':rates,'family_rates':family_rates,
        'interpretation':f'Restricted {design} AR design only. Rates have Monte Carlo error. No exact nominal coverage, general market validity or independent final evaluation is established.'}
    (output/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(pd.DataFrame(rates).to_string(index=False),flush=True);print(pd.DataFrame(family_rates).to_string(index=False),flush=True)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);parser.add_argument('--trials',type=int,default=100)
    parser.add_argument('--rows',type=int,default=800);parser.add_argument('--replicates',type=int,default=199);parser.add_argument('--seed',type=int,default=52901)
    parser.add_argument('--design',choices=('stationary','variance_break'),default='stationary')
    parser.add_argument('--mask-threshold',type=float,default=.6)
    args=parser.parse_args();run(args.output,args.trials,args.rows,args.replicates,args.seed,args.design,args.mask_threshold)
