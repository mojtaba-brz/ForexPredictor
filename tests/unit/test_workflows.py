import importlib.util,json,subprocess,sys
from pathlib import Path
import pytest
from indicator_lab.batch import BatchStore
from indicator_lab.workflows import WorkflowStore
from indicator_lab.storage import load_bundle
from indicator_lab.validation import ValidationStore

helper_spec=importlib.util.spec_from_file_location('workflow_extraction_helpers',Path(__file__).with_name('test_extraction_batches.py'))
helpers=importlib.util.module_from_spec(helper_spec);helper_spec.loader.exec_module(helpers)


@pytest.fixture
def workflow_setup(indicator_catalog,native_time_bundle,tmp_path,monkeypatch):
    extractions,parameter,terminal,reference,buffers,template=helpers.setup(indicator_catalog,native_time_bundle,tmp_path)
    extraction_id=extractions.plan(parameter,terminal,reference,buffers,['EURUSD'],['H1'],10000,136000,warmup_rows=0,buffer_declaration='Explicit synthetic profile')
    batches=BatchStore(tmp_path/'batches.sqlite3',tmp_path/'locks.sqlite3')
    workflows=WorkflowStore(tmp_path/'workflows.sqlite3',extractions,batches)
    attempts=[];timeouts=[];actual_run=extractions.run
    def observe(root,job_id,timeout,**kwargs):
        attempts.append(job_id)
        if timeouts:timeouts.pop();return {'state':'observation_timeout'}
        request=extractions.request({'request':json.loads((root/'jobs'/job_id/'request.json').read_text())},job_id)
        helpers.deliver_snapshot(root,request,reference,template);return {'state':'complete'}
    monkeypatch.setattr(extractions,'run',lambda key,**kwargs:actual_run(key,observe=observe,continuous=False,**kwargs))
    return workflows,extraction_id,attempts,timeouts


def test_workflow_waits_same_ids_pauses_analysis_and_resumes_exact_family(workflow_setup):
    workflows,key,attempts,timeouts=workflow_setup;timeouts.append(True)
    rule={'feature':'change(BUFFER,1)','long':'BUFFER > 0','short':'BUFFER < 0','mode':'event','conflict_policy':'ambiguous'}
    workflow=workflows.plan(key,[1,3],targets=('close','body'),rules=[rule])
    assert len(workflows.trials(workflow))==8
    workflows.run(workflow)
    assert workflows.get(workflow)['status']=='waiting' and not workflows.batches.recent()
    original_id=attempts[0]
    progress=[]
    workflows.run(workflow,cancelled=lambda:bool(progress and progress[-1][0]>=3),progress=lambda done,total:progress.append((done,total)))
    assert attempts[:2]==[original_id,original_id]
    assert workflows.get(workflow)['status']=='paused' and progress[-1][1]==10
    discovery=workflows.get(workflow)['discovery_id'];jobs=workflows.batches.jobs(discovery)
    assert sum(j['status']=='completed' for j in jobs)==1
    workflows.run(workflow)
    assert workflows.get(workflow)['status']=='completed'
    assert len(workflows.batches.recent())==1 and len(workflows.batches.jobs(discovery))==8
    before=[j['path'] for j in workflows.batches.jobs(discovery)];published=list(attempts)
    workflows.run(workflow)
    assert before==[j['path'] for j in workflows.batches.jobs(discovery)] and attempts==published
    assert all(j['status']=='completed' for j in workflows.batches.jobs(discovery))


def test_preflight_budget_rules_and_runner_lock_do_not_submit(workflow_setup):
    workflows,key,attempts,_=workflow_setup
    with pytest.raises(ValueError,match='budget'):workflows.plan(key,[1,3],budget=1)
    rejected=workflows.recent()[0];assert rejected['status']=='rejected' and not workflows.trials(rejected['id'])
    with pytest.raises(ValueError):workflows.plan(key,[1],rules=[{'feature':'lag(BUFFER,-1)','long':'BUFFER>0','short':'BUFFER<0','mode':'state','conflict_policy':'ambiguous'}])
    workflow=workflows.plan(key,[1])
    with BatchStore(workflows.path,workflows.path).runner_lock():
        with pytest.raises(ValueError,match='active'):workflows.run(workflow)
    assert not attempts and not workflows.batches.recent()
    assert all(j['job_id'] is None for j in workflows.extractions.jobs(key))


def test_unverified_recovered_extraction_cannot_enter_workflow(workflow_setup):
    workflows,key,attempts,_=workflow_setup
    with workflows.extractions.db() as db:db.execute("UPDATE plans SET status='recovering' WHERE id=?",(key,))
    with pytest.raises(ValueError,match='accepted extraction'):workflows.plan(key,[1])
    assert not attempts and not workflows.batches.recent()


def test_failed_extractions_are_never_silently_removed(workflow_setup):
    workflows,key,attempts,_=workflow_setup;workflow=workflows.plan(key,[1,3])
    with workflows.extractions.db() as db:db.execute("UPDATE jobs SET status='failed',error='Declared fixture failure' WHERE plan=? AND ordinal=0",(key,))
    workflows.run(workflow)
    assert workflows.get(workflow)['status']=='needs_attention'
    assert len(workflows.trials(workflow))==4 and not workflows.batches.recent()
    assert len(attempts)==1 and workflows.extractions.jobs(key)[0]['status']=='failed'


