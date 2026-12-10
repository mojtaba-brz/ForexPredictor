from dataclasses import replace
import numpy as np
import pandas as pd
import pytest
from scipy import stats
from arch.bootstrap import MovingBlockBootstrap
from indicator_lab.forecast_inference import LossSample,analyse_loss_samples,loss_influence,prepare_loss_samples
from indicator_lab.statistics import ReliabilitySpec
from indicator_lab.walk_forward import WalkForwardSpec,walk_forward_results
from indicator_lab.storage import load_bundle


def sample(empty=False):
    rng=np.random.default_rng(42);n=240
    frame=pd.DataFrame({'decision_timestamp':1000+np.arange(n)*3600,'model_loss':rng.uniform(.05,.7,n),'baseline_loss':rng.uniform(.1,.8,n),'eligible':np.arange(n)%5!=0})
    if empty:frame['eligible']=False
    definition={'metric':'brier_improvement','class_count':2,'horizon':3,'cohort_id':'fixture','candidate_id':'fixed','group':'test','units':'Brier score difference'}
    return LossSample.from_frame(frame,definition)


def test_full_grid_hac_matches_manual_bartlett_and_paired_reference():
    s=sample();spec=ReliabilitySpec(minimum_support=5,minimum_blocks=2,hac_lags=4,block_lengths=(6,),replicates=99)
    result=analyse_loss_samples([s],spec);row=result['summary'].iloc[0];delta=s.baseline[s.eligible]-s.model[s.eligible]
    assert row.estimate==pytest.approx(delta.mean())
    phi=loss_influence(s);assert np.all(phi[~s.eligible]==0)
    n=len(phi);centered=phi-phi.mean();variance=centered@centered
    for lag in range(1,5):variance+=2*(1-lag/5)*(centered[lag:]@centered[:-lag])
    se=np.sqrt(variance/n**2*n/(n-1))
    hac=result['intervals'].iloc[0]
    assert hac.standard_error==pytest.approx(se,rel=1e-12)
    assert row.raw_p==pytest.approx(2*stats.norm.sf(abs(delta.mean()/se)))
    assert result['intervals'].iloc[1].p_value==pytest.approx(stats.ttest_rel(s.baseline[s.eligible],s.model[s.eligible]).pvalue)
    bootstrap=MovingBlockBootstrap(6,np.arange(n),seed=spec.seed)
    expected=[]
    for _ in range(99):
        indices=bootstrap.update_indices();mask=s.eligible[indices];expected.append((s.baseline[indices]-s.model[indices])[mask].mean())
    np.testing.assert_allclose(result['draws'][row.trial_id],expected,atol=1e-15)
    again=analyse_loss_samples([s],spec)
    pd.testing.assert_frame_equal(result['draws'],again['draws'])
    assert result['metadata']['bootstrap']==again['metadata']['bootstrap']


def test_unavailable_tests_stay_in_family_and_cancellation_is_explicit():
    first=sample();empty=sample(True);d=empty.definition;d['candidate_id']='empty';empty=LossSample.from_frame(empty.to_frame(),d)
    result=analyse_loss_samples([first,empty],ReliabilitySpec(minimum_blocks=2,block_lengths=(6,),replicates=99))
    assert result['metadata']['family']['planned']==2
    row=result['summary'].iloc[1];assert row.trial_status=='empty' and pd.isna(row.raw_p) and pd.isna(row.adjusted_p)
    with pytest.raises(RuntimeError,match='cancelled'):analyse_loss_samples([first],cancelled=lambda:True)
    with pytest.raises(ValueError,match='unique'):analyse_loss_samples([first,first])


def test_walk_forward_losses_keep_neutral_pending_and_unscored_origins(bundle):
    forecast=walk_forward_results(load_bundle(bundle),[1,3],WalkForwardSpec(initial_train_rows=15,test_rows=5,minimum_train_samples=2))
    samples=prepare_loss_samples(forecast)
    assert len(samples)==4
    for s in samples:
        h=s.definition['horizon'];rows=forecast['predictions'].query('horizon==@h')
        assert len(s.timestamps)==21
        np.testing.assert_array_equal(s.eligible,rows.matched_score)
        column=s.definition['metric']
        np.testing.assert_allclose((s.baseline-s.model)[s.eligible],rows.loc[rows.matched_score,column])
        assert not s.eligible[-1]
    bad=dict(forecast);bad['predictions']=forecast['predictions'].loc[forecast['predictions'].matched_score]
    with pytest.raises(ValueError,match='complete forecast timeline'):prepare_loss_samples(bad)
