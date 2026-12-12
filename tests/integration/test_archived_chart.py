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
    assert chart.page_label.text() == 'Rows 1001–1002 of 1002'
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
