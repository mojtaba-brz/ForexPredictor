import importlib.util,json,time
from pathlib import Path
import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from indicator_lab.gui import MainWindow

spec=importlib.util.spec_from_file_location('registry_gui_helpers',Path(__file__).parents[1]/'unit/test_registry_views.py')
helpers=importlib.util.module_from_spec(spec);spec.loader.exec_module(helpers)


def test_paging_sort_identity_and_all_completed_snapshot_handoff(tmp_path,monkeypatch):
    batches,extractions,workflows,batch,extraction,workflow=helpers.populate(tmp_path)
    app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=tmp_path/'library.sqlite3');window.resize(1280,820);window.show()
    def forbidden(*args,**kwargs):raise AssertionError('GUI must query pages rather than all job definitions')
    def wait(worker):
        deadline=time.monotonic()+10
        while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
        assert worker.wait(1000);app.processEvents()
    try:
        for store in [window.batch.store,window.extractions.store]:monkeypatch.setattr(store,'jobs',forbidden)
        monkeypatch.setattr(window.workflows.store,'trials',forbidden)
        window.tabs.setCurrentIndex(9);window.history_workspace.setCurrentWidget(window.batch);page=window.batch;pager=page.job_pager
        app.processEvents();assert not page.setup.isExpanded() and page.jobs_table.height()>=140
        assert len(page.rows)==page.jobs_table.rowCount()==100 and pager.packet['total']==230
        pager.next.click();assert page.rows[0]['ordinal']==100
        pager.status.setCurrentText('failed');assert len(page.rows)==7 and pager.packet['total']==230
        pager.status.setCurrentText('all');pager.search.setText('literal%_');pager.filter_changed();assert len(page.rows)==1 and page.rows[0]['ordinal']==205
        pager.search.clear();pager.filter_changed();pager.sort_column(0);assert page.rows[0]['ordinal']==229
        # A visual reordering must still open the saved identity in the clicked cell.
        page.jobs_table.sortItems(0,Qt.AscendingOrder);expected=pager.record_at(0)['ordinal'];assert expected==130
        selected=[]
        def loaded(path,task):selected.append(int(path));return pd.DataFrame({'selected_ordinal':[int(path)]}),{'task_id':task,'ordinal':int(path)}
        monkeypatch.setattr(page.store,'load',loaded);page.open_result(0);wait(page.worker)
        assert selected==[expected] and int(page.summary.item(0,0).text())==expected
        window.history_workspace.setCurrentWidget(window.extractions);window.extractions.refresh()
        app.processEvents();assert not window.extractions.setup.isExpanded() and window.extractions.table.height()>=140
        assert len(window.extractions.rows)==100
        handoff=[];window.extractions.paths_ready.connect(handoff.append);window.extractions.send.click()
        assert len(handoff[0])==200 and handoff[0][-1]=='199'
        window.history_workspace.setCurrentWidget(window.workflows);window.workflows.refresh();wf=window.workflows
        app.processEvents();assert not wf.setup.isExpanded() and wf.table.height()>=140
        assert wf.job_pager.packet['total']==430 and len(wf.job_pager.rows)==100 and wf.open_results.isEnabled()
        wf.view_mode.setCurrentIndex(1);assert wf.job_pager.packet['total']==300
        wf.job_pager.next.click();wf.job_pager.next.click();assert wf.job_pager.rows[0]['ordinal']==200
        wf.job_pager.cell_selected(99);assert json.loads(wf.details.toPlainText())['selected']['ordinal']==299
        assert 'explicit_metadata_fixture' in json.loads(wf.details.toPlainText())['selected']['spec']
    finally:window.close();app.processEvents()
