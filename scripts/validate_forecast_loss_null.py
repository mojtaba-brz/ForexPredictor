"""Predeclared stationary equal-risk forecast-loss null; not fitted-model validation."""
import argparse
import json
from pathlib import Path
import time

import numpy as np
import pandas as pd

from indicator_lab.calibration_reporting import planned_failure_summary
from indicator_lab.domain import canonical_json,digest
from indicator_lab.forecast_inference import LossSample,analyse_loss_samples
from indicator_lab.statistics import ReliabilitySpec,adjust_family,wilson_interval


def null_samples(rows,seed,trial):
    rng=np.random.default_rng(np.random.SeedSequence([seed,trial]));burn=300
    innovations=rng.normal(size=(rows+burn+6,3));process=np.zeros_like(innovations)
    for i in range(1,len(process)):process[i]=process[i-1]*[.5,.6,.4]+innovations[i]
    process=process[burn:];q=.5+.3*np.tanh(process[:rows,1]);samples=[]
    for h in [1,5]:
        # Symmetric Gaussian future sums, not compounded price returns: exact P(up)=1/2.
        truth=np.array([process[i+1:i+h+1,0].sum()>0 for i in range(rows)])
        mask=np.abs(process[:rows,2])>.4;mask[-h:]=False;mask[120:123]=False
        model_brier=(q-truth)**2;baseline_brier=(1-q-truth)**2
        model_log=-np.log(np.where(truth,q,1-q));baseline_log=-np.log(np.where(truth,1-q,q))
        for metric,a,b,units in [('brier_improvement',model_brier,baseline_brier,'Brier score difference'),
                                ('log_loss_improvement',model_log,baseline_log,'natural-log score difference (nats)')]:
            frame=pd.DataFrame({'decision_timestamp':10000+np.arange(rows)*3600,'model_loss':a,'baseline_loss':b,'eligible':mask})
            samples.append(LossSample.from_frame(frame,{'metric':metric,'class_count':2,'horizon':h,
                'cohort_id':'explicit-stationary-equal-risk-null','candidate_id':'fixed-mirrored-forecasts',
                'group':'Exogenous symmetric forecasts','units':units}))
    return samples


