import json,time
import pandas as pd
import pytest
from PySide6.QtWidgets import QApplication,QLineEdit
from indicator_lab.walk_forward_gui import WalkForwardPage
from indicator_lab.walk_forward import WalkForwardSpec,walk_forward_results
from indicator_lab.storage import load_bundle
from indicator_lab.walk_forward_archive import load_walk_forward
from indicator_lab.domain import canonical_json,digest
from indicator_lab.validation import ValidationStore


def test_saved_run_gui_reopen_no_fit_replay_export_and_integrity(bundle,tmp_path,monkeypatch):
 app=QApplication.instance() or QApplication([]);horizons=QLineEdit('1,3');page=WalkForwardPage(horizons,tmp_path/'audit.sqlite3');page.resize(1280,820);page.show()
 try:
  data=load_bundle(bundle);result=walk_forward_results(data,[1,3],WalkForwardSpec(initial_train_rows=15,test_rows=5,minimum_train_samples=2))
  page.set_dataset(data,'buffer_0');page.show_result(result);page.export_to(tmp_path/'saved')
  def forbidden(*args,**kwargs):raise AssertionError('Saved-run reopening must not fit')
  monkeypatch.setattr('sklearn.linear_model.LogisticRegression.fit',forbidden)
  horizons.setText('10');page.load_saved(tmp_path/'saved');deadline=time.monotonic()+15
  while page.worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
  assert page.worker.wait(1000);app.processEvents()
  assert page.context.text().startswith('SAVED RUN'),page.status.text()
  assert page.dataset is None and not page.run.isEnabled() and horizons.text()=='10'
  assert page.initial_train.value()==15 and not page.initial_train.isEnabled()
  pd.testing.assert_frame_equal(page.result['predictions'],result['predictions'])
  page.export_to(tmp_path/'again');reopened=load_walk_forward(tmp_path/'again',tmp_path/'locks.sqlite3')
  pd.testing.assert_frame_equal(reopened['predictions'],result['predictions'])
  (tmp_path/'saved/metrics.parquet').write_bytes(b'corrupted')
  with pytest.raises(ValueError,match='checksum'):load_walk_forward(tmp_path/'saved',tmp_path/'locks.sqlite3')
  page.load_saved(tmp_path/'saved')
  assert page.worker.wait(10000);app.processEvents()
  assert page.result['metadata']['preview_id']==result['metadata']['preview_id']
 finally:page.close();app.processEvents()


def test_saved_run_cannot_bypass_active_final_lock_or_alter_replay(bundle,tmp_path):
 app=QApplication.instance() or QApplication([]);page=WalkForwardPage(QLineEdit('1'),tmp_path/'audit.sqlite3')
 try:
  data=load_bundle(bundle);result=walk_forward_results(data,[1],WalkForwardSpec(initial_train_rows=15,test_rows=5,minimum_train_samples=2))
  page.show_result(result);page.export_to(tmp_path/'saved')
  store=ValidationStore(tmp_path/'reserved.sqlite3');dates=data.bars.decision_timestamp
  store.reserve(data,bundle,int(dates.iloc[15]),int(dates.iloc[24]),int(dates.iloc[-1]),declaration='Synthetic import protection check')
  with pytest.raises(ValueError,match='Protected final'):load_walk_forward(tmp_path/'saved',store.path)
  marker=json.loads((tmp_path/'saved/COMPLETE').read_text());pred=pd.read_parquet(tmp_path/'saved/predictions.parquet');pred.loc[0,'model_p_1']=.123
  pred.to_parquet(tmp_path/'saved/predictions.parquet',index=False);marker['members']['predictions.parquet']=digest((tmp_path/'saved/predictions.parquet').read_bytes());(tmp_path/'saved/COMPLETE').write_bytes(canonical_json(marker))
  with pytest.raises(ValueError,match='replay'):load_walk_forward(tmp_path/'saved',tmp_path/'free.sqlite3')
 finally:page.close();app.processEvents()


def test_saved_run_rejects_missing_origins_with_valid_member_checksums(bundle,tmp_path):
 app=QApplication.instance() or QApplication([]);page=WalkForwardPage(QLineEdit('1'),tmp_path/'audit.sqlite3')
 try:
  result=walk_forward_results(load_bundle(bundle),[1],WalkForwardSpec(initial_train_rows=15,test_rows=5,minimum_train_samples=2))
  page.show_result(result);page.export_to(tmp_path/'saved')
  marker=json.loads((tmp_path/'saved/COMPLETE').read_text());pred=pd.read_parquet(tmp_path/'saved/predictions.parquet').iloc[1:]
  pred.to_parquet(tmp_path/'saved/predictions.parquet',index=False);marker['members']['predictions.parquet']=digest((tmp_path/'saved/predictions.parquet').read_bytes());(tmp_path/'saved/COMPLETE').write_bytes(canonical_json(marker))
  with pytest.raises(ValueError,match='origins'):load_walk_forward(tmp_path/'saved',tmp_path/'locks.sqlite3')
  extra=result['predictions'].iloc[[-1]].copy();extra['fold_id']=999;extra['source_row']+=1;extra['decision_timestamp']+=3600
  pd.concat([result['predictions'],extra],ignore_index=True).to_parquet(tmp_path/'saved/predictions.parquet',index=False)
  marker['members']['predictions.parquet']=digest((tmp_path/'saved/predictions.parquet').read_bytes());(tmp_path/'saved/COMPLETE').write_bytes(canonical_json(marker))
  with pytest.raises(ValueError,match='unplanned'):load_walk_forward(tmp_path/'saved',tmp_path/'locks.sqlite3')
 finally:page.close();app.processEvents()


def test_new_dataset_wins_over_a_delayed_saved_run(bundle,tmp_path,monkeypatch):
 import threading
 app=QApplication.instance() or QApplication([]);page=WalkForwardPage(QLineEdit('1'),tmp_path/'audit.sqlite3');ready=threading.Event();release=threading.Event()
 data=load_bundle(bundle);result=walk_forward_results(data,[1],WalkForwardSpec(initial_train_rows=15,test_rows=5,minimum_train_samples=2))
 def delayed(*args,**kwargs):ready.set();assert release.wait(5);return result
 monkeypatch.setattr('indicator_lab.walk_forward_archive.load_walk_forward',delayed)
 try:
  page.load_saved(tmp_path/'saved');assert ready.wait(5)
  page.set_dataset(data,'buffer_0');release.set();assert page.worker.wait(10000);app.processEvents()
  assert page.dataset is data and page.result is None and page.run.isEnabled()
 finally:release.set();page.worker.wait(10000);page.close();app.processEvents()
