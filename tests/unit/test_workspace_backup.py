from contextlib import closing
import json
import sqlite3
import zipfile

import pytest

from indicator_lab.storage import load_bundle
from indicator_lab.validation import ValidationStore
from indicator_lab.workspace_backup import export_workspace,restore_workspace,MARKER,LEDGER

DECLARATION='All workspace writers stopped; latest known exposure history; archived reservations consumed.'


def test_research_workspace_archive_preserves_files_and_newer_exposure(bundle,tmp_path):
    data=load_bundle(bundle)
    root=tmp_path/'data';root.mkdir()
    store=ValidationStore(root/LEDGER)
    dates=data.bars.decision_timestamp
    key=store.reserve(data,bundle,int(dates.iloc[15]),int(dates.iloc[24]),int(dates.iloc[-1]),declaration='Synthetic test')
    store.research_view(data,bundle)
    nested=root/'results';nested.mkdir();(nested/'result.parquet').write_bytes(b'fixture result')
    with closing(sqlite3.connect(root/'research_audit.sqlite3')) as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('CREATE TABLE results(value INTEGER)')
        db.execute('INSERT INTO results VALUES(42)');db.commit()
        archive=tmp_path/'backup.zip';report=export_workspace(root,archive,declaration=DECLARATION)
        assert report['files']==6 and report['referenced_sources']==1
        assert report['unresolved_sources']==0
    store.release(key,declaration='Consumed after backup')
    store.observe(data,'newer inspection')
    target=tmp_path/'restored'
    restored=restore_workspace(archive,target,active_ledger=store.path,declaration=DECLARATION)
    assert not restored['runnable_plans_restored'] and not restored['active_workspace_replaced']
    assert (target/'data/results/result.parquet').read_bytes()==b'fixture result'
    assert load_bundle(target/'data/recovered_sources'/data.dataset_id).dataset_id==data.dataset_id
    with closing(sqlite3.connect(target/'data/research_audit.sqlite3')) as db:
        assert db.execute('SELECT value FROM results').fetchone()==(42,)
    recovered=ValidationStore(target/'data'/LEDGER)
    assert recovered.detail(key)['status']=='released' and store.detail(key)['status']=='released'
    assert recovered.detail(key)['plan']==store.detail(key)['plan']
    with pytest.raises(ValueError,match='once'):recovered.open_final(key)
    with recovered.transaction() as db:
        assert db.execute("SELECT COUNT(*) FROM exposure WHERE reason='newer inspection'").fetchone()[0]==1
    with pytest.raises(ValueError,match='already exposed'):
        recovered.reserve(data,bundle,int(dates.iloc[15]),int(dates.iloc[24]),int(dates.iloc[-1]),declaration='Attempt stale reservation')
    assert json.loads((target/MARKER).read_bytes())['absolute_paths_rebound'] is False
    with pytest.raises(FileExistsError):restore_workspace(archive,target,active_ledger=store.path,declaration=DECLARATION)
    with pytest.raises(FileExistsError):export_workspace(root,archive,declaration=DECLARATION)


def test_archive_rejects_missing_ledger_and_destination_inside_source(tmp_path):
    root=tmp_path/'data';root.mkdir()
    target=tmp_path/'backup.zip'
    with pytest.raises(ValueError,match='ledger missing'):export_workspace(root,target,declaration=DECLARATION)
    assert not target.exists()
    with pytest.raises(ValueError,match='outside'):export_workspace(root,root/'backup.zip',declaration=DECLARATION)


def test_tampered_member_and_traversal_never_restore_or_modify_live_ledger(bundle,tmp_path):
    root=tmp_path/'data';root.mkdir();store=ValidationStore(root/LEDGER);store.observe(load_bundle(bundle))
    (root/'result.txt').write_text('original')
    archive=tmp_path/'backup.zip';export_workspace(root,archive,declaration=DECLARATION)
    with zipfile.ZipFile(archive) as source:
        entries={name:source.read(name) for name in source.namelist()}
    target=tmp_path/'restored'
    modified=tmp_path/'modified.zip'
    entries['data/result.txt']=b'modified'
    with zipfile.ZipFile(modified,'w') as out:
        for name,value in entries.items():out.writestr(name,value)
    with pytest.raises(ValueError,match='checksum'):
        restore_workspace(modified,target,active_ledger=store.path,declaration=DECLARATION)
    assert not target.exists()
    with zipfile.ZipFile(modified,'a') as out:out.writestr('../escaped.txt','bad')
    with pytest.raises(ValueError,match='Unsafe workspace member'):
        restore_workspace(modified,target,active_ledger=store.path,declaration=DECLARATION)
    assert not (tmp_path/'escaped.txt').exists()
    with store.transaction() as db:
        assert db.execute('SELECT COUNT(*) FROM exposure').fetchone()[0]==1


