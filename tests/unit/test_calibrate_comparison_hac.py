import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy.stats import norm

from scripts import calibrate_comparison_hac as calibration


def grid(design,trials,score=2.5):
    metrics=calibration.METRICS if design=='stationary' else calibration.PAIRED
    return pd.DataFrame([
        {'trial':trial,'hac_lags':lag,'block_length':block,'horizon':horizon,'metric':metric,
         'method':calibration.HAC,'valid':True,'estimate':float(score),'standard_error':1.}
        for trial in range(trials) for lag,block in calibration.CASES
        for horizon in calibration.HORIZONS for metric in metrics])


def test_predeclared_grid_and_unavailable_cells():
    frame=grid('stationary',2)
    assert calibration.trial_scores(frame,'stationary',2).tolist()==[2.5,2.5]
    frame.loc[0,'standard_error']=0.
    assert calibration.trial_scores(frame,'stationary',2).tolist()==[np.inf,2.5]
    with pytest.raises(ValueError,match='Incomplete or duplicate'):
        calibration.trial_scores(frame.iloc[1:],'stationary',2)
    with pytest.raises(ValueError,match='Missing predeclared'):
        calibration.trial_scores(frame.loc[frame.trial.eq(0)],'stationary',2)


def test_cutoff_order_statistic_and_fails_closed():
    scores=np.arange(1.,201.)
    assert calibration.calibrate_cutoff(scores)==196.
    assert calibration.calibrate_cutoff(np.ones(40))==pytest.approx(norm.ppf(.975))
    with pytest.raises(ValueError,match='Too few'):
        calibration.calibrate_cutoff(np.ones(38))
    scores[-10:]=np.inf
    with pytest.raises(ValueError,match='unavailable'):
        calibration.calibrate_cutoff(scores)
    with pytest.raises(ValueError):calibration.calibrate_cutoff([np.nan]*40)


def test_independent_gate_counts_missing_and_exact_binomial_bound():
    scores=np.r_[np.full(195,1.),[2.5,2.5,3.5,4.,np.inf]]
    report=calibration.evaluate_cutoff(scores,3.)
    assert report['normal_family_failures']==5
    assert report['calibrated_family_failures']==3
    assert report['unavailable_trials']==1 and report['trials']==200
    assert report['one_sided_upper_bound']>3/200
    assert calibration.evaluate_cutoff(np.ones(200),3.)['passes_declared_synthetic_gate']
    assert not calibration.evaluate_cutoff(np.ones(2),3.)['passes_declared_synthetic_gate']
    assert calibration.evaluate_cutoff(np.full(200,np.inf),3.)['one_sided_upper_bound']==1.


def test_study_freezes_before_independent_evaluation(tmp_path,monkeypatch):
    from indicator_lab.domain import canonical_json,digest
    output=tmp_path/'study';calls=[]
    def fake(folder,*,trials,rows,replicates,seed,design):
        folder=Path(folder);folder.mkdir();calls.append((folder.name,seed))
        if folder.name.endswith('-evaluation'):
            frozen=json.loads((output/'frozen-cutoff.json').read_text())
            assert frozen['critical']==3.
            frame=grid(design,trials,score=10.)
        else:
            assert not (output/'frozen-cutoff.json').exists()
            frame=grid(design,trials,score=3. if design=='variance_break' else 2.5)
        frame.to_parquet(folder/'trial-intervals.parquet',index=False)
    monkeypatch.setattr(calibration,'null_study',fake)
    report=calibration.run(output,calibration_trials=40,evaluation_trials=200)
    assert [name for name,_ in calls]==['stationary-calibration','variance_break-calibration',
                                        'stationary-evaluation','variance_break-evaluation']
    assert len({seed for _,seed in calls})==4
    assert report['frozen_cutoff']['critical']==3.
    assert not report['passes_both_synthetic_gates'] and not report['nominal_coverage_validated']
    assert not report['production_inference_changed']
    assert all(row['calibrated_family_failures']==200 for row in report['evaluations'].values())
    marker=json.loads((output/'COMPLETE').read_text())
    assert all(digest((output/name).read_bytes())==sha for name,sha in marker['members'].items())
    assert report['frozen_cutoff']['plan_sha256']==digest(canonical_json(json.loads((output/'plan.json').read_text())))
    with pytest.raises(FileExistsError):calibration.run(output,calibration_trials=40)


def test_command_returns_failure_when_synthetic_gate_fails(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(calibration, 'run', lambda *args, **kwargs: {
        'execution_complete': True, 'passes_both_synthetic_gates': False})
    assert calibration.main(['--output', str(tmp_path / 'failed')]) == 1
    assert json.loads(capsys.readouterr().out)['execution_complete'] is True
    monkeypatch.setattr(calibration, 'run', lambda *args, **kwargs: {
        'execution_complete': True, 'passes_both_synthetic_gates': True})
    assert calibration.main(['--output', str(tmp_path / 'passed')]) == 0
