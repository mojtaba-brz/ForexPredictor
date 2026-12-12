"""Predeclared bounded-price martingale null; never broker/profitability evidence."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import time

import numpy as np
import pandas as pd

from indicator_lab.calibration_reporting import planned_failure_summary
from indicator_lab.domain import canonical_json,digest
from indicator_lab.storage import Dataset
from indicator_lab.profitability import ContractAssumptions,CostAssumptions,ExecutionSpec,EXECUTION_SOURCE_SHA256
from indicator_lab.profitability_research import ProfitResearchSpec,research_execution,RESEARCH_SOURCE_SHA256
from indicator_lab.statistics import ReliabilitySpec,wilson_interval


def run(output,trials=200,rows=600,replicates=199,seed=934172):
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    cases=[('one_position',1),('independent',5)]
    options=ProfitResearchSpec(ReliabilitySpec(minimum_support=20,minimum_blocks=5,hac_lags=12,block_lengths=(10,20),replicates=replicates,seed=seed),cost_values=(0.,),cost_grid_mode='add_spread_points')
    plan={'schema_version':1,'trials':trials,'rows':rows,'replicates':replicates,'seed':seed,'cases':cases,
        'price':'P[0]=10000; independent Uniform(-0.01,+0.01) increments; next open equals prior close',
        'signal':'Sign of independent Gaussian AR(0.6), 300-row burn-in; available at bar close',
        'costs':'Explicit zero-cost synthetic scenario; fixed one-unit lots; capital 1000000, positive by the bounded-increment construction',
        'null':'Each future price increment has conditional mean zero. Fixed predictable positions give zero conditional expected modeled portfolio return. Independent complete-window ROI also has zero conditional mean. The same applies to the always-long benchmark and their difference.',
        'coverage':'Pointwise 95% HAC/block intervals for both zero-mean metrics; grid cases share underlying trials',
        'mc_intervals':'Pointwise Wilson95 on independent trial counts, not simultaneous across methods/cases',
        'limitations':'Synthetic zero-cost known-null arithmetic/calibration diagnostic, not validation of market stationarity, real costs, learned strategies or exact finite-sample coverage',
        'engine_sha256':EXECUTION_SOURCE_SHA256,'research_sha256':RESEARCH_SOURCE_SHA256,'specification':asdict(options)}
    (output/'plan.json').write_bytes(canonical_json(plan));observations=[];started=time.perf_counter()
    for trial in range(trials):
        rng=np.random.default_rng(np.random.SeedSequence([seed,trial]));price=10000+np.r_[0.,np.cumsum(rng.uniform(-.01,.01,rows))]
        noise=rng.normal(size=rows+300);latent=np.zeros(len(noise))
        for i in range(1,len(noise)):latent[i]=.6*latent[i-1]+noise[i]
        actions=np.where(latent[300:]>0,1,-1);times=1700000000+np.arange(rows+1)*60
        bars=pd.DataFrame({'bar_open_timestamp':times[:-1],'decision_timestamp':times[1:],
            'open':price[:-1],'close':price[1:],'high':np.maximum(price[:-1],price[1:]),'low':np.minimum(price[:-1],price[1:]),'is_warmup':False})
        manifest={'protocol_version':1,'symbol':'NULL','timeframe':'M1','synthetic':True,'clock_semantics':'Explicit regular synthetic source clock',
            'indicator':{'kind':'independent synthetic AR signal'}}
        data=Dataset(bars,manifest,{},digest(bars.to_csv(index=False,float_format='%.17g').encode()))
        trace=pd.DataFrame({'bar_open_timestamp':times[:-1],'signal_action':actions,'signal_eligible':True})
        summary={'dataset_id':data.dataset_id,'configuration_id':data.configuration_id,'signal_source':{'seed':seed,'trial':trial,'ar':.6}}
        contract=ContractAssumptions('NULL',.01,1.,'USD','USD',1.,1.,1.,'Explicit synthetic linear unit contract')
        for policy,horizon in cases:
            spec=ExecutionSpec(contract,CostAssumptions.gross_only(),horizon,1.,1000000.,overlap_policy=policy)
            result=research_execution(data,(trace,summary),spec,options,output/'audits'/f'{trial}-{policy}.sqlite3')
            selected=result['intervals'].loc[result['intervals'].metric.isin(('mean_net_pct','mean_excess_pct'))]
            for record in selected.to_dict('records'):
                available=record.get('low') is not None and np.isfinite(record['low'])
                observations.append({'trial':trial,'policy':policy,'horizon':horizon,'metric':record['metric'],
                    'method':record['method'],'block_length':record['block_length'],'available':available,
                    'excluded_zero':bool(available and not record['low']<=0<=record['high'])})
        if (trial+1)%10==0:print(f'Completed {trial+1}/{trials} independent martingale trials',flush=True)
    frame=pd.DataFrame(observations);frame.to_parquet(output/'trial-intervals.parquet',index=False);rates=[]
    for key,group in frame.groupby(['policy','horizon','metric','method','block_length'],dropna=False):
        valid=int(group.available.sum());rejected=int(group.excluded_zero.sum());lo,hi=wilson_interval(rejected,valid) if valid else (None,None)
        rates.append({'policy':key[0],'horizon':int(key[1]),'metric':key[2],'method':key[3],
            'block_length':None if pd.isna(key[4]) else int(key[4]),'planned_trials':trials,'valid_trials':valid,'unavailable_trials':trials-valid,
            'rejections':rejected,'rejection_rate':rejected/valid if valid else None,'mc95_low':lo,'mc95_high':hi,
            **planned_failure_summary(trials,valid,rejected)})
    report={'execution_complete':True,'nominal_coverage_claim':False,'plan':plan,'elapsed_seconds':time.perf_counter()-started,'results':rates}
    (output/'report.json').write_bytes(canonical_json(report));print(pd.DataFrame(rates).to_string(index=False),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--trials',type=int,default=200);parser.add_argument('--rows',type=int,default=600);parser.add_argument('--replicates',type=int,default=199);parser.add_argument('--seed',type=int,default=934172)
    args=parser.parse_args();run(args.output,args.trials,args.rows,args.replicates,args.seed)
