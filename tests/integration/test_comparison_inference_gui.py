import json
import time

import pandas as pd
from PySide6.QtWidgets import QApplication

from indicator_lab.comparison import ComparisonSelection,ComparisonSpec,comparison_results
from indicator_lab.comparison_inference import ContrastSample,analyse_contrasts,METRICS
from indicator_lab.domain import digest
from indicator_lab.features import compile_expression
from indicator_lab.signals import SignalDefinition
from indicator_lab.statistics import ReliabilitySpec
from indicator_lab.storage import load_bundle


def test_comparison_uncertainty_worker_settings_plots_export_replay_and_audit(bundle,tmp_path):
    from indicator_lab.gui import MainWindow
    app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=tmp_path/'library.sqlite3');window.show()
    page=window.comparison;uncertainty=page.uncertainty
    def wait(worker):
        until=time.monotonic()+20
        while worker.isRunning() and time.monotonic()<until:app.processEvents();time.sleep(.01)
        assert worker.wait(1000);app.processEvents()
    try:
        data=load_bundle(bundle)
        first=ComparisonSelection(data,'Causal forecasts',signal=SignalDefinition.from_expressions(data.configuration_id,compile_expression('buffer_0>0'),compile_expression('buffer_0<0')))
        second=ComparisonSelection(data,'Always long',signal=SignalDefinition.from_expressions(data.configuration_id,compile_expression('True'),compile_expression('False')))
        comparison=comparison_results([first,second],[1,3],ComparisonSpec(minimum_support=2))
        page.show_result(comparison);window.tabs.setCurrentIndex(7);page.workspace.setCurrentWidget(uncertainty)
        uncertainty.minimum.setValue(2);uncertainty.min_blocks.setValue(2);uncertainty.hac_lags.setValue(1)
        uncertainty.blocks.setText('3,6');uncertainty.replicates.setValue(99)
        uncertainty.confidence.setCurrentIndex(uncertainty.confidence.findData(.99));uncertainty.alpha.setValue(.1)
        uncertainty.run.click();wait(uncertainty.worker)
        assert uncertainty.result is not None,uncertainty.status.text()
        result=uncertainty.result;metadata=result['metadata']
        assert metadata['family']['planned']==8 and metadata['specification']['confidence']==.99 and metadata['specification']['alpha']==.1
        assert uncertainty.table.rowCount()==8 and uncertainty.progress_bar.value()==100
        for metric in METRICS:
            uncertainty.plot_metric.setCurrentIndex(uncertainty.plot_metric.findData(metric))
            for mode in ['Interval comparison','Block-length sensitivity','Bootstrap distribution']:
                uncertainty.plot_type.setCurrentText(mode);uncertainty.tabs.setCurrentIndex(2);app.processEvents();uncertainty.canvas.draw()
        uncertainty.search.setText('not a real selection');assert uncertainty.table.rowCount()==0;uncertainty.search.clear()
        page.export_to(tmp_path/'export')
        members=json.loads((tmp_path/'export/COMPLETE').read_text())['members']
        assert 'uncertainty/COMPLETE' in members
        assert all(digest((tmp_path/'export'/name).read_bytes())==sha for name,sha in members.items())
        source=json.loads((tmp_path/'export/comparison.json').read_text())
        assert source['uncertainty_export']=={'status':'included','preview_id':metadata['preview_id']}
        saved_meta=json.loads((tmp_path/'export/uncertainty/reliability.json').read_text())
        saved_samples=pd.read_parquet(tmp_path/'export/uncertainty/samples.parquet')
        prepared=[]
        for definition in saved_meta['samples']:
            definition=dict(definition);sid=definition.pop('sample_id')
            sample=ContrastSample.from_frame(saved_samples.loc[saved_samples.sample_id.eq(sid)],definition)
            assert sample.sample_id==sid;prepared.append(sample)
        settings=dict(saved_meta['specification']);settings['block_lengths']=tuple(settings['block_lengths'])
        replay=analyse_contrasts(prepared,ReliabilitySpec(**settings))
        pd.testing.assert_frame_equal(replay['summary'],result['summary'])
        pd.testing.assert_frame_equal(replay['draws'],result['draws'])
        run,trials=window.preview_history.audit.detail(metadata['audit_run_id'])
        intent=json.loads(run['settings_json'])
        assert intent['family_plan']['family_id']==metadata['family']['family_id']
        assert len(trials)==8==run['planned']==run['valid']+run['empty']+run['excluded']
        # Invalid settings and cancelled attempts retain the previous successful snapshot.
        uncertainty.blocks.setText('3,3');uncertainty.run.click()
        assert uncertainty.result is result and 'unique' in uncertainty.status.text()
        uncertainty.blocks.setText('3,6');uncertainty.run.click();assert page.busy();page.cancel_work();wait(uncertainty.worker)
        assert uncertainty.result is result and window.preview_history.audit.recent()[0]['status']=='cancelled'
        # The parent close guard reaches the inference worker, never destroys a live QThread.
        uncertainty.run.click();assert page.busy();window.close();assert window.isVisible();wait(uncertainty.worker)
        assert window.preview_history.audit.recent()[0]['status']=='cancelled'
        # Different-market-only comparisons have no within-market pairs; failed preparation is recorded.
        comparison=dict(comparison);comparison['pairs']=comparison['pairs'].iloc[:0];uncertainty.set_comparison(comparison)
        uncertainty.run.click();wait(uncertainty.worker)
        assert uncertainty.result is result and window.preview_history.audit.recent()[0]['status']=='failed'
    finally:
        if uncertainty.busy():uncertainty.cancel_work();wait(uncertainty.worker)
        window.close();app.processEvents()


