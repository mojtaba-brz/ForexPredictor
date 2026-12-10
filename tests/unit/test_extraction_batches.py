import json,shutil
from pathlib import Path
from dataclasses import asdict
import numpy as np
import pytest
from indicator_lab.extraction_batches import ExtractionStore
from indicator_lab.input_metadata import InputMetadata,ParameterSpec,ParameterDimension,ParameterPlan
from indicator_lab.configurations import BufferDefinition
from indicator_lab.bridge import terminal_identity,submit,resume_submission
from indicator_lab.domain import canonical_json,digest
from indicator_lab.storage import load_bundle


def setup(indicator_catalog,native_time_bundle,tmp_path):
 terminal,library,_,base=indicator_catalog
 meta=InputMetadata(base.definition,(ParameterSpec('Period',7,1),),'Explicit synthetic extraction test')
 config=meta.factory_configuration();plan=ParameterPlan(config,meta,(ParameterDimension.values(0,[1,2]),),10)
 template=native_time_bundle('template',10000+np.arange(36)*3600,np.arange(36),warmup=0)
 manifest=json.loads((template/'manifest.json').read_text());manifest['provenance']['terminal_id']=terminal_identity(terminal)
 store=ExtractionStore(tmp_path/'extractions.sqlite3',library.path)
 profile=(BufferDefinition(config.configuration_id,0),)
 return store,plan,terminal,manifest,profile,template


def deliver_snapshot(root,request,reference,template):
   folder=root/'jobs'/request.job_id
   manifest=json.loads((template/'manifest.json').read_text());manifest.update(job_id=request.job_id,source_id=reference['source_id'],warmup_rows=0)
   manifest['provenance'].update(terminal_id=request.terminal_id,requested_start=request.start,requested_stop=request.stop)
   indicator=manifest['indicator'];indicator.update(configuration=request.configuration.to_dict(),configuration_id=request.configuration.configuration_id,
    sha256=request.indicator_sha256,relative_path=request.indicator_path,buffers=[asdict(b) for b in request.buffers],
    parameters_sha256=digest(request.configuration.parameters_csv()),buffers_sha256=digest(request.buffers_csv()),
    typed_parameters=[{'position':0,'mql_type':14,'value':'\\Indicators\\'+request.indicator_path}]+[{'position':i,'mql_type':p.mql_type,'value':p.value} for i,p in enumerate(request.configuration.parameters,1)])
   shutil.copyfile(template/'data.csv',folder/'data.csv');content=canonical_json(manifest);(folder/'manifest.json').write_bytes(content);(folder/'COMPLETE').write_text(digest(content));(root/'request.csv').unlink()


def test_parameter_jobs_timeout_resume_same_id_and_checked_snapshot_reuse(indicator_catalog,native_time_bundle,tmp_path):
 store,plan,terminal,reference,profile,template=setup(indicator_catalog,native_time_bundle,tmp_path)
 key=store.plan(plan,terminal,reference,profile,['EURUSD'],['H1'],10000,136000,warmup_rows=0,buffer_declaration='Explicit invariant timing on synthetic values')
 assert len(store.jobs(key))==2
 published=[];calls=[]
 def publish(root,request):
  if request.job_id not in {r.job_id for r in published}:published.append(request)
  return resume_submission(root,request)
 def observe(root,job_id,timeout,**kwargs):
  calls.append(job_id)
  if len(calls)==1:return {'state':'observation_timeout'}
  request=next(r for r in published if r.job_id==job_id);deliver_snapshot(root,request,reference,template)
  return {'state':'complete'}
 store.run(key,publish=publish,observe=observe,continuous=False)
 first=store.jobs(key)[0]['job_id'];assert len(published)==1 and store.recent()[0]['status']=='waiting'
 store.run(key,publish=publish,observe=observe,continuous=False)
 assert len(published)==2 and calls[:2]==[first,first]
 assert all(j['status']=='completed' for j in store.jobs(key))
 reused=store.plan(plan,terminal,reference,profile,['EURUSD'],['H1'],10000,136000,warmup_rows=0,reuse_snapshots=True,buffer_declaration='Invariant synthetic profile')
 def forbidden(*args,**kwargs):raise AssertionError('Do not publish or observe on an explicit retained snapshot hit')
 store.run(reused,publish=forbidden,observe=forbidden)
 assert all(j['status']=='cached' for j in store.jobs(reused))
 for job in store.jobs(reused):assert load_bundle(Path(job['path'])).manifest['synthetic']
 changed=store.plan(plan,terminal,{**reference,'source_id':'changed-feed'},profile,['EURUSD'],['H1'],10000,136000,warmup_rows=0,reuse_snapshots=True,buffer_declaration='Invariant synthetic profile')
 assert store.jobs(changed)[0]['task_id']!=store.jobs(reused)[0]['task_id']


def test_extraction_plans_require_declaration_and_budget_before_publication(indicator_catalog,native_time_bundle,tmp_path):
 store,plan,terminal,reference,profile,_=setup(indicator_catalog,native_time_bundle,tmp_path)
 with pytest.raises(ValueError,match='declare'):store.plan(plan,terminal,reference,profile,['EURUSD'],['H1'],10000,136000)
 assert store.recent()[0]['status']=='rejected' and not store.jobs(store.recent()[0]['id'])
 with pytest.raises(ValueError,match='budget'):store.plan(plan,terminal,reference,profile,['EURUSD'],['H1'],10000,136000,budget=1,buffer_declaration='Invariant synthetic profile')
 assert not (terminal/'MQL5/Files/IndicatorLab/v1/request.csv').exists()

def test_automatic_observation_keeps_attempt_ids_and_terminal_failures(indicator_catalog,native_time_bundle,tmp_path):
 store,plan,terminal,reference,profile,_=setup(indicator_catalog,native_time_bundle,tmp_path)
 key=store.plan(plan,terminal,reference,profile,['EURUSD'],['H1'],10000,136000,warmup_rows=0,buffer_declaration='Invariant synthetic profile')
 published=[];seen={}
 def publish(root,request):
  if request.job_id not in published:published.append(request.job_id)
  return resume_submission(root,request)
 def observe(root,job_id,timeout,**kwargs):
  seen[job_id]=seen.get(job_id,0)+1
  if seen[job_id]==1:return {'state':'observation_timeout'}
  (root/'request.csv').unlink();return {'state':'failed','detail':'Explicit synthetic worker failure'}
 store.run(key,publish=publish,observe=observe)
 assert len(published)==2 and all(count==2 for count in seen.values())
 assert all(row['status']=='failed' and row['error'] for row in store.jobs(key))
 with store.db() as db:assert db.execute("SELECT COUNT(*) FROM events WHERE event='still_observing'").fetchone()[0]==2
 other=store.plan(plan,terminal,reference,profile,['EURUSD'],['H1'],10000,136000,warmup_rows=0,buffer_declaration='Invariant synthetic profile')
 with pytest.raises(ValueError,match='observation'):store.run(other,observation_seconds=-1,publish=publish)
 assert len(published)==2 and all(row['job_id'] is None for row in store.jobs(other))
