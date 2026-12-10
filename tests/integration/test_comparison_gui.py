import json
import time

import pandas as pd
from PySide6.QtWidgets import QApplication,QInputDialog
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg

from indicator_lab.comparison import ComparisonSelection,ComparisonSpec,comparison_results
from indicator_lab.comparison_plots import COMPARISON_PLOTS,COMPARISON_METRICS,PAIR_METRICS,draw_comparison
from indicator_lab.domain import digest
from indicator_lab.features import FeatureDefinition,compile_expression
from indicator_lab.signals import SignalDefinition
from indicator_lab.storage import load_bundle,Dataset


def test_comparison_plot_types_respect_samples_and_undefined_pairs(bundle):
    data=load_bundle(bundle);positive=compile_expression('buffer_0 > 0');negative=compile_expression('buffer_0 < 0')
    first=ComparisonSelection(data,'Causal',signal=SignalDefinition.from_expressions(data.configuration_id,positive,negative))
    second=ComparisonSelection(data,'Opposite',signal=SignalDefinition.from_expressions(data.configuration_id,negative,positive))
    result=comparison_results([first,second],[1,5],ComparisonSpec(minimum_support=2,rank_metric='direction_accuracy',stability_window=8,stability_stride=2))
    figure=Figure(figsize=(8,5),layout='constrained');canvas=FigureCanvasAgg(figure)
    for mode in COMPARISON_PLOTS:draw_comparison(figure,result,mode,sample='both',metric='direction_accuracy');canvas.draw();assert figure.axes
    # Separate cohorts and all-empty horizons still render genuine N/A values.
    result=comparison_results([ComparisonSelection(data,'Buffer'),ComparisonSelection(data,'Negative feature',feature=FeatureDefinition.from_expression(data.configuration_id,compile_expression('-buffer_0')))],[1000],ComparisonSpec(minimum_support=2))
    for mode in COMPARISON_PLOTS:draw_comparison(figure,result,mode);canvas.draw()
    # Histogram edges must include the complete availability baseline, not just condition outcomes.
    bars=data.bars.copy();bars.loc[8,'close']*=.5;bars.loc[8,'low']=bars.loc[8,'close']-.0002
    shocked=Dataset(bars,data.manifest,data.diagnostics,'explicit-shock-distribution-fixture')
    a=ComparisonSelection(shocked,'Long states',signal=SignalDefinition.from_expressions(shocked.configuration_id,positive,negative),group='Long')
    b=ComparisonSelection(shocked,'Long events',signal=SignalDefinition.from_expressions(shocked.configuration_id,positive,negative,mode='event'),group='Long')
    result=comparison_results([a,b],[1],ComparisonSpec(minimum_support=2))
    draw_comparison(figure,result,'Conditional return histogram');canvas.draw()
    baseline=result['samples'].loc[lambda values:values.eligible_common,'forward_return_pct']
    low,high=figure.axes[0].get_xlim();assert low<=baseline.min() and high>=baseline.max()


def test_gui_comparison_pin_reference_filters_exports_and_audited_failures(bundle,tmp_path,monkeypatch):
    from indicator_lab.gui import MainWindow
    app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=tmp_path/'library.sqlite3');window.show()
    page=window.comparison
    def wait(worker):
        deadline=time.monotonic()+15
        while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
        assert worker.wait(1000);app.processEvents()
    try:
        window.load_path(bundle);wait(window.worker);window.tabs.setCurrentIndex(7)
        page.scope.setCurrentIndex(page.scope.findData('all'));page.minimum.setValue(2);page.stability_window.setValue(8);page.stability_stride.setValue(2)
        page.alias.setText('Raw buffer');page.add.click();assert len(page.selections)==1
        # A computed feature is pinned using its successful schema, not current editor text.
        window.signals.feature.setText('-buffer_0');window.signals.run_button.click();wait(window.signals.worker)
        window.signals.feature.setText('0');page.source_kind.setCurrentIndex(page.source_kind.findData('feature'));page.alias.setText('Opposite feature');page.add.click()
        assert len(page.selections)==2 and page.selections[1].feature.expression_json==FeatureDefinition.from_expression(window.signals.dataset.configuration_id,compile_expression('-buffer_0')).expression_json
        page.run.click();wait(page.worker)
        assert page.result is not None and page.table.rowCount()==20 and page.pair_table.rowCount()==5
        assert page.result['metadata']['specification']['rank_metric']=='pearson'
        for mode in COMPARISON_PLOTS:page.plot_type.setCurrentText(mode);page.tabs.setCurrentIndex(3);app.processEvents();page.canvas.draw()
        page.result_sample.setCurrentIndex(page.result_sample.findData('common'));assert page.table.rowCount()==10
        page.result_filter.setText('does not exist');assert page.table.rowCount()==0;page.result_filter.clear()
        page.export_to(tmp_path/'comparison-export');metadata=json.loads((tmp_path/'comparison-export/comparison.json').read_text())
        assert metadata['audit_run_id'] and len(metadata['selections'])==2
        members=json.loads((tmp_path/'comparison-export/COMPLETE').read_text())['members']
        assert all(digest((tmp_path/'comparison-export'/name).read_bytes())==expected for name,expected in members.items())
        assert len(pd.read_csv(tmp_path/'comparison-export/estimates.csv'))==20
        data_id=page.selections[0].dataset.dataset_id
        pd.testing.assert_frame_equal(pd.read_parquet(tmp_path/f'comparison-export/inputs/{data_id}/bars.parquet'),page.selections[0].dataset.bars)
        saved=page.result
        # Pinned snapshots survive loading the same dataset again.
        window.load_path(bundle);wait(window.worker);assert len(page.selections)==2 and page.result is saved
        page.selection_table.setCurrentCell(1,1);page.pin_reference();assert list(page.references.values())==[page.selections[1].selection_id]
        page.selection_table.item(1,0).setCheckState(__import__('PySide6').QtCore.Qt.Unchecked);page.run.click()
        assert page.result is saved and 'Include the pinned reference' in page.status.text()
        page.selection_table.item(1,0).setCheckState(__import__('PySide6').QtCore.Qt.Checked)
        window.horizons.setText('1,2,3,5,10');page.run.click();page.cancel_work();wait(page.worker)
        assert page.result is saved and window.preview_history.audit.recent()[0]['status']=='cancelled'
        # A valid trial plan with a runtime-invalid feature records the failed attempt.
        bad=FeatureDefinition.from_expression(page.dataset.configuration_id,compile_expression('buffer_99'))
        page.add_selection(ComparisonSelection(page.dataset,'Missing feature input',feature=bad));page.run.click();wait(page.worker)
        assert page.result is saved and window.preview_history.audit.recent()[0]['status']=='failed'
        page.selection_table.setCurrentCell(2,1);page.remove_selected()
        monkeypatch.setattr(QInputDialog,'getItem',lambda *args,**kwargs:('buffer_0',True))
        page.load_external(bundle);wait(page.worker)
        assert 'already pinned' in page.status.text() and len(page.selections)==2
    finally:
        if page.busy():page.cancel_work();wait(page.worker)
        window.close();app.processEvents()
