"""Explicit, cancellable desktop workspace selection; no archived jobs are run."""
from pathlib import Path
from datetime import datetime

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QHBoxLayout,
                              QLabel, QLineEdit, QPushButton, QVBoxLayout)
from .ui import primary
from .workspace_activation import (ACTIVATION, ACTIVE_POINTER, activate_workspace,
                                   prepare_workspace)


class SelectionWorker(QThread):
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, source, destination, home, ledger, declaration, parent=None):
        super().__init__(parent)
        self.source, self.destination = source, destination
        self.home, self.ledger, self.declaration = home, ledger, declaration

    def run(self):
        try:
            if self.destination is not None:
                prepare_workspace(self.source, self.destination, active_ledger=self.ledger,
                                  declaration=self.declaration, cancelled=self.isInterruptionRequested)
                prepared = self.destination
            else:
                prepared = self.source
            result = activate_workspace(prepared, self.home.parent / ACTIVE_POINTER,
                                        active_ledger=self.ledger, home_library=self.home,
                                        cancelled=self.isInterruptionRequested)
            self.completed.emit(result)
        except Exception as error:
            self.failed.emit(str(error))


class WorkspaceSelectionDialog(QDialog):
    def __init__(self, home_library, ledger, parent=None):
        super().__init__(parent)
        self.home = Path(home_library).resolve()
        self.ledger = Path(ledger).resolve()
        self.worker = None
        self.result_info = None
        self.setWindowTitle("Activate recovered workspace")
        self.resize(600, 300)
        layout = QVBoxLayout(self)
        note = QLabel("Choose a recovered archive folder or an already prepared workspace. "
                      "A new workspace copies indicator settings, not executable archived plans. "
                      "The original protection ledger remains shared. Close other application "
                      "instances and stop all research before continuing.")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.source = QLineEdit()
        self.source.setPlaceholderText("Recovered or prepared folder")
        row = QHBoxLayout()
        row.addWidget(self.source, 1)
        self.browse_source = QPushButton("Browse...")
        self.browse_source.clicked.connect(self.choose_source)
        row.addWidget(self.browse_source)
        layout.addLayout(row)
        self.destination = QLineEdit()
        self.destination.setPlaceholderText("New workspace folder (must not exist)")
        row = QHBoxLayout()
        row.addWidget(self.destination, 1)
        self.browse_destination = QPushButton("Browse...")
        self.browse_destination.clicked.connect(self.choose_destination)
        row.addWidget(self.browse_destination)
        layout.addLayout(row)
        self.confirm = QCheckBox("All other workspace writers are stopped; keep all prior exposure protections.")
        layout.addWidget(self.confirm)
        self.status = QLabel("The selected workspace will open on the next application launch.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        row = QHBoxLayout()
        row.addStretch()
        self.cancel = QPushButton("Close")
        self.cancel.clicked.connect(self.reject)
        row.addWidget(self.cancel)
        self.start = QPushButton("Select workspace")
        primary(self.start)
        self.start.clicked.connect(self.start_work)
        row.addWidget(self.start)
        layout.addLayout(row)
        for field in (self.source, self.destination):
            field.textChanged.connect(self.update_controls)
        self.confirm.toggled.connect(self.update_controls)
        self.update_controls()

    def is_prepared(self):
        value = self.source.text().strip()
        if not value:
            return False
        marker = Path(value) / ACTIVATION
        return marker.exists() or marker.is_symlink()

    def update_controls(self, *_):
        idle = self.worker is None
        prepared = self.is_prepared()
        for field in (self.source, self.browse_source, self.confirm):
            field.setEnabled(idle)
        for field in (self.destination, self.browse_destination):
            field.setEnabled(idle and not prepared)
        self.start.setEnabled(idle and self.confirm.isChecked() and bool(self.source.text().strip())
                              and (prepared or bool(self.destination.text().strip())))

    def choose_source(self):
        path = QFileDialog.getExistingDirectory(self, "Choose recovered or prepared workspace")
        if path:
            self.source.setText(path)

    def choose_destination(self):
        path = QFileDialog.getExistingDirectory(self, "Choose parent for new workspace")
        if path:
            self.destination.setText(str(Path(path) / ("IndicatorLab-workspace-" +
                                                       datetime.now().strftime("%Y%m%d-%H%M%S"))))

    def start_work(self):
        if not self.start.isEnabled():
            return
        self.result_info = None
        destination = None if self.is_prepared() else Path(self.destination.text().strip())
        self.worker = SelectionWorker(Path(self.source.text().strip()), destination,
                                      self.home, self.ledger, self.confirm.text(), self)
        self.worker.completed.connect(self.completed)
        self.worker.failed.connect(lambda error: self.status.setText("Selection failed: " + error))
        self.worker.finished.connect(self.worker_finished)
        self.cancel.setText("Cancel")
        self.status.setText("Verifying workspace and preserving exposure history...")
        self.update_controls()
        self.worker.start()

    def completed(self, result):
        self.result_info = result

    def worker_finished(self):
        worker, self.worker = self.worker, None
        worker.deleteLater()
        self.cancel.setText("Close")
        self.update_controls()
        if self.result_info is not None:
            self.accept()

    def reject(self):
        if self.worker is not None:
            self.worker.requestInterruption()
            self.status.setText("Cancelling at a safe checkpoint...")
        else:
            super().reject()

    def closeEvent(self, event):
        if self.worker is not None:
            self.reject()
            event.ignore()
        else:
            super().closeEvent(event)
