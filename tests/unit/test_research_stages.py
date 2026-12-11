import importlib.util,json,subprocess,sys
from pathlib import Path
import pytest
from indicator_lab.research_stages import ResearchStages
from indicator_lab.storage import load_bundle
from indicator_lab.validation import ValidationStore,evaluate_frozen,load_frozen_result,freeze_family
from indicator_lab.validation import open_research_bundle
from indicator_lab.comparison import ComparisonSelection
from indicator_lab.signals import SignalDefinition
from indicator_lab.statistics import ReliabilitySpec

spec=importlib.util.spec_from_file_location('stage_workflow_helpers',Path(__file__).with_name('test_workflows.py'))
helpers=importlib.util.module_from_spec(spec);spec.loader.exec_module(helpers)
workflow_setup=helpers.workflow_setup


@pytest.fixture
def stage_setup(workflow_setup,tmp_path):
    workflows,key,attempts,timeouts=workflow_setup;source=tmp_path/'template';data=load_bundle(source)
    validation=ValidationStore(workflows.batches.locks)
    reservation=validation.reserve(data,source,int(data.bars.decision_timestamp.iloc[17]),int(data.bars.decision_timestamp.iloc[27]),int(data.bars.decision_timestamp.iloc[-1]),declaration='Explicitly synthetic stage lifecycle; not fresh broker evidence')
    stages=ResearchStages(tmp_path/'research_stages.sqlite3',workflows,validation)
    campaign=stages.create(reservation,'Synthetic research family','Fixed cohort and declared discovery/refinement research',budget=100)
    return stages,campaign,key,attempts,timeouts


def options():return {'horizons':[1,3],'rules':[{'feature':'BUFFER','long':'BUFFER>0','short':'BUFFER<0','mode':'state','conflict_policy':'ambiguous'}]}


def uncertainty():return ReliabilitySpec(minimum_support=2,minimum_blocks=2,hac_lags=2,block_lengths=(2,),replicates=99)


def native_plan(store,key,*,values=(3,4),symbol='EURUSD'):
    from dataclasses import replace
    from indicator_lab.input_metadata import ParameterPlan,ParameterDimension
    from indicator_lab.configurations import BufferDefinition
    extraction=store.workflows.extractions
    with extraction.db() as db:settings=json.loads(db.execute('SELECT request FROM plans WHERE id=?',(key,)).fetchone()[0])
    parameter=ParameterPlan.from_dict(settings['parameter_plan']);parameter=replace(parameter,dimensions=(ParameterDimension.values(0,values),))
    buffers=tuple(BufferDefinition(**{**b,'sentinels':tuple(b['sentinels'])}) for b in settings['buffers'])
    reference={'source_id':settings['reference_source_id'],'synthetic':settings['synthetic_reference'],'provenance':{'terminal_id':settings['reference_terminal_id']}}
    return extraction.plan(parameter,Path(settings['data_path']),reference,buffers,[symbol],['H1'],settings['start'],settings['stop'],warmup_rows=0,buffer_declaration='Explicitly synthetic invariant buffer profile')


