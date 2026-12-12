"""Interactive charts of saved descriptive summaries; no analysis is rerun."""
import numpy as np
from pandas.api.types import is_numeric_dtype, is_bool_dtype
from matplotlib.figure import Figure
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox

MAX_ROWS = 1000


class ArchivedSummaryChart(QWidget):
    def __init__(self, summary, parent=None):
        super().__init__(parent)
        self.summary = summary.iloc[:MAX_ROWS].copy()
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Saved numeric field"))
        self.field = QComboBox()
        for column in self.summary.columns:
            if is_numeric_dtype(self.summary[column]) and not is_bool_dtype(self.summary[column]):
                self.field.addItem(str(column), column)
        controls.addWidget(self.field, 1)
        layout.addLayout(controls)
        self.figure = Figure(figsize=(6, 3), tight_layout=True)
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.axes = self.figure.add_subplot(111)
        layout.addWidget(NavigationToolbar2QT(self.canvas, self))
        layout.addWidget(self.canvas, 1)
        layout.addWidget(QLabel("Saved row order, not time. Missing values are omitted; no new estimates. "
                                "First 1000 saved rows only."))
        self.field.currentIndexChanged.connect(self.redraw)
        self.redraw()

    def redraw(self, *_):
        self.axes.clear()
        if self.field.count():
            column = self.field.currentData()
            values = self.summary[column].to_numpy(dtype=float, na_value=np.nan)
            valid = np.isfinite(values)
            self.axes.scatter(np.flatnonzero(valid), values[valid], s=18)
            self.axes.set_ylabel(str(column))
            self.axes.set_xlabel("Saved row position (zero-based)")
        else:
            self.axes.text(.5, .5, "No numeric summary fields", ha="center",
                           transform=self.axes.transAxes)
        self.canvas.draw_idle()
