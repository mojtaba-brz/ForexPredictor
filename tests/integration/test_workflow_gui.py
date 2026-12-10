import importlib.util,json,time
from pathlib import Path
from PySide6.QtWidgets import QApplication
from indicator_lab.gui import MainWindow

spec=importlib.util.spec_from_file_location('workflow_gui_helpers',Path(__file__).parents[1]/'unit/test_extraction_batches.py')
helpers=importlib.util.module_from_spec(spec);spec.loader.exec_module(helpers)


def test_combined_gui_registers_runs_and_opens_exact_discovery_plan(indicator_catalog,native_time_bundle,tmp_path,monkeypatch):
    extractions,parameter,terminal,reference,buffers,template=helpers.setup(indicator_catalog,native_time_bundle,tmp_path)
    key=extractions.plan(parameter,terminal,reference,buffers,['EURUSD'],['H1'],10000,136000,warmup_rows=0,buffer_declaration='Explicit synthetic profile')
    app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=extractions.library)
    window.resize(1280,820);window.show();page=window.workflows
    def wait(worker):
        deadline=time.monotonic()+15
        while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
        assert worker.wait(1000);app.processEvents()
    try:
        window.tabs.setCurrentIndex(9);window.history_workspace.setCurrentWidget(page);app.processEvents()
        assert page.extraction_plans.currentData()==key
        window.horizons.setText('1,3');window.batch.budget.setValue(4)
        page.register.click();wait(page.worker)
        workflow=page.workflow_id;assert len(page.store.trials(workflow))==4
        assert '2 extractions + 4 discovery jobs' in page.plan_summary.text()
        # Editing the setup after registration cannot change the saved workflow.
        window.horizons.setText('10');window.batch.budget.setValue(1)
        original=window.extractions.store.run;attempts=[]
        def observer(root,job_id,timeout,**kwargs):
            attempts.append(job_id)
            request=extractions.request({'request':json.loads((root/'jobs'/job_id/'request.json').read_text())},job_id)
            helpers.deliver_snapshot(root,request,reference,template);return {'state':'complete'}
        monkeypatch.setattr(window.extractions.store,'run',lambda key,**kwargs:original(key,observe=observer,**kwargs))
        page.run_button.click();wait(page.worker)
        assert page.store.get(workflow)['status']=='completed' and len(attempts)==2
        assert page.progress_bar.value()==page.progress_bar.maximum()==6 and page.open_results.isEnabled()
        assert window.width()==1280 and window.height()==820
        page.open_results.click();app.processEvents()
        assert window.history_workspace.currentWidget() is window.batch
        assert window.batch.batch_id==page.store.get(workflow)['discovery_id'] and len(window.batch.rows)==4
        window.history_workspace.setCurrentWidget(page);app.processEvents();page.run_button.click();wait(page.worker)
        assert len(attempts)==2 and len(window.batch.store.recent())==1
    finally:window.close();app.processEvents()
