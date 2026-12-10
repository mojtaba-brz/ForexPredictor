import json,time
import numpy as np
import pandas as pd
import pytest
from PySide6.QtWidgets import QApplication
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg

from indicator_lab.normalization import NormalizationSpec,BinningSpec
from indicator_lab.relationships import relationship_results,correlation_diagnostics
from indicator_lab.relationship_plots import PLOTS,draw_relationship
from indicator_lab.storage import load_bundle


def test_paired_samples_discovery_purging_empty_bins_and_reference_diagnostics(bundle):
    dataset=load_bundle(bundle)
    frame,bins,meta=relationship_results(dataset,[1,5],discovery_rows=20,scope='discovery')
    for h in [1,5]:
        rows=frame[frame.horizon.eq(h)];eligible=rows[rows.eligible]
        assert eligible.endpoint_timestamp.le(dataset.bars.bar_open_timestamp.iloc[19]).all()
        assert bins[bins.horizon.eq(h)].n.sum()==len(eligible)
        diagnostic=next(v for v in meta['correlations'] if v['horizon']==h)
        assert diagnostic['n']==len(eligible)
        assert eligible.normalized_feature.corr(eligible.forward_return_pct)==pytest.approx(diagnostic['pearson'])
    assert any(bins.n==0) and len(frame)==72
    coefficients=correlation_diagnostics([1,2,3],[3,2,1])
    assert coefficients['pearson']==pytest.approx(-1) and coefficients['spearman']==pytest.approx(-1) and coefficients['kendall_tau_b']==pytest.approx(-1)
    assert coefficients['mutual_information_nats'] is None
    assert correlation_diagnostics([1,1,1],[1,2,3])['pearson'] is None


def test_all_plot_types_use_the_same_untrimmed_pairs(bundle):
    result=relationship_results(load_bundle(bundle),[1],discovery_rows=20,scope='all')
    for mode in PLOTS:
        figure=Figure(figsize=(7,4),layout='constrained');canvas=FigureCanvasAgg(figure)
        draw_relationship(figure,result,1,mode);canvas.draw()
        assert figure.axes and figure.axes[0].get_title().endswith(f"N={result[0].eligible.sum()}")
    draw_relationship(figure,result,1,'Bin mean / median',selected_bin=1)
    assert figure.axes[0].get_title().endswith(f"N={result[0].eligible.sum()}")


def test_gui_relationships_calculate_plot_and_export(bundle,tmp_path):
    from indicator_lab.gui import MainWindow
    app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=tmp_path/'library.sqlite3');window.show()
    def wait(worker):
        deadline=time.monotonic()+15
        while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
        assert worker.wait(1000);app.processEvents()
    window.load_path(bundle);wait(window.worker);window.tabs.setCurrentIndex(4);page=window.relationships
    page.method.setCurrentIndex(page.method.findData('rolling_zscore'));page.window.setValue(3);page.minimum.setValue(2)
    page.compute();wait(page.worker)
    assert page.result is not None and page.table.rowCount()==35
    for mode in PLOTS:page.plot_type.setCurrentText(mode);app.processEvents()
    page.export_to(tmp_path/'relations')
    metadata=json.loads((tmp_path/'relations/relationships.json').read_text())
    assert metadata['normalization']['specification']['method']=='rolling_zscore'
    assert metadata['discovery_rows']==21 and metadata['scope']=='post_discovery'
    assert (tmp_path/'relations/plot.svg').stat().st_size>1000
    saved=page.result;page.source.setCurrentIndex(1);page.compute()
    assert page.result is saved and 'Compute a feature' in page.status.text()
    window.close();app.processEvents()
