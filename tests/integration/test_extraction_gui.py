import importlib.util,json,time
from pathlib import Path
from PySide6.QtWidgets import QApplication
from indicator_lab.gui import MainWindow
from indicator_lab.configurations import ConfiguredExtractionRequest
from indicator_lab.bridge import submit,terminal_identity,terminal_mailbox

spec=importlib.util.spec_from_file_location('extraction_test_helpers',Path(__file__).parents[1]/'unit/test_extraction_batches.py');helpers=importlib.util.module_from_spec(spec);spec.loader.exec_module(helpers)


def test_gui_parameter_extraction_to_discovery_handoff(indicator_catalog,native_time_bundle,tmp_path,monkeypatch):
 _,parameter,terminal,reference,buffers,template=helpers.setup(indicator_catalog,native_time_bundle,tmp_path)
 library=indicator_catalog[1];library.save_configuration(parameter.configuration,'synthetic base');library.save_research_definition('parameter_plan',parameter.to_dict(),'two periods')
 request=ConfiguredExtractionRequest('e'*32,terminal_identity(terminal),'EURUSD','H1',10000,136000,parameter.configuration,buffers,0)
 folder=submit(terminal_mailbox(terminal),request);helpers.deliver_snapshot(terminal_mailbox(terminal),request,reference,template)
 app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=library.path);window.show();page=window.extractions
 def wait(worker):
  deadline=time.monotonic()+15
  while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
  assert worker.wait(1000);app.processEvents()
 try:
  window.tabs.setCurrentIndex(9);window.history_workspace.setCurrentWidget(page)
  assert not page.start.isEnabled() and not page.stop.isEnabled()
  page.read_reference(folder);wait(page.worker);assert page.saved_parameters.count()==1
  assert page.start.isEnabled() and page.stop.isEnabled()
  page.use_saved();assert page.parameter_plan is not None
  page.read_reference(folder);wait(page.worker);assert page.parameter_plan is None
  page.use_saved()
  page.plan_extractions();assert page.plan_id is None and 'Confirm' in page.status.text()
  page.invariant.setChecked(True);page.budget.setValue(1);page.plan_extractions();wait(page.worker)
  assert page.plan_status=='rejected' and not page.run_button.isEnabled()
  page.budget.setValue(100)
  page.invariant.setChecked(True);page.plan_extractions();wait(page.worker);assert len(page.store.jobs(page.plan_id))==2
  original=page.store.run
  def observer(root,job_id,timeout,**kwargs):
   raw=json.loads((root/'jobs'/job_id/'request.json').read_text());native=page.store.request({'request':raw},job_id)
   helpers.deliver_snapshot(root,native,reference,template);return {'state':'complete'}
  monkeypatch.setattr(page.store,'run',lambda key,**kwargs:original(key,observe=observer,**kwargs))
  page.run_button.click();wait(page.worker);assert all(r['status']=='completed' for r in page.rows)
  page.send.click();assert window.history_workspace.currentWidget() is window.batch
  assert len(window.batch.paths.toPlainText().splitlines())==2
  window.batch.plan.click();wait(window.batch.worker);assert len(window.batch.store.jobs(window.batch.batch_id))==10
 finally:window.close();app.processEvents()