def test_coarse_refinement_freeze_and_once_only_final_with_all_lineage(stage_setup):
    store,campaign,key,attempts,_=stage_setup
    coarse=store.register_stage(campaign,key,'coarse',options(),declaration='Predeclared broad discovery cases')
    with pytest.raises(ValueError,match='coordinator'):store.workflows.run(store.stage(coarse)['workflow_id'])
    store.run_stage(coarse);assert store.stage(coarse)['state']=='completed'
    refined=store.register_stage(campaign,key,'refinement',options(),selected_parents=[0],declaration='Manual discovery-only refinement of case zero',exclusion_reason='Other cases not selected for this refinement')
    with store.db() as db:
        decisions=[dict(r) for r in db.execute('SELECT * FROM decisions WHERE stage_id=?',(refined,))]
        assert len(decisions)==4 and sum(d['selected'] for d in decisions)==1
    store.run_stage(refined)
    for stage in [coarse,refined]:
        workflow=store.workflows.get(store.stage(stage)['workflow_id'])
        assert all(json.loads(j['spec'])['discovery_rows']==18 for j in store.workflows.batches.jobs(workflow['discovery_id']))
    reservation=store.get(campaign)['validation_id'];assert store.validation.detail(reservation)['status']=='reserved'
    # Different config finalists; duplicate horizon cases are not extra finalists.
    family=store.freeze_final(campaign,[0,2],[1,3],uncertainty(),declaration='Selected two discovery finalists; final family declared before opening')
    assert len(family['tests'])==8 and family['research_context']['planned_search_jobs']==8
    assert store.validation.detail(reservation)['status']=='frozen'
    assert store.freeze_final(campaign,[0,2],[1,3],uncertainty(),declaration='Selected two discovery finalists; final family declared before opening')==family
    with pytest.raises(ValueError,match='immutable'):store.freeze_final(campaign,[0],[1],uncertainty(),declaration='Changed selection')
    with pytest.raises(ValueError):store.register_stage(campaign,key,'refinement',options(),selected_parents=[0],declaration='After freeze tuning forbidden')
    result=evaluate_frozen(store.validation,reservation)
    assert result['metadata']['family']['planned']==8 and store.validation.detail(reservation)['status']=='completed'
    saved=load_frozen_result(store.validation,reservation)
    assert saved['metadata']['frozen_family']['research_context']==family['research_context']
    with pytest.raises(ValueError,match='once'):evaluate_frozen(store.validation,reservation)
    assert len(attempts)==2  # existing native snapshots reused for the refinement


def test_campaign_rejections_keep_intents_and_cannot_freeze_outside_lineage(stage_setup):
    store,campaign,key,attempts,_=stage_setup
    with pytest.raises(ValueError,match='case'):store.register_stage(campaign,key,'refinement',options(),selected_parents=[0],declaration='Not executed parent')
    coarse=store.register_stage(campaign,key,'coarse',options(),declaration='Predeclared cases')
    with pytest.raises(ValueError,match='Complete'):store.freeze_final(campaign,[0],[1],uncertainty(),declaration='Premature freeze')
    store.run_stage(coarse)
    with pytest.raises(ValueError,match='distinct finalist'):store.freeze_final(campaign,[0,1],[1],uncertainty(),declaration='Duplicate horizon cases rejected')
    with store.db() as db:assert db.execute('SELECT COUNT(*) FROM finals').fetchone()[0]==0
    with pytest.raises(ValueError,match='broad'):store.register_stage(campaign,key,'coarse',options(),declaration='Adaptive additional broad search cannot be undeclared')
    case=store.case(campaign,0);settings=json.loads(case['job']['spec']);data=open_research_bundle(Path(settings['path']),store.validation.path)
    finalist=ComparisonSelection(data,'Attempt outside campaign',signal=SignalDefinition.from_dict(settings['rule']['signal']),group='Long',source_path=settings['path'])
    with pytest.raises(ValueError,match='Research stages'):freeze_family(store.validation,store.get(campaign)['validation_id'],[finalist],[1],uncertainty())
    assert len(attempts)==2


def test_stage_registration_process_death_binds_one_workflow_and_one_case_family(stage_setup):
    store,campaign,key,_,_=stage_setup
    code='''import os,sys
from indicator_lab.batch import BatchStore
from indicator_lab.extraction_batches import ExtractionStore
from indicator_lab.workflows import WorkflowStore
from indicator_lab.validation import ValidationStore
from indicator_lab.research_stages import ResearchStages
e=ExtractionStore(sys.argv[2],sys.argv[3]);b=BatchStore(sys.argv[4],sys.argv[5]);w=WorkflowStore(sys.argv[6],e,b);s=ResearchStages(sys.argv[1],w,ValidationStore(sys.argv[5]))
original=w.plan
def interrupted(*args,**kwargs):
 original(*args,**kwargs)
 os._exit(17)
w.plan=interrupted
s.register_stage(sys.argv[7],sys.argv[8],'coarse',{'horizons':[1,3]},declaration='Predeclared interrupted stage fixture')
'''
    child=subprocess.run([sys.executable,'-c',code,str(store.path),str(store.workflows.extractions.path),str(store.workflows.extractions.library),str(store.workflows.batches.path),str(store.validation.path),str(store.workflows.path),campaign,key],capture_output=True,text=True,timeout=20)
    assert child.returncode==17,child.stderr
    stage=store.stages(campaign)[0];assert stage['state']=='planning' and len(store.workflows.recent())==1
    store.run_stage(stage['id']);assert store.stage(stage['id'])['state']=='completed' and len(store.workflows.recent())==1
    with store.db() as db:assert db.execute('SELECT COUNT(*) FROM cases').fetchone()[0]==4


