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


def test_old_discovery_batch_history_and_workflow_handoff(tmp_path,monkeypatch):
 app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=tmp_path/'library.sqlite3')
 page=window.batch
 try:
  # Metadata-only test records: no scientific jobs are executed.
  old='a'*32
  with page.store.db() as db:
   db.execute('INSERT INTO batches VALUES(?,?,?,?,?)',(old,'2026-01-01','completed','{}',None))
   db.executemany('INSERT INTO batches VALUES(?,?,?,?,?)',[
    (f'{i:032x}','2026-12-10','failed','{}',None) for i in range(101)])
  def forbidden(*args,**kwargs):raise AssertionError('Do not load truncated full definitions')
  monkeypatch.setattr(page.store,'recent',forbidden)
  page.refresh()
  assert page.saved.count()==100 and page.history_count.text()=='102 batches | 1/2'
  page.history_next.click()
  assert page.saved.count()==2 and page.history_page==1
  page.saved.setCurrentIndex(page.saved.findData(old))
  page.refresh()
  assert page.batch_id==old and page.history_page==1
  page.history_search.setText('failed');page.search_history()
  assert page.saved.findData(old)==-1 and page.batch_id!=old
  window.open_workflow_discovery(old);app.processEvents()
  assert page.batch_id==old and page.history_query=='' and page.history_page==1
  page.history_search.setText('absent');page.search_history()
  assert page.batch_id is None and not page.run_button.isEnabled()
  page.history_search.setText(old);page.search_history()
  assert page.batch_id==old
  page.history_search.setText('completed');page.search_history()
  with page.store.db() as db:db.execute("UPDATE batches SET status='failed' WHERE id=?",(old,))
  page.refresh()
  assert page.batch_id==old and page.history_query==''
 finally:window.close();app.processEvents()
