import time
from PySide6.QtWidgets import QApplication

from indicator_lab.storage import load_bundle
from indicator_lab.validation import ValidationStore
from indicator_lab.workspace_backup_gui import WorkspaceBackupDialog
from indicator_lab.workspace_backup import LEDGER,MARKER


def wait(app,dialog):
    deadline=time.monotonic()+15
    while dialog.busy() and time.monotonic()<deadline:
        app.processEvents();time.sleep(.01)
    assert not dialog.busy()


def test_desktop_backup_and_restore_without_manual_schema_or_ledger_replacement(bundle,tmp_path):
    app=QApplication.instance() or QApplication([])
    root=tmp_path/'data';root.mkdir();ledger=root/LEDGER
    data=load_bundle(bundle);store=ValidationStore(ledger);store.observe(data)
    backup=tmp_path/'workspace.zip';target=tmp_path/'restored'
    export=WorkspaceBackupDialog(root,ledger,additional_bundles=(bundle,))
    restore=WorkspaceBackupDialog(root,ledger,True)
    try:
        export.destination.setText(str(backup))
        assert not export.start.isEnabled()
        export.confirm.setChecked(True);assert export.start.isEnabled()
        export.start.click();wait(app,export)
        assert backup.exists() and 'backup created' in export.status.text()
        restore.source.setText(str(backup));restore.destination.setText(str(target))
        assert not restore.start.isEnabled()
        restore.confirm.setChecked(True);restore.start.click();wait(app,restore)
        assert (target/MARKER).exists()
        assert 'separate folder' in restore.status.text()
        assert load_bundle(target/'data/recovered_sources'/data.dataset_id).dataset_id==data.dataset_id
        assert restore.open_recovered.isEnabled() and restore.recovered.count()==1
        restore.open_recovered.click()
        assert restore.selected_source['dataset_id']==data.dataset_id
        assert restore.selected_source['path']==str(target/'data/recovered_sources'/data.dataset_id)

        with store.transaction() as db:
            assert db.execute('SELECT COUNT(*) FROM exposure').fetchone()[0]==1
    finally:
        export.close();restore.close();app.processEvents()


def test_recovered_loader_checks_identity_before_recording_exposure(bundle,tmp_path):
    from indicator_lab.gui import LoadWorker
    app=QApplication.instance() or QApplication([])
    ledger=tmp_path/'active.sqlite3'
    store=ValidationStore(ledger)
    with store.transaction() as db:assert db.execute('SELECT COUNT(*) FROM exposure').fetchone()[0]==0
    worker=LoadWorker(bundle,[1],locks_path=ledger,expected_dataset_id='0'*64)
    results=[];errors=[]
    worker.loaded.connect(results.append);worker.failed.connect(errors.append);worker.start()
    deadline=time.monotonic()+15
    while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert worker.wait(1000);app.processEvents()
    assert not results and errors and 'identity changed' in errors[0]
    with store.transaction() as db:assert db.execute('SELECT COUNT(*) FROM exposure').fetchone()[0]==0
    worker=LoadWorker(bundle,[1],locks_path=ledger,expected_dataset_id=load_bundle(bundle).dataset_id)
    worker.loaded.connect(results.append);worker.failed.connect(errors.append);worker.start()
    deadline=time.monotonic()+15
    while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert worker.wait(1000);app.processEvents()
    assert len(results)==1 and len(errors)==1
    with store.transaction() as db:assert db.execute('SELECT COUNT(*) FROM exposure').fetchone()[0]==1
