import importlib.util
import json
from pathlib import Path
import subprocess
import sys

import pytest

from indicator_lab.batch import BatchStore
from indicator_lab.recovered_extraction import register_recovered_extraction
from indicator_lab.recovered_workflow import recovered_workflows,register_recovered_workflow
from indicator_lab.workspace_backup import LEDGER,export_workspace,restore_workspace
from indicator_lab.workflows import WorkflowStore

spec=importlib.util.spec_from_file_location('recovered_extraction_fixture',Path(__file__).with_name('test_recovered_extraction.py'))
helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)


def setup(indicator_catalog,native_time_bundle,tmp_path,*,owner=None):
    old,extraction,active,_,reference=helper.setup(indicator_catalog,native_time_bundle,tmp_path)
    original=old.path.parent
    workflows=WorkflowStore(original/'workflows.sqlite3',old,BatchStore(original/'batches.sqlite3',original/LEDGER))
    workflow=workflows.plan(extraction,[1,2],targets=('close','body'),budget=32,owner_context=owner)
    archive=tmp_path/'workflow.zip';export_workspace(original,archive,declaration=helper.DECLARATION,additional_bundles=(Path(reference),))
    recovered=tmp_path/'workflow-recovered';report=restore_workspace(archive,recovered,active_ledger=active.path.parent/LEDGER,declaration=helper.DECLARATION)
    new_extraction=register_recovered_extraction(recovered,extraction,active,report['recovered_sources'][0]['path'],active_ledger=active.path.parent/LEDGER,declaration=helper.DECLARATION)
    target=WorkflowStore(active.path.parent/'workflows.sqlite3',active,BatchStore(active.path.parent/'batches.sqlite3',active.path.parent/LEDGER))
    return workflows,workflow,target,new_extraction,recovered


def test_standalone_workflow_recovery_preserves_full_family(indicator_catalog,native_time_bundle,tmp_path):
    old,identity,active,extraction,recovered=setup(indicator_catalog,native_time_bundle,tmp_path)
    before=(recovered/'data'/'workflows.sqlite3').read_bytes()
    assert recovered_workflows(recovered)['rows'][0]['id']==identity
    new=register_recovered_workflow(recovered,identity,active,extraction,declaration=helper.DECLARATION)
    assert new!=identity and active.get(new)['status']=='ready'
    assert [(r['extraction_ordinal'],json.loads(r['spec'])) for r in active.trials(new)]==[(r['extraction_ordinal'],json.loads(r['spec'])) for r in old.trials(identity)]
    assert (recovered/'data'/'workflows.sqlite3').read_bytes()==before
    assert all(r['job_id'] is None for r in active.extractions.jobs(extraction))
    assert not active.batches.recent()


def test_archived_campaign_workflow_cannot_be_reopened(indicator_catalog,native_time_bundle,tmp_path):
    _,identity,active,extraction,recovered=setup(indicator_catalog,native_time_bundle,tmp_path,owner={'campaign_id':'a'*32,'stage_id':'b'*32})
    with pytest.raises(ValueError,match='campaigns remain closed'):
        register_recovered_workflow(recovered,identity,active,extraction,declaration=helper.DECLARATION)
    assert not active.recent()


def test_changed_engine_is_not_silently_reused(indicator_catalog,native_time_bundle,tmp_path,monkeypatch):
    from indicator_lab import recovered_workflow
    _,identity,active,extraction,recovered=setup(indicator_catalog,native_time_bundle,tmp_path)
    monkeypatch.setattr(recovered_workflow,'engine_identity',lambda:'different engine')
    with pytest.raises(ValueError,match='engine or dependencies changed'):
        register_recovered_workflow(recovered,identity,active,extraction,declaration=helper.DECLARATION)
    assert not active.recent()


