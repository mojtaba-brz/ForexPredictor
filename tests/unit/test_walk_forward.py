from dataclasses import replace
import json

import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss,log_loss

from indicator_lab.walk_forward import WalkForwardSpec,fold_plan,walk_forward_results,probability_losses,replay_predictions
from indicator_lab.classification import LogisticSpec,probabilities_from_state
from indicator_lab.normalization import NormalizationSpec
from indicator_lab.storage import load_bundle,Dataset
from indicator_lab.targets import TargetPolicy


def test_contiguous_fold_plan_expanding_rolling_and_embargo_are_exact(bundle):
    data=load_bundle(bundle);model=LogisticSpec(embargo_rows=2)
    spec=WalkForwardSpec(initial_train_rows=15,test_rows=5,minimum_train_samples=2)
    rows=pd.DataFrame(fold_plan(data,[1,5],spec,model));first=rows.query('horizon==1')
    assert first.test_start_row.tolist()==[17,22,27,32] and first.test_stop_row.tolist()==[22,27,32,36]
    assert first.train_stop_row.tolist()==[15,20,25,30] and first.train_start_row.eq(0).all()
    rolling=pd.DataFrame(fold_plan(data,[1],replace(spec,window='rolling',rolling_train_rows=10),model))
    assert rolling.train_start_row.tolist()==[5,10,15,20]
    for spec in [replace(spec,max_folds=1),replace(spec,initial_train_rows=35)]:
        with pytest.raises(ValueError):fold_plan(data,[1],spec,model)
    with pytest.raises(ValueError):WalkForwardSpec(window='rolling',initial_train_rows=10,rolling_train_rows=20)
    with pytest.raises(ValueError):fold_plan(data,[True],WalkForwardSpec())


@pytest.mark.parametrize('window',['expanding','rolling'])
def test_fold_fits_scalers_coefficients_and_baselines_match_independent_sklearn(window,bundle):
    data=load_bundle(bundle);bars=data.feature_frame();model=LogisticSpec(embargo_rows=2,probability_threshold=.6)
    spec=WalkForwardSpec(window=window,initial_train_rows=15,test_rows=5,rolling_train_rows=10,minimum_train_samples=2)
    result=walk_forward_results(data,[1,3],spec,NormalizationSpec('discovery_minmax'),model)
    assert not result['predictions'].duplicated(['horizon','decision_timestamp']).any()
    for descriptor in result['folds'].itertuples():
        lo,stop=descriptor.train_start_row,descriptor.train_stop_row;h=descriptor.horizon
        series=bars.buffer_0;scaling=series.iloc[lo:stop].loc[lambda values:np.isfinite(values)&~bars.loc[values.index,'is_warmup']]
        low,high=scaling.min(),scaling.max();x=(series-low)/(high-low)
        fit=result['metadata']['normalization'][str(descriptor.fold_id)]['buffer_0']['state']
        assert fit['parameters']=={'low':low,'high':high}
        assert fit.get('fit_start_row',0)==lo
        raw=bars.close.shift(-h)-bars.close;labels=np.sign(raw)
        position=np.arange(len(bars));training=(position>=lo)&(position<stop-h)&np.isfinite(x)&~bars.is_warmup&labels.notna()&labels.ne(0)
        assert descriptor.train_n==int(training.sum())
        state=result['metadata']['models'][str(descriptor.fold_id)][str(h)]
        if labels[training].nunique()<2 or len(x[training])<2:assert state['status']=='not_fit';continue
        estimator=LogisticRegression(C=1.,max_iter=1000,tol=1e-8,solver='lbfgs',penalty='l2',fit_intercept=True,class_weight=None,random_state=1729)
        estimator.fit(x[training].to_numpy()[:,None],labels[training].astype(int))
        np.testing.assert_allclose(state['coefficients'],estimator.coef_,atol=1e-12,rtol=0)
        assert state['training_label_end_decision_max']<=descriptor.train_last_decision
        rows=result['predictions'].query('fold_id==@descriptor.fold_id and horizon==@h')
        available=~rows.missing_feature&~rows.is_warmup
        expected=estimator.predict_proba(x.iloc[rows.loc[available,'source_row']].to_numpy()[:,None])
        np.testing.assert_allclose(rows.loc[available,['model_p_-1','model_p_1']],expected,atol=1e-12,rtol=0)
        assert rows.loc[available,'baseline_p_1'].eq(labels[training].eq(1).mean()).all()
        assert rows.loc[available,'model_predicted_direction'].eq(np.where(expected[:,1]>=.6,1,-1)).all()
        matrix=result['fold_inputs'].query('fold_id==@descriptor.fold_id').set_index('source_row')
        replay=probabilities_from_state(matrix.loc[rows.loc[available,'source_row'],['buffer_0::normalized_feature']],state)
        np.testing.assert_allclose(replay,expected,atol=1e-12,rtol=0)


