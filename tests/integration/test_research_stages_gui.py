import importlib.util,json,time,os
from pathlib import Path
from PySide6.QtWidgets import QApplication,QMessageBox
from indicator_lab.gui import MainWindow
from indicator_lab.validation import ValidationStore
from indicator_lab.storage import load_bundle
from indicator_lab.domain import canonical_json,digest

spec=importlib.util.spec_from_file_location('research_stage_gui_helpers',Path(__file__).parents[1]/'unit/test_workflows.py')
helpers=importlib.util.module_from_spec(spec);spec.loader.exec_module(helpers)
workflow_setup=helpers.workflow_setup


def test_gui_discovery_refinement_and_explicit_once_only_validation(workflow_setup,tmp_path,monkeypatch):
    workflows,key,attempts,_=workflow_setup;workflows.batches.locks=tmp_path/'research_locks.sqlite3';source=tmp_path/'template'
    manifest=json.loads((source/'manifest.json').read_text());manifest['provenance']['future_only_diagnostic']=123.456
    encoded=canonical_json(manifest);(source/'manifest.json').write_bytes(encoded);(source/'COMPLETE').write_text(digest(encoded));raw=load_bundle(source)
    ledger=ValidationStore(workflows.batches.locks);reservation=ledger.reserve(raw,source,int(raw.bars.decision_timestamp.iloc[17]),int(raw.bars.decision_timestamp.iloc[27]),int(raw.bars.decision_timestamp.iloc[-1]),declaration='Synthetic GUI lifecycle only; no fresh market claim')
    app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=workflows.extractions.library);window.resize(1280,820);window.show();page=window.research_stages
    monkeypatch.setattr(window.extractions.store,'run',workflows.extractions.run)
    def wait(worker):
        deadline=time.monotonic()+20
        while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
        assert worker.wait(1000);app.processEvents()
    try:
        window.tabs.setCurrentIndex(9);window.history_workspace.setCurrentWidget(page)
        assert page.reservations.currentData()==reservation
        page.label.setText('Synthetic research stages');page.question.setText('Predeclared two-period discovery, manual refinement and frozen final family');page.create.click();wait(page.worker)
        campaign=page.campaign_id;assert campaign and 'SYNTHETIC' in page.context.text()
        # Newer metadata rows must not silently replace the selected old campaign.
        # These are selector-only fixtures; they are never opened as reservations.
        ids=[f'fixture-{i:032x}' for i in range(101)]
        with page.store.db() as db:
            db.executemany('INSERT INTO campaigns VALUES(?,?,?,?,?)',[
                (identity,'Newer metadata fixture','9999-12-31',identity,'{}') for identity in ids])
        page.refresh()
        assert page.campaign_id==campaign and page.history_page==1
        assert page.saved.count()==2 and page.history_count.text()=='102 campaigns | 2/2'
        page.history_search.setText('no matching campaign');page.search_history()
        assert page.campaign_id is None and not page.run_button.isEnabled()
        page.history_search.setText(campaign);page.search_history()
        assert page.campaign_id==campaign and page.history_count.text()=='1 campaigns | 1/1'
        with page.store.db() as db:
            db.executemany('DELETE FROM campaigns WHERE id=?',[(identity,) for identity in ids])
        page.history_search.clear();page.search_history()
        assert page.campaign_id==campaign
        window.horizons.setText('1,3');window.batch.add_variant();page.reason.setText('Predeclared coarse variants before inspection');page.register.click();wait(page.worker)
        assert page.pager.packet['total']==4 and page.run_button.isEnabled()
        page.run_button.click();wait(page.worker);assert len(attempts)==2 and ledger.detail(reservation)['status']=='reserved'
        assert page.workspace.currentWidget() is page.run_page and page.pager.table.height()>=140
        screenshot=os.environ.get('INDICATOR_LAB_STAGE_SCREENSHOT')
        if screenshot:assert window.grab().save(screenshot)
        assert not page.run_button.isEnabled()
        page.pager.cell_selected(0);page.refine_case();page.reason.setText('Refine case zero using discovery only');page.register.click();wait(page.worker);page.run_button.click();wait(page.worker)
        assert page.pager.packet['total']==8 and len(attempts)==2
        page.final_cases.setText('0,2');page.final_reason.setText('Two fixed finalists; unchanged rule settings; no economic success inferred')
        page.open_validation();app.processEvents();locked=window.locked_validation
        assert locked.plan_id==reservation and not locked.freeze.isEnabled()
        assert 'future_only_diagnostic' not in locked.details.toPlainText()
        assert ledger.detail(reservation)['plan']['source_manifest']['provenance']['future_only_diagnostic']==123.456
        locked.frozen_horizons.setText('1,3');locked.minimum.setValue(2);locked.min_blocks.setValue(2);locked.lags.setValue(2);locked.blocks.setText('2');locked.replicates.setValue(99)
        window.tabs.setCurrentIndex(9);window.history_workspace.setCurrentWidget(page);page.freeze.click();wait(page.worker)
        assert ledger.detail(reservation)['status']=='frozen' and locked.open_final.isEnabled()
        assert len(ledger.detail(reservation)['frozen']['tests'])==8
        monkeypatch.setattr(QMessageBox,'question',lambda *args,**kwargs:QMessageBox.Yes)
        locked.open_final.click();wait(locked.worker)
        assert ledger.detail(reservation)['status']=='completed' and not locked.open_final.isEnabled()
        locked.saved.click();wait(locked.worker)
        with ledger.transaction() as db:assert db.execute("SELECT COUNT(*) FROM validation_events WHERE plan_id=? AND event='opened'",(reservation,)).fetchone()[0]==1
        window.tabs.setCurrentIndex(9);window.history_workspace.setCurrentWidget(page);app.processEvents()
        assert not page.run_button.isEnabled() and not page.stage_section.isEnabled()
        assert len(page.store.stages(campaign))==2
    finally:window.close();app.processEvents()
