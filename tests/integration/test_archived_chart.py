import numpy as np
import pandas as pd
from PySide6.QtWidgets import QApplication

from indicator_lab.archived_chart import ArchivedSummaryChart


def test_archived_chart_saved_rows_and_missing_values():
    app = QApplication.instance() or QApplication([])
    summary = pd.DataFrame({"label": ["a", "b", "c"], "count": [1, 2, 3],
                            "effect": [0.1, np.nan, -0.3]})
    original = summary.copy(deep=True)
    chart = ArchivedSummaryChart(summary)
    assert chart.field.count() == 2
    chart.field.setCurrentIndex(1)
    offsets = chart.axes.collections[0].get_offsets()
    np.testing.assert_allclose(offsets, [[0, 0.1], [2, -0.3]])
    pd.testing.assert_frame_equal(summary, original)
    chart.close()
    app.processEvents()


def test_archived_chart_pages_and_point_inspection():
    from matplotlib.backend_bases import MouseEvent
    app = QApplication.instance() or QApplication([])
    summary = pd.DataFrame({'value': np.arange(1002, dtype=float)})
    summary.loc[1000, 'value'] = np.nan
    chart = ArchivedSummaryChart(summary)
    chart.show()
    chart.canvas.draw()
    pages = []
    chart.pageChanged.connect(lambda start, end: pages.append((start, end)))
    assert chart.next.isEnabled()
    chart.next.click()
    assert pages[-1] == (1000, 1002)
    assert chart.page_label.text() == 'Rows 1001 to 1002 of 1002'
    np.testing.assert_allclose(chart.axes.collections[0].get_offsets(), [[1001, 1001]])
    chart.canvas.draw()
    x, y = chart.axes.transData.transform((1001, 1001))
    chart.inspect_point(MouseEvent('motion_notify_event', chart.canvas, x, y))
    assert chart.annotation.get_visible()
    assert 'Row 1001' in chart.annotation.get_text()
    chart.previous.click()
    assert chart.page == 0
    assert not chart.previous.isEnabled()
    chart.close()
    app.processEvents()


def test_archived_target_chart_uses_verified_endpoint_and_omits_missing():
    import matplotlib.dates as mdates
    from indicator_lab.archived_chart import ArchivedTargetsChart
    app = QApplication.instance() or QApplication([])
    targets = pd.DataFrame({'return_pct_h1': [.1, -.2, np.nan],
                            'endpoint_time_h1': [1700000000, 1700003600, np.nan]})
    metadata = {'source_manifest': {'synthetic': False, 'clock_semantics': 'UTC',
                                    'provenance': {'utc_mapping_verified': True}}}
    chart = ArchivedTargetsChart(targets, metadata)
    assert chart.axis_mode == 'utc'
    assert chart.axes.get_xlabel() == 'Target endpoint bar open (UTC)'
    assert chart.axes.get_ylabel() == 'return_pct_h1 (%)'
    assert chart.field.count() == 1
    offsets = chart.axes.collections[0].get_offsets()
    assert len(offsets) == 2
    assert abs(mdates.num2date(offsets[0, 0]).timestamp() - 1700000000) < .001
    chart.close(); app.processEvents()


def test_archived_target_chart_does_not_infer_utc_or_ambiguous_time():
    from indicator_lab.archived_chart import ArchivedTargetsChart
    app = QApplication.instance() or QApplication([])
    targets = pd.DataFrame({'return_pct_h1': [.1, -.2, .3],
                            'endpoint_time_h1': [1700000000, 1700003600, 1700007200]})
    chart = ArchivedTargetsChart(targets, {'source_manifest': {'synthetic': False,
        'clock_semantics': 'broker server time', 'provenance': {'utc_mapping_verified': False}}})
    assert chart.axis_mode == 'source' and 'UTC unverified' in chart.axes.get_xlabel()
    np.testing.assert_allclose(chart.axes.collections[0].get_offsets()[:, 0], targets.endpoint_time_h1)
    chart.close()
    targets.loc[2, 'endpoint_time_h1'] = targets.loc[1, 'endpoint_time_h1']
    chart = ArchivedTargetsChart(targets, {'source_manifest': {'synthetic': False,
        'clock_semantics': 'UTC', 'provenance': {'utc_mapping_verified': True}}})
    assert chart.axis_mode == 'row' and 'not timestamps' in chart.note.text()
    np.testing.assert_allclose(chart.axes.collections[0].get_offsets()[:, 0], [0, 1, 2])
    chart.close(); app.processEvents()


