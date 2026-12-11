"""Recovery must register new exploratory attempts, never reactivate history."""
import json
from pathlib import Path
import pytest

from indicator_lab.batch import BatchStore
from indicator_lab.domain import canonical_json,digest
from indicator_lab.recovered_discovery import recovered_batches,register_recovered_discovery
from indicator_lab.storage import load_bundle
from indicator_lab.validation import ValidationStore
from indicator_lab.workspace_backup import export_workspace,restore_workspace,LEDGER

DECLARATION='All workspace writers stopped; latest archive; consumed reservations; discovery only.'


def fixture_workspace(bundle,tmp_path,*,protected=False):
    root=tmp_path/'original';root.mkdir()
    ledger=ValidationStore(root/LEDGER)
    if protected:
        data=load_bundle(bundle);dates=data.bars.decision_timestamp
        ledger.reserve(data,bundle,int(dates.iloc[15]),int(dates.iloc[24]),int(dates.iloc[-1]),declaration='Synthetic protection')
    source=BatchStore(root/'batches.sqlite3',ledger.path)
    batch=source.plan([bundle],[1,2],discovery_fraction=.7,targets=('close','body'),budget=32)
    archive=tmp_path/'archive.zip'
    export_workspace(root,archive,declaration=DECLARATION)
    return source,batch,archive


def active_workspace(tmp_path):
    root=tmp_path/'active';root.mkdir()
    ledger=ValidationStore(root/LEDGER)
    with ledger.transaction():pass
    return BatchStore(root/'batches.sqlite3',ledger.path)


def test_recover_discovery_uses_new_identity_and_original_scientific_family(bundle,tmp_path):
    source,old,archive=fixture_workspace(bundle,tmp_path)
    active=active_workspace(tmp_path)
    target=tmp_path/'recovered'
    restore_workspace(archive,target,active_ledger=active.locks,declaration=DECLARATION)
    original_registry=target/'data'/'batches.sqlite3'
    before=original_registry.read_bytes()
    # The original path must not be required after recovery.
    bundle.rename(bundle.with_name('offline'))
    packet=recovered_batches(target)
    assert packet['total']==1 and packet['rows'][0]['id']==old
    assert recovered_batches(target,offset=100)['rows']==[]
    new=register_recovered_discovery(target,old,active,declaration=DECLARATION)
    assert old!=new
    original=source.jobs(old);current=active.jobs(new)
    assert len(original)==len(current)==4
    for a,b in zip(original,current):
        old_spec=json.loads(a['spec']);new_spec=json.loads(b['spec'])
        assert Path(new_spec.pop('path')).is_relative_to(target)
        old_spec.pop('path')
        assert old_spec==new_spec
    assert original_registry.read_bytes()==before
    assert all(j['status']=='planned' for j in source.jobs(old))
    with active.db() as db:
        event=db.execute("SELECT detail FROM events WHERE batch=? AND event='recovered_discovery_registered'",(new,)).fetchone()
        assert json.loads(event[0])['archived_batch_id']==old
    active.run(new)
    assert all(j['status'] in ('completed','cached') for j in active.jobs(new))


def test_recovery_refuses_archived_protected_prefix(bundle,tmp_path):
    _,old,archive=fixture_workspace(bundle,tmp_path,protected=True)
    active=active_workspace(tmp_path);target=tmp_path/'recovered'
    restore_workspace(archive,target,active_ledger=active.locks,declaration=DECLARATION)
    with pytest.raises(ValueError,match='protected-prefix'):
        register_recovered_discovery(target,old,active,declaration=DECLARATION)
    assert active.recent()==[]


def test_newer_protection_cannot_silently_change_recovered_family(bundle,tmp_path):
    _,old,archive=fixture_workspace(bundle,tmp_path)
    active=active_workspace(tmp_path);target=tmp_path/'recovered'
    data=load_bundle(bundle);dates=data.bars.decision_timestamp
    ledger=ValidationStore(active.locks)
    key=ledger.reserve(data,bundle,int(dates.iloc[15]),int(dates.iloc[24]),int(dates.iloc[-1]),declaration='New protected scope')
    restore_workspace(archive,target,active_ledger=active.locks,declaration=DECLARATION)
    with pytest.raises(ValueError,match='scope or trial semantics changed'):
        register_recovered_discovery(target,old,active,declaration=DECLARATION)
    assert active.recent()[0]['status']=='rejected'
    assert ledger.detail(key)['status']=='reserved'
    with pytest.raises(ValueError,match='accepted batch'):active.run(active.recent()[0]['id'])


