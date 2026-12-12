import json
import pytest
from scripts.validate_comparison_null import run


def test_sparse_mask_retains_unavailable_planned_trials(tmp_path, capsys):
    report = run(tmp_path / 'sparse', trials=1, rows=100, replicates=99,
                 seed=3152, mask_threshold=5.)
    assert report['plan']['mask_threshold'] == 5.
    assert report['rates']
    assert all(row['planned_trials'] == 1 for row in report['rates'])
    assert all(row['planned_failure_rate'] == 1 for row in report['rates'])
    assert all(row['unavailable_trials'] == 1 for row in report['rates'])
    assert json.loads((tmp_path / 'sparse' / 'plan.json').read_text())['mask_threshold'] == 5.


@pytest.mark.parametrize('threshold', [-1., 5.1, float('nan')])
def test_invalid_sparse_mask_is_rejected(tmp_path, threshold):
    with pytest.raises(ValueError, match='mask threshold'):
        run(tmp_path / 'invalid', trials=1, rows=100, replicates=99, mask_threshold=threshold)
