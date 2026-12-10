import json,time
import pandas as pd
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtCore import QDateTime,QTimeZone
from indicator_lab.gui import MainWindow
from indicator_lab.domain import digest


def test_gui_freezes_models_opens_once_and_reloads_without_refit(bundle,tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=tmp_path/'library.sqlite3');window.show()
    page=window.locked_validation
    def wait(worker):
        deadline=time.monotonic()+15
        while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
        assert worker.wait(1000);app.processEvents()
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.Yes)
    try:
        window.tabs.setCurrentIndex(6);window.reliability_workspace.setCurrentWidget(page)
        page.read_source(bundle);wait(page.worker)
        dates=page.source['dates']
        for field,index in [(page.discovery_end,15),(page.validation_end,24)]:field.setDateTime(QDateTime.fromSecsSinceEpoch(dates[index],QTimeZone.UTC))
        page.fresh.setChecked(True);page.reserve.click();wait(page.worker);wait(window.worker)
        assert window.data_table.rowCount()==25
        page.plan_kind.setCurrentIndex(1);page.model_norm.setCurrentText('discovery_minmax');page.add_model.click()
        page.model_c.setValue(2);page.add_model.click()
        page.minimum.setValue(2);page.min_blocks.setValue(2);page.lags.setValue(1);page.blocks.setText('2');page.replicates.setValue(99);page.frozen_horizons.setText('1,3')
        page.freeze.click();wait(page.worker)
        entry=page.store.detail(page.plan_id);assert entry['status']=='frozen',page.status.text()
        assert len(entry['frozen']['tests'])==8 and not page.plan_kind.isEnabled()
        def forbidden(*args,**kwargs):raise AssertionError('No refitting after freeze')
        monkeypatch.setattr('sklearn.linear_model.LogisticRegression.fit',forbidden)
        page.open_final.click();wait(page.worker)
        assert page.store.detail(page.plan_id)['status']=='completed',page.status.text()
        result=page.model_results.result;assert result is not None
        assert result['metadata']['family']['planned']==8 and not page.open_final.isEnabled()
        assert 'ONE-TIME FROZEN MODEL' in page.model_results.context.text()
        for mode in ['Interval comparison','Block-length sensitivity','Bootstrap distribution']:
            page.model_results.plot_type.setCurrentText(mode);page.model_results.tabs.setCurrentIndex(2);app.processEvents();page.model_results.canvas.draw()
        planning=page.model_results.effect_planning;planning.effect.setValue(.02);planning.power.setValue(.85)
        assert planning.metadata['original_family_planned']==8 and planning.frame.iloc[0].target_power==.85
        assert result['metadata']['family']['planned']==8
        page.model_results.export_to(tmp_path/'export')
        members=json.loads((tmp_path/'export/COMPLETE').read_text())['members']
        assert 'effect-planning.json' in members and 'predictions.parquet' in members and all(digest((tmp_path/'export'/name).read_bytes())==sha for name,sha in members.items())
        page.saved.click();wait(page.worker);pd.testing.assert_frame_equal(page.model_results.result['predictions'],result['predictions'])
        page.refresh();assert page.plan_kind.currentData()=='models' and page.candidate_list.count()==2
        assert page.model_c.value()==1 and page.model_norm.currentText()=='discovery_minmax'
    finally:
        window.close();app.processEvents()
