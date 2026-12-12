"""Independent synthetic calibration of a conservative HAC sensitivity interval.

The production inference engine, frozen families and market exposure ledger
are deliberately untouched. Fit only on predeclared synthetic null trials,
then assess the frozen cutoff on independent synthetic evaluation trials.
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import beta, norm

from indicator_lab.domain import canonical_json, digest
from scripts.validate_comparison_null import run as null_study

DESIGNS=('stationary','variance_break')
PAIRED=('paired_accuracy_gap_pp','paired_signed_event_gap_pct')
METRICS=('conditional_mean_gap_pct','conditional_up_gap_pp',*PAIRED)
CASES=((12,10),(24,20))
HORIZONS=(1,5)
HAC='HAC (Bartlett, normal approximation)'


def trial_scores(frame, design, trials):
    """Keep the entire predeclared grid; an unavailable cell fails its trial."""
    if design not in DESIGNS or type(trials) is not int or not 1<=trials<=5000:
        raise ValueError('Invalid synthetic calibration design or trial count')
    metrics=METRICS if design=='stationary' else PAIRED
    expected={(lag,block,horizon,metric) for lag,block in CASES for horizon in HORIZONS for metric in metrics}
    required={'trial','hac_lags','block_length','horizon','metric','method','valid','estimate','standard_error'}
    if not required.issubset(frame.columns):raise ValueError('Missing actual inference records')
    selected=frame.loc[frame.method.eq(HAC)]
    if not selected.trial.isin(range(trials)).all():raise ValueError('Unexpected trial identity')
    scores=np.full(trials,np.inf);seen=set()
    for trial,group in selected.groupby('trial',sort=False):
        keys=list(zip(group.hac_lags,group.block_length,group.horizon,group.metric))
        if len(keys)!=len(expected) or set(keys)!=expected:
            raise ValueError('Incomplete or duplicate predeclared HAC cell grid')
        seen.add(int(trial))
        values=group.estimate.to_numpy(dtype=float);errors=group.standard_error.to_numpy(dtype=float)
        if not group.valid.eq(True).all() or not np.isfinite(values).all() or not np.isfinite(errors).all() or np.any(errors<=0):
            continue
        with np.errstate(over='ignore',invalid='ignore',divide='ignore'):
            ratios=np.abs(values/errors)
        if np.isfinite(ratios).all():scores[int(trial)]=float(np.max(ratios))
    if len(seen)!=trials:raise ValueError('Missing predeclared synthetic trials')
    return scores


def calibrate_cutoff(scores, coverage=.975):
    """One-sided order-statistic tolerance for an exchangeable synthetic trial."""
    if type(coverage) not in (int,float) or not .9<=coverage<1:
        raise ValueError('Declare a valid calibration coverage')
    x=np.asarray(scores,dtype=float)
    if x.ndim!=1 or not len(x) or np.isnan(x).any() or np.any(x<0):
        raise ValueError('Invalid calibration trial scores')
    rank=math.ceil((len(x)+1)*coverage)
    if rank>len(x):raise ValueError('Too few calibration trials for the predeclared rank')
    critical=float(np.partition(x,rank-1)[rank-1])
    if not np.isfinite(critical):
        raise ValueError('Calibration unavailable: too many trials contain undefined HAC cells')
    return max(critical,float(norm.ppf(.975)))


def evaluate_cutoff(scores, critical, *, upper_alpha=.025, tolerance=.075):
    """Exact one-sided binomial upper limit on independent composite failures."""
    x=np.asarray(scores,dtype=float)
    if x.ndim!=1 or not len(x) or np.isnan(x).any() or np.any(x<0):
        raise ValueError('Invalid evaluation trial scores')
    if not np.isfinite(critical) or critical<float(norm.ppf(.975)) or not 0<upper_alpha<1 or not 0<tolerance<1:
        raise ValueError('Invalid frozen cutoff or evaluation threshold')
    n=len(x);unavailable=int(np.isinf(x).sum())
    normal=float(norm.ppf(.975))
    baseline=int(np.sum(x>normal));failures=int(np.sum(x>critical))
    upper=1. if failures==n else float(beta.ppf(1-upper_alpha,failures+1,n-failures))
    return {'trials':n,'unavailable_trials':unavailable,
            'normal_family_failures':baseline,'calibrated_family_failures':failures,
            'normal_family_failure_rate':baseline/n,'calibrated_family_failure_rate':failures/n,
            'one_sided_upper_bound':upper,'upper_alpha':upper_alpha,'tolerance':tolerance,
            'passes_declared_synthetic_gate':upper<=tolerance}


def run(output, *, calibration_trials=200, evaluation_trials=200, rows=800, replicates=99, seed=780301):
    """Execute fixed designs; no evaluation-informed cutoff changes or retries."""
    if (type(calibration_trials) is not int or not 39<=calibration_trials<=5000
            or type(evaluation_trials) is not int or not 1<=evaluation_trials<=5000
            or type(rows) is not int or not 100<=rows<=10000
            or type(replicates) is not int or not 99<=replicates<=10000
            or type(seed) is not int or not 0<=seed<=2**32-1-305000):
        raise ValueError('Invalid calibration study budget')
    output=Path(output);output.mkdir(parents=True,exist_ok=False)
    plan={'schema_version':1,'engine':'synthetic-max-absolute-hac.v1','designs':list(DESIGNS),
          'calibration_trials':calibration_trials,'evaluation_trials':evaluation_trials,
          'rows':rows,'replicates':replicates,'seed':seed,
          'streams':{design:{'calibration':seed+200000*i,'evaluation':seed+200000*i+100000}
                     for i,design in enumerate(DESIGNS)},
          'calibration_coverage':.975,'baseline_pointwise_critical':float(norm.ppf(.975)),
          'evaluation_upper_alpha_per_design':.025,'evaluation_failure_tolerance':.075,
          'family':'Max absolute HAC statistic across every declared horizon/lag/metric cell within each synthetic trial',
          'missing_policy':'Unavailable HAC cell counts as a family failure; no discarded trial',
          'scope':'Synthetic diagnostic only; not a market confidence interval, production p-value or final-holdout result'}
    (output/'plan.json').write_bytes(canonical_json(plan))
    cutoffs={};calibration={}
    for design in DESIGNS:
        folder=output/(design+'-calibration')
        null_study(folder,trials=calibration_trials,rows=rows,replicates=replicates,
                   seed=plan['streams'][design]['calibration'],design=design)
        scores=trial_scores(pd.read_parquet(folder/'trial-intervals.parquet'),design,calibration_trials)
        cutoffs[design]=calibrate_cutoff(scores,plan['calibration_coverage'])
        calibration[design]={'trials':calibration_trials,'unavailable_trials':int(np.isinf(scores).sum()),
                             'critical':cutoffs[design]}
    frozen={'plan_sha256':digest(canonical_json(plan)),'design_calibration':calibration,
            'critical':max(cutoffs.values()),'no_evaluation_informed_updates':True}
    (output/'frozen-cutoff.json').write_bytes(canonical_json(frozen))
    evaluations={}
    for design in DESIGNS:
        folder=output/(design+'-evaluation')
        null_study(folder,trials=evaluation_trials,rows=rows,replicates=replicates,
                   seed=plan['streams'][design]['evaluation'],design=design)
        scores=trial_scores(pd.read_parquet(folder/'trial-intervals.parquet'),design,evaluation_trials)
        evaluations[design]=evaluate_cutoff(scores,frozen['critical'],
            upper_alpha=plan['evaluation_upper_alpha_per_design'],tolerance=plan['evaluation_failure_tolerance'])
    report={'execution_complete':True,'nominal_coverage_validated':False,'production_inference_changed':False,
            'frozen_cutoff':frozen,'evaluations':evaluations,
            'passes_both_synthetic_gates':all(row['passes_declared_synthetic_gate'] for row in evaluations.values()),
            'limitations':'The independent Monte Carlo gate is a 7.5% composite family-failure tolerance, not proof of exact 95% coverage. '
                          'The two 97.5% one-sided binomial limits are Bonferroni-adjusted across the two predeclared designs. '
                          'No fitted-market calibration, market holdout or production inference change is implied.'}
    (output/'report.json').write_bytes(canonical_json(report))
    members=['plan.json','frozen-cutoff.json','report.json']
    for design in DESIGNS:
        for phase in ('calibration','evaluation'):
            members.append(f'{design}-{phase}/trial-intervals.parquet')
    (output/'COMPLETE').write_bytes(canonical_json({'members':{name:digest((output/name).read_bytes())
        for name in members}}))
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--calibration-trials',type=int,default=200)
    parser.add_argument('--evaluation-trials',type=int,default=200)
    parser.add_argument('--rows',type=int,default=800)
    parser.add_argument('--replicates',type=int,default=99)
    parser.add_argument('--seed',type=int,default=780301)
    args=parser.parse_args(argv)
    report=run(args.output,calibration_trials=args.calibration_trials,
        evaluation_trials=args.evaluation_trials,rows=args.rows,replicates=args.replicates,seed=args.seed)
    print(json.dumps(report,indent=2))
    return 0 if report['passes_both_synthetic_gates'] else 1


if __name__=='__main__':
    raise SystemExit(main())
