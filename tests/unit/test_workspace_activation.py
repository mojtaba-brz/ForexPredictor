import importlib.util
import json
from pathlib import Path
import sqlite3

import pytest

from indicator_lab.library import LibraryStore
from indicator_lab.storage import load_bundle
from indicator_lab.validation import ValidationStore,workspace_locks
from indicator_lab.workspace_activation import ACTIVATION,inspect_prepared_workspace,prepare_workspace
from indicator_lab.workspace_backup import LEDGER,export_workspace,restore_workspace

spec=importlib.util.spec_from_file_location('recovered_extraction_fixture',Path(__file__).with_name('test_recovered_extraction.py'))
helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)


def fixture(indicator_catalog,native_time_bundle,tmp_path):
    old,_,active,_,reference=helper.setup(indicator_catalog,native_time_bundle,tmp_path)
    original=old.path.parent;source=load_bundle(Path(reference));dates=source.bars.decision_timestamp
    original_ledger=ValidationStore(original/LEDGER)
    original_ledger.reserve(source,reference,int(dates.iloc[15]),int(dates.iloc[24]),int(dates.iloc[-1]),declaration='Synthetic archived final')
    with sqlite3.connect(old.library) as db,sqlite3.connect(original/'library.sqlite3') as copy:db.backup(copy)
    archive=tmp_path/'settings-workspace.zip'
    export_workspace(original,archive,declaration=helper.DECLARATION,additional_bundles=(Path(reference),))
    recovered=tmp_path/'settings-recovered';restore_workspace(archive,recovered,active_ledger=active.path.parent/LEDGER,declaration=helper.DECLARATION)
    return recovered,active.path.parent/LEDGER,source,reference,indicator_catalog[3]


def test_prepared_workspace_uses_active_ledger_and_keeps_archived_final_consumed(indicator_catalog,native_time_bundle,tmp_path):
    recovered,ledger,source,reference,configuration=fixture(indicator_catalog,native_time_bundle,tmp_path)
    old=(recovered/'data'/'library.sqlite3').read_bytes();destination=tmp_path/'new-workspace'
    result=prepare_workspace(recovered,destination,active_ledger=ledger,declaration=helper.DECLARATION)
    marker=json.loads((destination/ACTIVATION).read_bytes())
    assert result['archived_plans_resumed'] is False and marker['active_ledger']==str(ledger.resolve())
    assert inspect_prepared_workspace(destination,active_ledger=ledger)['recovered_archive']==str(recovered.resolve())
    assert workspace_locks(destination,ledger)==ledger and not (destination/LEDGER).exists()
    assert LibraryStore(destination/'library.sqlite3').load_configuration(configuration.configuration_id)==configuration
    assert (recovered/'data'/'library.sqlite3').read_bytes()==old
    assert not (destination/'batches.sqlite3').exists() and not (destination/'workflows.sqlite3').exists()
    dates=source.bars.decision_timestamp
    with pytest.raises(ValueError,match='already exposed'):
        ValidationStore(ledger).reserve(source,reference,int(dates.iloc[15]),int(dates.iloc[24]),int(dates.iloc[-1]),declaration='Attempt to reopen archived final')


def test_prepare_refuses_archive_or_existing_workspace_as_destination(indicator_catalog,native_time_bundle,tmp_path):
    recovered,ledger,_,_,_=fixture(indicator_catalog,native_time_bundle,tmp_path)
    with pytest.raises(ValueError,match='outside'):
        prepare_workspace(recovered,recovered/'new',active_ledger=ledger,declaration=helper.DECLARATION)
    with pytest.raises(ValueError,match='outside'):
        prepare_workspace(recovered,ledger.parent/'new',active_ledger=ledger,declaration=helper.DECLARATION)
    destination=tmp_path/'existing';destination.mkdir();(destination/'keep').write_text('keep')
    with pytest.raises(FileExistsError):prepare_workspace(recovered,destination,active_ledger=ledger,declaration=helper.DECLARATION)
    assert (destination/'keep').read_text()=='keep'


def test_cancelled_preparation_is_not_activatable(indicator_catalog,native_time_bundle,tmp_path):
    recovered,ledger,_,_,_=fixture(indicator_catalog,native_time_bundle,tmp_path)
    destination=tmp_path/'cancelled'
    with pytest.raises(RuntimeError,match='cancelled'):
        prepare_workspace(recovered,destination,active_ledger=ledger,declaration=helper.DECLARATION,cancelled=lambda:True)
    assert not (destination/ACTIVATION).exists()