def test_freeze_handoff_reconciles_committed_ledger_after_interruption(stage_setup,monkeypatch):
    import indicator_lab.research_stages as module
    store,campaign,key,_,_=stage_setup;stage=store.register_stage(campaign,key,'coarse',options(),declaration='Predeclared interrupted freeze test');store.run_stage(stage)
    original=module.freeze_family
    def interrupted(*args,**kwargs):original(*args,**kwargs);raise KeyboardInterrupt('After ledger freeze commit')
    monkeypatch.setattr(module,'freeze_family',interrupted)
    with pytest.raises(KeyboardInterrupt):store.freeze_final(campaign,[0],[1],uncertainty(),declaration='One fixed finalist')
    reservation=store.get(campaign)['validation_id'];assert store.validation.detail(reservation)['status']=='frozen'
    monkeypatch.setattr(module,'freeze_family',original)
    family=store.freeze_final(campaign,[0],[1],uncertainty(),declaration='One fixed finalist')
    assert family['research_context']['campaign_id']==campaign
    with pytest.raises(RuntimeError):evaluate_frozen(store.validation,reservation,cancelled=lambda:True)
    assert store.validation.detail(reservation)['status']=='failed'
    with pytest.raises(ValueError,match='once'):evaluate_frozen(store.validation,reservation)


def test_parameter_refinement_and_cohort_budget_guards_precede_execution(stage_setup):
    store,campaign,key,attempts,_=stage_setup
    wrong=native_plan(store,key,symbol='GBPUSD')
    with pytest.raises(ValueError,match='cohort'):store.register_stage(campaign,wrong,'coarse',options(),declaration='Wrong market must not execute')
    with pytest.raises(ValueError,match='budget'):store.register_stage(campaign,key,'coarse',{'horizons':list(range(1,52))},declaration='Oversized family rejected and retained')
    assert store.stages(campaign)[0]['state']=='rejected' and not attempts
    # A separate campaign fixture has a sufficient budget for actual refinement.


def test_new_typed_parameter_variants_refine_on_the_identical_discovery_cutoff(stage_setup):
    store,campaign,key,attempts,_=stage_setup
    coarse=store.register_stage(campaign,key,'coarse',options(),declaration='Predeclared defaults');store.run_stage(coarse)
    finer=native_plan(store,key)
    refined=store.register_stage(campaign,finer,'refinement',options(),selected_parents=[0],declaration='Explicit nearby parameter refinement on discovery only');store.run_stage(refined)
    assert store.stage(refined)['state']=='completed' and len(attempts)==4
    flow=store.workflows.get(store.stage(refined)['workflow_id']);rows=store.workflows.batches.jobs(flow['discovery_id'])
    assert all(json.loads(r['spec'])['discovery_rows']==18 for r in rows)


def test_predeclared_discovery_queue_pauses_and_resumes_without_opening_final(stage_setup):
    store,campaign,key,attempts,_=stage_setup;second=native_plan(store,key)
    first=store.register_stage(campaign,key,'coarse',options(),declaration='First broad branch predeclared')
    following=store.register_stage(campaign,second,'coarse',options(),declaration='Second broad branch predeclared')
    progress=[];store.run_pending(campaign,cancelled=lambda:bool(progress and progress[-1]>=1),progress=lambda done,total:progress.append(done))
    assert store.stage(first)['state']=='completed' and store.stage(following)['state']=='ready' and len(attempts)==2
    store.run_pending(campaign)
    assert store.stage(following)['state']=='completed' and len(attempts)==4
    assert store.validation.detail(store.get(campaign)['validation_id'])['status']=='reserved'
    with store.db() as db:assert db.execute('SELECT COUNT(*) FROM finals').fetchone()[0]==0


