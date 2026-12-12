"""Predeclared dependent-null coverage experiment; synthetic, not broker evidence."""
import argparse
import json
from importlib.metadata import version
from pathlib import Path
import time

import numpy as np
import pandas as pd
from arch.bootstrap import MovingBlockBootstrap

from indicator_lab.calibration_reporting import planned_failure_summary
from indicator_lab.statistics import InferenceSample,influence,hac_interval,wilson_interval


def run(output,trials=200,rows=1200,replicates=499,seed=81273):
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    cases=[(12,10),(24,20),(48,40)];horizons=[1,5]
    plan={'schema_version':1,'trials':trials,'rows':rows,'replicates':replicates,'seed':seed,'horizons':horizons,
        'cases':[{'hac_lags':lag,'block_length':block} for lag,block in cases],
        'return_ar':.5,'signal_ar':.6,'innovation_std_pct':.05,'burn_in':300,'confidence':.95,
        'null':'The signal AR process is independent of every price innovation. Conditional minus baseline P(up) is exactly zero.',
        'target':'100*(close[t+h]/close[t]-1); positive prices compound Gaussian AR one-bar percentage returns',
        'conditional_probability_truth':{'h1':.5,'h5':None},
        'probability_note':'Only h=1 has an exactly symmetric probability truth here. Compound h=5 returns are not assumed to have P(up)=0.5.',
        'monte_carlo_intervals':'Pointwise Wilson intervals on independent simulation-trial rejection counts; not simultaneous across this grid'}
    (output/'plan.json').write_text(json.dumps(plan,indent=2),encoding='utf-8')
    counters={(h,lag,block):{'hac_lift':0,'block_lift':0,'hac_probability':0,'block_probability':0,'wilson_probability':0,
        'valid_hac_lift':0,'valid_block_lift':0,'valid_probability':0} for h in horizons for lag,block in cases}
    rng=np.random.default_rng(seed);started=time.perf_counter()
    for trial in range(trials):
        size=rows+plan['burn_in']+max(horizons)+1
        eps=rng.normal(0,.05,size);eta=rng.normal(size=size);returns=np.zeros(size);signal=np.zeros(size)
        for i in range(1,size):returns[i]=.5*returns[i-1]+eps[i];signal[i]=.6*signal[i-1]+eta[i]
        close=100*np.cumprod(1+returns/100);origin=np.arange(plan['burn_in'],plan['burn_in']+rows)
        condition=signal[origin]>0;samples={}
        for h in horizons:
            y=100*(close[origin+h]/close[origin]-1);direction=np.sign(close[origin+h]-close[origin])
            frame=pd.DataFrame({'decision_timestamp':100000+np.arange(rows)*60,'outcome':y,'direction':direction,
                'feature':signal[origin],'eligible':True,'condition':condition})
            samples[h]=InferenceSample.from_frame(frame,{'cohort_id':'explicit-dependent-null','horizon':h,'group':'Exogenous positive state'})
        for lag,block in cases:
            generator=MovingBlockBootstrap(block,np.arange(rows),seed=seed+trial)
            indices=np.stack([generator.update_indices() for _ in range(replicates)])
            sampled_condition=condition[indices];counts=sampled_condition.sum(axis=1)
            for h,data in samples.items():
                record=counters[h,lag,block];up=(data.direction==1).astype(float);ps=float(up[condition].mean());pb=float(up.mean());lift=100*(ps-pb)
                scores,reason=influence(data,'lift_up_pp');assert reason is None,reason
                interval=hac_interval(lift,scores,max(lag,h-1),null=0.)
                if interval['low'] is not None:
                    record['valid_hac_lift']+=1;record['hac_lift']+=not interval['low']<=0<=interval['high']
                sampled_up=up[indices];probabilities=(sampled_up*sampled_condition).sum(axis=1)/counts
                lifts=100*(probabilities-sampled_up.mean(axis=1));assert np.isfinite(lifts).all()
                low,high=np.quantile(lifts,[.025,.975]);record['valid_block_lift']+=1;record['block_lift']+=not low<=0<=high
                if h==1:
                    p_scores,reason=influence(data,'p_up');assert reason is None,reason
                    ci=hac_interval(ps,p_scores,lag,metric='p_up')
                    assert ci['low'] is not None;record['valid_probability']+=1;record['hac_probability']+=not ci['low']<=.5<=ci['high']
                    low,high=np.quantile(probabilities,[.025,.975]);record['block_probability']+=not low<=.5<=high
                    low,high=wilson_interval(int(up[condition].sum()),int(condition.sum()));record['wilson_probability']+=not low<=.5<=high
        if (trial+1)%25==0:print(f'Completed {trial+1}/{trials} independent null trials',flush=True)
    result=[]
    for (h,lag,block),counts in counters.items():
        for method,valid_key in [('hac_lift','valid_hac_lift'),('block_lift','valid_block_lift'),
                ('hac_probability','valid_probability'),('block_probability','valid_probability'),('wilson_probability','valid_probability')]:
            if h == 5 and valid_key == 'valid_probability':
                continue  # h=5 probability truth was explicitly not declared
            valid=counts[valid_key]
            rejected=int(counts[method]);low,high=wilson_interval(rejected,int(valid)) if valid else (None,None)
            result.append({'horizon':h,'hac_lags':lag,'block_length':block,'method':method,'planned_trials':trials,'valid_trials':valid,
                'unavailable_trials':trials-valid,'rejections':rejected,'rejection_rate':rejected/valid if valid else None,'mc95_low':low,'mc95_high':high,
                **planned_failure_summary(trials,int(valid),rejected)})
    table=pd.DataFrame(result);table.to_csv(output/'rates.csv',index=False,float_format='%.17g')
    report={'success':True,'execution_complete':True,'nominal_coverage_claim':False,'plan':plan,
        'libraries':{name:version(name) for name in ('numpy','pandas','scipy','statsmodels','arch')},
        'elapsed_seconds':round(time.perf_counter()-started,3),'results':table.to_dict('records'),
        'interpretation':'One finite-sample stationary AR design only. Rates are estimates with Monte Carlo uncertainty; small blocks/lags can under-cover. No exact nominal or market-wide coverage claim.'}
    (output/'report.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(table.to_string(index=False),flush=True);return report


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);parser.add_argument('--trials',type=int,default=200)
    parser.add_argument('--rows',type=int,default=1200);parser.add_argument('--replicates',type=int,default=499);parser.add_argument('--seed',type=int,default=81273)
    args=parser.parse_args();run(args.output,args.trials,args.rows,args.replicates,args.seed)
