"""Exploratory fixed-cutoff sensitivity based on the retained synthetic study.

Never replace the registered HAC tests, their adjustment, or final-validation
methods. A wider interval is not a calibrated market confidence interval.
"""
import numpy as np
import pandas as pd

from .domain import canonical_json,digest
from .statistics import BOUNDS

METHOD='Synthetic-cutoff sensitivity (not CI)'
HAC='HAC (Bartlett, normal approximation)'
CRITICAL=3.177627354000856


def sensitivity_policy():
    return {
        'version':1,'method':METHOD,'critical':CRITICAL,
        'formula':'estimate +/- critical * original HAC standard error; clip only to mathematical metric bounds',
        'study_commit':'9151a8efb00054b47790bccc95c490c145f95a45',
        'study_run':'48730979777',
        'study_url':'https://github.com/mojtaba-brz/ForexPredictor/actions/runs/48730979777',
        'study':{'seed':780301,'rows':800,'horizons':[1,5],'hac_lags':[12,24],'confidence':.95,
                 'minimum_support':20,'minimum_blocks':5,'hac_correction':True,
                 'calibration_trials_per_design':100,'evaluation_trials_per_design':200,
                 'stationary':{'failures':2,'trials':200,'one_sided_upper_bound':0.03565466839723975},
                 'variance_break_paired_only':{'failures':5,'trials':200,'one_sided_upper_bound':0.057374351126845816},
                 'composite_failure_tolerance':.075},
        'interpretation':'Fixed exploratory sensitivity only. Matching numeric settings do not establish that real data follow the synthetic null designs. No nominal confidence, calibrated p-value, simultaneous market coverage or holdout claim.',
        'primary_inference_changed':False,'nominal_coverage_validated':False,
        'unavailable_policy':'Retain every HAC trial; never rescue an unavailable original interval'
    }


def with_hac_sensitivity(result,*,cancelled=lambda:False):
    """Return a separate, reproducible exploratory preview with all original tests."""
    metadata=result['metadata']
    if metadata.get('engine')!='comparison-inference.v1' or 'hac_sensitivity' in metadata:
        raise ValueError('Sensitivity requires an unmodified exploratory comparison inference result')
    summary=result['summary'].copy()
    intervals=result['intervals']
    hac=intervals.loc[intervals.method.eq(HAC)]
    if (not len(summary) or summary.trial_id.duplicated().any() or hac.trial_id.duplicated().any()
            or set(hac.trial_id)!=set(summary.trial_id)):
        raise ValueError('Sensitivity requires exactly one original HAC row per planned trial')
    policy=sensitivity_policy();spec=metadata['specification'];study=policy['study']
    original=summary.set_index('trial_id')
    extra=[];rows=[]
    for row in hac.to_dict('records'):
        if cancelled():raise RuntimeError('Comparison sensitivity cancelled')
        trial=original.loc[row['trial_id']]
        point,se=row['estimate'],row['standard_error']
        same_grid=(trial.timeline_n==study['rows'] and row['horizon'] in study['horizons']
                   and trial.hac_lags in study['hac_lags']
                   and all(spec[key]==study[key] for key in ('minimum_support','minimum_blocks','hac_correction','confidence')))
        low=high=None
        reason=None
        if pd.isna(row['low']) or pd.isna(row['high']) or pd.isna(point) or pd.isna(se) or not np.isfinite([point,se]).all() or se<=0:
            reason='Original HAC unavailable: '+(str(row['reason']) if pd.notna(row['reason']) else 'invalid estimate or standard error')
        else:
            with np.errstate(over='ignore',invalid='ignore'):
                low=float(point-CRITICAL*se);high=float(point+CRITICAL*se)
            if not np.isfinite([low,high]).all():
                low=high=None;reason='Nonfinite fixed-cutoff sensitivity bounds'
            else:
                lower,upper=BOUNDS.get(row['metric'],(None,None))
                if lower is not None:low=max(low,lower)
                if upper is not None:high=min(high,upper)
        context='Selected HAC grid settings match; data-generating assumptions unverified' if same_grid else 'Outside studied numeric settings; extrapolative sensitivity only'
        extra.append({**row,'method':METHOD,'low':low,'high':high,'confidence':np.nan,
                      'p_value':np.nan,'adjusted_p':np.nan,'reason':reason,
                      'sensitivity_critical':CRITICAL,'sensitivity_scope':context})
        rows.append({'trial_id':row['trial_id'],'sensitivity_low':low,'sensitivity_high':high,
                     'sensitivity_reason':reason,'sensitivity_scope':context})
    frame=pd.DataFrame(rows).set_index('trial_id')
    for key in frame.columns:summary[key]=summary.trial_id.map(frame[key])
    new_intervals=intervals.copy()
    new_intervals['sensitivity_critical']=np.nan
    new_intervals['sensitivity_scope']=None
    # Append nonempty derived rows using the existing schema, preserving missing values.
    derived=pd.DataFrame(extra).reindex(columns=new_intervals.columns)
    new_intervals=pd.DataFrame.from_records(new_intervals.to_dict('records')+derived.to_dict('records'),columns=new_intervals.columns)
    identity=digest(canonical_json({'original_preview_id':metadata['preview_id'],'policy':policy}))
    new_metadata={**metadata,'preview_id':identity,
                  'hac_sensitivity':{**policy,'original_preview_id':metadata['preview_id'],
                                     'planned':len(rows),'available':sum(r['sensitivity_low'] is not None for r in rows)},
                  'warnings':[*metadata['warnings'],'Fixed synthetic-cutoff sensitivity is not a market confidence interval; primary tests unchanged.']}
    return {**result,'summary':summary,'intervals':new_intervals,'metadata':new_metadata}