def test_scores_use_matched_unique_origins_and_keep_pending_forecasts(bundle):
    data=load_bundle(bundle);spec=WalkForwardSpec(initial_train_rows=15,test_rows=5,minimum_train_samples=2)
    result=walk_forward_results(data,[1,3],spec)
    for h in [1,3]:
        rows=result['predictions'].query('horizon==@h');assert len(rows)==len(data.bars)-15
        assert rows.source_row.is_unique and rows.iloc[-1].target_pending and np.isfinite(rows.iloc[-1].model_p_1)
        scored=rows.loc[rows.matched_score];model=result['metrics'].query('scope=="aggregate" and source=="model" and horizon==@h').iloc[0]
        baseline=result['metrics'].query('scope=="aggregate" and source=="baseline" and horizon==@h').iloc[0]
        assert model.n==baseline.n==len(scored)
        assert model.brier==pytest.approx(brier_score_loss(scored.target_direction.eq(1),scored.model_p_1))
        assert model.log_loss==pytest.approx(log_loss(scored.target_direction,scored[['model_p_-1','model_p_1']],labels=[-1,1]))
        assert model.brier==pytest.approx(scored.model_brier_loss.mean()) and baseline.log_loss==pytest.approx(scored.baseline_log_loss.mean())
        assert baseline.brier-model.brier==pytest.approx(scored.brier_improvement.mean())
        assert not rows.loc[~rows.matched_score,'model_brier_loss'].notna().any()
    for classes,truth,probabilities in [([-1,1],[-1,1],[[1.,0.],[.2,.8]]),([-1,0,1],[-1,0,1],[[1.,0.,0.],[.3,.4,.3],[0.,0.,1.]])]:
        brier,log=probability_losses(truth,probabilities,classes)
        assert log.mean()==pytest.approx(log_loss(truth,probabilities,labels=classes))
        assert brier.mean()==pytest.approx(brier_score_loss(truth,np.array(probabilities),labels=classes,scale_by_half=(len(classes)==2)))


def test_mutating_future_prices_and_features_does_not_change_past_fits_or_predictions(bundle):
    data=load_bundle(bundle);spec=WalkForwardSpec(initial_train_rows=15,test_rows=5,minimum_train_samples=2);model=LogisticSpec(embargo_rows=2)
    before=walk_forward_results(data,[1,3],spec,NormalizationSpec('discovery_minmax'),model)
    bars=data.bars.copy();bars.loc[25:,'close']*=2;bars.loc[25:,'buffer_0']=50
    after=walk_forward_results(Dataset(bars,data.manifest,data.diagnostics,'explicit-future-mutation'),[1,3],spec,NormalizationSpec('discovery_minmax'),model)
    columns=['source_row','horizon','model_p_-1','model_p_1','baseline_p_-1','baseline_p_1']
    pd.testing.assert_frame_equal(before['predictions'].query('source_row<25')[columns],after['predictions'].query('source_row<25')[columns])
    for fold_id in ['0','1','2']:
        assert before['metadata']['normalization'][fold_id]==after['metadata']['normalization'][fold_id]
        for h in ['1','3']:
            a=before['metadata']['models'][fold_id][h];b=after['metadata']['models'][fold_id][h]
            assert a['training_data_sha256']==b['training_data_sha256']
            np.testing.assert_array_equal(a['coefficients'],b['coefficients'])


def test_causal_warmup_history_is_retained_outside_rolling_fit_window(bundle):
    data=load_bundle(bundle);spec=WalkForwardSpec(window='rolling',initial_train_rows=18,test_rows=6,rolling_train_rows=8,minimum_train_samples=2)
    normalization=NormalizationSpec('rolling_zscore',window=10,min_periods=5,zero_variance='zero')
    result=walk_forward_results(data,[1],spec,normalization)
    bars=data.feature_frame();expected=(bars.buffer_0-bars.buffer_0.rolling(10,min_periods=5).mean())/bars.buffer_0.rolling(10,min_periods=5).std(ddof=0)
    rows=result['fold_inputs'].query('fold_id==0');np.testing.assert_allclose(rows['buffer_0::normalized_feature'],expected.iloc[rows.source_row],equal_nan=True)
    assert rows.source_row.min()==10 and np.isfinite(rows['buffer_0::normalized_feature'].iloc[0])


