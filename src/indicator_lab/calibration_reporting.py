"""Conservative summaries for simulation trials with unavailable outcomes."""
from .statistics import wilson_interval


def planned_failure_summary(planned, valid, rejected):
    """Count unavailable trials as failures, alongside observed rejections.

    This is a conservative composite diagnostic, not an estimate of the
    unobserved rejection rate or a calibrated confidence interval for it.
    """
    if any(type(n) is not int for n in (planned, valid, rejected)):
        raise ValueError('Trial counts must be integers')
    if planned < 1 or not 0 <= rejected <= valid <= planned:
        raise ValueError('Inconsistent trial counts')
    failures = rejected + planned - valid
    low, high = wilson_interval(failures, planned)
    return {'planned_failure_count': failures, 'planned_failure_rate': failures / planned,
            'planned_failure_mc95_low': low, 'planned_failure_mc95_high': high}
