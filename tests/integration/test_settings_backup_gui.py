import time

from PySide6.QtWidgets import QApplication

from indicator_lab.library import LibraryStore
from indicator_lab.library_gui import LibraryPage


def wait(app,worker):
    deadline=time.monotonic()+15
    while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert worker.wait(1000);app.processEvents()


def test_gui_backup_and_restore_settings_without_touching_holdouts(indicator_catalog,tmp_path):
    app=QApplication.instance() or QApplication([]);_,source,_,config=indicator_catalog
    source_page=LibraryPage(source.path);target=LibraryStore(tmp_path/'restored.sqlite3');target_page=LibraryPage(target.path)
    backup=tmp_path/'settings.json';ledger=tmp_path/'research_locks.sqlite3';ledger.write_bytes(b'unchanged ledger')
    try:
        source_page.backup_to(backup);wait(app,source_page.worker)
        assert backup.is_file() and 'not included' in source_page.status.text()
        target_page.restore_from(backup);wait(app,target_page.worker)
        assert target.load_configuration('fixture')==config
        assert 'could not be matched' in target_page.status.text()
        assert ledger.read_bytes()==b'unchanged ledger'
    finally:source_page.close();target_page.close();app.processEvents()
