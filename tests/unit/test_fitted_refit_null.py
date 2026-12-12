import json
from pathlib import Path
import hashlib
import pandas as pd
import pytest
from scripts import validate_fitted_refit_null as study


def test_fitted_diagnostic_retains_full_trial_and_draw_grid(tmp_path):
    out = tmp_path / 'study'
    report = study.run(out, trials=2, training_rows=30, test_rows=100, replicates=99, seed=911)
    assert report['execution_complete'] and not report['nominal_coverage_validated']
    intervals = pd.read_parquet(out / 'trial-intervals.parquet')
    draws = pd.read_parquet(out / 'refit-draws.parquet')
    assert len(intervals) == 2 * len(study.METHODS)
    assert len(draws) == 2 * 99
    assert len((out / 'trials.jsonl').read_text().splitlines()) == 2
    for row in report['results'].values():
        assert row['planned_trials'] == row['valid_trials'] + row['unavailable_trials'] == 2
    marker = json.loads((out / 'COMPLETE').read_text())
    assert all(hashlib.sha256((out / name).read_bytes()).hexdigest() == sha
               for name, sha in marker['members'].items())


def test_fitted_diagnostic_retains_failed_trials_and_draws(tmp_path, monkeypatch):
    def fail(*args): raise ValueError('controlled fitting failure')
    monkeypatch.setattr(study, '_predict', fail)
    out = tmp_path / 'failed'
    report = study.run(out, trials=1, training_rows=20, test_rows=100, replicates=99, seed=9)
    intervals = pd.read_parquet(out / 'trial-intervals.parquet')
    draws = pd.read_parquet(out / 'refit-draws.parquet')
    assert len(intervals) == len(study.METHODS) and not intervals.valid.any()
    assert len(draws) == 99 and draws.value.isna().all()
    assert all(row['unavailable_as_failure_count'] == 1 for row in report['results'].values())


def test_fitted_diagnostic_rejects_seed_overflow(tmp_path):
    with pytest.raises(ValueError):
        study.run(tmp_path / 'bad', trials=2, seed=2**32)


def test_fitted_pair_is_exchangeable_and_conditional_expectation_is_exact():
    import numpy as np
    rng = np.random.default_rng(42)
    x_train = rng.normal(size=(60, 2))
    y_train = np.tile([0, 1], 30)
    x_test = rng.normal(size=(200, 2))
    a, b = study._predict(x_train, y_train, x_test)
    swapped_a, swapped_b = study._predict(x_train[:, ::-1], y_train, x_test[:, ::-1])
    np.testing.assert_allclose(a, swapped_b)
    np.testing.assert_allclose(b, swapped_a)
    np.testing.assert_allclose(study._loss(a, .5),
        .5 * study._loss(a, 0) + .5 * study._loss(a, 1))


def test_any_failed_refit_draw_makes_trial_unavailable(tmp_path, monkeypatch):
    original = study._predict
    calls = 0
    def fail_one(*args):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise ValueError('controlled bootstrap failure')
        return original(*args)
    monkeypatch.setattr(study, '_predict', fail_one)
    out = tmp_path / 'one-failed-draw'
    report = study.run(out, trials=1, training_rows=30, test_rows=100, replicates=99, seed=911)
    draws = pd.read_parquet(out / 'refit-draws.parquet')
    assert len(draws) == 99 and draws.value.isna().sum() == 1
    assert report['results'][study.METHODS[-1]]['unavailable_trials'] == 1
    assert report['results'][study.METHODS[-1]]['unavailable_as_failure_count'] == 1


def test_data_and_bootstrap_random_streams_are_distinct_and_reproducible():
    import numpy as np
    streams = study._trial_streams(434021, 0)
    values = [tuple(s.generate_state(8)) for s in streams]
    assert len(set(values)) == 3
    assert values == [tuple(s.generate_state(8)) for s in study._trial_streams(434021, 0)]
    assert values != [tuple(s.generate_state(8)) for s in study._trial_streams(434021, 1)]


def test_fitted_diagnostic_replays_exactly_for_same_seed(tmp_path):
    first, second = tmp_path / 'first', tmp_path / 'second'
    for path in (first, second):
        study.run(path, trials=1, training_rows=30, test_rows=100, replicates=99, seed=721)
    pd.testing.assert_frame_equal(pd.read_parquet(first / 'trial-intervals.parquet'),
                                  pd.read_parquet(second / 'trial-intervals.parquet'))
    pd.testing.assert_frame_equal(pd.read_parquet(first / 'refit-draws.parquet'),
                                  pd.read_parquet(second / 'refit-draws.parquet'))
