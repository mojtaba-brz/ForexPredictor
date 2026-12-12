import time
import numpy as np
import pandas as pd
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from indicator_lab import recovered_results
from indicator_lab.recovered_campaigns_gui import ArchivedResultDialog


def wait_for(app, condition, timeout=8):
    deadline=time.monotonic()+timeout
    while not condition() and time.monotonic()<deadline:
        app.processEvents()
        time.sleep(.01)
    assert condition()


def test_archived_result_loads_verified_targets_without_blocking_ui(monkeypatch):
    app=QApplication.instance() or QApplication([])
    summary=pd.DataFrame({'effect':[.2]})
    targets=pd.DataFrame({'return_pct_h1':[.1,.2],
                          'endpoint_time_h1':[1700000000,1700003600]})
    metadata={'source_manifest':{'synthetic':False,'clock_semantics':'UTC',
                                 'provenance':{'utc_mapping_verified':True}}}
    calls=[]
    def load(*args,include_targets=False,include_identity=False):
        calls.append((include_targets,include_identity))
        time.sleep(.15)
        return ('Verified', (summary,metadata,targets,'identity') if include_targets
                else (summary,metadata,'identity'))
    monkeypatch.setattr(recovered_results,'archived_case_result',load)
    dialog=ArchivedResultDialog('folder','campaign','stage',0)
    dialog.show()
    fired=[];QTimer.singleShot(20,lambda:fired.append(True))
    wait_for(app,lambda:bool(fired))
    assert dialog.worker is not None and dialog.worker.isRunning()
    wait_for(app,lambda:dialog.worker is None)
    assert dialog.tabs.count()==1 and dialog.load_targets.isEnabled()
    dialog.load_targets.click()
    wait_for(app,lambda:dialog.worker is None)
    assert dialog.tabs.count()==2 and dialog.target_loaded
    assert calls==[(False,True),(True,True)]
    chart=dialog.tabs.currentWidget().findChild(__import__('indicator_lab.archived_chart',fromlist=['ArchivedTargetsChart']).ArchivedTargetsChart)
    assert chart.axis_mode=='utc'
    dialog.close();app.processEvents()


def test_archived_result_refuses_changed_identity_and_reports_corruption(monkeypatch):
    app=QApplication.instance() or QApplication([])
    summary=pd.DataFrame({'n':[1]});targets=pd.DataFrame({'return_pct_h1':[.1]})
    def changed(*args,include_targets=False,include_identity=False):
        return ('Verified',(summary,{},targets,'changed') if include_targets else (summary,{},'original'))
    monkeypatch.setattr(recovered_results,'archived_case_result',changed)
    dialog=ArchivedResultDialog('folder','campaign','stage',0);dialog.show()
    wait_for(app,lambda:dialog.worker is None)
    dialog.load_targets.click();wait_for(app,lambda:dialog.worker is None)
    assert dialog.tabs.count()==1 and 'changed' in dialog.status.text().lower()
    dialog.close();app.processEvents()
    def corrupt(*args,**kwargs):raise ValueError('checksum mismatch')
    monkeypatch.setattr(recovered_results,'archived_case_result',corrupt)
    dialog=ArchivedResultDialog('folder','campaign','stage',0);dialog.show()
    wait_for(app,lambda:dialog.worker is None)
    assert 'checksum mismatch' in dialog.status.text()
    assert dialog.tabs.count()==0 and not dialog.load_targets.isEnabled()
    dialog.close();app.processEvents()


def test_archived_result_defers_close_until_verification_finishes(monkeypatch):
    app=QApplication.instance() or QApplication([])
    def slow(*args,**kwargs):
        time.sleep(.15)
        return ('Unavailable',None)
    monkeypatch.setattr(recovered_results,'archived_case_result',slow)
    dialog=ArchivedResultDialog('folder','campaign','stage',0);dialog.show()
    assert dialog.worker.isRunning()
    dialog.reject()
    assert dialog.close_requested
    wait_for(app,lambda:dialog.worker is None)
    assert not dialog.isVisible()
    app.processEvents()
