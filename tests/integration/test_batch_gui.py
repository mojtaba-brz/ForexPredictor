import time
import pytest
from PySide6.QtWidgets import QApplication
from indicator_lab.gui import MainWindow


@pytest.mark.parametrize('with_rules',[False,True])
def test_gui_discovery_batch_plan_run_cache_and_reload(bundle,tmp_path,with_rules):
 app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=tmp_path/'library.sqlite3');window.show()
 def wait(worker):
  deadline=time.monotonic()+15
  while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
  assert worker.wait(1000);app.processEvents()
 try:
  window.tabs.setCurrentIndex(9);window.history_workspace.setCurrentWidget(window.batch);page=window.batch
  if with_rules:
   page.rule_section.setExpanded(True);page.rule_mode.setCurrentText('event');page.add_rule.click();assert page.rule_list.count()==1
  page.paths.setPlainText(str(bundle));window.horizons.setText('1,3');page.plan.click();wait(page.worker)
  assert len(page.store.jobs(page.batch_id))==2
  page.run_button.click();wait(page.worker)
  assert all(job['status']=='completed' for job in page.store.jobs(page.batch_id))
  page.open_result(0);wait(page.worker);assert page.summary.rowCount()==(5 if with_rules else 1)
  first=page.batch_id;page.plan.click();wait(page.worker);assert page.batch_id!=first
  page.run_button.click();wait(page.worker)
  assert all(job['status']=='cached' for job in page.store.jobs(page.batch_id))
  page.refresh();assert page.jobs_table.rowCount()==2
 finally:
  window.close();app.processEvents()
