"""Hypothetical normal-location planning using an explicitly estimated HAC SE."""
import math
import numpy as np
import pandas as pd
from scipy.stats import norm
from scipy.optimize import brentq

MEAN_METRICS={'mean_return_pct','baseline_mean_return_pct','mean_excess_return_pct','lift_up_pp',
    'conditional_mean_gap_pct','conditional_up_gap_pp','paired_accuracy_gap_pp','paired_signed_event_gap_pct',
    'brier_improvement','log_loss_improvement'}


def location_power(effect,se,alpha):
    if not np.isfinite(effect) or not np.isfinite(se) or se<=0 or not 0<alpha<1:raise ValueError('Require finite effect, positive SE and alpha in (0,1)')
    critical=norm.isf(alpha/2);noncentral=abs(effect)/se
    return float(norm.sf(critical-noncentral)+norm.cdf(-critical-noncentral))


def effect_plan(result,*,effect=None,power=.8,alpha=.05,multiplicity='bonferroni',metric=None):
    if not .5<power<1 or not 0<alpha<1 or multiplicity not in ('bonferroni','unadjusted'):raise ValueError('Declare target power, alpha and a planning multiplicity policy')
    if effect is not None and (not np.isfinite(effect) or effect<=0):raise ValueError('Practical effect must be a positive magnitude in the selected metric units')
    if effect is not None and metric is None and result['summary'].metric.nunique()>1:raise ValueError('Select one metric before applying a practical effect in its units')
    planned=int(result['metadata']['family']['planned'])
    if planned<1:raise ValueError('Retain a nonempty original family denominator')
    test_alpha=alpha/planned if multiplicity=='bonferroni' else alpha
    critical=norm.isf(test_alpha/2)
    standardized=brentq(lambda value:location_power(value,1.,test_alpha)-power,0.,critical+norm.isf((1-power)/2)+2)
    hac=result['intervals'].loc[result['intervals'].method.str.startswith('HAC')]
    if hac.trial_id.duplicated().any():raise ValueError('Ambiguous HAC uncertainty for a trial')
    lookup=hac.set_index('trial_id');rows=[]
    records=result['summary'] if metric is None else result['summary'].loc[result['summary'].metric.eq(metric)]
    for record in records.to_dict('records'):
        trial=record['trial_id'];ci=lookup.loc[trial] if trial in lookup.index else None
        se=float(ci.standard_error) if ci is not None and pd.notna(ci.standard_error) else None
        reason=None
        if record.get('inference_role')=='exploratory diagnostic':reason='Outside the frozen primary family; define a new prospective family before using multiplicity planning'
        elif record['metric'] not in MEAN_METRICS:reason='No supported smooth mean/difference planning model for this metric'
        elif se is None or not np.isfinite(se) or se<=0:reason='No finite positive dependence-aware standard error'
        mde=standardized*se if reason is None else None
        hypothetical=location_power(effect,se,test_alpha) if mde is not None and effect is not None else None
        with np.errstate(over='ignore',divide='ignore',invalid='ignore'):
            multiplier=float(np.square(np.float64(mde)/effect)) if mde is not None and effect is not None else None
        if multiplier is not None and not np.isfinite(multiplier):multiplier=None;reason='Nonfinite timeline scaling'
        timeline=record.get('timeline_n');required=None
        if multiplier is not None and timeline is not None and np.isfinite(timeline*multiplier):required=max(2,math.ceil(timeline*multiplier))
        rows.append({**{key:record.get(key) for key in ['trial_id','metric','group','horizon','units','timeline_n','n']},
            'hac_standard_error':se,'planning_alpha':alpha,'per_test_alpha':test_alpha,'family_planned':planned,
            'target_power':power,'approximate_mde':mde,'practical_effect_magnitude':effect,'hypothetical_power':hypothetical,
            'timeline_multiplier':multiplier,'approximate_required_timeline_rows':required,'reason':reason})
    metadata={'engine':'effect-planning.v1','source_preview_id':result['metadata']['preview_id'],'target_power':power,
        'planning_alpha':alpha,'metric':metric,'multiplicity':multiplicity,'original_family_planned':planned,'effect':effect,
        'definitions':'Two-sided normal location alternative, with the supplied HAC SE held fixed. MDE numerically inverts both rejection tails. Hypothetical power uses the user effect, never the observed estimate.',
        'limitations':['Approximate follow-up planning, not measured power, validated sample-size guarantee or economic acceptance',
            'Timeline scaling assumes unchanged sampling rate, missingness, conditional support, long-run covariance and estimator/model behavior; it is not an IID signal-count calculation',
            'Bonferroni planning alpha is a conservative proxy, not an inversion of BY/BH/Holm or a repair for invalid underlying inference',
            'A threshold entered after viewing results is exploratory; it cannot change frozen hypotheses or make an inspected period fresh',
            'Each row uses its own metric units; a shared magnitude across different units has no common economic meaning']}
    return pd.DataFrame(rows),metadata
