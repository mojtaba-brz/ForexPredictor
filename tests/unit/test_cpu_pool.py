import ctypes,json,os,subprocess,sys,time
from pathlib import Path
from ctypes import wintypes
import pandas as pd
import pytest
from indicator_lab.batch import BatchStore
from indicator_lab.resource_limits import ExecutionLimits,WorkerJob
from indicator_lab.file_locks import owned_lock

pytestmark=pytest.mark.skipif(os.name!='nt',reason='Windows Job Object integration is platform-specific')


def open_process(pid,access=0x100000):
    api=ctypes.WinDLL('kernel32',use_last_error=True)
    api.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];api.OpenProcess.restype=wintypes.HANDLE
    api.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD];api.WaitForSingleObject.restype=wintypes.DWORD
    api.CloseHandle.argtypes=[wintypes.HANDLE];api.CloseHandle.restype=wintypes.BOOL
    handle=api.OpenProcess(access,False,pid)
    assert handle,ctypes.get_last_error()
    return api,handle


def test_parallel_matches_serial_exactly_and_keeps_duplicate_ordinals(bundle,tmp_path):
    serial=BatchStore(tmp_path/'serial/batches.sqlite3',tmp_path/'locks.sqlite3');parallel=BatchStore(tmp_path/'parallel/batches.sqlite3',serial.locks)
    rules=[{'feature':'change(BUFFER,1)','long':'BUFFER>0','short':'BUFFER<0','mode':m,'conflict_policy':'ambiguous'} for m in ['state','event']]
    options={'rules':rules,'targets':('close','body'),'neutral_modes':('three_way','conditional_binary')}
    a=serial.plan([bundle,bundle],[1,3],**options);b=parallel.plan([bundle,bundle],[1,3],execution=ExecutionLimits('process',2).to_dict(),**options)
    assert [j['task_id'] for j in serial.jobs(a)]==[j['task_id'] for j in parallel.jobs(b)]
    serial.run(a);parallel.run(b)
    for left,right in zip(serial.jobs(a),parallel.jobs(b)):
        assert left['status']==right['status'] and right['status'] in ('completed','cached')
        for member in ['summary.parquet','targets.parquet','traces.parquet']:
            pd.testing.assert_frame_equal(pd.read_parquet(Path(left['path'])/member),pd.read_parquet(Path(right['path'])/member),check_exact=True)
    before=[j['path'] for j in parallel.jobs(b)];parallel.run(b);assert before==[j['path'] for j in parallel.jobs(b)]
    with parallel.db() as db:
        usage=json.loads(db.execute("SELECT detail FROM events WHERE batch=? AND event='cpu_resource_usage' ORDER BY id LIMIT 1",(b,)).fetchone()[0])
        assert len(usage['workers'])==2 and all(r['peak_pool_commit_bytes']<=512*1024**2 for r in usage['workers'])


def test_parallel_pause_resume_and_failed_duplicates_remain_visible(bundle,tmp_path):
    store=BatchStore(tmp_path/'batches.sqlite3',tmp_path/'locks.sqlite3');policy=ExecutionLimits('process',2).to_dict()
    batch=store.plan([bundle,bundle],[1,2,3,4],execution=policy);progress=[]
    store.run(batch,cancelled=lambda:bool(progress and progress[-1]>=1),progress=lambda done,total:progress.append(done))
    assert store.recent()[0]['status']=='paused' and any(j['status']=='planned' for j in store.jobs(batch))
    store.run(batch);assert all(j['status'] in ('completed','cached') for j in store.jobs(batch))
    failure=store.plan([bundle,bundle,bundle],[1],execution=policy)
    with (bundle/'data.csv').open('ab') as stream:stream.write(b'Explicit invalid fixture bytes')
    store.run(failure);assert all(j['status']=='failed' and j['error'] for j in store.jobs(failure))
    with store.db() as db:
        assert db.execute("SELECT COUNT(*) FROM events WHERE batch=? AND event='started'",(failure,)).fetchone()[0]==1
        assert db.execute("SELECT COUNT(*) FROM events WHERE batch=? AND event='duplicate_terminal_failure_reused'",(failure,)).fetchone()[0]==2


def test_worker_job_denies_commit_above_limit_before_computation():
    code="import os,sys;print(os.getpid(),flush=True);sys.stdin.readline();a=bytearray(16*1024**2);print('BASELINE',flush=True)\ntry:\n b=bytearray(512*1024**2)\nexcept MemoryError:\n print('DENIED',flush=True)\nelse:\n raise AssertionError('Expected committed-memory denial')\n"
    child=subprocess.Popen([sys.executable,'-c',code],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,creationflags=subprocess.CREATE_NO_WINDOW)
    job=WorkerJob(ExecutionLimits('process',1,256,256));handle=None
    try:
        actual_pid=int(child.stdout.readline());handle=job.assign(actual_pid)
        child.stdin.write('go\n');child.stdin.flush();output,errors=child.communicate(timeout=10)
        assert child.returncode==0 and output.splitlines()==['BASELINE','DENIED'],errors
        assert job.usage()['per_worker_limit_bytes']==256*1024**2
    finally:
        job.close()
        if handle is not None:job.close_worker(handle)
        if child.poll() is None:child.kill()
        child.communicate(timeout=5)