def test_shared_ledger_workspace_backup_preserves_protection(indicator_catalog,native_time_bundle,tmp_path):
    recovered,ledger,source,reference,_=fixture(indicator_catalog,native_time_bundle,tmp_path)
    destination=tmp_path/'new-workspace';prepare_workspace(recovered,destination,active_ledger=ledger,declaration=helper.DECLARATION)
    archive=tmp_path/'new-workspace.zip'
    export_workspace(destination,archive,active_ledger=ledger,declaration=helper.DECLARATION,additional_bundles=(Path(reference),))
    restored=tmp_path/'roundtrip';restore_workspace(archive,restored,active_ledger=None,declaration=helper.DECLARATION)
    dates=source.bars.decision_timestamp
    with pytest.raises(ValueError,match='already exposed'):
        ValidationStore(restored/'data'/LEDGER).reserve(source,reference,int(dates.iloc[15]),int(dates.iloc[24]),int(dates.iloc[-1]),declaration='Attempt stale final')
    assert not (destination/LEDGER).exists()


def test_backup_rejects_shared_ledger_changes(indicator_catalog,native_time_bundle,tmp_path):
    recovered,ledger,_,_,_=fixture(indicator_catalog,native_time_bundle,tmp_path)
    destination=tmp_path/'new-workspace';prepare_workspace(recovered,destination,active_ledger=ledger,declaration=helper.DECLARATION)
    archive=tmp_path/'changing.zip';changed=[]
    def mutate(*_):
        if not changed:
            with ValidationStore(ledger).transaction() as db:ValidationStore(ledger)._event(db,None,'test_concurrent_change',{})
            changed.append(True)
    with pytest.raises(ValueError,match='changed during backup'):
        export_workspace(destination,archive,active_ledger=ledger,declaration=helper.DECLARATION,progress=mutate)
    assert changed and not archive.exists()


def test_prepared_workspace_rejects_replaced_ledger(indicator_catalog,native_time_bundle,tmp_path):
    import shutil
    recovered,ledger,_,_,_=fixture(indicator_catalog,native_time_bundle,tmp_path)
    destination=tmp_path/'new-workspace';prepare_workspace(recovered,destination,active_ledger=ledger,declaration=helper.DECLARATION)
    previous=ledger.with_name('previous.sqlite3');ledger.rename(previous);shutil.copy2(previous,ledger)
    with pytest.raises(ValueError,match='ledger was replaced'):
        inspect_prepared_workspace(destination,active_ledger=ledger)


def test_activation_pointer_cannot_replace_library_ledger_or_unrelated_file(indicator_catalog,native_time_bundle,tmp_path):
    from indicator_lab.workspace_activation import ACTIVE_POINTER,activate_workspace
    recovered,ledger,_,_,_=fixture(indicator_catalog,native_time_bundle,tmp_path)
    destination=tmp_path/'prepared';prepare_workspace(recovered,destination,active_ledger=ledger,declaration=helper.DECLARATION)
    home=ledger.parent/'library.sqlite3';LibraryStore(home).entries()
    unrelated=ledger.parent/'notes.txt';unrelated.write_text('keep')
    for target in (ledger,home,unrelated,destination/ACTIVE_POINTER):
        original=target.read_bytes() if target.is_file() else None
        with pytest.raises(ValueError,match='dedicated active workspace selection'):
            activate_workspace(destination,target,active_ledger=ledger,home_library=home)
        assert (target.read_bytes() if target.is_file() else None)==original


def test_activation_selection_roundtrip_and_fail_closed_gui(indicator_catalog,native_time_bundle,tmp_path):
    from PySide6.QtWidgets import QApplication
    from indicator_lab.gui import MainWindow
    from indicator_lab.workspace_activation import ACTIVE_POINTER,activate_workspace,load_active_workspace
    recovered,ledger,source,reference,_=fixture(indicator_catalog,native_time_bundle,tmp_path)
    destination=tmp_path/'prepared';prepare_workspace(recovered,destination,active_ledger=ledger,declaration=helper.DECLARATION)
    home=ledger.parent/'library.sqlite3';LibraryStore(home).entries()
    pointer=home.parent/ACTIVE_POINTER
    assert load_active_workspace(pointer) is None
    activate_workspace(destination,pointer,active_ledger=ledger,home_library=home)
    info=load_active_workspace(pointer,home_library=home,active_ledger=ledger)
    assert info['library']==str((destination/'library.sqlite3').resolve())
    assert info['active_ledger']==str(ledger.resolve())
    app=QApplication.instance() or QApplication([])
    with pytest.raises(ValueError,match='shared protection ledger'):
        MainWindow(library_database=destination/'library.sqlite3')
    other=tmp_path/'other.sqlite3'
    with ValidationStore(other).transaction():pass
    with pytest.raises(ValueError,match='ledger differs'):
        MainWindow(library_database=destination/'library.sqlite3',locks_path=other)
    window=MainWindow(library_database=destination/'library.sqlite3',locks_path=ledger)
    try:
        assert window.locks_path==ledger and window.batch.store.locks==ledger
        assert window.locked_validation.store.path==ledger
        assert not (destination/LEDGER).exists()
    finally:window.close();app.processEvents()
    with pytest.raises(ValueError,match='different protection ledger'):
        load_active_workspace(pointer,home_library=home,active_ledger=other)
    dates=source.bars.decision_timestamp
    with pytest.raises(ValueError,match='already exposed'):
        ValidationStore(ledger).reserve(source,reference,int(dates.iloc[15]),int(dates.iloc[24]),int(dates.iloc[-1]),declaration='Attempt stale final')
    pointer.write_text('invalid selection')
    with pytest.raises(ValueError):
        activate_workspace(destination,pointer,active_ledger=ledger,home_library=home)
    assert pointer.read_text()=='invalid selection'


