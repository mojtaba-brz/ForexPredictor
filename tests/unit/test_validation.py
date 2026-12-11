from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import json

import numpy as np
import pandas as pd
import pytest
from statsmodels.stats.multitest import multipletests

from indicator_lab.validation import ValidationStore,freeze_family,evaluate_frozen,load_frozen_result,prepare_frozen_samples,open_research_bundle
from indicator_lab.storage import load_bundle,Dataset
from indicator_lab.statistics import ReliabilitySpec
from indicator_lab.comparison import ComparisonSelection
from indicator_lab.signals import SignalDefinition
from indicator_lab.features import compile_expression


def reserve(store,data,path):
    return store.reserve(data,path,int(data.bars.decision_timestamp.iloc[15]),int(data.bars.decision_timestamp.iloc[24]),
        int(data.bars.decision_timestamp.iloc[-1]),declaration='Synthetic lifecycle fixture; no fresh market claim')


def finalist(data,path,group='Long'):
    rules=SignalDefinition.from_expressions(data.configuration_id,compile_expression('buffer_0>0'),compile_expression('buffer_0<0'))
    return ComparisonSelection(data,'Synthetic fixed rules',signal=rules,group=group,source_path=str(path))


def test_exposure_is_by_market_time_across_dataset_configuration_and_timeframe(bundle,tmp_path):
    data=load_bundle(bundle);store=ValidationStore(tmp_path/'locks.sqlite3');store.observe(data,'already inspected')
    clone=Dataset(data.bars.copy(),{**data.manifest,'timeframe':'M15'},data.diagnostics,'another-dataset-id')
    with pytest.raises(ValueError,match='already exposed'):reserve(store,clone,bundle)
    clock=Dataset(data.bars.copy(),{**data.manifest,'clock_semantics':'a newly worded clock'},data.diagnostics,'another-clock-id')
    with pytest.raises(ValueError,match='another clock'):reserve(store,clock,bundle)
    # Different source/symbol is distinct identity, without claiming economic independence.
    other=Dataset(data.bars.copy(),{**data.manifest,'symbol':'GBPUSD'},data.diagnostics,'another-market')
    assert reserve(store,other,bundle)


def test_reserved_period_is_hidden_before_any_view_values_and_cannot_be_relabelled(bundle,tmp_path):
    raw=load_bundle(bundle);before=raw.bars.copy();store=ValidationStore(tmp_path/'locks.sqlite3');plan_id=reserve(store,raw,bundle)
    view=open_research_bundle(bundle,store.path)
    assert len(view.bars)==25 and view.dataset_id!=raw.dataset_id
    assert view.manifest['research_access']['raw_dataset_id']==raw.dataset_id
    assert view.bars.decision_timestamp.max()==raw.bars.decision_timestamp.iloc[24]
    assert view.diagnostics['protected_holdout_hidden_rows']==11
    assert view.diagnostics['constant_buffer']==(view.bars.buffer_0.nunique(dropna=True)<=1)
    pd.testing.assert_frame_equal(raw.bars,before)
    with pytest.raises(ValueError,match='Protected final'):store.observe(raw)
    store.release(plan_id,declaration='Consumed permanently for exploratory work; fresh data required next')
    assert len(open_research_bundle(bundle,store.path).bars)==36
    with pytest.raises(ValueError,match='already exposed'):reserve(store,raw,bundle)


def test_freeze_is_immutable_concurrent_open_exactly_once_and_failures_stay_consumed(bundle,tmp_path):
    data=load_bundle(bundle);store=ValidationStore(tmp_path/'locks.sqlite3');plan_id=reserve(store,data,bundle)
    spec=ReliabilitySpec(minimum_support=2,minimum_blocks=2,hac_lags=1,block_lengths=(2,),replicates=99)
    view=open_research_bundle(bundle,store.path)
    family=freeze_family(store,plan_id,[finalist(view,bundle)],[1,3],spec)
    assert len(family['tests'])==4 and store.detail(plan_id)['status']=='frozen'
    with pytest.raises(ValueError,match='immutable'):freeze_family(store,plan_id,[finalist(view,bundle)],[1],spec)
    def attempt(_):
        try:store.open_final(plan_id);return 'opened'
        except ValueError:return 'rejected'
    with ThreadPoolExecutor(max_workers=2) as pool:outcomes=list(pool.map(attempt,range(2)))
    assert sorted(outcomes)==['opened','rejected']
    store.finish(plan_id,error='explicit test failure after opening')
    assert store.detail(plan_id)['status']=='failed'
    with pytest.raises(ValueError,match='once'):store.open_final(plan_id)
    with pytest.raises(ValueError,match='Protected final'):store.observe(data)


