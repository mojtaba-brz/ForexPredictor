"""Desktop shell: background loading, real imported values, explicit phase limits."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys

import pandas as pd
from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                              QListWidget, QMainWindow, QPushButton, QSplitter, QTabWidget,
                              QTableWidget, QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget)

from .storage import load_bundle
from .targets import analysis_summary

TABS = ["MT5 & Data", "Indicator Library & Configurations", "Features & Signals",
        "Direction & Probability", "Returns & Relationships", "Horizons & Regimes",
        "Statistical Reliability & Validation", "Comparison", "Profitability", "Experiments & History"]


def configure_application_font() -> None:
    # Qt's offscreen Windows plugin does not discover system fonts reliably.
    # Use the same installed font for the real app and rendered acceptance images.
    font_file = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "segoeui.ttf"
    if "Segoe UI" not in QFontDatabase.families() and font_file.is_file():
        QFontDatabase.addApplicationFont(str(font_file))
    if "Segoe UI" in QFontDatabase.families():
        QApplication.instance().setFont(QFont("Segoe UI", 10))


class LoadWorker(QThread):
    loaded = Signal(object)
    failed = Signal(str)

    def __init__(self, path: Path, horizons: list[int], parent=None):
        super().__init__(parent)
        self.path, self.horizons = path, horizons

    def run(self) -> None:
        try:
            dataset = load_bundle(self.path)
            frame, summary = analysis_summary(dataset.bars, self.horizons)
            self.loaded.emit((dataset, frame, summary))
        except Exception as error:
            self.failed.emit(str(error))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        configure_application_font()
        self.setWindowTitle("MT5 Indicator Research Laboratory — Phase 0 / Phase 1 pilot")
        self.resize(1250, 760)
        self.worker = None
        self.bundle_path = None
        outer = QWidget()
        layout = QVBoxLayout(outer)
        self.context = QLabel("No dataset selected. Research only. No live orders.")
        self.context.setWordWrap(True)
        layout.addWidget(self.context)
        controls = QHBoxLayout()
        self.open_button = QPushButton("Open extraction bundle…")
        self.open_button.clicked.connect(self.choose_bundle)
        controls.addWidget(self.open_button)
        controls.addWidget(QLabel("Horizons (actual bars):"))
        self.horizons = QLineEdit("1,2,3,5,10")
        self.horizons.setMaximumWidth(200)
        controls.addWidget(self.horizons)
        self.recalculate = QPushButton("Recalculate")
        self.recalculate.clicked.connect(lambda: self.load_path(self.bundle_path) if self.bundle_path else None)
        controls.addWidget(self.recalculate)
        controls.addStretch()
        layout.addLayout(controls)
        splitter = QSplitter()
        self.navigation = QListWidget()
        self.navigation.addItem("Local research project")
        self.navigation.setMaximumWidth(250)
        splitter.addWidget(self.navigation)
        self.tabs = QTabWidget()
        self.data_table = QTableWidget()
        self.return_table = QTableWidget()
        self.provenance = QTextEdit()
        self.provenance.setReadOnly(True)
        for index, title in enumerate(TABS):
            if index == 0:
                page = self.data_table
            elif index == 4:
                page = self.return_table
            elif index == 9:
                page = self.provenance
            else:
                page = QLabel(f"{title}\nScheduled for a later milestone; no computed results yet.")
                page.setWordWrap(True)
            self.tabs.addTab(page, title.replace("&", "&&"))
        splitter.addWidget(self.tabs)
        layout.addWidget(splitter, 1)
        self.setCentralWidget(outer)
        self.statusBar().showMessage("Open a completed bundle or generate the explicitly synthetic pilot with the CLI.")

    def choose_bundle(self):
        selected = QFileDialog.getExistingDirectory(self, "Select bundle containing manifest.json and COMPLETE")
        if selected:
            self.load_path(Path(selected))

    def load_path(self, path: Path):
        if self.worker and self.worker.isRunning():
            return
        try:
            horizons = [int(value.strip()) for value in self.horizons.text().split(",")]
            if not horizons or any(h <= 0 for h in horizons) or len(set(horizons)) != len(horizons):
                raise ValueError("Use unique positive integer horizons")
        except ValueError as error:
            self.show_error(str(error))
            return
        self.bundle_path = path
        self.open_button.setEnabled(False)
        self.recalculate.setEnabled(False)
        self.statusBar().showMessage("Loading and validating checksums, chronology and availability…")
        self.worker = LoadWorker(path, horizons, self)
        self.worker.loaded.connect(self.show_dataset)
        self.worker.failed.connect(self.show_error)
        self.worker.finished.connect(self.loading_finished)
        self.worker.start()

    def loading_finished(self):
        self.open_button.setEnabled(True)
        self.recalculate.setEnabled(True)

    def show_error(self, message: str):
        self.statusBar().showMessage("ERROR: " + message)

    @staticmethod
    def fill_table(table: QTableWidget, frame: pd.DataFrame):
        preview = frame.head(500)
        table.setSortingEnabled(False)
        table.clear()
        table.setColumnCount(len(preview.columns))
        table.setRowCount(len(preview))
        table.setHorizontalHeaderLabels([str(c) for c in preview.columns])
        for i, row in enumerate(preview.itertuples(index=False, name=None)):
            for j, value in enumerate(row):
                item = QTableWidgetItem("N/A" if pd.isna(value) else str(value))
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                table.setItem(i, j, item)
        table.resizeColumnsToContents()

    def show_dataset(self, result):
        dataset, frame, summary = result
        manifest = dataset.manifest
        label = "SYNTHETIC — OFFLINE FIXTURE" if manifest["synthetic"] else "MT5 HISTORICAL — integration acceptance pending"
        self.context.setText(f"{label} | {manifest['symbol']} {manifest['timeframe']} | "
                             f"{dataset.diagnostics['rows']} bars | {manifest['clock_semantics']} | "
                             "Raw change: price units. Return: %. Three-way direction; no inference.")
        self.fill_table(self.data_table, dataset.bars)
        target_columns = [c for c in frame if c.startswith(("raw_change_", "return_pct_", "direction_", "endpoint_", "eligible_"))]
        self.fill_table(self.return_table, frame[["bar_open_timestamp", "buffer_0", *target_columns]])
        self.provenance.setPlainText(json.dumps({"manifest": manifest, "diagnostics": dataset.diagnostics,
                                               "horizon_counts": summary}, indent=2))
        self.navigation.clear()
        self.navigation.addItems(["Local research project", dataset.dataset_id[:16], manifest['symbol'] + " " + manifest['timeframe']])
        self.statusBar().showMessage("Validated bundle loaded. First 500 rows displayed; CLI exports complete Parquet values.")

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            self.statusBar().showMessage("Please wait for the bounded import to finish before closing.")
            event.ignore()
        else:
            event.accept()


def launch(bundle: Path | None = None) -> int:
    app = QApplication.instance() or QApplication(sys.argv[:1])
    window = MainWindow()
    window.show()
    if bundle:
        window.load_path(bundle)
    return app.exec()
