"""Exposure protection must be monotonic, including when restoring stale snapshots."""
import json
from pathlib import Path

import pytest

from indicator_lab.domain import canonical_json,digest
from indicator_lab.protection_backup import export_protection,import_protection
from indicator_lab.storage import load_bundle
from indicator_lab.validation import ValidationStore


DECLARATION='Latest known archive; archived reservations will be consumed, not reopened.'


def reserve(store,data,bundle):
    dates=data.bars.decision_timestamp
    return store.reserve(data,bundle,int(dates.iloc[15]),int(dates.iloc[24]),int(dates.iloc[-1]),
        declaration='Synthetic protection archive fixture')


def test_archive_keeps_original_plan_and_imports_protection_without_reopening(bundle,tmp_path):
    data=load_bundle(bundle)
    source=ValidationStore(tmp_path/'source.sqlite3');key=reserve(source,data,bundle)
    source.research_view(data,bundle)
    archive=tmp_path/'protection.json'
    result=export_protection(source.path,archive)
    assert source.detail(key)['status']=='reserved'
    document=json.loads(archive.read_bytes())
    assert result['sha256']==digest(canonical_json(document['ledger']))
    assert document['ledger']['validation_plans'][0][0]==key
    assert document['ledger']['validation_events']
    target=ValidationStore(tmp_path/'target.sqlite3')
    report=import_protection(target.path,archive,declaration=DECLARATION)
    assert report['archived_plans_consumed']==1 and report['added_exposures']==2
    assert not report['runnable_plans_restored'] and target.recent()==[]
    with pytest.raises(ValueError,match='already exposed'):reserve(target,data,bundle)
    assert import_protection(target.path,archive,declaration=DECLARATION)['added_exposures']==0
    with pytest.raises(FileExistsError):export_protection(source.path,archive)


def test_stale_snapshot_never_downgrades_opened_or_failed_plan(bundle,tmp_path):
    data=load_bundle(bundle)
    store=ValidationStore(tmp_path/'locks.sqlite3');key=reserve(store,data,bundle)
    plan=store.detail(key)['plan']
    store.freeze(key,{'tests':[],'plan_sha256':digest(canonical_json(plan))})
    archive=tmp_path/'before-open.json';export_protection(store.path,archive)
    store.open_final(key);store.finish(key,error='Test failure after one opening')
    import_protection(store.path,archive,declaration=DECLARATION)
    assert store.detail(key)['status']=='failed'
    with pytest.raises(ValueError,match='once'):store.open_final(key)
    with pytest.raises(ValueError,match='already exposed'):reserve(store,data,bundle)


def test_import_exposure_refuses_open_of_overlapping_unopened_plan(bundle,tmp_path):
    data=load_bundle(bundle)
    source=ValidationStore(tmp_path/'source.sqlite3');source.observe(data)
    archive=tmp_path/'exposure.json';export_protection(source.path,archive)
    target=ValidationStore(tmp_path/'target.sqlite3');key=reserve(target,data,bundle)
    plan=target.detail(key)['plan']
    target.freeze(key,{'tests':[],'plan_sha256':digest(canonical_json(plan))})
    import_protection(target.path,archive,declaration=DECLARATION)
    assert target.detail(key)['status']=='frozen'
    with pytest.raises(ValueError,match='exposed after reservation'):target.open_final(key)


def test_tampering_and_missing_source_never_initialize_empty_ledger(bundle,tmp_path):
    source=ValidationStore(tmp_path/'source.sqlite3')
    target=tmp_path/'target.sqlite3';archive=tmp_path/'protection.json'
    with pytest.raises(FileNotFoundError):export_protection(source.path,archive)
    assert not source.path.exists() and not archive.exists()
    reserve(source,load_bundle(bundle),bundle);export_protection(source.path,archive)
    doc=json.loads(archive.read_bytes())
    doc['ledger']['validation_plans'][0][3]+=1
    archive.write_bytes(canonical_json(doc))
    with pytest.raises(ValueError,match='checksum'):import_protection(target,archive,declaration=DECLARATION)
    assert not target.exists()
    doc['sha256']=digest(canonical_json(doc['ledger']));archive.write_bytes(canonical_json(doc))
    with pytest.raises(ValueError,match='archived validation plan'):import_protection(target,archive,declaration=DECLARATION)
    assert not target.exists()


def test_cancelled_merge_rolls_back_exposures_and_audit_event(bundle,tmp_path):
    source=ValidationStore(tmp_path/'source.sqlite3');data=load_bundle(bundle)
    source.observe(data,'first');source.observe(data,'second')
    archive=tmp_path/'protection.json';export_protection(source.path,archive)
    target=ValidationStore(tmp_path/'target.sqlite3')
    with target.transaction() as db:assert db.execute('SELECT COUNT(*) FROM exposure').fetchone()[0]==0
    checks=iter([False,False,True])
    with pytest.raises(RuntimeError,match='cancelled'):
        import_protection(target.path,archive,declaration=DECLARATION,cancelled=lambda:next(checks))
    with target.transaction() as db:
        assert db.execute('SELECT COUNT(*) FROM exposure').fetchone()[0]==0
        assert db.execute('SELECT COUNT(*) FROM validation_events').fetchone()[0]==0


def test_cli_roundtrip_requires_explicit_declaration(bundle,tmp_path):
    from indicator_lab.cli import main
    source=ValidationStore(tmp_path/'source.sqlite3')
    data=load_bundle(bundle);source.observe(data)
    archive=tmp_path/'ledger.json';target=tmp_path/'target.sqlite3'
    assert main(['protection-backup','--ledger',str(source.path),'export',str(archive)])==0
    assert main(['protection-backup','--ledger',str(target),'import',str(archive),'--declaration',DECLARATION])==0
    with pytest.raises(ValueError,match='already exposed'):reserve(ValidationStore(target),data,bundle)