def run(output,trials=100,rows=800,replicates=199,seed=67341):
    if trials<2 or rows<150 or replicates<99:raise ValueError('Require at least 2 trials, 150 rows and 99 replicates')
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    plan={'schema_version':1,'trials':trials,'rows':rows,'replicates':replicates,'seed':seed,'burn_in':300,
        'horizons':[1,5],'cases':[{'hac_lags':12,'block_length':10},{'hac_lags':24,'block_length':20}],
        'confidence':.95,'alpha':.05,'ar_coefficients':[.5,.6,.4],
        'target':'sign of sum of next h Gaussian AR observations; terminal h outcomes excluded',
        'forecast':'q=.5+.3*tanh(independent stationary AR(.6)); benchmark 1-q',
        'mask':'abs(independent AR(.4))>.4, internal rows120:123 excluded, last h outcomes pending',
        'null':'Symmetric future sum is independent of q and mask, with P(up)=.5. Mirrored probabilities have identical expected Brier and log losses, so every loss-gap mean is exactly zero.',
        'family':'All four horizon/loss HAC tests pooled before estimates, BY/Holm/BH sensitivity',
        'mc_intervals':'Pointwise Wilson95 on independent simulation-trial event counts; sensitivity cases share trials, not independent replications',
        'limitations':'Fixed exogenous forecast-process diagnostic only. Benchmark is mirrored q, not a trained frequency baseline. No model fitting, refit uncertainty, adaptive selection, market validity or exact nominal coverage claim.'}
    plan_bytes=canonical_json(plan);(output/'plan.json').write_bytes(plan_bytes);started=time.perf_counter();observations=[];families=[]
    for trial in range(trials):
        samples=null_samples(rows,seed,trial);folder=output/f'trial-{trial:04}';folder.mkdir()
        pd.concat([s.to_frame().assign(sample_id=s.sample_id) for s in samples]).to_parquet(folder/'samples.parquet',index=False)
        (folder/'definitions.json').write_bytes(canonical_json([{'sample_id':s.sample_id,**s.definition} for s in samples]))
        local=[];local_family=[]
        for case in plan['cases']:
            spec=ReliabilitySpec(hac_lags=case['hac_lags'],block_lengths=(case['block_length'],),replicates=replicates,seed=seed+trial)
            result=analyse_loss_samples(samples,spec)
            for record in result['intervals'].to_dict('records'):
                valid=pd.notna(record['low']) and pd.notna(record['high'])
                local.append({'trial':trial,**case,'horizon':record['horizon'],'metric':record['metric'],'method':record['method'],
                    'valid':valid,'rejects_zero':bool(valid and not record['low']<=0<=record['high'])})
            for correction in ['fdr_by','holm','fdr_bh']:
                adjusted,counts=adjust_family(result['summary'].raw_p.tolist(),correction,.05)
                local_family.append({'trial':trial,**case,'correction':correction,'valid_tests':counts['valid'],
                    'any_rejection':bool(np.any(adjusted<.05))})
            result['summary'].to_parquet(folder/f"summary-L{case['block_length']}.parquet",index=False)
            result['intervals'].to_parquet(folder/f"intervals-L{case['block_length']}.parquet",index=False)
            result['draws'].to_parquet(folder/f"draws-L{case['block_length']}.parquet",index=False)
            (folder/f"metadata-L{case['block_length']}.json").write_bytes(canonical_json(result['metadata']))
        (folder/'events.json').write_bytes(canonical_json({'intervals':local,'families':local_family}))
        observations.extend(local);families.extend(local_family)
        if (trial+1)%10==0:print(f'Completed {trial+1}/{trials} independent loss-null trials',flush=True)
    table=pd.DataFrame(observations);family_table=pd.DataFrame(families);rates=[];family_rates=[]
    keys=['hac_lags','block_length','horizon','metric','method']
    for values,group in table.groupby(keys,sort=False):
        valid=int(group.valid.sum());rejects=int(group.rejects_zero.sum());lo,hi=wilson_interval(rejects,valid)
        rates.append({**dict(zip(keys,[v.item() if isinstance(v,np.generic) else v for v in values])),
            'planned_trials':trials,'valid_trials':valid,'unavailable_trials':trials-valid,'rejections':rejects,
            'rejection_rate':rejects/valid if valid else None,'mc95_low':lo,'mc95_high':hi,
            **planned_failure_summary(trials,valid,rejects)})
    keys=['hac_lags','block_length','correction']
    for values,group in family_table.groupby(keys,sort=False):
        rejects=int(group.any_rejection.sum());lo,hi=wilson_interval(rejects,len(group))
        family_rates.append({**dict(zip(keys,[v.item() if isinstance(v,np.generic) else v for v in values])),
            'trials':len(group),'family_rejections':rejects,'family_rejection_rate':rejects/len(group),
            'mc95_low':lo,'mc95_high':hi,'all_tests_valid_trials':int(group.valid_tests.eq(4).sum()),
            **planned_failure_summary(len(group),int(group.valid_tests.eq(4).sum()),
                int(group.loc[group.valid_tests.eq(4),'any_rejection'].sum()))})
    pd.DataFrame(rates).to_csv(output/'rates.csv',index=False);pd.DataFrame(family_rates).to_csv(output/'family-rates.csv',index=False)
    report={'execution_complete':True,'nominal_coverage_validated':False,'plan_sha256':digest(plan_bytes),
        'plan':plan,'elapsed_seconds':round(time.perf_counter()-started,3),'rates':rates,'family_rates':family_rates,
        'libraries':result['metadata']['libraries']}
    (output/'report.json').write_bytes(canonical_json(report));print(json.dumps(report),flush=True);return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--trials',type=int,default=100);parser.add_argument('--rows',type=int,default=800)
    parser.add_argument('--replicates',type=int,default=199);parser.add_argument('--seed',type=int,default=67341)
    args=parser.parse_args();run(args.output,args.trials,args.rows,args.replicates,args.seed)
