import pytest

from indicator_lab.features import FeatureDefinition, compile_expression
from indicator_lab.signals import SignalDefinition
from indicator_lab.profitability import ContractAssumptions, CostAssumptions, ExecutionSpec
from indicator_lab.profitability_research import ProfitResearchSpec
from indicator_lab.profitability_validation import freeze_profitability, prepare_final_candidate, evaluate_profitability, load_profitability_result
from indicator_lab.storage import load_bundle
from indicator_lab.validation import ValidationStore


def test_freeze_profitability_registers_complete_family_and_rejects_duplicates(bundle, tmp_path):
    data = load_bundle(bundle)
    store = ValidationStore(tmp_path / 'locks.sqlite3')
    dates = data.bars.decision_timestamp
    plan = store.reserve(data, bundle, int(dates.iloc[15]), int(dates.iloc[24]), int(dates.iloc[-1]), declaration='Synthetic test')
    feature = FeatureDefinition.from_expression(data.configuration_id, compile_expression('buffer_0'))
    signal = SignalDefinition.from_expressions(data.configuration_id, compile_expression('buffer_0>0'), compile_expression('buffer_0<0'))
    contract = ContractAssumptions(data.manifest['symbol'], .0001, 1., 'USD', 'USD', 1., 1., 1., 'Synthetic test')
    candidate = {'feature': feature, 'signal': signal, 'execution': ExecutionSpec(contract, CostAssumptions.gross_only(), 1, 1.)}
    with pytest.raises(ValueError, match='Duplicate'):
        freeze_profitability(store, plan, [candidate, candidate], ProfitResearchSpec())
    assert store.detail(plan)['status'] == 'reserved'
    reverse = {'feature': feature, 'signal': SignalDefinition.from_expressions(data.configuration_id, compile_expression('buffer_0<0'), compile_expression('buffer_0>0')), 'execution': candidate['execution']}
    family = freeze_profitability(store, plan, [candidate, reverse], ProfitResearchSpec())
    assert len(family['tests']) == 4
    assert store.detail(plan)['status'] == 'frozen'
    final, (trace, summary), restored = prepare_final_candidate(store.detail(plan)['plan'], family['candidates'][0])
    assert final.bars.decision_timestamp.min() == dates.iloc[25]
    assert final.bars.decision_timestamp.max() == dates.iloc[-1]
    assert len(trace) == len(final.bars)
    assert summary['dataset_id'] == final.dataset_id
    assert restored == candidate['execution']
    result = evaluate_profitability(store, plan)
    assert store.detail(plan)['status'] == 'completed'
    assert len(result['summary']) == 4
    assert result['metadata']['correction']['planned'] == 4
    assert result['metadata']['correction']['valid'] + result['metadata']['correction']['excluded'] == 4
    assert len(load_profitability_result(store, plan)['summary']) == 4
    extra = store.path.parent / 'validation_results' / plan / 'unexpected.txt'
    extra.write_text('unexpected')
    with pytest.raises(ValueError, match='manifest mismatch'):
        load_profitability_result(store, plan)
    extra.unlink()
    with pytest.raises(ValueError, match='once'):
        evaluate_profitability(store, plan)
    (store.path.parent / 'validation_results' / plan / 'family.parquet').write_bytes(b'tampered')
    with pytest.raises(ValueError, match='checksum'):
        load_profitability_result(store, plan)


