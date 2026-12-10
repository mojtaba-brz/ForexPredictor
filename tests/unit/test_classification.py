from dataclasses import replace
import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import brier_score_loss,log_loss,roc_auc_score,balanced_accuracy_score

from indicator_lab.classification import LogisticSpec,logistic_preview,score_probabilities,probabilities_from_state
from indicator_lab.normalization import NormalizationSpec
from indicator_lab.storage import load_bundle,Dataset
from indicator_lab.targets import TargetPolicy


def test_reference_binary_and_three_way_metrics_and_explicit_empty_bins():
    y=np.array([-1,1,-1,1]);prob=np.array([[.9,.1],[.3,.7],[.2,.8],[.1,.9]])
    metrics,classes,roc,calibration=score_probabilities(y,prob,[-1,1])
    assert metrics['brier']==pytest.approx(brier_score_loss(y==1,prob[:,1]))
    assert metrics['log_loss']==pytest.approx(log_loss(y,prob,labels=[-1,1]))
    assert metrics['roc_auc_up']==pytest.approx(roc_auc_score(y==1,prob[:,1]))
    assert metrics['balanced_accuracy']==pytest.approx(balanced_accuracy_score(y,np.where(prob[:,1]>=.5,1,-1)))
    assert len(calibration)==20 and any(row['n']==0 for row in calibration)
    y=np.array([-1,0,1,0]);prob=np.array([[.7,.2,.1],[.2,.7,.1],[.1,.3,.6],[.3,.4,.3]])
    metrics,_,_,_=score_probabilities(y,prob,[-1,0,1])
    assert metrics['brier']==pytest.approx(brier_score_loss(y,prob,labels=[-1,0,1],scale_by_half=False))
    empty=score_probabilities([],np.empty((0,2)),[-1,1])
    assert empty[0]['brier'] is None and len(empty[3])==20
    with pytest.raises(ValueError):score_probabilities([1.5],[[.1,.9]],[-1,1])


def test_purging_replay_and_known_causal_relation(bundle):
    dataset=load_bundle(bundle);result=logistic_preview(dataset,[1,5],discovery_rows=21)
    predictions=result['predictions'];meta=result['metadata']
    first=result['metrics'].query('horizon==1 and source=="model"').iloc[0]
    baseline=result['metrics'].query('horizon==1 and source=="baseline"').iloc[0]
    assert first.roc_auc_up==1 and first.brier<baseline.brier
    for h in [1,5]:
        rows=predictions[predictions.horizon.eq(h)]
        assert not rows.loc[rows.eligible_train,'validation_scope'].any()
        assert rows.loc[rows.eligible_train,'endpoint_close_timestamp'].le(meta['training_end_decision_timestamp']).all()
        assert rows.iloc[21-h:21].purged_boundary.all()
        state=meta['models'][str(h)];valid=rows.eligible_validation
        values=result['inputs'].set_index('bar_open_timestamp').loc[rows.loc[valid,'bar_open_timestamp'],meta['feature_names']]
        replay=probabilities_from_state(values,state)
        for j,label in enumerate(state['fitted_classes']):
            np.testing.assert_allclose(replay[:,j],rows.loc[valid,f'model_p_{label}'],rtol=0,atol=1e-14)
    assert meta['models']['1']['training_label_end_decision_max']<=meta['training_end_decision_timestamp']


def test_future_label_mutation_cannot_change_training_or_probabilities(bundle):
    dataset=load_bundle(bundle);before=logistic_preview(dataset,[1,3],discovery_rows=21)
    changed=dataset.bars.copy();changed.loc[21:,'close']*=1.1
    mutated=Dataset(changed,dataset.manifest,dataset.diagnostics,'explicit-future-mutation')
    after=logistic_preview(mutated,[1,3],discovery_rows=21)
    for h in ['1','3']:
        np.testing.assert_array_equal(before['metadata']['models'][h]['coefficients'],after['metadata']['models'][h]['coefficients'])
        np.testing.assert_array_equal(before['metadata']['models'][h]['baseline_class_probabilities'],after['metadata']['models'][h]['baseline_class_probabilities'])
    for name in ['model_p_-1','model_p_1','baseline_p_-1','baseline_p_1']:
        np.testing.assert_array_equal(before['predictions'][name],after['predictions'][name])


def test_one_class_empty_constant_and_nonconverged_are_not_fake_success(bundle):
    original=load_bundle(bundle);bars=original.bars.copy()
    bars.close=np.arange(len(bars))+100.;bars.open=bars.close;bars.high=bars.close+1;bars.low=bars.close-1
    dataset=Dataset(bars,original.manifest,original.diagnostics,'explicit-one-class-fixture')
    result=logistic_preview(dataset,[1],discovery_rows=21)
    assert result['metadata']['models']['1']['status']=='not_fit'
    assert 'one class' in result['metadata']['models']['1']['reason']
    result=logistic_preview(original,[1000],discovery_rows=21)
    assert result['metrics'].n.eq(0).all() and result['metrics'].brier.isna().all()
    result=logistic_preview(original,[1],model_spec=LogisticSpec(max_iterations=1),discovery_rows=21)
    assert result['metadata']['models']['1']['status']=='not_converged'
    assert result['predictions'].model_p_1.isna().all()
    bars=original.bars.copy();bars.buffer_0=0.
    result=logistic_preview(Dataset(bars,original.manifest,original.diagnostics,'constant-input'),[1],discovery_rows=21)
    assert 'constant' in result['metadata']['models']['1']['reason']


def test_three_way_and_multibuffer_are_scoped_to_one_configuration(bundle):
    dataset=load_bundle(bundle)
    result=logistic_preview(dataset,[1],discovery_rows=21,target_policy=TargetPolicy())
    assert result['metadata']['class_order']==[-1,0,1]
    assert result['predictions'][['model_p_-1','model_p_0','model_p_1']].dropna().sum(axis=1).sub(1).abs().max()<1e-12
    bars=dataset.bars.copy();bars['buffer_1']=bars.buffer_0**2
    result=logistic_preview(Dataset(bars,dataset.manifest,dataset.diagnostics,'two-buffers'),[1],discovery_rows=21,all_buffers=True)
    assert len(result['metadata']['feature_names'])==2
    with pytest.raises(RuntimeError,match='cancelled'):logistic_preview(dataset,[1],discovery_rows=21,cancelled=lambda:True)


def test_validation_only_class_is_never_learned_and_undefined_scores_are_explicit(bundle):
    original=load_bundle(bundle);bars=original.bars.copy()
    bars.close=np.where(np.arange(len(bars))%2,101.,100.);bars.loc[21:,'close']=100.
    dataset=Dataset(bars,original.manifest,original.diagnostics,'unseen-neutral-validation-class')
    result=logistic_preview(dataset,[1],discovery_rows=21,target_policy=TargetPolicy())
    state=result['metadata']['models']['1'];rows=result['predictions'].query('eligible_validation')
    assert state['status']=='fitted' and state['fitted_classes']==[-1,1]
    assert state['unseen_validation_classes']==[0]
    assert rows.target_direction.eq(0).all() and rows.model_p_0.eq(0).all()
    metric=result['metrics'].query('source=="model"').iloc[0]
    assert np.isfinite(metric.log_loss) and pd.isna(metric.roc_auc_macro)
    assert pd.isna(metric.recall_macro) and metric.balanced_accuracy==0
    assert 'class absent' in metric.reason
