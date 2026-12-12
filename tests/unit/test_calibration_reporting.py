import pytest
from indicator_lab.calibration_reporting import planned_failure_summary


def test_planned_failure_retains_unavailable_trials_and_uncertainty():
    report = planned_failure_summary(200, 190, 5)
    assert report['planned_failure_count'] == 15
    assert report['planned_failure_rate'] == .075
    assert report['planned_failure_mc95_low'] < .075 < report['planned_failure_mc95_high']
    assert planned_failure_summary(10, 0, 0)['planned_failure_rate'] == 1
    assert planned_failure_summary(10, 10, 0)['planned_failure_rate'] == 0


@pytest.mark.parametrize('counts', [(0, 0, 0), (10, 11, 0), (10, 5, 6), (10, -1, 0), (10.0, 10, 0)])
def test_planned_failure_rejects_invalid_counts(counts):
    with pytest.raises(ValueError):
        planned_failure_summary(*counts)