def test_end_to_end_final_correction_purging_replay_and_no_future_export(bundle,tmp_path):
    data=load_bundle(bundle);store=ValidationStore(tmp_path/'locks.sqlite3')
    end=int(data.bars.decision_timestamp.iloc[32])
    plan_id=store.reserve(data,bundle,int(data.bars.decision_timestamp.iloc[14]),int(data.bars.decision_timestamp.iloc[23]),end,
        declaration='Previously unopened synthetic final segment')
    view=open_research_bundle(bundle,store.path)
    settings=ReliabilitySpec(confidence=.99,alpha=.1,correction='holm',minimum_support=2,minimum_blocks=2,hac_lags=1,block_lengths=(2,3),replicates=99)
    family=freeze_family(store,plan_id,[finalist(view,bundle,'Long'),finalist(view,bundle,'Short')],[1,3],settings)
    assert len(family['tests'])==8
    result=evaluate_frozen(store,plan_id)
    entry=store.detail(plan_id);assert entry['status']=='completed'
    assert result['metadata']['family']['planned']==8 and result['metadata']['family']['family_id']==entry['frozen_sha256']
    summary=result['summary'];primary=summary.inference_role.eq('frozen primary family')
    valid=primary&summary.raw_p.notna();p=summary.loc[primary,'raw_p'].fillna(1).to_numpy()
    np.testing.assert_allclose(summary.loc[valid,'adjusted_p'],multipletests(p,alpha=.1,method='holm')[1][summary.loc[primary,'raw_p'].notna()])
    assert summary.loc[~primary,'adjusted_p'].isna().all()
    assert result['input_bars'].decision_timestamp.max()==end
    assert result['samples'].decision_timestamp.min()==data.bars.decision_timestamp.iloc[24]
    # Last h labels remain missing; final origins retain the complete 9-row grid.
    assert result['samples'].groupby('sample_id').size().eq(9).all()
    for definition in result['metadata']['samples']:
        rows=result['samples'].loc[result['samples'].sample_id.eq(definition['sample_id'])]
        assert not rows.eligible.tail(definition['horizon']).any()
    saved=load_frozen_result(ValidationStore(store.path),plan_id)
    for name in ['summary','intervals','samples','draws','influences','input_bars']:pd.testing.assert_frame_equal(saved[name],result[name])
    with pytest.raises(ValueError,match='once'):evaluate_frozen(store,plan_id)
    samples,_,_=prepare_frozen_samples(entry['plan'],family)
    assert len(samples)==4
    file=Path(entry['result_path'])/'draws.parquet';file.write_bytes(file.read_bytes()+b'tamper')
    with pytest.raises(ValueError,match='checksum'):load_frozen_result(store,plan_id)


def test_cancel_before_preparation_consumes_without_hidden_retry(bundle,tmp_path):
    data=load_bundle(bundle);store=ValidationStore(tmp_path/'locks.sqlite3');plan_id=reserve(store,data,bundle)
    spec=ReliabilitySpec(minimum_support=2,minimum_blocks=2,block_lengths=(2,),replicates=99)
    freeze_family(store,plan_id,[finalist(open_research_bundle(bundle,store.path),bundle)],[1],spec)
    with pytest.raises(RuntimeError,match='consumed'):evaluate_frozen(store,plan_id,cancelled=lambda:True)
    assert store.detail(plan_id)['status']=='failed'
    with pytest.raises(ValueError,match='once'):evaluate_frozen(store,plan_id)


def test_stopped_final_has_no_later_labels_and_is_invariant_to_later_mutation(bundle,tmp_path,monkeypatch):
    from indicator_lab import storage
    data=load_bundle(bundle);store=ValidationStore(tmp_path/'locks.sqlite3');end=int(data.bars.decision_timestamp.iloc[31])
    plan_id=store.reserve(data,bundle,int(data.bars.decision_timestamp.iloc[14]),int(data.bars.decision_timestamp.iloc[23]),end,
        declaration='Synthetic temporal-invariance test')
    spec=ReliabilitySpec(minimum_support=2,minimum_blocks=2,block_lengths=(2,),replicates=99)
    family=freeze_family(store,plan_id,[finalist(open_research_bundle(bundle,store.path),bundle)],[1,3],spec)
    plan=store.detail(plan_id)['plan'];before,_,_=prepare_frozen_samples(plan,family)
    changed=data.bars.copy();changed.loc[32:,'close']*=100;changed.loc[32:,'buffer_0']=-999
    # Inject a changed in-memory source to isolate temporal arithmetic; production
    # file/hash changes are separately rejected by the immutable-source test.
    monkeypatch.setattr(storage,'load_bundle',lambda _:Dataset(changed,data.manifest,data.diagnostics,data.dataset_id))
    after,_,_=prepare_frozen_samples(plan,family)
    for a,b in zip(before,after):
        pd.testing.assert_frame_equal(a.to_frame(),b.to_frame())
        assert np.isnan(a.outcome[-a.definition['horizon']:]).all()


