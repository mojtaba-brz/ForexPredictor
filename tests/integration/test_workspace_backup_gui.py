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
        with store.transaction() as db:
            assert db.execute('SELECT COUNT(*) FROM exposure').fetchone()[0]==1
    finally:
        export.close();restore.close();app.processEvents()