def test_explicit_cutoff_cannot_reach_protected_dates_or_mix_fractional_scope(stage_setup):
    store,campaign,_,_,_=stage_setup;plan=store.validation.detail(store.get(campaign)['validation_id'])['plan']
    source=Path(plan['source_path']);batches=store.workflows.batches
    with pytest.raises(ValueError,match='either'):batches.plan([source],[1],discovery_end=plan['split']['discovery_end'])
    with pytest.raises(ValueError,match='safe research grid'):batches.plan([source],[1],discovery_fraction=None,discovery_end=plan['split']['research_end'])


@pytest.fixture
def archived_coarse(stage_setup,tmp_path):
    import sqlite3
    from indicator_lab.workspace_backup import LEDGER,export_workspace,restore_workspace
    store,campaign,key,attempts,_=stage_setup
    stage=store.register_stage(campaign,key,'coarse',options(),declaration='Predeclared synthetic archived search')
    store.register_stage(campaign,key,'coarse',{'horizons':[2]},declaration='Second predeclared synthetic coarse stage')
    reservation=store.get(campaign)['validation_id']
    store.validation.release(reservation,declaration='Permanently consumed original final; no restoration')
    original=tmp_path/'archive-original';original.mkdir()
    for path,name in ((store.path,'research_stages.sqlite3'),(store.workflows.path,'workflows.sqlite3'),
                      (store.workflows.extractions.path,'extractions.sqlite3'),(store.validation.path,LEDGER)):
        source=sqlite3.connect(path);destination=sqlite3.connect(original/name)
        try:source.backup(destination)
        finally:source.close();destination.close()
    archive=tmp_path/'coarse.zip'
    export_workspace(original,archive,declaration='Synthetic archive fixture',additional_bundles=(tmp_path/'template',))
    recovered=tmp_path/'coarse-recovered'
    # Restore to inactive history without creating an executable copy.
    restore_workspace(archive,recovered,active_ledger=None,declaration='Synthetic archived exposure')
    return store,campaign,stage,key,reservation,recovered,attempts


def fresh_campaign_target(archived_coarse,native_time_bundle,tmp_path,*,shifted=True,changed=False):
    import shutil
    import numpy as np
    from dataclasses import replace
    from indicator_lab.batch import BatchStore
    from indicator_lab.extraction_batches import ExtractionStore
    from indicator_lab.workflows import WorkflowStore
    from indicator_lab.library import LibraryStore,IndicatorDefinition
    from indicator_lab.input_metadata import ParameterPlan,ParameterDimension
    from indicator_lab.configurations import BufferDefinition
    from indicator_lab.bridge import terminal_identity
    from indicator_lab.domain import canonical_json,digest
    old,_,_,key,_,_,_=archived_coarse
    root=tmp_path/'new-active';root.mkdir()
    library=LibraryStore(old.workflows.extractions.library)
    with old.workflows.extractions.db() as db:
        settings=json.loads(db.execute('SELECT request FROM plans WHERE id=?',(key,)).fetchone()[0])
    prior=ParameterPlan.from_dict(settings['parameter_plan'])
    terminal=tmp_path/'rebound-terminal'
    shutil.copytree(Path(settings['data_path'])/'MQL5/Indicators',terminal/'MQL5/Indicators')
    (terminal/'MQL5/Files').mkdir()
    row=library.refresh(terminal/'MQL5/Indicators')['records'][0]
    definition=IndicatorDefinition(**{k:row[k] for k in ('schema_version','scope_id','relative_path','binary_sha256')})
    metadata=replace(prior.metadata,definition=definition)
    parameter=replace(prior,metadata=metadata,configuration=metadata.factory_configuration())
    if changed:parameter=replace(parameter,dimensions=(ParameterDimension.values(0,[1,3]),))
    buffer=BufferDefinition(parameter.configuration.configuration_id,0)
    # This fixture is from the identical synthetic feed, later dates and a
    # separate terminal directory with the exact same indicator bytes.
    start=300000 if shifted else 10000
    path=native_time_bundle('new-reserved',start+np.arange(36)*3600,np.arange(36),snapshot=start+200000,
                            source_id=settings['reference_source_id'])
    manifest=json.loads((path/'manifest.json').read_text())
    manifest['provenance']['terminal_id']=terminal_identity(terminal)
    raw=canonical_json(manifest);(path/'manifest.json').write_bytes(raw);(path/'COMPLETE').write_text(digest(raw))
    data=load_bundle(path)
    ledger=ValidationStore(root/'research_locks.sqlite3')
    reservation=ledger.reserve(data,path,int(data.bars.decision_timestamp.iloc[17]),int(data.bars.decision_timestamp.iloc[27]),
        int(data.bars.decision_timestamp.iloc[-1]),declaration='Synthetic reserved fixture; archive must be checked before use')
    extraction=ExtractionStore(root/'extractions.sqlite3',library.path)
    identity=extraction.plan(parameter,terminal,data.manifest,(buffer,),['EURUSD'],['H1'],start,start+35*3600,warmup_rows=0,
        buffer_declaration='Identical synthetic buffer profile; explicit new dates and terminal')
    workflow=WorkflowStore(root/'workflows.sqlite3',extraction,BatchStore(root/'batches.sqlite3',ledger.path))
    return ResearchStages(root/'research_stages.sqlite3',workflow,ledger),reservation,identity


