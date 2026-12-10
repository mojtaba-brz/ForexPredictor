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
