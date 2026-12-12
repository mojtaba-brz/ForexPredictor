import json

import pandas as pd
import pytest

from indicator_lab.domain import digest
from scripts import validate_selection_null as study


def test_replay_preserves_all_candidates_and_planned_trials(tmp_path):
    a = tmp_path / 'a'
    b = tmp_path / 'b'
    report = study.run(a, trials=8, rows=20, candidates=4, seed=82)
    assert study.run(b, trials=8, rows=20, candidates=4, seed=82) == report
    candidates = pd.read_parquet(a / 'candidates.parquet')
    assert len(candidates) == 32
    assert candidates.groupby('trial').selected.sum().eq(1).all()
    selected = candidates[candidates.selected].set_index('trial')
    assert (selected.search_p == candidates.groupby('trial').search_p.min()).all()
    assert all(value['planned'] == value['valid'] == 8 for value in report['results'].values())
    manifest = json.loads((a / 'COMPLETE').read_bytes())
    for name, checksum in manifest['members'].items():
        assert digest((a / name).read_bytes()) == checksum


def test_failure_retains_planned_denominators(tmp_path, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError('deliberate failure')
    monkeypatch.setattr(study.stats, 'ttest_1samp', fail)
    report = study.run(tmp_path / 'failure', trials=2, rows=10, candidates=3)
    assert all(v['unavailable'] == 2 and v['failure_rate'] == 1 for v in report['results'].values())
    assert len(pd.read_parquet(tmp_path / 'failure' / 'candidates.parquet')) == 6


def test_budget_is_bounded(tmp_path):
    with pytest.raises(ValueError):
        study.run(tmp_path / 'bad', candidates=101)
