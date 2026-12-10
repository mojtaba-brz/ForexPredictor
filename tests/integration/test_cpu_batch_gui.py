import json,os,time
import pytest
from PySide6.QtWidgets import QApplication
from indicator_lab.gui import MainWindow


@pytest.mark.skipif(os.name!='nt',reason='Windows bounded-process integration')
def test_gui_runs_the_frozen_cpu_budget_from_a_background_thread(bundle,tmp_path):
    app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=tmp_path/'library.sqlite3');window.show()
    def wait(worker):
        deadline=time.monotonic()+20
        while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
        assert worker.wait(1000);app.processEvents()
    try:
        window.tabs.setCurrentIndex(9);window.history_workspace.setCurrentWidget(window.batch);page=window.batch
        page.execution.setExpanded(True);page.execution.mode.setCurrentIndex(1);page.execution.workers.setValue(min(2,os.cpu_count() or 1))
        page.paths.setPlainText(str(bundle));window.horizons.setText('1,3');page.plan.click();wait(page.worker)
        frozen=json.loads(page.store.recent()[0]['request'])['execution'];assert frozen['mode']=='process'
        page.execution.mode.setCurrentIndex(0)
        page.run_button.click();wait(page.worker)
        assert all(j['status']=='completed' for j in page.store.jobs(page.batch_id))
        with page.store.db() as db:
            ready=[json.loads(r[0]) for r in db.execute("SELECT detail FROM events WHERE batch=? AND event='cpu_worker_ready'",(page.batch_id,))]
            assert len(ready)==frozen['workers']
    finally:window.close();app.processEvents()