def test_opt_in_fixed_hac_sensitivity_is_audited_exported_and_replayable(bundle,tmp_path):
    from indicator_lab.comparison_inference_gui import ComparisonInferencePage
    from indicator_lab.hac_sensitivity import with_hac_sensitivity,METHOD,sensitivity_policy
    from indicator_lab.research_audit import ResearchAudit
    from PySide6.QtWidgets import QLineEdit
    app=QApplication.instance() or QApplication([])
    data=load_bundle(bundle)
    first=ComparisonSelection(data,'Causal forecasts',signal=SignalDefinition.from_expressions(data.configuration_id,compile_expression('buffer_0>0'),compile_expression('buffer_0<0')))
    second=ComparisonSelection(data,'Always long',signal=SignalDefinition.from_expressions(data.configuration_id,compile_expression('True'),compile_expression('False')))
    comparison=comparison_results([first,second],[1,3],ComparisonSpec(minimum_support=2))
    audit=tmp_path/'audit.sqlite3'
    page=ComparisonInferencePage(QLineEdit('1,3'),audit)
    def wait():
        until=time.monotonic()+20
        while page.worker.isRunning() and time.monotonic()<until:app.processEvents();time.sleep(.01)
        assert page.worker.wait(1000);app.processEvents()
    try:
        page.set_comparison(comparison);page.minimum.setValue(2);page.min_blocks.setValue(2)
        page.hac_lags.setValue(1);page.blocks.setText('3,6');page.replicates.setValue(99)
        assert not page.hac_sensitivity.isChecked()
        page.hac_sensitivity.setChecked(True);page.run.click();wait()
        assert page.result is not None,page.status.text()
        result=page.result;meta=result['metadata']
        assert meta['hac_sensitivity']['critical']==sensitivity_policy()['critical']
        assert meta['family']['planned']==8
        assert 'not a market confidence interval' in page.status.text()
        assert result['intervals'].method.eq(METHOD).sum()==8
        record,trials=ResearchAudit(audit).detail(meta['audit_run_id'])
        intent=json.loads(record['settings_json'])
        assert intent['hac_sensitivity']==sensitivity_policy()
        assert len(trials)==8 and all('sensitivity_scope' in row for row in trials)
        page.export_to(tmp_path/'sensitivity')
        exported=json.loads((tmp_path/'sensitivity/reliability.json').read_text())
        assert exported['hac_sensitivity']==meta['hac_sensitivity']
        members=json.loads((tmp_path/'sensitivity/COMPLETE').read_text())['members']
        assert all(digest((tmp_path/'sensitivity'/name).read_bytes())==sha for name,sha in members.items())
        frame=pd.read_parquet(tmp_path/'sensitivity/samples.parquet')
        samples=[]
        for definition in exported['samples']:
            definition=dict(definition);identity=definition.pop('sample_id')
            s=ContrastSample.from_frame(frame.loc[frame.sample_id.eq(identity)],definition)
            assert s.sample_id==identity;samples.append(s)
        settings=dict(exported['specification']);settings['block_lengths']=tuple(settings['block_lengths'])
        replay=with_hac_sensitivity(analyse_contrasts(samples,ReliabilitySpec(**settings)))
        pd.testing.assert_frame_equal(replay['summary'],result['summary'])
        pd.testing.assert_frame_equal(replay['intervals'],result['intervals'])
        assert replay['metadata']['preview_id']==meta['preview_id']
        page.hac_sensitivity.setChecked(False)
        assert page.result is result
        page.run.click();wait()
        assert 'hac_sensitivity' not in page.result['metadata']
        assert not page.result['intervals'].method.eq(METHOD).any()
    finally:
        if page.busy():page.cancel_work();wait()
        page.close();app.processEvents()