def test_recover_coarse_definition_with_new_reservation_and_exact_binary_rebind(archived_coarse,native_time_bundle,tmp_path,capsys):
    from indicator_lab.cli import main
    old,campaign,stage,key,old_reservation,recovered,attempts=archived_coarse
    target,reservation,extraction=fresh_campaign_target(archived_coarse,native_time_bundle,tmp_path)
    before=(recovered/'data'/'research_stages.sqlite3').read_bytes()
    assert main(['workspace-backup','fresh-campaign',str(recovered),campaign,stage,'--reservation',reservation,
        '--extraction',extraction,'--label','New synthetic campaign','--declaration','Fresh later synthetic data; old period consumed',
        '--database',str(target.path),'--workflows',str(target.workflows.path),'--extractions',str(target.workflows.extractions.path),
        '--batches',str(target.workflows.batches.path),'--library',str(target.workflows.extractions.library),
        '--active-ledger',str(target.validation.path)])==0
    result=json.loads(capsys.readouterr().out)
    assert result['campaign_id']!=campaign and result['stage_id']!=stage
    assert result['old_final_restored'] is False and result['old_attempts_reused'] is False
    current=target.get(result['campaign_id']);assert current['validation_id']==reservation
    assert target.stage(result['stage_id'])['state']=='ready'
    assert old.validation.detail(old_reservation)['status']=='released'
    assert target.validation.detail(reservation)['status']=='reserved'
    assert len(target.workflows.trials(target.stage(result['stage_id'])['workflow_id']))==4
    assert not attempts and not target.workflows.batches.recent()
    assert all(row['job_id'] is None for row in target.workflows.extractions.jobs(extraction))
    assert (recovered/'data'/'research_stages.sqlite3').read_bytes()==before
    with target.validation.transaction() as db:
        assert db.execute('SELECT COUNT(*) FROM exposure').fetchone()[0]>=1
    with target.db() as db:
        assert db.execute("SELECT COUNT(*) FROM events WHERE event='fresh_campaign_registered'").fetchone()[0]==1


