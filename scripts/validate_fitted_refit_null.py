"""Predeclared fitted-model diagnostic; synthetic evidence, not market validation."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from indicator_lab.domain import canonical_json, digest
from indicator_lab.forecast_inference import LossSample, analyse_loss_samples
from indicator_lab.statistics import ReliabilitySpec, wilson_interval

METHODS = ('HAC (Bartlett, normal approximation)',
           'Paired t (independence between pairs reference)',
           'Moving-block percentile', 'Exploratory iid train-and-test refit percentile')


def _trial_streams(seed, trial):
    return np.random.SeedSequence([seed, trial]).spawn(3)


def _loss(probability, truth):
    p = np.clip(probability, np.finfo(float).eps, 1 - np.finfo(float).eps)
    return -(truth * np.log(p) + (1 - truth) * np.log1p(-p))


def _predict(train_x, train_y, test_x):
    predictions = []
    for column in (0, 1):
        model = LogisticRegression(C=1., solver='lbfgs', max_iter=500)
        model.fit(train_x[:, [column]], train_y)
        predictions.append(model.predict_proba(test_x[:, [column]])[:, 1])
    return predictions


def _summarize(group, trials):
    valid = int(group.valid.sum())
    unavailable = trials - valid
    rejects = int(group.rejects_zero.sum())
    misses = int(group.misses_conditional_truth.sum())
    low, high = wilson_interval(rejects, valid)
    worst = rejects + unavailable
    worst_low, worst_high = wilson_interval(worst, trials)
    cond_low, cond_high = wilson_interval(misses, valid)
    return {'planned_trials': trials, 'valid_trials': valid, 'unavailable_trials': unavailable,
            'null_rejections': rejects, 'conditional_truth_misses': misses,
            'null_rejection_rate_available': rejects / valid if valid else None,
            'null_rejection_mc95': [low, high],
            'conditional_miss_rate_available': misses / valid if valid else None,
            'conditional_miss_mc95': [cond_low, cond_high],
            'unavailable_as_failure_count': worst,
            'unavailable_as_failure_rate': worst / trials,
            'unavailable_as_failure_mc95': [worst_low, worst_high]}


def run(output, *, trials=200, training_rows=60, test_rows=200, replicates=99, seed=334021):
    if (type(trials) is not int or not 1 <= trials <= 5000 or
        type(training_rows) is not int or not 20 <= training_rows <= 10000 or
        type(test_rows) is not int or not 100 <= test_rows <= 10000 or
        type(replicates) is not int or not 99 <= replicates <= 10000 or
        type(seed) is not int or not 0 <= seed <= 2**32-1):
        raise ValueError('Invalid fitted-model diagnostic budget')
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    plan = {'schema_version': 1, 'design': 'iid-exchangeable-fitted-logistic-v1',
            'trials': trials, 'training_rows': training_rows, 'test_rows': test_rows,
            'replicates': replicates, 'seed': seed,
            'random_streams': 'Separate SeedSequence child streams per trial for data, refit resampling, and frozen-loss resampling.',
            'training': 'Two equally regularized one-feature logistic models fit the same independent Bernoulli(0.5) labels using exchangeable independent Gaussian features.',
            'evaluation': 'Disjoint iid Gaussian features and independent Bernoulli(0.5) labels; horizon one; no model selection.',
            'null': 'Exchangeability makes the unconditional expected out-of-sample log-loss gap zero; the conditional gap given fitted models and test features need not be zero.',
            'conditional_truth': 'Exact Bernoulli(0.5) expected baseline-minus-model log loss averaged over the observed test features, conditional on both fitted models.',
            'fixed_methods': 'Application paired t, HAC lag 4 and moving-block percentile length 10 on frozen test losses.',
            'refit_method': 'Exploratory iid percentile bootstrap resamples paired training rows, refits both models, and resamples paired test rows; any failed replicate makes this trial unavailable.',
            'monte_carlo_uncertainty': 'Pointwise Wilson 95% intervals over independent trials; unavailable trials count as failures in the conservative diagnostic.',
            'limitations': 'One iid model-fitting design only; no overlap, serial dependence, selection, market validity, exact nominal confidence claim or production method change.'}
    plan_bytes = canonical_json(plan)
    (output / 'plan.json').write_bytes(plan_bytes)
    records, draws = [], []
    for trial in range(trials):
        data_stream, refit_stream, frozen_stream = _trial_streams(seed, trial)
        rng = np.random.default_rng(data_stream)
        bootstrap_rng = np.random.default_rng(refit_stream)
        frozen_seed = int(frozen_stream.generate_state(1, dtype=np.uint32)[0])
        x_train = rng.normal(size=(training_rows, 2))
        y_train = rng.integers(0, 2, size=training_rows)
        x_test = rng.normal(size=(test_rows, 2))
        y_test = rng.integers(0, 2, size=test_rows)
        trial_records = []
        try:
            pa, pb = _predict(x_train, y_train, x_test)
            truth = float(np.mean(_loss(pb, .5) - _loss(pa, .5)))
            frame = pd.DataFrame({'decision_timestamp': 10000 + np.arange(test_rows) * 3600,
                                  'model_loss': _loss(pa, y_test), 'baseline_loss': _loss(pb, y_test),
                                  'eligible': np.ones(test_rows, dtype=bool)})
            definition = {'metric': 'log_loss_improvement', 'class_count': 2, 'horizon': 1,
                          'cohort_id': 'iid-fitted-null', 'candidate_id': 'exchangeable-logistic',
                          'group': 'Frozen fitted models', 'units': 'natural-log score difference (nats)'}
            result = analyse_loss_samples([LossSample.from_frame(frame, definition)],
                ReliabilitySpec(hac_lags=4, block_lengths=(10,), replicates=replicates, seed=frozen_seed))
            for row in result['intervals'].to_dict('records'):
                low, high = row['low'], row['high']
                valid = pd.notna(low) and pd.notna(high) and np.isfinite([low, high]).all()
                trial_records.append({'trial': trial, 'method': row['method'], 'valid': bool(valid),
                    'low': float(low) if valid else None, 'high': float(high) if valid else None,
                    'conditional_truth': truth, 'rejects_zero': bool(valid and not low <= 0 <= high),
                    'misses_conditional_truth': bool(valid and not low <= truth <= high),
                    'reason': None if valid else str(row.get('reason') or 'Unavailable interval')})
            vals = []
            for replicate in range(replicates):
                try:
                    tr = bootstrap_rng.integers(0, training_rows, training_rows)
                    te = bootstrap_rng.integers(0, test_rows, test_rows)
                    a, b = _predict(x_train[tr], y_train[tr], x_test[te])
                    value = float(np.mean(_loss(b, y_test[te]) - _loss(a, y_test[te])))
                    if not np.isfinite(value): raise ValueError('Nonfinite refit draw')
                    vals.append(value)
                    draws.append({'trial': trial, 'replicate': replicate, 'value': value, 'reason': None})
                except Exception as error:
                    draws.append({'trial': trial, 'replicate': replicate, 'value': None,
                                  'reason': type(error).__name__ + ': ' + str(error)})
            valid = len(vals) == replicates
            low, high = np.quantile(vals, [.025, .975]) if valid else (None, None)
            trial_records.append({'trial': trial, 'method': METHODS[-1], 'valid': valid,
                'low': float(low) if valid else None, 'high': float(high) if valid else None,
                'conditional_truth': truth, 'rejects_zero': bool(valid and not low <= 0 <= high),
                'misses_conditional_truth': bool(valid and not low <= truth <= high),
                'reason': None if valid else 'One or more refit draws failed'})
        except Exception as error:
            reason = type(error).__name__ + ': ' + str(error)
            observed = {r['method'] for r in trial_records}
            trial_records.extend({'trial': trial, 'method': method, 'valid': False, 'low': None,
                'high': None, 'conditional_truth': None, 'rejects_zero': False,
                'misses_conditional_truth': False, 'reason': reason} for method in METHODS if method not in observed)
            existing = {d['replicate'] for d in draws if d['trial'] == trial}
            draws.extend({'trial': trial, 'replicate': r, 'value': None, 'reason': 'Trial failed: '+reason}
                         for r in range(replicates) if r not in existing)
        if {r['method'] for r in trial_records} != set(METHODS):
            raise RuntimeError('Unexpected engine methods; refusing an incomplete trial grid')
        records.extend(trial_records)
        with (output / 'trials.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps({'trial': trial, 'methods': trial_records,
                'refit_draws': [d for d in draws if d['trial'] == trial]}, allow_nan=False)+'\n')
        if (trial+1) % 10 == 0: print(f'Completed {trial+1}/{trials} independent trials', flush=True)
    table = pd.DataFrame(records)
    table.to_parquet(output / 'trial-intervals.parquet', index=False)
    pd.DataFrame(draws).to_parquet(output / 'refit-draws.parquet', index=False)
    summaries = {method: _summarize(table[table.method.eq(method)], trials) for method in METHODS}
    report = {'execution_complete': True, 'nominal_coverage_validated': False,
              'production_inference_changed': False, 'plan_sha256': digest(plan_bytes), 'results': summaries}
    (output / 'report.json').write_bytes(canonical_json(report))
    names = ['plan.json', 'trials.jsonl', 'trial-intervals.parquet', 'refit-draws.parquet', 'report.json']
    (output / 'COMPLETE').write_bytes(canonical_json({'members': {name: digest((output/name).read_bytes()) for name in names}}))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--trials', type=int, default=200)
    parser.add_argument('--training-rows', type=int, default=60)
    parser.add_argument('--test-rows', type=int, default=200)
    parser.add_argument('--replicates', type=int, default=99)
    parser.add_argument('--seed', type=int, default=334021)
    args = parser.parse_args()
    print(json.dumps(run(args.output, trials=args.trials, training_rows=args.training_rows,
        test_rows=args.test_rows, replicates=args.replicates, seed=args.seed), indent=2))


if __name__ == '__main__': main()