def test_archived_target_chart_never_treats_synthetic_or_ambiguous_claim_as_utc():
    from indicator_lab.archived_chart import ArchivedTargetsChart
    app = QApplication.instance() or QApplication([])
    targets = pd.DataFrame({'return_pct_h1': [1.], 'endpoint_time_h1': [1700000000]})
    for manifest in ({'synthetic': True, 'clock_semantics': 'UTC', 'provenance': {'utc_mapping_verified': True}},
                     {'synthetic': False, 'clock_semantics': 'broker source clock', 'provenance': {'utc_mapping_verified': True}},
                     {'synthetic': False, 'clock_semantics': 'UTC', 'provenance': {}}):
        chart = ArchivedTargetsChart(targets, {'source_manifest': manifest})
        assert chart.axis_mode == 'source'
        chart.close()
    app.processEvents()


def test_archived_target_chart_pages_and_toolbar_reset():
    from indicator_lab.archived_chart import ArchivedTargetsChart
    app = QApplication.instance() or QApplication([])
    targets = pd.DataFrame({'return_pct_h1': np.arange(1002, dtype=float),
                            'endpoint_time_h1': 1700000000 + np.arange(1002) * 3600})
    chart = ArchivedTargetsChart(targets, {})
    chart.show();chart.canvas.draw()
    initial = chart.axes.get_xlim()
    chart.toolbar.push_current()
    chart.axes.set_xlim(initial[0] + 10000, initial[1] - 10000)
    chart.toolbar.home()
    np.testing.assert_allclose(chart.axes.get_xlim(), initial)
    chart.next.click();chart.canvas.draw()
    assert chart.page_label.text() == 'Rows 1001 to 1002 of 1002'
    assert len(chart.axes.collections[0].get_offsets()) == 2
    np.testing.assert_allclose(chart.axes.collections[0].get_offsets()[:, 0], targets.endpoint_time_h1.iloc[1000:])
    chart.close();app.processEvents()


def test_archived_target_hover_reports_retained_utc_endpoint():
    from matplotlib.backend_bases import MouseEvent
    from indicator_lab.archived_chart import ArchivedTargetsChart
    app=QApplication.instance() or QApplication([])
    targets=pd.DataFrame({'return_pct_h1':[.25], 'endpoint_time_h1':[1700000000]})
    metadata={'source_manifest':{'synthetic':False,'clock_semantics':'UTC',
                                 'provenance':{'utc_mapping_verified':True}}}
    chart=ArchivedTargetsChart(targets,metadata);chart.show();chart.canvas.draw()
    point=chart.axes.collections[0].get_offsets()[0]
    x,y=chart.axes.transData.transform(point)
    chart.inspect_point(MouseEvent('motion_notify_event',chart.canvas,x,y))
    assert chart.annotation.get_visible()
    assert '2023-11-14T22:13:20+00:00' in chart.annotation.get_text()
    assert '0.25' in chart.annotation.get_text()
    chart.close();app.processEvents()


def test_target_chart_displays_actual_retained_synthetic_batch(bundle, tmp_path):
    from indicator_lab.archived_chart import ArchivedTargetsChart
    from indicator_lab.batch import BatchStore
    app=QApplication.instance() or QApplication([])
    store=BatchStore(tmp_path/'batch.sqlite3',tmp_path/'locks.sqlite3')
    batch=store.plan([bundle],[1]);store.run(batch)
    job=store.jobs(batch)[0]
    assert job['status']=='completed'
    _,metadata,targets=store.load(job['path'],job['task_id'],include_targets=True)
    chart=ArchivedTargetsChart(targets,metadata)
    index=chart.field.findText('return_pct_h1');assert index>=0
    chart.field.setCurrentIndex(index)
    assert chart.axis_mode=='source'
    expected=targets[['endpoint_time_h1','return_pct_h1']].dropna().to_numpy(dtype=float)
    np.testing.assert_allclose(chart.axes.collections[0].get_offsets(),expected)
    chart.close();app.processEvents()