def test_recovery_rejects_relabelled_archived_period_after_protection_import(archived_coarse,native_time_bundle,tmp_path):
    from indicator_lab.recover_campaign import register_fresh_campaign
    _,campaign,stage,_,_,recovered,_=archived_coarse
    target,reservation,extraction=fresh_campaign_target(archived_coarse,native_time_bundle,tmp_path,shifted=False)
    with pytest.raises(ValueError,match='already exposed archived data'):
        register_fresh_campaign(recovered,campaign,stage,target,reservation,extraction,label='Stale period',
            declaration='Synthetic rejected reuse')
    assert not target.recent() and not target.workflows.recent()
    with target.validation.transaction() as db:assert db.execute('SELECT COUNT(*) FROM exposure').fetchone()[0]>=1


def test_recovery_rejects_changed_parameter_family_and_old_reservation(archived_coarse,native_time_bundle,tmp_path):
    from indicator_lab.recover_campaign import register_fresh_campaign
    _,campaign,stage,_,old_reservation,recovered,_=archived_coarse
    target,reservation,extraction=fresh_campaign_target(archived_coarse,native_time_bundle,tmp_path,changed=True)
    with pytest.raises(ValueError,match='cannot be reopened'):
        register_fresh_campaign(recovered,campaign,stage,target,old_reservation,extraction,label='Old final',declaration='Rejected')
    with pytest.raises(ValueError,match='New extraction differs'):
        register_fresh_campaign(recovered,campaign,stage,target,reservation,extraction,label='Changed family',declaration='Rejected')
    assert not target.recent() and not target.workflows.recent()


def test_fresh_campaign_dialog_requires_explicit_declaration_and_confirmation(archived_coarse,native_time_bundle,tmp_path):
    from PySide6.QtWidgets import QApplication,QDialog
    from indicator_lab.recovered_campaigns_gui import FreshCampaignDialog
    target,reservation,extraction=fresh_campaign_target(archived_coarse,native_time_bundle,tmp_path)
    app=QApplication.instance() or QApplication([])
    dialog=FreshCampaignDialog(target)
    try:
        assert dialog.reservations.currentData()==reservation and not dialog.register.isEnabled()
        dialog.label.setText('New campaign')
        dialog.extractions.setText(extraction)
        dialog.declaration.setText('Fresh synthetic cohort; archived final consumed')
        assert not dialog.register.isEnabled()
        dialog.confirm.setChecked(True);assert dialog.register.isEnabled()
        dialog.choose()
        assert dialog.result()==QDialog.DialogCode.Accepted
        assert dialog.reservation==reservation and dialog.extraction==extraction
        assert not target.recent() and not target.workflows.recent()
    finally:dialog.close();app.processEvents()


def test_full_coarse_recovery_preserves_order_and_all_predeclared_cases(archived_coarse,native_time_bundle,tmp_path):
    from indicator_lab.recover_campaign import register_fresh_campaign_family
    old,campaign,first,_,_,recovered,attempts=archived_coarse
    second=old.stages(campaign)[1]['id']
    target,reservation,extraction=fresh_campaign_target(archived_coarse,native_time_bundle,tmp_path)
    with pytest.raises(ValueError,match='Map every archived coarse stage'):
        register_fresh_campaign_family(recovered,campaign,{first:extraction},target,reservation,label='Incomplete',declaration='Synthetic')
    assert not target.recent()
    result=register_fresh_campaign_family(recovered,campaign,{second:extraction,first:extraction},target,reservation,
        label='Full new family',declaration='Fresh synthetic period; archived final consumed')
    assert result['complete_coarse_family'] is True and len(result['stage_ids'])==2
    stages=target.stages(result['campaign_id'])
    assert [row['id'] for row in stages]==result['stage_ids']
    assert [json.loads(row['request'])['options']['horizons'] for row in stages]==[[1,3],[2]]
    assert [json.loads(row['request'])['estimated_jobs'] for row in stages]==[4,2]
    target._plan(result['campaign_id'])
    with target.db() as db:
        assert db.execute('SELECT COUNT(*) FROM cases').fetchone()[0]==6
    assert not attempts and not target.workflows.batches.recent()