def test_parent_exit_kills_the_actual_interpreter_not_only_venv_redirector():
    child_code="import os,sys,time;print(os.getpid(),flush=True);sys.stdin.readline();time.sleep(300)"
    code=f'''import subprocess,sys
from indicator_lab.resource_limits import WorkerJob,ExecutionLimits
p=subprocess.Popen([sys.executable,'-c',{child_code!r}],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
pid=int(p.stdout.readline());job=WorkerJob(ExecutionLimits('process',1,256,256));handle=job.assign(pid)
p.stdin.write('go\\n');p.stdin.flush();print(pid,flush=True);sys.stdin.read()
'''
    parent=subprocess.Popen([sys.executable,'-c',code],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,creationflags=subprocess.CREATE_NO_WINDOW)
    api=handle=None
    try:
        actual_pid=int(parent.stdout.readline());api,handle=open_process(actual_pid)
        assert api.WaitForSingleObject(handle,0)==258
        parent.terminate();parent.communicate(timeout=10)
        assert api.WaitForSingleObject(handle,5000)==0
    finally:
        if parent.poll() is None:parent.terminate();parent.communicate(timeout=5)
        if handle:api.CloseHandle(handle)


def test_held_worker_lease_prevents_false_recovery(bundle,tmp_path):
    store=BatchStore(tmp_path/'batches.sqlite3',tmp_path/'locks.sqlite3');batch=store.plan([bundle],[1])
    session=tmp_path/'cpu_sessions/fixture';session.mkdir(parents=True)
    with store.db() as db:store.event(db,batch,None,'cpu_session',json.dumps({'directory':str(session),'workers':1}))
    with owned_lock(session/'worker-0.lease'):
        with pytest.raises(ValueError,match='still owns'):store.run(batch)
        assert store.jobs(batch)[0]['status']=='planned'
    store.run(batch);assert store.jobs(batch)[0]['status']=='completed'


def test_process_death_mid_compute_releases_leases_and_recovers_same_jobs(bundle,tmp_path,monkeypatch):
    from indicator_lab.storage import load_bundle,Dataset
    from indicator_lab.domain import digest,canonical_json
    from indicator_lab.array_cache import ArrayCache
    store=BatchStore(tmp_path/'batches.sqlite3',tmp_path/'locks.sqlite3');batch=store.plan([bundle],[1,3],execution=ExecutionLimits('process',2).to_dict())
    data=load_bundle(bundle);n=json.loads(store.jobs(batch)[0]['spec'])['discovery_rows']
    prefix=Dataset(data.bars.iloc[:n].copy(),data.manifest,{'rows':n,'synthetic':True},digest(canonical_json({'source':data.dataset_id,'discovery_rows':n})))
    cache=ArrayCache(tmp_path/'array_cache');monkeypatch.setattr(cache,'materialize',lambda key,*args,**kwargs:key);key=cache.features(prefix)
    command="import sys;from indicator_lab.batch import BatchStore;BatchStore(sys.argv[1],sys.argv[2]).run(sys.argv[3])"
    parent=None;handles=[]
    try:
        with owned_lock(tmp_path/'array_cache/.writers'/(key+'.lock')):
            parent=subprocess.Popen([sys.executable,'-c',command,str(store.path),str(store.locks),batch],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,creationflags=subprocess.CREATE_NO_WINDOW)
            deadline=time.monotonic()+20
            while time.monotonic()<deadline:
                with store.db() as db:ready=[json.loads(r[0]) for r in db.execute("SELECT detail FROM events WHERE batch=? AND event='cpu_worker_ready'",(batch,))]
                if len(ready)==2 and all(j['status']=='running' for j in store.jobs(batch)):break
                assert parent.poll() is None,parent.communicate();time.sleep(.02)
            assert len(ready)==2 and all(j['status']=='running' for j in store.jobs(batch))
            handles=[open_process(r['pid']) for r in ready]
            parent.terminate();parent.communicate(timeout=10)
            assert all(api.WaitForSingleObject(handle,5000)==0 for api,handle in handles)
        original=[j['task_id'] for j in store.jobs(batch)];store.run(batch)
        assert original==[j['task_id'] for j in store.jobs(batch)] and all(j['status']=='completed' for j in store.jobs(batch))
        with store.db() as db:assert db.execute("SELECT COUNT(*) FROM events WHERE batch=? AND event='recovered_after_runner_release'",(batch,)).fetchone()[0]==2
    finally:
        if parent is not None and parent.poll() is None:parent.terminate();parent.communicate(timeout=10)
        for api,handle in handles:api.CloseHandle(handle)