def test_process_death_cannot_expose_unverified_workflow(indicator_catalog,native_time_bundle,tmp_path):
    _,identity,active,extraction,recovered=setup(indicator_catalog,native_time_bundle,tmp_path)
    script='''import os,sys
from indicator_lab.batch import BatchStore
from indicator_lab.extraction_batches import ExtractionStore
from indicator_lab.workflows import WorkflowStore
from indicator_lab.recovered_workflow import register_recovered_workflow
store=WorkflowStore(sys.argv[1],ExtractionStore(sys.argv[2],sys.argv[3]),BatchStore(sys.argv[4],sys.argv[5]))
store.trials=lambda *_:os._exit(17)
register_recovered_workflow(sys.argv[6],sys.argv[7],store,sys.argv[8],declaration='process exit test')
'''
    args=[str(active.path),str(active.extractions.path),str(active.extractions.library),str(active.batches.path),str(active.batches.locks),str(recovered),identity,extraction]
    result=subprocess.run([sys.executable,'-c',script,*args],timeout=30)
    assert result.returncode==17
    new=active.recent()[0];assert new['status']=='recovering'
    with pytest.raises(ValueError,match='accepted workflow'):active.run(new['id'])


def test_gui_and_cli_register_complete_new_workflow(indicator_catalog,native_time_bundle,tmp_path,capsys):
    from PySide6.QtWidgets import QApplication
    from indicator_lab.cli import main
    from indicator_lab.workspace_backup import recovered_source_choices
    from indicator_lab.workspace_backup_gui import RecoveredWorkflowDialog
    app=QApplication.instance() or QApplication([])
    _,identity,active,_,recovered=setup(indicator_catalog,native_time_bundle,tmp_path)
    dialog=RecoveredWorkflowDialog(recovered)
    try:
        assert dialog.choices.currentData()==identity and dialog.references.currentData()
        assert not dialog.register.isEnabled();dialog.confirm.setChecked(True);assert dialog.register.isEnabled()
        dialog.choose();assert dialog.plan_id==identity
    finally:dialog.close();app.processEvents()
    reference=recovered_source_choices(recovered)[0]['path']
    assert main(['workspace-backup','list-workflows',str(recovered)])==0
    assert json.loads(capsys.readouterr().out)['rows'][0]['id']==identity
    assert main(['workspace-backup','reuse-workflow',str(recovered),identity,'--reference',reference,
        '--database',str(active.path),'--extractions',str(active.extractions.path),'--library',str(active.extractions.library),
        '--batches',str(active.batches.path),'--active-ledger',str(active.batches.locks),'--declaration',helper.DECLARATION])==0
    result=json.loads(capsys.readouterr().out)
    assert result['old_attempts_reused'] is False and active.get(result['workflow_id'])['status']=='ready'


def test_main_window_recovers_workflow_without_running_it(indicator_catalog,native_time_bundle,tmp_path,monkeypatch):
    import time
    from PySide6.QtCore import QTimer,Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication,QFileDialog
    from indicator_lab.gui import MainWindow
    from indicator_lab.workspace_backup_gui import RecoveredWorkflowDialog
    app=QApplication.instance() or QApplication([])
    _,_,active,_,recovered=setup(indicator_catalog,native_time_bundle,tmp_path)
    window=MainWindow(library_database=active.extractions.library,locks_path=active.batches.locks)
    monkeypatch.setattr(QFileDialog,'getExistingDirectory',lambda *_:str(recovered))
    def confirm():
        dialog=app.activeModalWidget();assert isinstance(dialog,RecoveredWorkflowDialog)
        QTest.mouseClick(dialog.confirm,Qt.MouseButton.LeftButton)
        QTest.mouseClick(dialog.register,Qt.MouseButton.LeftButton)
    try:
        window.show();app.processEvents();QTimer.singleShot(0,confirm)
        window.reuse_recovered_workflow()
        deadline=time.monotonic()+15
        while window.workflows.busy() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
        assert window.workflows.worker.wait(1000);app.processEvents()
        result=window.workflows.store.recent()
        assert len(result)==1 and result[0]['status']=='ready'
        assert all(job['status']=='planned' and job['job_id'] is None for job in window.extractions.store.jobs(json.loads(result[0]['request'])['extraction_id']))
        assert not window.batch.store.recent()
    finally:window.close();app.processEvents()