def test_cancelled_final_is_consumed(bundle, tmp_path, monkeypatch):
    data = load_bundle(bundle)
    store = ValidationStore(tmp_path / 'locks.sqlite3')
    dates = data.bars.decision_timestamp
    plan = store.reserve(data, bundle, int(dates.iloc[15]), int(dates.iloc[24]), int(dates.iloc[-1]), declaration='Synthetic test')
    feature = FeatureDefinition.from_expression(data.configuration_id, compile_expression('buffer_0'))
    signal = SignalDefinition.from_expressions(data.configuration_id, compile_expression('buffer_0>0'), compile_expression('buffer_0<0'))
    contract = ContractAssumptions(data.manifest['symbol'], .0001, 1., 'USD', 'USD', 1., 1., 1., 'Synthetic test')
    candidate = {'feature': feature, 'signal': signal, 'execution': ExecutionSpec(contract, CostAssumptions.gross_only(), 1, 1.)}
    freeze_profitability(store, plan, [candidate], ProfitResearchSpec())
    with monkeypatch.context() as patch:
        patch.setattr('indicator_lab.profitability_validation.preparation_source_sha256', lambda: 'changed')
        with pytest.raises(ValueError, match='changed'):
            evaluate_profitability(store, plan)
    assert store.detail(plan)['status'] == 'frozen'
    with pytest.raises(RuntimeError, match='cancelled'):
        evaluate_profitability(store, plan, cancelled=lambda: True)
    assert store.detail(plan)['status'] == 'failed'
    with pytest.raises(ValueError, match='once'):
        evaluate_profitability(store, plan)


def test_failed_finalist_retains_family_denominator(bundle, tmp_path, monkeypatch):
    import indicator_lab.profitability_validation as module
    data=load_bundle(bundle);store=ValidationStore(tmp_path/'locks.sqlite3');dates=data.bars.decision_timestamp
    plan=store.reserve(data,bundle,int(dates.iloc[15]),int(dates.iloc[24]),int(dates.iloc[-1]),declaration='Synthetic test')
    feature=FeatureDefinition.from_expression(data.configuration_id,compile_expression('buffer_0'))
    signal=SignalDefinition.from_expressions(data.configuration_id,compile_expression('buffer_0>0'),compile_expression('buffer_0<0'))
    contract=ContractAssumptions(data.manifest['symbol'],.0001,1.,'USD','USD',1.,1.,1.,'Synthetic test')
    freeze_profitability(store,plan,[{'feature':feature,'signal':signal,'execution':ExecutionSpec(contract,CostAssumptions.gross_only(),1,1.)}],ProfitResearchSpec())
    def fail(*args,**kwargs):raise ValueError('Synthetic failed finalist')
    monkeypatch.setattr(module,'research_execution',fail)
    result=evaluate_profitability(store,plan)
    assert result['metadata']['correction']['planned']==2 and result['metadata']['correction']['excluded']==2
    assert result['summary'].error.str.contains('Synthetic failed').all()
    assert len(load_profitability_result(store,plan)['summary'])==2


def test_frozen_family_rejects_historical_fx_before_final_opening(bundle,tmp_path):
    from indicator_lab.fx_rates import FXQuotes
    data=load_bundle(bundle);store=ValidationStore(tmp_path/'locks.sqlite3');dates=data.bars.decision_timestamp
    plan=store.reserve(data,bundle,int(dates.iloc[15]),int(dates.iloc[24]),int(dates.iloc[-1]),declaration='Synthetic test')
    feature=FeatureDefinition.from_expression(data.configuration_id,compile_expression('buffer_0'))
    signal=SignalDefinition.from_expressions(data.configuration_id,compile_expression('buffer_0>0'),compile_expression('buffer_0<0'))
    contract=ContractAssumptions(data.manifest['symbol'],.0001,1.,'EUR','USD',1.,1.,1.,'Synthetic')
    quotes=FXQuotes('EUR','USD',(int(data.bars.bar_open_timestamp.iloc[0])-1,),(1.1,),(1.2,),'synthetic',data.manifest['clock_semantics'],10000000)
    with pytest.raises(ValueError,match='loaded after opening'):
        freeze_profitability(store,plan,[{'feature':feature,'signal':signal,'execution':ExecutionSpec(contract,CostAssumptions.gross_only(),1,1.,fx_quotes=quotes)}],ProfitResearchSpec())
    assert store.detail(plan)['status']=='reserved'
