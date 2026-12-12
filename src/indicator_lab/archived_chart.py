"""Interactive, read-only views of retained descriptive summary rows."""
import numpy as np
from pandas.api.types import is_numeric_dtype, is_bool_dtype
from matplotlib.figure import Figure
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QPushButton

MAX_ROWS = 1000


class ArchivedSummaryChart(QWidget):
    pageChanged = Signal(int, int)

    def __init__(self, summary, parent=None):
        super().__init__(parent)
        self.summary = summary
        self.page = 0
        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Saved numeric field"))
        self.field = QComboBox()
        for column in summary.columns:
            if is_numeric_dtype(summary[column]) and not is_bool_dtype(summary[column]):
                self.field.addItem(str(column), column)
        controls.addWidget(self.field, 1)
        self.previous = QPushButton("Previous rows")
        self.next = QPushButton("Next rows")
        self.page_label = QLabel()
        for widget in (self.previous, self.next, self.page_label):
            controls.addWidget(widget)
        layout.addLayout(controls)
        self.figure = Figure(figsize=(6, 3), tight_layout=True)
        self.canvas = FigureCanvasQTAgg(self.figure)
        self.axes = self.figure.add_subplot(111)
        layout.addWidget(NavigationToolbar2QT(self.canvas, self))
        layout.addWidget(self.canvas, 1)
        note = QLabel("Saved row position, not time; missing and nonfinite values are omitted. "
                      "Hover over a point to inspect its saved value. No new estimates.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.field.currentIndexChanged.connect(self.redraw)
        self.previous.clicked.connect(lambda: self.move_page(-1))
        self.next.clicked.connect(lambda: self.move_page(1))
        self.canvas.mpl_connect('motion_notify_event', self.inspect_point)
        self.redraw()

    def move_page(self, delta):
        self.page = min(max(0, self.page + delta), max(0, (len(self.summary) - 1) // MAX_ROWS))
        self.redraw()

    def redraw(self, *_):
        self.axes.clear()
        start = self.page * MAX_ROWS
        end = min(start + MAX_ROWS, len(self.summary))
        self.previous.setEnabled(self.page > 0)
        self.next.setEnabled(end < len(self.summary))
        self.page_label.setText(f"Rows {start + 1 if end else 0}–{end} of {len(self.summary)}")
        self.pageChanged.emit(start, end)
        self.points = None
        self.annotation = None
        if self.field.count():
            column = self.field.currentData()
            values = self.summary[column].iloc[start:end].to_numpy(dtype=float, na_value=np.nan)
            valid = np.isfinite(values)
            self.points = self.axes.scatter(start + np.flatnonzero(valid), values[valid], s=18)
            self.axes.set_ylabel(str(column))
            self.axes.set_xlabel("Saved row position (zero-based)")
            self.annotation = self.axes.annotate('', xy=(0, 0), xytext=(10, 10),
                                                 textcoords='offset points',
                                                 bbox={'boxstyle': 'round', 'fc': 'white'})
            self.annotation.set_visible(False)
        else:
            self.axes.text(.5, .5, "No numeric summary fields", ha="center",
                           transform=self.axes.transAxes)
        self.canvas.draw_idle()

    def inspect_point(self, event):
        if self.points is None or self.annotation is None:
            return
        visible = self.annotation.get_visible()
        contains, info = self.points.contains(event) if event.inaxes == self.axes else (False, {})
        if contains and len(info['ind']):
            x, y = self.points.get_offsets()[info['ind'][0]]
            self.annotation.xy = (x, y)
            self.annotation.set_text(f"Row {int(x)}\n{self.field.currentText()}: {y:.8g}")
            self.annotation.set_visible(True)
            self.canvas.draw_idle()
        elif visible:
            self.annotation.set_visible(False)
            self.canvas.draw_idle()
