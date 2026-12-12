import json
from pathlib import Path
import pytest
from indicator_lab.batch import BatchStore


def test_batch_preflight_cache_duplicate_requests_pause_resume_and_integrity(bundle,tmp_path,monkeypatch):
    # Consecutive Windows registrations may share the same clock reading.
    monkeypatch.setattr('indicator_lab.batch.now',lambda:'2026-12-10T00:00:00+00:00')
    store=BatchStore(tmp_path/'batch.sqlite3',tmp_path/'locks.sqlite3')
    with pytest.raises(ValueError,match='budget'):store.plan([bundle],[1,3],budget=1)
    assert store.recent()[0]['status']=='rejected'
    batch=store.plan([bundle,bundle],[1,3]);jobs=store.jobs(batch)
    assert len(jobs)==4 and len({j['task_id'] for j in jobs})==2
    count=[]
    store.run(batch,cancelled=lambda:len(count)>=1,progress=lambda done,total:count.append(done))
    assert store.recent()[0]['status']=='paused' and store.jobs(batch)[0]['status']=='completed'
    store.run(batch)
    assert [j['status'] for j in store.jobs(batch)]==['completed','completed','cached','cached']
    row=store.jobs(batch)[0];summary,metadata=store.load(row['path'],row['task_id'])
    assert metadata['task_spec']['discovery_rows']==21 and metadata['batch_scope'].startswith('Discovery')
    retained_summary,retained_metadata,targets=store.load(row['path'],row['task_id'],include_targets=True)
    assert retained_summary.equals(summary) and retained_metadata==metadata
    assert len(targets)==21 and 'endpoint_time_h1' in targets.columns
    before=[j['path'] for j in store.jobs(batch)];store.run(batch);assert before==[j['path'] for j in store.jobs(batch)]
    other=store.plan([bundle],[1]);store.run(other);assert store.jobs(other)[0]['status']=='cached'
    Path(row['path'],'summary.parquet').write_bytes(b'corrupted')
    third=store.plan([bundle],[1]);store.run(third);assert store.jobs(third)[0]['status']=='completed'
    with store.db() as db:assert db.execute("SELECT COUNT(*) FROM events WHERE event='invalid_cache'").fetchone()[0]==1


def test_batch_process_lock_and_changed_protected_scope_are_explicit(bundle,tmp_path):
    store=BatchStore(tmp_path/'batch.sqlite3',tmp_path/'locks.sqlite3');batch=store.plan([bundle],[1])
    with store.runner_lock():
        with pytest.raises(ValueError,match='active'):store.run(batch)
    with (bundle/'data.csv').open('ab') as stream:stream.write(b'changed')
    store.run(batch);assert store.jobs(batch)[0]['status']=='failed'
    assert store.jobs(batch)[0]['error']
    with store.db() as db:assert db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0]==1

def test_cache_axes_and_process_crash_recovery(bundle,tmp_path,monkeypatch):
    import subprocess,sys
    store=BatchStore(tmp_path/'batch.sqlite3',tmp_path/'locks.sqlite3');batch=store.plan([bundle],[1])
    original=store.jobs(batch)[0]['task_id']
    different=store.plan([bundle],[1],targets=('body',))
    assert store.jobs(different)[0]['task_id']!=original
    scope=store.plan([bundle],[1],discovery_fraction=.7)
    assert store.jobs(scope)[0]['task_id']!=original
    code="""import sys
from indicator_lab.batch import BatchStore
s=BatchStore(sys.argv[1],sys.argv[2])
with s.runner_lock():
 with s.db() as db: db.execute(\"UPDATE jobs SET status='running' WHERE batch=?\",(sys.argv[3],))
 print('OWNED',flush=True)
 sys.stdin.read()
"""
    child=subprocess.Popen([sys.executable,'-c',code,str(store.path),str(store.locks),batch],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
    try:
        assert child.stdout.readline().strip()=='OWNED'
        with pytest.raises(ValueError,match='active'):store.run(batch)
    finally:child.terminate();child.communicate(timeout=10)
    store.run(batch);assert store.jobs(batch)[0]['status']=='completed'
    with store.db() as db:assert db.execute("SELECT COUNT(*) FROM events WHERE event='recovered_after_runner_release'").fetchone()[0]==1
    planned=store.plan([bundle],[1]);original_version=__import__('indicator_lab.batch',fromlist=['version']).version
    monkeypatch.setattr('indicator_lab.batch.version',lambda name:'changed' if name=='numpy' else original_version(name))
    store.run(planned);assert store.jobs(planned)[0]['status']=='failed'
    assert 'version changed' in store.jobs(planned)[0]['error']

def test_warm_batch_avoids_schema_rewrites_and_repeated_version_reads(bundle,tmp_path,monkeypatch):
    import sqlite3
    import indicator_lab.batch as batch_module
    import indicator_lab.array_cache as array_module
    import indicator_lab.storage as storage_module
    store=BatchStore(tmp_path/'batch.sqlite3',tmp_path/'locks.sqlite3')
    versions=[];actual_version=batch_module.version
    def counted_version(name):versions.append(name);return actual_version(name)
    monkeypatch.setattr(batch_module,'version',counted_version);monkeypatch.setattr(array_module,'version',counted_version)
    batch=store.plan([bundle],[1,2,3]);assert len(versions)==2
    statements=[];original_connect=sqlite3.connect
    def connect(*args,**kwargs):
        db=original_connect(*args,**kwargs);db.set_trace_callback(statements.append);return db
    monkeypatch.setattr(sqlite3,'connect',connect)
    loaded=[];original_load=storage_module.load_bundle
    def load(*args,**kwargs):loaded.append(args[0]);return original_load(*args,**kwargs)
    monkeypatch.setattr(storage_module,'load_bundle',load)
    store.run(batch)
    assert len(versions)==6 and len(loaded)==3
    assert not any('CREATE TABLE' in sql.upper() or 'PRAGMA USER_VERSION=1' in sql.upper() for sql in statements)
    assert all(row['status']=='completed' for row in store.jobs(batch))


def test_batch_byte_budget_keeps_rejection_and_compiles_each_rule_once(bundle,tmp_path,monkeypatch):
    import indicator_lab.batch as module
    store=BatchStore(tmp_path/'batch.sqlite3',tmp_path/'locks.sqlite3');compiled=[];original=module.compile_rule
    def counted(*args,**kwargs):compiled.append(args);return original(*args,**kwargs)
    monkeypatch.setattr(module,'compile_rule',counted)
    rule={'feature':'BUFFER','long':'BUFFER>0','short':'BUFFER<0','mode':'event','conflict_policy':'ambiguous'}
    key=store.plan([bundle],[1,2,3,4],targets=('close','body'),neutral_modes=('three_way','conditional_binary'),rules=[rule])
    assert len(compiled)==1 and len(store.jobs(key))==16
    monkeypatch.setattr(module,'MAX_PLAN_BYTES',1)
    with pytest.raises(ValueError,match='registration budget'):store.plan([bundle],[1],rules=[rule])
    rejected=store.recent()[0];assert rejected['status']=='rejected' and not store.jobs(rejected['id'])
    assert not (tmp_path/'batch_results').exists()
