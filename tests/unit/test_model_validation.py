import numpy as np
import pandas as pd
import pytest
from indicator_lab.model_validation import freeze_models,evaluate_models,load_model_result
from indicator_lab.validation import ValidationStore
from indicator_lab.statistics import ReliabilitySpec
from indicator_lab.normalization import NormalizationSpec
from indicator_lab.storage import load_bundle


def reserve(store,data,path):
    dates=data.bars.decision_timestamp
    return store.reserve(data,path,int(dates.iloc[15]),int(dates.iloc[24]),int(dates.iloc[-1]),declaration='Explicit synthetic model lifecycle fixture')


@pytest.mark.parametrize('neutral',['conditional_binary','three_way'])
@pytest.mark.parametrize('method',['raw','discovery_minmax'])
def test_frozen_models_no_refit_once_only_replay_and_common_grid(bundle,tmp_path,monkeypatch,method,neutral):
    data=load_bundle(bundle);store=ValidationStore(tmp_path/'locks.sqlite3');pid=reserve(store,data,bundle)
    spec=ReliabilitySpec(minimum_support=2,minimum_blocks=2,hac_lags=1,block_lengths=(2,),replicates=99)
    from indicator_lab.targets import TargetPolicy
    family=freeze_models(store,pid,[{'normalization':NormalizationSpec(method)}],[1,3],spec,target_policy=TargetPolicy(0,neutral))
    assert len(family['tests'])==4 and store.detail(pid)['status']=='frozen'
    for state in family['candidates'][0]['models'].values():
        assert state['training_label_end_decision_max']<=family['candidates'][0]['models']['1']['train_cutoff_decision_timestamp']
    def forbidden(*args,**kwargs):raise AssertionError('Final evaluation must never fit')
    monkeypatch.setattr('sklearn.linear_model.LogisticRegression.fit',forbidden)
    result=evaluate_models(store,pid)
    assert store.detail(pid)['status']=='completed'
    assert result['metadata']['family']['planned']==4
    assert len(result['predictions'])==22 and result['predictions'].decision_timestamp.min()==data.bars.decision_timestamp.iloc[25]
    assert result['samples'].groupby('sample_id').eligible.last().eq(False).all()
    saved=load_model_result(store,pid)
    pd.testing.assert_frame_equal(saved['predictions'],result['predictions'])
    from indicator_lab.classification import probabilities_from_state
    candidate=family['candidates'][0];matrix=result['model_inputs'].set_index('decision_timestamp')
    for h in [1,3]:
        rows=result['predictions'].query('horizon==@h');columns=[f'model_p_{c}' for c in candidate['class_order']]
        expected=probabilities_from_state(matrix.loc[rows.decision_timestamp,candidate['feature_names']],candidate['models'][str(h)])
        full=np.zeros((len(rows),len(columns)))
        for j,c in enumerate(candidate['class_order']):
            fitted=candidate['models'][str(h)]['fitted_classes']
            if c in fitted:full[:,j]=expected[:,fitted.index(c)]
        np.testing.assert_allclose(rows[columns],full,atol=1e-14)
    with pytest.raises(ValueError,match='once'):evaluate_models(store,pid)
    folder=store.path.parent/'validation_results'/pid
    (folder/'predictions.parquet').write_bytes(b'tampered')
    with pytest.raises(ValueError,match='checksum'):load_model_result(store,pid)


def test_cancellation_consumes_final_and_duplicate_freeze_does_not_open(bundle,tmp_path):
    data=load_bundle(bundle);store=ValidationStore(tmp_path/'locks.sqlite3');pid=reserve(store,data,bundle)
    spec=ReliabilitySpec(minimum_support=2,minimum_blocks=2,hac_lags=1,block_lengths=(2,),replicates=99)
    with pytest.raises(ValueError,match='duplicate'):freeze_models(store,pid,[{},{}],[1],spec)
    assert store.detail(pid)['status']=='reserved'
    with pytest.raises(ValueError,match='frozen logistic'):evaluate_models(store,pid)
    freeze_models(store,pid,[{}],[1],spec)
    from indicator_lab.validation import evaluate_frozen
    with pytest.raises(ValueError,match='matching'):evaluate_frozen(store,pid)
    assert store.detail(pid)['status']=='frozen'
    with pytest.raises(RuntimeError,match='cancelled'):evaluate_models(store,pid,cancelled=lambda:True)
    assert store.detail(pid)['status']=='failed'
    with pytest.raises(ValueError,match='once'):evaluate_models(store,pid)

def test_invalid_models_stay_planned_and_source_tampering_consumes(bundle,native_time_bundle,tmp_path):
    path=native_time_bundle('oneclass',np.arange(100)*3600+10000,np.arange(100),snapshot=500000)
    data=load_bundle(path);store=ValidationStore(tmp_path/'oneclass.sqlite3');dates=data.bars.decision_timestamp
    pid=store.reserve(data,path,int(dates.iloc[49]),int(dates.iloc[74]),int(dates.iloc[-1]),declaration='Synthetic one-class fixture')
    spec=ReliabilitySpec(minimum_support=2,minimum_blocks=2,hac_lags=1,block_lengths=(2,),replicates=99)
    freeze_models(store,pid,[{}],[1,3],spec);result=evaluate_models(store,pid)
    assert result['metadata']['family']['planned']==4 and result['metadata']['family']['valid']==0
    assert result['summary'].n.eq(0).all() and result['summary'].adjusted_p.isna().all()
    raw=load_bundle(bundle);second=ValidationStore(tmp_path/'tamper.sqlite3');other=reserve(second,raw,bundle)
    freeze_models(second,other,[{}],[1],spec)
    with (bundle/'data.csv').open('ab') as stream:stream.write(b'corrupted')
    with pytest.raises(ValueError):evaluate_models(second,other)
    assert second.detail(other)['status']=='failed'