def test_legacy_exports_seed_market_exposure_once_before_freshness_claim(bundle,tmp_path):
    from indicator_lab.domain import canonical_json
    data=load_bundle(bundle);project=tmp_path/'workspace';folder=project/'artifacts/retained/inputs/source';folder.mkdir(parents=True)
    data.bars.to_parquet(folder/'bars.parquet',index=False)
    (folder/'source.json').write_bytes(canonical_json({'manifest':data.manifest,'dataset_id':data.dataset_id}))
    store=ValidationStore(project/'data/research_locks.sqlite3');store.seed_legacy(project)
    with store.transaction() as db:
        assert db.execute('SELECT COUNT(*) FROM exposure').fetchone()[0]==1
    store.seed_legacy(project)
    with store.transaction() as db:
        assert db.execute('SELECT COUNT(*) FROM exposure').fetchone()[0]==1
    with pytest.raises(ValueError,match='already exposed'):reserve(store,data,bundle)


def test_matching_availability_and_parameter_changes_cannot_silently_change_family(bundle,tmp_path):
    data=load_bundle(bundle);store=ValidationStore(tmp_path/'locks.sqlite3');plan_id=reserve(store,data,bundle)
    spec=ReliabilitySpec(minimum_support=2,minimum_blocks=2,block_lengths=(2,),replicates=99)
    a=finalist(open_research_bundle(bundle,store.path),bundle)
    with pytest.raises(ValueError,match='distinct'):freeze_family(store,plan_id,[a,a],[1],spec)
    with pytest.raises(ValueError,match='positive'):freeze_family(store,plan_id,[a],[0],spec)
    freeze_family(store,plan_id,[a],[1],spec)
    # Modifying the immutable native source after freeze is an error, not a new trial.
    (bundle/'data.csv').write_bytes((bundle/'data.csv').read_bytes()+b'\n')
    with pytest.raises(ValueError):evaluate_frozen(store,plan_id)
    assert store.detail(plan_id)['status']=='failed'


def test_frozen_plan_hash_catches_changed_boundaries_and_new_exposure_before_open(bundle,tmp_path):
    data=load_bundle(bundle);store=ValidationStore(tmp_path/'locks.sqlite3');plan_id=reserve(store,data,bundle)
    spec=ReliabilitySpec(minimum_support=2,minimum_blocks=2,block_lengths=(2,),replicates=99)
    freeze_family(store,plan_id,[finalist(open_research_bundle(bundle,store.path),bundle)],[1],spec)
    entry=store.detail(plan_id);altered=dict(entry['plan']);altered['split']={**altered['split'],'research_end':altered['split']['research_end']+1}
    with store.transaction() as db:db.execute('UPDATE validation_plans SET plan_json=? WHERE plan_id=?',(json.dumps(altered),plan_id))
    with pytest.raises(ValueError,match='integrity'):store.open_final(plan_id)
    with store.transaction() as db:
        db.execute('UPDATE validation_plans SET plan_json=? WHERE plan_id=?',(entry['plan_json'],plan_id))
        store._expose(db,data,'simulated newly discovered prior outside exposure')
    with pytest.raises(ValueError,match='exposed after'):store.open_final(plan_id)


def test_split_dates_must_not_silently_exceed_source_coverage(bundle,tmp_path):
    data=load_bundle(bundle);store=ValidationStore(tmp_path/'locks.sqlite3')
    with pytest.raises(ValueError,match='coverage'):
        store.reserve(data,bundle,int(data.bars.decision_timestamp.iloc[15]),int(data.bars.decision_timestamp.iloc[24]),
            int(data.bars.decision_timestamp.iloc[-1])+3600,declaration='Synthetic coverage test')
    with pytest.raises(ValueError,match='declaration'):
        store.reserve(data,bundle,int(data.bars.decision_timestamp.iloc[15]),int(data.bars.decision_timestamp.iloc[24]),
            int(data.bars.decision_timestamp.iloc[-1]),declaration='')


