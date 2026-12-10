import json
import time

import numpy as np
import pandas as pd
from PySide6.QtWidgets import QApplication

from indicator_lab.domain import digest
from indicator_lab.walk_forward import replay_predictions
from indicator_lab.walk_forward_plots import PLOTS


def test_gui_walk_forward_windows_plots_export_replay_failures_and_cancel(bundle,tmp_path):
    from indicator_lab.gui import MainWindow
    app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=tmp_path/'library.sqlite3');window.resize(1450,950);window.show();page=window.walk_forward
    def wait(worker):
        deadline=time.monotonic()+25
        while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
        assert worker.wait(1000);app.processEvents()
    try:
        window.load_path(bundle);wait(window.worker);window.tabs.setCurrentIndex(6);window.reliability_workspace.setCurrentWidget(page)
        window.horizons.setText('1,3');page.initial_train.setValue(15);page.train_window.setValue(10);page.test_rows.setValue(5);page.support.setValue(2);page.embargo.setValue(2)
        page.method.setCurrentIndex(page.method.findData('discovery_minmax'));page.window_mode.setCurrentIndex(page.window_mode.findData('rolling'))
        page.run.click();wait(page.worker)
        assert page.result is not None,page.status.text()
        result=page.result;metadata=result['metadata'];assert len(result['folds'])==8 and page.progress_bar.value()==100
        assert page.tables['aggregate'].rowCount()==6 and metadata['walk_spec']['window']=='rolling'
        for mode in PLOTS:page.plot_type.setCurrentText(mode);page.tabs.setCurrentIndex(4);app.processEvents();page.canvas.draw();assert page.canvas.height()>180
        page.metric_choice.setCurrentIndex(page.metric_choice.findData('roc_auc_up'));page.plot_type.setCurrentText('Cumulative loss improvement')
        assert page.metric_choice.currentData()=='brier'
        page.plot_fold.setCurrentIndex(page.plot_fold.findData(0));page.plot_type.setCurrentText('Calibration');page.canvas.draw()
        page.search.setText('not a real fold');assert page.tables['aggregate'].rowCount()==0;page.search.clear()
        page.export_to(tmp_path/'walk-export');folder=tmp_path/'walk-export';complete=json.loads((folder/'COMPLETE').read_text())
        assert all(digest((folder/name).read_bytes())==sha for name,sha in complete['members'].items())
        exported={'metadata':json.loads((folder/'walk-forward.json').read_text()),'predictions':pd.read_parquet(folder/'predictions.parquet'),'fold_inputs':pd.read_parquet(folder/'fold_inputs.parquet')}
        replay=replay_predictions(exported).sort_values(['fold_id','horizon','source_row']);expected=exported['predictions'].sort_values(['fold_id','horizon','source_row'])
        columns=[key for key in replay if '_p_' in key];np.testing.assert_allclose(replay[columns],expected[columns],equal_nan=True,atol=1e-12)
        run,trials=window.preview_history.audit.detail(metadata['audit_run_id'])
        assert run['planned']==8==run['valid']+run['empty']+run['excluded']==len(trials)
        assert json.loads(run['settings_json'])['planning_state']=='Fold/horizon plan bound before fitting'
        # Changed settings do not rewrite retained fits or exports.
        page.source.setCurrentIndex(page.source.findData(True));page.run.click();assert page.result is result and 'Compute the selected feature' in page.status.text()
        page.source.setCurrentIndex(0);page.run.click();page.cancel_work();wait(page.worker)
        assert page.result is result and window.preview_history.audit.recent()[0]['status']=='cancelled'
        page.initial_train.setValue(35);page.run.click();wait(page.worker)
        assert page.result is result and window.preview_history.audit.recent()[0]['status']=='failed'
        page.initial_train.setValue(15);page.iterations.setValue(1);page.run.click();wait(page.worker)
        assert page.result['folds'].status.eq('not_converged').all()
        window.horizons.setText('100');page.run.click();wait(page.worker)
        assert page.result['metrics'].n.eq(0).all()
        for mode in PLOTS:page.plot_type.setCurrentText(mode);page.canvas.draw()
        page.export_to(tmp_path/'empty-export')
    finally:
        if page.busy():page.cancel_work();wait(page.worker)
        window.close();app.processEvents()


def test_protected_research_prefix_and_close_guard_apply_to_walk_forward(bundle,tmp_path):
    from indicator_lab.gui import MainWindow
    from indicator_lab.validation import ValidationStore
    from indicator_lab.storage import load_bundle
    app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=tmp_path/'library.sqlite3');window.show()
    data=load_bundle(bundle);store=ValidationStore(window.locks_path)
    store.reserve(data,bundle,int(data.bars.decision_timestamp.iloc[15]),int(data.bars.decision_timestamp.iloc[24]),
        int(data.bars.decision_timestamp.iloc[-1]),declaration='Synthetic protected walk-forward preview')
    def wait(worker):
        deadline=time.monotonic()+20
        while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
        assert worker.wait(1000);app.processEvents()
    try:
        window.load_path(bundle);wait(window.worker);page=window.walk_forward
        assert len(page.dataset.bars)==25
        page.initial_train.setValue(15);page.test_rows.setValue(5);page.support.setValue(2);page.run.click()
        window.close();assert window.isVisible();wait(page.worker)
        assert window.preview_history.audit.recent()[0]['status']=='cancelled'
    finally:
        if window.walk_forward.busy():window.walk_forward.cancel_work();wait(window.walk_forward.worker)
        window.close();app.processEvents()
