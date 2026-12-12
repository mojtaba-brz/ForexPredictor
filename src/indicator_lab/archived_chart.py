"""Interactive, read-only views of retained descriptive summary rows."""
import re
from datetime import timezone
import numpy as np
import pandas as pd
import matplotlib.dates as mdates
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
        self.toolbar = NavigationToolbar2QT(self.canvas, self)
        layout.addWidget(self.toolbar)
        layout.addWidget(self.canvas, 1)
        self.note = QLabel("Saved row position, not time; missing and nonfinite values are omitted. "
                           "Hover over a point to inspect its saved value. No new estimates.")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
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
        self.page_label.setText(f'Rows {start + 1 if end else 0} to {end} of {len(self.summary)}')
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
        self.toolbar.update()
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


class ArchivedTargetsChart(ArchivedSummaryChart):
    """Display retained target values against validated endpoint coordinates."""
    def __init__(self, targets, metadata, parent=None):
        self.metadata = metadata if isinstance(metadata, dict) else {}
        self._timelines = {}
        self.axis_mode = 'row'
        self._point_rows = np.array([], dtype=int)
        super().__init__(targets, parent)
        for index in reversed(range(self.field.count())):
            if str(self.field.itemData(index)).startswith('endpoint_time_h'):
                self.field.removeItem(index)
        self.redraw()

    def _timeline(self, column):
        match = re.search(r'_h([1-9][0-9]*)$', str(column))
        if not match:
            return None
        key = 'endpoint_time_h' + match.group(1)
        if key in self._timelines:
            return self._timelines[key]
        if key not in self.summary or not is_numeric_dtype(self.summary[key]):
            self._timelines[key] = None
            return None
        values = self.summary[key].to_numpy(dtype=float, na_value=np.nan)
        finite = np.isfinite(values)
        present = values[finite]
        # Never turn repeated, decreasing, fractional or out-of-range clock
        # coordinates into a time axis; missing endpoints remain missing.
        valid = (len(present) > 0 and np.all(present > 0) and
                 np.all(present <= 32503680000) and
                 np.all(present == np.floor(present)) and
                 np.all(np.diff(present) > 0))
        self._timelines[key] = values if valid else None
        return self._timelines[key]

    def _utc_verified(self):
        manifest = self.metadata.get('source_manifest')
        if not isinstance(manifest, dict) or manifest.get('synthetic') is not False:
            return False
        provenance = manifest.get('provenance')
        semantics = manifest.get('clock_semantics')
        return (isinstance(provenance, dict) and provenance.get('utc_mapping_verified') is True
                and isinstance(semantics, str) and semantics.strip().casefold() in
                {'utc', 'utc seconds', 'utc epoch seconds'})

    def redraw(self, *_):
        self.axes.clear()
        start = self.page * MAX_ROWS
        end = min(start + MAX_ROWS, len(self.summary))
        self.previous.setEnabled(self.page > 0)
        self.next.setEnabled(end < len(self.summary))
        self.page_label.setText(f'Rows {start + 1 if end else 0} to {end} of {len(self.summary)}')
        self.pageChanged.emit(start, end)
        self.points = None
        self.annotation = None
        self._point_rows = np.array([], dtype=int)
        self.axis_mode = 'row'
        if not self.field.count():
            self.axes.text(.5, .5, "No numeric target fields", ha="center", transform=self.axes.transAxes)
            self.note.setText('No retained numeric target fields are available.')
            self.toolbar.update()
            self.canvas.draw_idle()
            return
        column = self.field.currentData()
        values = self.summary[column].iloc[start:end].to_numpy(dtype=float, na_value=np.nan)
        finite_values = np.isfinite(values)
        timeline = self._timeline(column)
        if timeline is None:
            x = start + np.arange(end-start)
            valid = finite_values
            self.axes.set_xlabel('Saved row position (zero-based)')
            self.note.setText('No safe endpoint timeline for this field; rows are not timestamps. Missing values are omitted.')
        else:
            seconds = timeline[start:end]
            valid = finite_values & np.isfinite(seconds)
            if self._utc_verified():
                self.axis_mode = 'utc'
                x = seconds / 86400.0 + mdates.date2num(pd.Timestamp('1970-01-01', tz='UTC').to_pydatetime())
                self.axes.xaxis.set_major_formatter(mdates.DateFormatter('%Y-%m-%d\n%H:%M', tz=timezone.utc))
                self.axes.set_xlabel('Target endpoint bar open (UTC)')
                self.note.setText('Retained endpoint timestamps are verified UTC. Missing values and endpoints are omitted.')
            else:
                self.axis_mode = 'source'
                x = seconds
                self.axes.set_xlabel('Target endpoint bar open (source-clock seconds; UTC unverified)')
                self.note.setText('Retained endpoint coordinates use the source clock. UTC alignment is not established.')
        self._point_rows = start + np.flatnonzero(valid)
        self.points = self.axes.scatter(x[valid], values[valid], s=18)
        units = ' (%)' if '_pct_' in str(column) else ''
        self.axes.set_ylabel(str(column) + units)
        self.annotation = self.axes.annotate('', xy=(0, 0), xytext=(10, 10), textcoords='offset points',
                                             bbox={'boxstyle': 'round', 'fc': 'white'})
        self.annotation.set_visible(False)
        self.toolbar.update()
        self.canvas.draw_idle()

    def inspect_point(self, event):
        if self.points is None or self.annotation is None:
            return
        visible = self.annotation.get_visible()
        contains, info = self.points.contains(event) if event.inaxes == self.axes else (False, {})
        if contains and len(info['ind']):
            index = info['ind'][0]
            x, y = self.points.get_offsets()[index]
            self.annotation.xy = (x, y)
            coordinate = (mdates.num2date(x, tz=timezone.utc).isoformat() if self.axis_mode == 'utc'
                          else f'{int(x)}' if self.axis_mode == 'source' else 'row axis')
            self.annotation.set_text(f"Row {self._point_rows[index]}\nEndpoint: {coordinate}\n{self.field.currentText()}: {y:.8g}")
            self.annotation.set_visible(True)
            self.canvas.draw_idle()
        elif visible:
            self.annotation.set_visible(False)
            self.canvas.draw_idle()