def test_clock_coordinates_cannot_bypass_protection_by_appearing_disjoint(bundle,tmp_path):
    raw=load_bundle(bundle)
    shifted=raw.bars.copy()
    for name in ('bar_open_timestamp','decision_timestamp'):
        shifted[name]+=10**7
    other=Dataset(shifted,{**raw.manifest,'clock_semantics':'unverified shifted clock'},raw.diagnostics,'shifted-clock')
    store=ValidationStore(tmp_path/'exposure.sqlite3');store.observe(other)
    with pytest.raises(ValueError,match='another clock'):reserve(store,raw,bundle)
    locked=ValidationStore(tmp_path/'locked.sqlite3');identity=reserve(locked,raw,bundle)
    with pytest.raises(ValueError,match='another clock'):locked.observe(other)
    with pytest.raises(ValueError,match='another clock'):locked.research_view(other)
    with pytest.raises(ValueError,match='another clock'):reserve(locked,other,bundle)
    spec=ReliabilitySpec(minimum_support=2,minimum_blocks=2,block_lengths=(2,),replicates=99)
    freeze_family(locked,identity,[finalist(open_research_bundle(bundle,locked.path),bundle)],[1],spec)
    # Simulate subsequently imported exposure under an incomparable clock.
    with locked.transaction() as db:locked._expose(db,other,'newly discovered archived exposure')
    with pytest.raises(ValueError,match='another clock'):locked.open_final(identity)
    assert locked.detail(identity)['status']=='frozen'


def related_clone(data,source,*,shift=0):
    frame=data.bars.copy()
    for column in ('bar_open_timestamp','decision_timestamp'):
        frame[column]+=shift
    return Dataset(frame,{**data.manifest,'source_id':source},data.diagnostics,'alias-'+source)


def test_transitive_feed_aliases_block_freshness_even_with_disjoint_coordinates(bundle,tmp_path):
    from indicator_lab.validation import market
    raw=load_bundle(bundle)
    second=related_clone(raw,'second-feed',shift=10**7)
    third=related_clone(raw,'third-feed',shift=2*10**7)
    store=ValidationStore(tmp_path/'related.sqlite3')
    store.observe(raw,'Previously inspected source')
    assert store.declare_related_market(market(raw),market(second),declaration='Same underlying feed; clock equivalence unknown')['added']
    assert store.declare_related_market(market(second),market(third),declaration='Related renamed feed')['added']
    assert not store.declare_related_market(market(second),market(raw),declaration='Same underlying feed; clock equivalence unknown')['added']
    assert len(store.related_market_declarations())==2
    with store.transaction() as db:assert db.execute('PRAGMA user_version').fetchone()[0]==2
    with pytest.raises(ValueError,match='Related market has prior exposure'):reserve(store,third,bundle)
    assert not store.recent()
    # Exploration is still allowed where no final protection conflicts.
    assert store.research_view(second).dataset_id==second.dataset_id
    unrelated=related_clone(raw,'unrelated-feed',shift=3*10**7)
    assert reserve(store,unrelated,bundle)


def test_new_alias_invalidates_existing_frozen_plan_without_reopening(bundle,tmp_path):
    from indicator_lab.validation import market
    raw=load_bundle(bundle);other=related_clone(raw,'alternate-feed',shift=10**7)
    store=ValidationStore(tmp_path/'related.sqlite3')
    identity=reserve(store,raw,bundle)
    spec=ReliabilitySpec(minimum_support=2,minimum_blocks=2,block_lengths=(2,),replicates=99)
    freeze_family(store,identity,[finalist(open_research_bundle(bundle,store.path),bundle)],[1],spec)
    store.observe(other,'Previously observed alternate feed')
    store.declare_related_market(market(raw),market(other),declaration='Discovered alias; conservative protection')
    with pytest.raises(ValueError,match='Related market has a protected final'):
        store.research_view(other)
    with pytest.raises(ValueError,match='Related market has a protected final'):
        store.observe(other)
    with pytest.raises(ValueError,match='Related market has prior exposure'):
        store.open_final(identity)
    assert store.detail(identity)['status']=='frozen'
    store.release(identity,declaration='Permanently consume the invalidated reservation')
    with pytest.raises(ValueError,match='Related market has prior exposure'):
        reserve(store,other,bundle)


def test_related_market_validation_rejects_mixed_native_and_synthetic(bundle,tmp_path):
    from indicator_lab.validation import market
    raw=load_bundle(bundle);left=market(raw);right={**left,'source_id':'other'}
    store=ValidationStore(tmp_path/'alias.sqlite3')
    with pytest.raises(ValueError,match='different market'):store.declare_related_market(left,left,declaration='Invalid')
    with pytest.raises(ValueError,match='synthetic and native'):store.declare_related_market(left,{**right,'synthetic':not left['synthetic']},declaration='Invalid')
    with pytest.raises(ValueError,match='declaration required'):store.declare_related_market(left,right,declaration=' ')
    assert store.related_market_declarations()==[]