def test_process_death_after_discovery_registration_reuses_the_saved_id(workflow_setup):
    workflows,key,_,_=workflow_setup
    workflows.extractions.run(key);workflow=workflows.plan(key,[1,3])
    code='''import os,sys
from indicator_lab.extraction_batches import ExtractionStore
from indicator_lab.batch import BatchStore
from indicator_lab.workflows import WorkflowStore
e=ExtractionStore(sys.argv[2],sys.argv[3]);b=BatchStore(sys.argv[4],sys.argv[5]);w=WorkflowStore(sys.argv[1],e,b)
original=b.plan
def stop(*args,**kwargs):
 original(*args,**kwargs)
 os._exit(17)
b.plan=stop
w.run(sys.argv[6])
'''
    child=subprocess.run([sys.executable,'-c',code,str(workflows.path),str(workflows.extractions.path),str(workflows.extractions.library),str(workflows.batches.path),str(workflows.batches.locks),workflow],capture_output=True,text=True,timeout=20)
    assert child.returncode==17,child.stderr
    assert workflows.get(workflow)['status']=='running' and len(workflows.batches.recent())==1
    saved=workflows.get(workflow)['discovery_id'];assert workflows.batches.recent()[0]['id']==saved
    workflows.run(workflow)
    assert workflows.get(workflow)['status']=='completed'
    assert len(workflows.batches.recent())==1 and len(workflows.batches.jobs(saved))==4


def test_workflow_preserves_final_protection_and_refuses_engine_drift(workflow_setup,monkeypatch):
    workflows,key,_,_=workflow_setup;workflows.extractions.run(key)
    first=workflows.extractions.jobs(key)[0];data=load_bundle(Path(first['path']))
    locks=ValidationStore(workflows.batches.locks)
    reservation=locks.reserve(data,first['path'],int(data.bars.decision_timestamp.iloc[15]),int(data.bars.decision_timestamp.iloc[24]),int(data.bars.decision_timestamp.iloc[-1]),declaration='Synthetic reserved lifecycle')
    workflow=workflows.plan(key,[1]);workflows.run(workflow)
    assert workflows.get(workflow)['status']=='completed' and locks.detail(reservation)['status']=='reserved'
    for job in workflows.batches.jobs(workflows.get(workflow)['discovery_id']):
        _,metadata=workflows.batches.load(job['path'],job['task_id'])
        assert metadata['task_spec']['discovery_rows']==15
    changed=workflows.plan(key,[1]);monkeypatch.setattr('indicator_lab.workflows.engine_identity',lambda:'changed')
    with pytest.raises(ValueError,match='engine'):workflows.run(changed)
    assert workflows.get(changed)['status']=='needs_attention' and len(workflows.batches.recent())==1


def test_interrupted_batch_registration_can_resume_but_cannot_change_identity(bundle,tmp_path,monkeypatch):
    import indicator_lab.batch as batch_module
    batches=BatchStore(tmp_path/'batches.sqlite3',tmp_path/'locks.sqlite3');saved='a'*32
    original=batch_module.open_research_bundle
    def interrupted(*args,**kwargs):raise KeyboardInterrupt('Synthetic planner interruption')
    monkeypatch.setattr(batch_module,'open_research_bundle',interrupted)
    with pytest.raises(KeyboardInterrupt):batches.plan([bundle],[1,3],batch_id=saved)
    assert batches.recent()[0]['status']=='planning' and not batches.jobs(saved)
    monkeypatch.setattr(batch_module,'open_research_bundle',original)
    assert batches.plan([bundle],[1,3],batch_id=saved)==saved
    assert batches.plan([bundle],[1,3],batch_id=saved)==saved
    with pytest.raises(ValueError,match='different settings'):batches.plan([bundle],[2],batch_id=saved)
    assert len(batches.jobs(saved))==2 and batches.recent()[0]['status']=='ready'


def test_workflow_serialized_budget_is_atomic_and_rules_compile_once_per_variant(workflow_setup,monkeypatch):
    import indicator_lab.workflows as module
    workflows,key,attempts,_=workflow_setup;compiled=[];original=module.compile_rule
    def counted(*args,**kwargs):compiled.append(args);return original(*args,**kwargs)
    monkeypatch.setattr(module,'compile_rule',counted)
    rule={'feature':'change(BUFFER,1)','long':'BUFFER>0','short':'BUFFER<0','mode':'state','conflict_policy':'ambiguous'}
    options={'horizons':[1,2,3,4],'targets':('close','body'),'neutral_modes':('three_way','conditional_binary'),'rules':[rule]}
    workflow=workflows.plan(key,**options);trials=workflows.trials(workflow);request=json.loads(workflows.get(workflow)['request'])
    assert len(trials)==32 and len(compiled)==2
    assert request['registered_trial_bytes']==sum(len(r['spec'].encode()) for r in trials)
    monkeypatch.setattr(module,'MAX_PLAN_BYTES',request['registered_trial_bytes']//2)
    with pytest.raises(ValueError,match='registration budget'):workflows.plan(key,**options)
    rejected=workflows.recent()[0]
    assert rejected['status']=='rejected' and not workflows.trials(rejected['id']) and not attempts
    assert all(j['job_id'] is None for j in workflows.extractions.jobs(key))


@pytest.mark.skipif(__import__('os').name!='nt',reason='Windows bounded-process integration')
def test_workflow_freezes_cpu_resources_and_only_parallelizes_discovery(workflow_setup):
    from indicator_lab.resource_limits import ExecutionLimits
    workflows,key,attempts,_=workflow_setup;limits=ExecutionLimits('process',2).to_dict()
    workflow=workflows.plan(key,[1,3],execution=limits);request=json.loads(workflows.get(workflow)['request'])
    assert request['options']['execution']==limits
    workflows.run(workflow)
    assert workflows.get(workflow)['status']=='completed' and len(attempts)==2
    with workflows.batches.db() as db:
        ready=db.execute("SELECT COUNT(*) FROM events WHERE batch=? AND event='cpu_worker_ready'",(workflows.get(workflow)['discovery_id'],)).fetchone()[0]
        assert ready==2
