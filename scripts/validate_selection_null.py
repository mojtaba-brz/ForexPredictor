"""Predeclared IID search-selection diagnostic; not market validation."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from indicator_lab.domain import canonical_json, digest
from indicator_lab.statistics import adjust_family, wilson_interval

METHODS = ('selected_raw', 'selected_holm', 'selected_independent')


def run(output, *, trials=2000, rows=100, candidates=20, seed=734021):
    if (type(trials) is not int or not 1 <= trials <= 10000 or
            type(rows) is not int or not 10 <= rows <= 10000 or
            type(candidates) is not int or not 2 <= candidates <= 100 or
            type(seed) is not int or not 0 <= seed < 2**32):
        raise ValueError('Invalid selection diagnostic budget')
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    plan = {'schema_version': 1, 'design': 'iid-null-adaptive-selection-v1',
            'trials': trials, 'rows_per_sample': rows, 'candidates': candidates, 'seed': seed,
            'streams': 'Each trial has separate SeedSequence child streams for search and independent evaluation.',
            'null': 'Each candidate has independent standard-normal observations with mean zero in both samples.',
            'selection': 'Choose the smallest two-sided search-sample one-sample t-test p-value, ties by candidate index.',
            'methods': 'Selected raw p; selected Holm-adjusted p over the entire declared search family; selected raw p from an independent evaluation sample.',
            'alpha': .05, 'uncertainty': 'Pointwise Wilson 95% intervals across trials; unavailable trials count as failures in a separate conservative rate.',
            'limitations': 'One IID global-null scenario; no dependence, fitting, effect heterogeneity, repeated holdout reuse, market validity or production inference change.'}
    plan_bytes = canonical_json(plan)
    (output / 'plan.json').write_bytes(plan_bytes)
    trial_rows, candidate_rows = [], []
    for trial in range(trials):
        search_seed, evaluation_seed = np.random.SeedSequence([seed, trial]).spawn(2)
        try:
            search = np.random.default_rng(search_seed).normal(size=(rows, candidates))
            evaluation = np.random.default_rng(evaluation_seed).normal(size=(rows, candidates))
            raw = np.asarray(stats.ttest_1samp(search, 0, axis=0).pvalue)
            independent = np.asarray(stats.ttest_1samp(evaluation, 0, axis=0).pvalue)
            if not np.isfinite(raw).all() or not np.isfinite(independent).all():
                raise ValueError('Nonfinite test p-value')
            adjusted, counts = adjust_family(raw, 'holm', .05)
            if counts['valid'] != candidates or not np.isfinite(adjusted).all():
                raise ValueError('Incomplete search family')
            selected = int(np.argmin(raw))
            candidate_rows.extend({'trial': trial, 'candidate': i, 'selected': i == selected,
                'search_p': float(raw[i]), 'holm_p': float(adjusted[i]),
                'independent_p': float(independent[i]), 'reason': None} for i in range(candidates))
            values = (raw[selected], adjusted[selected], independent[selected])
            trial_rows.extend({'trial': trial, 'method': method, 'valid': True,
                'p': float(value), 'rejected': bool(value <= .05), 'reason': None}
                for method, value in zip(METHODS, values))
        except Exception as error:
            reason = type(error).__name__ + ': ' + str(error)
            candidate_rows.extend({'trial': trial, 'candidate': i, 'selected': False,
                'search_p': None, 'holm_p': None, 'independent_p': None, 'reason': reason}
                for i in range(candidates))
            trial_rows.extend({'trial': trial, 'method': method, 'valid': False,
                'p': None, 'rejected': False, 'reason': reason} for method in METHODS)
    table = pd.DataFrame(trial_rows)
    table.to_parquet(output / 'trials.parquet', index=False)
    pd.DataFrame(candidate_rows).to_parquet(output / 'candidates.parquet', index=False)
    summaries = {}
    for method in METHODS:
        group = table[table.method.eq(method)]
        valid = int(group.valid.sum())
        rejected = int(group.rejected.sum())
        unavailable = trials - valid
        summaries[method] = {'planned': trials, 'valid': valid, 'unavailable': unavailable,
            'rejections': rejected, 'rate_available': rejected / valid if valid else None,
            'mc95_available': list(wilson_interval(rejected, valid)),
            'unavailable_as_failure': rejected + unavailable,
            'failure_rate': (rejected + unavailable) / trials,
            'failure_mc95': list(wilson_interval(rejected + unavailable, trials))}
    report = {'execution_complete': True, 'production_inference_changed': False,
              'plan_sha256': digest(plan_bytes), 'results': summaries}
    (output / 'report.json').write_bytes(canonical_json(report))
    names = ('plan.json', 'trials.parquet', 'candidates.parquet', 'report.json')
    (output / 'COMPLETE').write_bytes(canonical_json({'members': {name: digest((output / name).read_bytes()) for name in names}}))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--trials', type=int, default=2000)
    parser.add_argument('--rows', type=int, default=100)
    parser.add_argument('--candidates', type=int, default=20)
    parser.add_argument('--seed', type=int, default=734021)
    args = parser.parse_args()
    print(json.dumps(run(args.output, trials=args.trials, rows=args.rows,
                         candidates=args.candidates, seed=args.seed), indent=2))


if __name__ == '__main__':
    main()