def test_interrupted_coarse_family_cannot_execute_or_freeze(archived_coarse,native_time_bundle,tmp_path,monkeypatch):
    from indicator_lab.recover_campaign import register_fresh_campaign_family
    old,campaign,first,_,_,recovered,attempts=archived_coarse
    second=old.stages(campaign)[1]['id']
    target,reservation,extraction=fresh_campaign_target(archived_coarse,native_time_bundle,tmp_path)
    register=target.register_stage
    def interrupt(*args,**kwargs):
        if target.recent() and target.stages(target.recent()[0]['id']):
            raise RuntimeError('Synthetic interrupted second registration')
        return register(*args,**kwargs)
    monkeypatch.setattr(target,'register_stage',interrupt)
    with pytest.raises(RuntimeError,match='interrupted second'):
        register_fresh_campaign_family(recovered,campaign,{first:extraction,second:extraction},target,reservation,
            label='Interrupted full family',declaration='Synthetic')
    new=target.recent()[0]['id'];stage=target.stages(new)[0]['id']
    with pytest.raises(ValueError,match='registration is incomplete'):target.run_stage(stage)
    with pytest.raises(ValueError,match='registration is incomplete'):target.run_pending(new)
    with pytest.raises(ValueError,match='registration is incomplete'):
        target.freeze_final(new,[0],[1],uncertainty(),declaration='Must not freeze incomplete family')
    assert target.validation.detail(reservation)['status']=='reserved'
    assert not attempts and not target.workflows.batches.recent()


def test_full_family_stage_map_requires_unique_ids(tmp_path):
    from indicator_lab.recover_campaign import load_stage_map
    path=tmp_path/'stage-map.json';stage='a'*32;extraction='b'*32
    path.write_text(json.dumps({stage:extraction}))
    assert load_stage_map(path)=={stage:extraction}
    path.write_text('{"'+stage+'":"'+extraction+'","'+stage+'":"'+extraction+'"}')
    with pytest.raises(ValueError,match='Duplicate'):load_stage_map(path)
    path.write_text(json.dumps({stage:'invalid'}))
    with pytest.raises(ValueError,match='exact campaign'):load_stage_map(path)


def test_source_graph_family_can_register_coarse_campaign_without_running(stage_setup):
    from indicator_lab.graph_family import GraphFamily
    from indicator_lab.source_graph import SourceGraphConfiguration,SourceNode,SourceBinding
    from indicator_lab.configurations import BufferDefinition,TypedParameter
    from indicator_lab.input_metadata import ParameterPlan
    store,campaign,key,attempts,_=stage_setup
    extraction=store.workflows.extractions
    with extraction.db() as db:
        settings=json.loads(db.execute('SELECT request FROM plans WHERE id=?',(key,)).fetchone()[0])
    definition=ParameterPlan.from_dict(settings['parameter_plan']).configuration.definition
    graphs=tuple(SourceGraphConfiguration((
        SourceNode('MA',tuple(TypedParameter(7,v) for v in (period,0,0,1))),
        SourceNode('CUSTOM',(TypedParameter(7,0),),definition,(SourceBinding(0,0),),'short_apply_to')
    )) for period in (3,5))
    family=GraphFamily(graphs)
    # Planner-only synthetic metadata. This is not a native graph extraction.
    reference={'source_id':settings['reference_source_id'],'synthetic':settings['synthetic_reference'],
               'provenance':{'terminal_id':settings['reference_terminal_id']},
               'indicator':{'configuration':graphs[0].to_dict()}}
    identity=extraction.plan(family,settings['data_path'],reference,(BufferDefinition(graphs[0].configuration_id,0),),
        settings['symbols'],settings['timeframes'],settings['start'],settings['stop'],warmup_rows=0,
        buffer_declaration='Synthetic graph root buffer profile')
    stage=store.register_stage(campaign,identity,'coarse',options(),declaration='Predeclared synthetic graph variants')
    current=store.stage(stage)
    assert current['state']=='ready'
    assert json.loads(current['request'])['indicators']==[definition.relative_path]
    trials=store.workflows.trials(current['workflow_id'])
    assert len(trials)==4
    assert {json.loads(row['spec'])['configuration_id'] for row in trials}=={g.configuration_id for g in graphs}
    assert not attempts and not store.workflows.batches.recent()
