import json,time
from PySide6.QtWidgets import QApplication,QLineEdit
from indicator_lab.walk_forward_gui import WalkForwardPage
from indicator_lab.walk_forward import WalkForwardSpec,walk_forward_results
from indicator_lab.storage import load_bundle
from indicator_lab.domain import digest


def test_walk_forward_loss_worker_views_audit_and_replay_export(bundle,tmp_path):
    app=QApplication.instance() or QApplication([])
    from indicator_lab.gui import configure_application_font
    configure_application_font()
    horizons=QLineEdit('1,3');page=WalkForwardPage(horizons,tmp_path/'audit.sqlite3');page.resize(1280,820);page.show()
    try:
        data=load_bundle(bundle);forecast=walk_forward_results(data,[1,3],WalkForwardSpec(initial_train_rows=15,test_rows=5,minimum_train_samples=2))
        page.set_dataset(data,'buffer_0');page.show_result(forecast);loss=page.loss;page.workspace.setCurrentWidget(loss)
        loss.minimum.setValue(2);loss.min_blocks.setValue(2);loss.hac_lags.setValue(2);loss.blocks.setText('3');loss.replicates.setValue(99)
        loss.run.click();deadline=time.monotonic()+15
        while loss.busy() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
        assert loss.worker.wait(1000);app.processEvents()
        assert loss.result is not None,loss.status.text()
        assert loss.result['metadata']['family']['planned']==4
        for mode in ['Interval comparison','Block-length sensitivity','Bootstrap distribution']:
            loss.plot_type.setCurrentText(mode);loss.tabs.setCurrentIndex(2);app.processEvents();loss.canvas.draw()
        loss.export_to(tmp_path/'export')
        marker=json.loads((tmp_path/'export/COMPLETE').read_text())
        assert 'forecast_predictions.parquet' in marker['members']
        assert all(digest((tmp_path/'export'/name).read_bytes())==sha for name,sha in marker['members'].items())
        from indicator_lab.research_audit import ResearchAudit
        audit=ResearchAudit(tmp_path/'audit.sqlite3');run,trials=audit.detail(loss.result['metadata']['audit_run_id'])
        assert run['planned']==4 and len(trials)==4
    finally:
        if page.busy():page.cancel_work();loss.worker.wait(5000)
        page.close();app.processEvents()