def test_recovery_refuses_changed_bundle_and_inactive_ledger(bundle,tmp_path):
    _,old,archive=fixture_workspace(bundle,tmp_path)
    active=active_workspace(tmp_path);target=tmp_path/'recovered'
    result=restore_workspace(archive,target,active_ledger=active.locks,declaration=DECLARATION)
    archived=BatchStore(target/'data'/'batches.sqlite3',target/'data'/LEDGER)
    with pytest.raises(ValueError,match='active workspace'):
        register_recovered_discovery(target,old,archived,declaration=DECLARATION)
    path=Path(result['recovered_sources'][0]['path'])
    manifest=json.loads((path/'manifest.json').read_bytes())
    manifest['source_id']='changed source'
    raw=canonical_json(manifest);(path/'manifest.json').write_bytes(raw);(path/'COMPLETE').write_text(digest(raw))
    with pytest.raises(ValueError,match='identity changed'):
        register_recovered_discovery(target,old,active,declaration=DECLARATION)
    assert active.recent()==[]


def test_recovery_cancellation_and_cli(bundle,tmp_path):
    from indicator_lab.cli import main
    _,old,archive=fixture_workspace(bundle,tmp_path)
    active=active_workspace(tmp_path);target=tmp_path/'recovered'
    restore_workspace(archive,target,active_ledger=active.locks,declaration=DECLARATION)
    with pytest.raises(RuntimeError,match='cancelled'):
        register_recovered_discovery(target,old,active,declaration=DECLARATION,cancelled=lambda:True)
    assert active.recent()==[]
    assert main(['workspace-backup','list-discovery',str(target)])==0
    assert main(['workspace-backup','reuse-discovery',str(target),old,'--database',str(active.path),
                 '--active-ledger',str(active.locks),'--declaration',DECLARATION])==0
    assert len(active.recent())==1 and active.recent()[0]['status']=='ready'


def test_interrupted_recovery_never_runs_or_rearchives(bundle,tmp_path):
    source,batch,archive=fixture_workspace(bundle,tmp_path)
    with source.db() as db:db.execute("UPDATE batches SET status='recovering' WHERE id=?",(batch,))
    with pytest.raises(ValueError,match='accepted batch'):source.run(batch)
    # A recovered but unverified batch is not eligible for later recovery.
    second=tmp_path/'interrupted.zip'
    export_workspace(source.path.parent,second,declaration=DECLARATION)
    active=active_workspace(tmp_path);target=tmp_path/'recovered'
    restore_workspace(second,target,active_ledger=active.locks,declaration=DECLARATION)
    assert recovered_batches(target)['total']==0
    with pytest.raises(ValueError,match='accepted archived'):register_recovered_discovery(target,batch,active,declaration=DECLARATION)


def test_process_death_during_verification_leaves_batch_unrunnable(bundle,tmp_path):
    import subprocess,sys
    _,old,archive=fixture_workspace(bundle,tmp_path)
    active=active_workspace(tmp_path);target=tmp_path/'recovered'
    restore_workspace(archive,target,active_ledger=active.locks,declaration=DECLARATION)
    script='''import os,sys
from indicator_lab.batch import BatchStore
from indicator_lab.recovered_discovery import register_recovered_discovery
store=BatchStore(sys.argv[1],sys.argv[2])
store.jobs=lambda *_:os._exit(17)
register_recovered_discovery(sys.argv[3],sys.argv[4],store,declaration='interrupted recovery test')
'''
    result=subprocess.run([sys.executable,'-c',script,str(active.path),str(active.locks),str(target),old],timeout=30)
    assert result.returncode==17
    interrupted=active.recent()[0]
    assert interrupted['status']=='recovering'
    with pytest.raises(ValueError,match='accepted batch'):active.run(interrupted['id'])
