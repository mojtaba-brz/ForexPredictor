"""Validate the declared equal-risk null and the experiment's retained evidence."""
import importlib.util
import json
from pathlib import Path
import numpy as np
import pandas as pd
from indicator_lab.domain import digest

path=Path(__file__).resolve().parents[2]/'scripts/validate_forecast_loss_null.py'
spec=importlib.util.spec_from_file_location('forecast_loss_null',path)
study=importlib.util.module_from_spec(spec);spec.loader.exec_module(study)


def test_equal_risk_design_is_deterministic_masked_and_symmetric():
    first=study.null_samples(200,67341,0);again=study.null_samples(200,67341,0)
    assert [s.sample_id for s in first]==[s.sample_id for s in again]
    for sample in first:
        frame=sample.to_frame();h=sample.definition['horizon']
        assert len(frame)==200 and not frame.eligible.iloc[-h:].any()
        assert not frame.eligible.iloc[120:123].any()
        assert np.diff(frame.decision_timestamp).min()==3600
        # Mirrored probabilities on a Bernoulli(1/2) target: exchange the outcome
        # and both proper scoring losses exchange, proving conditional mean gap 0.
        if sample.definition['metric']=='log_loss_improvement':
            realized_p=np.exp(-frame.model_loss.to_numpy())
            np.testing.assert_allclose(np.exp(-frame.baseline_loss),1-realized_p,atol=1e-15)
        else:
            np.testing.assert_allclose(np.sqrt(frame.model_loss)+np.sqrt(frame.baseline_loss),1,atol=1e-15)


def test_null_experiment_preserves_unavailable_counts_and_replay_inputs(tmp_path):
    output=tmp_path/'study';report=study.run(output,trials=2,rows=160,replicates=99)
    assert report['execution_complete'] and not report['nominal_coverage_validated']
    assert report['plan_sha256']==digest((output/'plan.json').read_bytes())
    assert len(report['rates'])==24 and len(report['family_rates'])==6
    assert all(r['planned_trials']==r['valid_trials']+r['unavailable_trials']==2 for r in report['rates'])
    assert all(r['trials']==2 for r in report['family_rates'])
    assert len(json.loads((output/'trial-0000/events.json').read_text())['intervals'])==24
    draws=pd.read_parquet(output/'trial-0000/draws-L10.parquet')
    assert len(draws)==99 and len(draws.columns)==6
    assert len(pd.read_parquet(output/'trial-0000/samples.parquet'))==640
