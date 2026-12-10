import json
import time

import numpy as np
import pandas as pd
from PySide6.QtWidgets import QApplication

from indicator_lab.domain import digest
from indicator_lab.classification import probabilities_from_state


def test_gui_chronological_forecast_plots_export_and_invalid_states(bundle,tmp_path):
    from indicator_lab.gui import MainWindow
    app=QApplication.instance() or QApplication([])
    window=MainWindow(library_database=tmp_path/'library.sqlite3');window.show()
    def wait(worker):
        deadline=time.monotonic()+15
        while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
        assert worker.wait(1000);app.processEvents()
    try:
        window.load_path(bundle);wait(window.worker)
        owner=window.relationships;page=owner.forecast
        window.tabs.setCurrentIndex(4);owner.tabs.setCurrentWidget(page)
        owner.method.setCurrentIndex(owner.method.findData('discovery_minmax'))
        page.embargo.setValue(2);page.run.click();wait(page.worker)
        assert page.result is not None and page.metrics.rowCount()==10
        metadata=page.result['metadata'];predictions=page.result['predictions']
        assert metadata['model_spec']['embargo_rows']==2
        for horizon in metadata['horizons']:
            rows=predictions[predictions.horizon.eq(horizon)]
            assert not rows.iloc[:23].eligible_validation.any()
            assert rows.loc[~rows.validation_scope,'model_p_1'].isna().all()
            assert rows.loc[rows.eligible_train,'endpoint_close_timestamp'].le(metadata['training_end_decision_timestamp']).all()
        for mode in ['ROC','Calibration','Validation probabilities','Confusion matrix']:
            page.plot_type.setCurrentText(mode);app.processEvents();page.canvas.draw()
            assert page.figure.axes
        page.which_class.setCurrentIndex(page.which_class.findData(0));page.plot_type.setCurrentText('ROC');page.canvas.draw()
        assert any('N/A' in text.get_text() for text in page.figure.axes[0].texts)
        destination=tmp_path/'forecast';page.export_to(destination)
        exported=json.loads((destination/'models.json').read_text())
        complete=json.loads((destination/'COMPLETE').read_text())
        assert exported['preview_id']==metadata['preview_id']
        assert all(digest((destination/name).read_bytes())==expected for name,expected in complete['members'].items())
        values=pd.read_parquet(destination/'inputs.parquet').set_index('bar_open_timestamp')
        rows=pd.read_parquet(destination/'predictions.parquet').query('horizon==1 and eligible_validation')
        state=exported['models']['1']
        replay=probabilities_from_state(values.loc[rows.bar_open_timestamp,exported['feature_names']],state)
        np.testing.assert_allclose(replay[:,1],rows.model_p_1,atol=1e-14,rtol=0)
        saved=page.result;owner.source.setCurrentIndex(1);page.run.click()
        assert page.result is saved and 'Compute the selected feature' in page.status.text()
        owner.source.setCurrentIndex(0)
        page.iterations.setValue(1);page.run.click();wait(page.worker)
        assert page.result['metadata']['models']['1']['status']=='not_converged'
        assert page.result['predictions'].model_p_1.isna().all()
        assert 'Unfitted/invalid' in page.status.text()
        # All-empty outcomes must still allow every view/export without Qt exceptions.
        owner.horizons.setText('100');page.run.click();wait(page.worker)
        assert page.result['metrics'].n.eq(0).all()
        assert list(page.result['classes'].columns)[:3]==['horizon','source','class']
        for mode in ['ROC','Calibration','Validation probabilities','Confusion matrix']:
            page.plot_type.setCurrentText(mode);page.canvas.draw()
        page.export_to(tmp_path/'empty-forecast')
    finally:
        if page.busy():page.cancel_work();wait(page.worker)
        window.close();app.processEvents()
