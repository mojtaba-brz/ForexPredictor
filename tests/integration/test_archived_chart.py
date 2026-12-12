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