def test_cancelled_workspace_operations_do_not_publish_partial_data(bundle,tmp_path):
    root=tmp_path/'data';root.mkdir();store=ValidationStore(root/LEDGER);store.observe(load_bundle(bundle))
    archive=tmp_path/'backup.zip'
    with pytest.raises(RuntimeError,match='cancelled'):
        export_workspace(root,archive,declaration=DECLARATION,cancelled=lambda:True)
    assert not archive.exists()
    export_workspace(root,archive,declaration=DECLARATION)
    target=tmp_path/'restored'
    with pytest.raises(RuntimeError,match='cancelled'):
        restore_workspace(archive,target,active_ledger=store.path,declaration=DECLARATION,cancelled=lambda:True)
    assert not target.exists()


def test_workspace_backup_cli(bundle,tmp_path):
    from indicator_lab.cli import main
    root=tmp_path/'data';root.mkdir();store=ValidationStore(root/LEDGER);store.observe(load_bundle(bundle))
    archive=tmp_path/'backup.zip';target=tmp_path/'restored'
    assert main(['workspace-backup','export',str(archive),'--data-root',str(root),'--declaration',DECLARATION])==0
    assert main(['workspace-backup','restore',str(archive),str(target),'--active-ledger',str(store.path),'--declaration',DECLARATION])==0
    assert (target/MARKER).is_file()


def test_completed_final_result_can_be_reopened_without_reevaluation(bundle,tmp_path):
    import pandas as pd
    from indicator_lab.domain import canonical_json,digest
    from indicator_lab.validation import persist_frozen,load_frozen_result
    data=load_bundle(bundle);root=tmp_path/'data';root.mkdir()
    store=ValidationStore(root/LEDGER);dates=data.bars.decision_timestamp
    key=store.reserve(data,bundle,int(dates.iloc[15]),int(dates.iloc[24]),int(dates.iloc[-1]),declaration='Synthetic completed archive')
    plan=store.detail(key)['plan']
    store.freeze(key,{'tests':[],'plan_sha256':digest(canonical_json(plan))})
    store.open_final(key)
    frozen_hash=store.detail(key)['frozen_sha256']
    frames={name:pd.DataFrame({'value':[1.0,2.0]}) for name in ('input_bars','samples','influences','draws','summary','intervals')}
    result={**frames,'metadata':{'preview_id':'synthetic','family':{'family_id':frozen_hash}}}
    folder=root/'validation_results'/key
    persist_frozen(result,folder);store.finish(key,result_path=folder)
    archive=tmp_path/'completed.zip';target=tmp_path/'recovered'
    export_workspace(root,archive,declaration=DECLARATION)
    report=restore_workspace(archive,target,active_ledger=store.path,declaration=DECLARATION)
    assert report['historical_plans']==1 and report['completed_results_reconnected']==1
    recovered=ValidationStore(target/'data'/LEDGER)
    assert recovered.detail(key)['status']=='completed'
    assert recovered.detail(key)['frozen_sha256']==frozen_hash
    loaded=load_frozen_result(recovered,key)
    for name in frames:pd.testing.assert_frame_equal(loaded[name],frames[name])
    with pytest.raises(ValueError,match='once'):recovered.open_final(key)


def test_clean_recovery_and_additional_selected_external_bundle(bundle,tmp_path):
    root=tmp_path/'data';root.mkdir();store=ValidationStore(root/LEDGER)
    data=load_bundle(bundle);store.observe(data)
    archive=tmp_path/'backup.zip';target=tmp_path/'restored'
    report=export_workspace(root,archive,declaration=DECLARATION,additional_bundles=(bundle,tmp_path/'missing'))
    assert report['referenced_sources']==1 and report['unresolved_sources']==1
    restored=restore_workspace(archive,target,active_ledger=None,declaration=DECLARATION)
    assert restored['unresolved_sources']==1
    assert load_bundle(target/'data/recovered_sources'/data.dataset_id).dataset_id==data.dataset_id
    with ValidationStore(target/'data'/LEDGER).transaction() as db:
        assert db.execute('SELECT COUNT(*) FROM exposure').fetchone()[0]==1


def test_recovered_source_map_is_pinned_and_rejects_traversal(bundle,tmp_path):
    from indicator_lab.workspace_backup import recovered_source_choices
    root=tmp_path/'data';root.mkdir();store=ValidationStore(root/LEDGER)
    data=load_bundle(bundle);store.observe(data)
    archive=tmp_path/'backup.zip';target=tmp_path/'restored'
    export_workspace(root,archive,declaration=DECLARATION,additional_bundles=(bundle,))
    report=restore_workspace(archive,target,active_ledger=store.path,declaration=DECLARATION)
    choices=recovered_source_choices(target)
    assert choices==report['recovered_sources']
    assert choices==[{'original_path':str(bundle),'path':str(target/'data/recovered_sources'/data.dataset_id),'dataset_id':data.dataset_id}]
    marker=target/MARKER;value=json.loads(marker.read_bytes())
    value['source_references'][str(bundle)]='../external'
    marker.write_text(json.dumps(value))
    with pytest.raises(ValueError,match='Unsafe workspace member'):recovered_source_choices(target)