@pytest.mark.parametrize('arguments',[{'mode':'bad'},{'workers':True},{'mode':'process','workers':9},{'mode':'process','workers':2,'total_memory_mib':512},{'mode':'inline','workers':2}])
def test_execution_policy_rejects_unsupported_or_excessive_budgets(arguments):
    with pytest.raises(ValueError):ExecutionLimits(**arguments)


def test_abrupt_worker_exit_retains_failures_and_resource_evidence(bundle,tmp_path,monkeypatch):
    from indicator_lab.storage import load_bundle,Dataset
    from indicator_lab.domain import digest,canonical_json
    from indicator_lab.array_cache import ArrayCache
    store=BatchStore(tmp_path/'batches.sqlite3',tmp_path/'locks.sqlite3');batch=store.plan([bundle,bundle],[1],execution=ExecutionLimits('process',2).to_dict())
    data=load_bundle(bundle);n=json.loads(store.jobs(batch)[0]['spec'])['discovery_rows']
    prefix=Dataset(data.bars.iloc[:n].copy(),data.manifest,{'rows':n,'synthetic':True},digest(canonical_json({'source':data.dataset_id,'discovery_rows':n})))
    cache=ArrayCache(tmp_path/'array_cache');monkeypatch.setattr(cache,'materialize',lambda key,*args,**kwargs:key);key=cache.features(prefix)
    parent=None;api=handle=None
    try:
        with owned_lock(tmp_path/'array_cache/.writers'/(key+'.lock')):
            parent=subprocess.Popen([sys.executable,'-c','import sys;from indicator_lab.batch import BatchStore;BatchStore(sys.argv[1],sys.argv[2]).run(sys.argv[3])',str(store.path),str(store.locks),batch],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,creationflags=subprocess.CREATE_NO_WINDOW)
            deadline=time.monotonic()+20;ready=[]
            while time.monotonic()<deadline:
                with store.db() as db:ready=[json.loads(r[0]) for r in db.execute("SELECT detail FROM events WHERE batch=? AND event='cpu_worker_ready'",(batch,))]
                if ready and store.jobs(batch)[0]['status']=='running':break
                assert parent.poll() is None,parent.communicate();time.sleep(.02)
            assert ready and store.jobs(batch)[0]['status']=='running'
            api,handle=open_process(ready[0]['pid'],0x100001);api.TerminateProcess.argtypes=[wintypes.HANDLE,wintypes.UINT];api.TerminateProcess.restype=wintypes.BOOL
            assert api.TerminateProcess(handle,17)
            _,errors=parent.communicate(timeout=10);assert parent.returncode==0,errors
        assert all(j['status']=='failed' and j['error'] for j in store.jobs(batch))
        assert not list((tmp_path/'array_cache').glob('*/COMPLETE'))
        with store.db() as db:
            resources=json.loads(db.execute("SELECT detail FROM events WHERE batch=? AND event='cpu_resource_usage'",(batch,)).fetchone()[0])
            assert len(resources['workers'])==1 and resources['workers'][0]['peak_pool_commit_bytes']>0
            assert db.execute("SELECT COUNT(*) FROM events WHERE batch=? AND event='duplicate_terminal_failure_reused'",(batch,)).fetchone()[0]==1
    finally:
        if parent is not None and parent.poll() is None:parent.terminate();parent.communicate(timeout=10)
        if handle:api.CloseHandle(handle)


def test_windowless_parent_can_run_hidden_bounded_workers(bundle,tmp_path):
    runtime=Path(sys.executable).with_name('pythonw.exe')
    assert runtime.is_file(),'Supported Windows environment must include pythonw for the root launcher'
    store=BatchStore(tmp_path/'batches.sqlite3',tmp_path/'locks.sqlite3');batch=store.plan([bundle],[1,3],execution=ExecutionLimits('process',2).to_dict())
    report=tmp_path/'windowless-result.json'
    code="import json,sys;from pathlib import Path;from indicator_lab.batch import BatchStore;s=BatchStore(sys.argv[1],sys.argv[2]);s.run(sys.argv[3]);Path(sys.argv[4]).write_text(json.dumps([r['status'] for r in s.jobs(sys.argv[3])]))"
    result=subprocess.run([str(runtime),'-c',code,str(store.path),str(store.locks),batch,str(report)],capture_output=True,timeout=20)
    assert result.returncode==0,result.stderr
    assert json.loads(report.read_text())==['completed','completed']