def test_one_class_empty_missing_categories_and_nonconvergence_remain_visible(bundle):
    data=load_bundle(bundle);spec=WalkForwardSpec(initial_train_rows=15,test_rows=5,minimum_train_samples=2)
    bars=data.bars.copy();bars.close=np.arange(len(bars))+100.
    one=walk_forward_results(Dataset(bars,data.manifest,data.diagnostics,'one-class-fixture'),[1],spec)
    assert one['folds'].status.eq('not_fit').all()
    assert one['metrics'].query('source=="model"').n.eq(0).all() and one['metrics'].query('source=="available_baseline"').n.max()>0
    empty=walk_forward_results(data,[1000],spec)
    assert empty['metrics'].n.eq(0).all() and empty['folds'].trial_status.eq('empty').all()
    assert list(empty['roc'].columns)==['source','horizon','fold_id','scope','class','fpr','tpr','threshold']
    bars=data.bars.copy();bars.buffer_0=np.nan;bars.loc[20:,'buffer_0']=[-1.,1.]*8
    missing=walk_forward_results(Dataset(bars,data.manifest,data.diagnostics,'unknown-categories'),[1],spec,NormalizationSpec('discrete_one_hot'))
    assert missing['folds'].iloc[0].status=='not_fit' and 'No valid discovery categories' in missing['folds'].iloc[0].reason
    assert len(missing['folds'])==len(fold_plan(data,[1],spec))
    invalid=walk_forward_results(data,[1],spec,model_spec=LogisticSpec(max_iterations=1))
    assert invalid['folds'].status.eq('not_converged').all() and invalid['predictions'].model_p_1.isna().all()


def test_three_way_multibuffer_budget_cancellation_and_determinism(bundle):
    data=load_bundle(bundle);bars=data.bars.copy();bars['buffer_1']=bars.buffer_0**2;data=Dataset(bars,data.manifest,data.diagnostics,'two-buffers')
    spec=WalkForwardSpec(initial_train_rows=15,test_rows=5,minimum_train_samples=2)
    before=walk_forward_results(data,[1,3],spec,target_policy=TargetPolicy(),all_buffers=True)
    after=walk_forward_results(data,[1,3],spec,target_policy=TargetPolicy(),all_buffers=True)
    pd.testing.assert_frame_equal(before['predictions'],after['predictions']);assert before['metadata']['preview_id']==after['metadata']['preview_id']
    assert len([column for column in before['fold_inputs'] if '::' in column])==2
    assert before['predictions'][['model_p_-1','model_p_0','model_p_1']].dropna().sum(axis=1).sub(1).abs().max()<1e-12
    with pytest.raises(RuntimeError,match='cancelled'):walk_forward_results(data,[1],spec,cancelled=lambda:True)
    calls=[]
    with pytest.raises(RuntimeError,match='cancelled'):
        walk_forward_results(data,[1,3],spec,cancelled=lambda:bool(calls),progress=lambda done,total:calls.append(done))
    encoded=walk_forward_results(data,[1,3],spec,NormalizationSpec('discrete_one_hot'),target_policy=TargetPolicy(),all_buffers=True)
    replay=replay_predictions(encoded).sort_values(['fold_id','horizon','source_row'])
    expected=encoded['predictions'].sort_values(['fold_id','horizon','source_row'])
    columns=[name for name in replay if '_p_' in name]
    np.testing.assert_allclose(replay[columns],expected[columns],equal_nan=True,atol=1e-12)


def test_export_preserves_nonlexical_input_order_across_json_roundtrip(bundle):
    from indicator_lab.domain import canonical_json
    data=load_bundle(bundle);bars=data.bars.copy();bars['buffer_10']=bars.buffer_0**2;bars['buffer_2']=np.arange(len(bars),dtype=float)
    bars=bars[[name for name in bars if not name.startswith('buffer_')]+['buffer_2','buffer_0','buffer_10']]
    data=Dataset(bars,data.manifest,data.diagnostics,'explicit-nonlexical-buffer-order')
    result=walk_forward_results(data,[1],WalkForwardSpec(initial_train_rows=15,test_rows=5,minimum_train_samples=2),all_buffers=True)
    result['metadata']=json.loads(canonical_json(result['metadata']))
    assert result['metadata']['feature_names_by_fold']['0']==['buffer_2::normalized_feature','buffer_0::normalized_feature','buffer_10::normalized_feature']
    replay=replay_predictions(result).sort_values(['fold_id','horizon','source_row']);expected=result['predictions'].sort_values(['fold_id','horizon','source_row'])
    columns=[name for name in replay if '_p_' in name]
    np.testing.assert_allclose(replay[columns],expected[columns],equal_nan=True,atol=1e-12)