def test_desktop_startup_selection_and_return_home(indicator_catalog,native_time_bundle,tmp_path,capsys):
    from indicator_lab.cli import main
    from indicator_lab.workspace_activation import ACTIVE_POINTER,startup_workspace,return_to_home
    recovered,ledger,source,reference,_=fixture(indicator_catalog,native_time_bundle,tmp_path)
    home=ledger.parent/'library.sqlite3';LibraryStore(home).entries()
    destination=tmp_path/'prepared'
    assert main(['workspace-backup','prepare',str(recovered),str(destination),
                 '--active-ledger',str(ledger),'--declaration',helper.DECLARATION])==0
    capsys.readouterr()
    assert startup_workspace(home)['selected'] is False
    options=['--home-library',str(home),'--active-ledger',str(ledger)]
    assert main(['workspace-backup','activate',str(destination),*options,
                 '--declaration',helper.DECLARATION])==0
    capsys.readouterr()
    assert main(['workspace-backup','selected',*options])==0
    selected=json.loads(capsys.readouterr().out)
    assert selected['selected'] is True and selected['library']==str(destination/'library.sqlite3')
    assert startup_workspace(home)['active_ledger']==str(ledger)
    pointer=home.parent/ACTIVE_POINTER
    archive=tmp_path/'home-backup.zip'
    export_workspace(home.parent,archive,active_ledger=ledger,declaration=helper.DECLARATION)
    import zipfile
    with zipfile.ZipFile(archive) as saved:assert 'data/'+ACTIVE_POINTER not in saved.namelist()
    assert main(['workspace-backup','return-home',*options,'--declaration',helper.DECLARATION])==0
    capsys.readouterr()
    assert not pointer.exists() and startup_workspace(home)['library']==str(home)
    assert return_to_home(home,active_ledger=ledger)['selected'] is False
    dates=source.bars.decision_timestamp
    with pytest.raises(ValueError,match='already exposed'):
        ValidationStore(ledger).reserve(source,reference,int(dates.iloc[15]),int(dates.iloc[24]),int(dates.iloc[-1]),declaration='Attempt stale final')
    pointer.write_text('broken')
    with pytest.raises(ValueError):startup_workspace(home)
    assert pointer.read_text()=='broken'


def test_workspace_dialog_selects_only_after_confirmed_background_operation(indicator_catalog,native_time_bundle,tmp_path):
    import time
    from PySide6.QtWidgets import QApplication,QDialog
    from indicator_lab.workspace_activation import startup_workspace
    from indicator_lab.workspace_selection_gui import WorkspaceSelectionDialog
    recovered,ledger,_,_,_=fixture(indicator_catalog,native_time_bundle,tmp_path)
    home=ledger.parent/'library.sqlite3';LibraryStore(home).entries()
    destination=tmp_path/'prepared'
    app=QApplication.instance() or QApplication([])
    dialog=WorkspaceSelectionDialog(home,ledger)
    try:
        dialog.source.setText(str(recovered));dialog.destination.setText(str(destination))
        assert not dialog.start.isEnabled()
        dialog.confirm.setChecked(True);assert dialog.start.isEnabled()
        dialog.start.click()
        deadline=time.monotonic()+15
        while dialog.worker is not None and time.monotonic()<deadline:
            app.processEvents();time.sleep(.01)
        assert dialog.worker is None and dialog.result()==QDialog.DialogCode.Accepted,dialog.status.text()
        assert startup_workspace(home)['library']==str(destination/'library.sqlite3')
        assert not (destination/'batches.sqlite3').exists() and not (destination/LEDGER).exists()
    finally:dialog.close();app.processEvents()
