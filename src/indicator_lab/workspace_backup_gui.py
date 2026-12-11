"""Modal, cancellable desktop entry point for workspace data archives."""
from pathlib import Path

from PySide6.QtCore import QThread,Signal
from PySide6.QtWidgets import (QCheckBox,QComboBox,QDialog,QFileDialog,QHBoxLayout,QLabel,QLineEdit,
                              QProgressBar,QPushButton,QVBoxLayout)

from .ui import primary


class ArchiveWorker(QThread):
    completed=Signal(object);failed=Signal(str);progress=Signal(int,int)

    def __init__(self,root,ledger,source,destination,restore,declaration,parent=None,*,additional_bundles=()):
        super().__init__(parent)
        self.root=root;self.ledger=ledger;self.source=source;self.destination=destination
        self.restore=restore;self.declaration=declaration;self.additional_bundles=additional_bundles

    def run(self):
        from .workspace_backup import export_workspace,restore_workspace
        try:
            options={'declaration':self.declaration,'cancelled':self.isInterruptionRequested,
                     'progress':self.progress.emit}
            if self.restore:
                result=restore_workspace(self.source,self.destination,active_ledger=self.ledger,**options)
            else:
                result=export_workspace(self.root,self.destination,active_ledger=self.ledger,additional_bundles=self.additional_bundles,**options)
            self.completed.emit(result)
        except Exception as error:self.failed.emit(str(error))


class WorkspaceBackupDialog(QDialog):
    def __init__(self,root,ledger,restore=False,parent=None,*,additional_bundles=()):
        super().__init__(parent);self.root=Path(root);self.ledger=Path(ledger)
        self.restore=restore;self.worker=None;self.additional_bundles=additional_bundles;self.selected_source=None
        self.setWindowTitle('Restore research archive' if restore else 'Back up research data')
        self.resize(620,330)
        layout=QVBoxLayout(self)
        self.description=QLabel(
            'Recover data into a new folder, without replacing the active workspace. Archived final reservations become consumed. The current exposure ledger is preserved. Historical paths and executable plans are not rebound or restarted.' if restore else
            'Save the retained research data directory, including settings, registries, results, datasets and exposure history. Referenced completed dataset bundles are included when available; other external files and unfinished MT5 jobs are not included. Close all other instances and stop any research before starting.')
        self.description.setWordWrap(True);layout.addWidget(self.description)
        if restore:
            self.source=QLineEdit();self.source.setPlaceholderText('Choose research backup ZIP')
            row=QHBoxLayout();row.addWidget(self.source,1)
            choose=QPushButton('Choose archive...');choose.clicked.connect(self.choose_source);row.addWidget(choose);layout.addLayout(row)
        else:self.source=None
        self.destination=QLineEdit()
        self.destination.setPlaceholderText('New restore folder (must not exist)' if restore else 'New ZIP backup file')
        row=QHBoxLayout();row.addWidget(self.destination,1)
        choose=QPushButton('Browse...');choose.clicked.connect(self.choose_destination);row.addWidget(choose);layout.addLayout(row)
        self.confirm=QCheckBox('All other workspace writers are stopped; this is the latest known backup and archived reservations will be consumed, not reopened.' if restore else 'All other application instances, scripts and research jobs using this workspace are stopped.')
        layout.addWidget(self.confirm)
        self.status=QLabel('Choose the destination to begin.');self.status.setWordWrap(True);layout.addWidget(self.status)
        self.bar=QProgressBar();self.bar.hide();layout.addWidget(self.bar)
        self.recovered=QComboBox();self.recovered.hide();layout.addWidget(self.recovered)
        self.open_recovered=QPushButton('Open selected recovered dataset');self.open_recovered.hide()
        self.open_recovered.clicked.connect(self.open_selected);layout.addWidget(self.open_recovered)
        row=QHBoxLayout();row.addStretch()
        self.cancel=QPushButton('Close');self.cancel.clicked.connect(self.cancel_or_close);row.addWidget(self.cancel)
        self.start=QPushButton('Restore to new folder' if restore else 'Create backup');primary(self.start)
        self.start.clicked.connect(self.start_work);row.addWidget(self.start);layout.addLayout(row)
        self.confirm.toggled.connect(self.update_controls);self.destination.textChanged.connect(self.update_controls)
        if self.source:self.source.textChanged.connect(self.update_controls)
        self.update_controls()

    def busy(self):return self.worker is not None

    def update_controls(self,*_):
        for field in (self.destination,self.confirm,self.source):
            if field is not None:field.setEnabled(not self.busy())
        self.start.setEnabled(not self.busy() and self.confirm.isChecked() and bool(self.destination.text().strip())
                              and (not self.restore or bool(self.source.text().strip())))

    def choose_source(self):
        path,_=QFileDialog.getOpenFileName(self,'Select research backup',filter='Research backup (*.zip)')
        if path:self.source.setText(path)

    def choose_destination(self):
        if self.restore:
            parent=QFileDialog.getExistingDirectory(self,'Choose parent folder for a new recovered research directory')
            if parent:
                from datetime import datetime
                self.destination.setText(str(Path(parent)/('IndicatorLab-recovered-'+datetime.now().strftime('%Y%m%d-%H%M%S'))))
        else:
            path,_=QFileDialog.getSaveFileName(self,'Save research backup',filter='Research backup (*.zip)')
            if path:self.destination.setText(path if path.lower().endswith('.zip') else path+'.zip')

    def start_work(self):
        if self.busy() or not self.start.isEnabled():return
        self.recovered.clear();self.recovered.hide();self.open_recovered.hide()
        self.worker=ArchiveWorker(self.root,self.ledger,Path(self.source.text()) if self.source else None,
            Path(self.destination.text()),self.restore,self.confirm.text(),self,additional_bundles=self.additional_bundles)
        self.worker.progress.connect(self.on_progress);self.worker.completed.connect(self.completed)
        self.worker.failed.connect(lambda error:self.status.setText('Operation failed: '+error))
        self.worker.finished.connect(self.worker_finished)
        self.cancel.setText('Cancel');self.bar.setRange(0,0);self.bar.show()
        self.status.setText('Restoring and verifying research data...' if self.restore else 'Creating verified research backup...')
        self.update_controls();self.worker.start()

    def on_progress(self,done,total):
        self.bar.setRange(0,total);self.bar.setValue(done)

    def completed(self,result):
        self.status.setText(('Recovered research data into a separate folder. Historical plans are not runnable. ' if self.restore else
                             'Research backup created. ')+str(result['path'])+
                            (f" | {result['unresolved_sources']} referenced sources unavailable; review the archive report." if result.get('unresolved_sources') else ''))

        if self.restore and result.get('recovered_sources'):
            for source in result['recovered_sources']:
                self.recovered.addItem(source['original_path'],source)
            self.recovered.show();self.open_recovered.show();self.open_recovered.setEnabled(False)

    def open_selected(self):
        if self.busy():return
        source=self.recovered.currentData()
        if source is not None:
            self.selected_source=source;self.accept()

    def worker_finished(self):
        worker=self.worker;self.worker=None;worker.deleteLater()
        self.cancel.setText('Close');self.update_controls();self.open_recovered.setEnabled(self.recovered.count()>0)

    def cancel_or_close(self):
        if self.busy():self.worker.requestInterruption();self.status.setText('Cancelling at a safe checkpoint...')
        else:self.accept()

    def reject(self):
        if self.busy():self.cancel_or_close()
        else:super().reject()

    def closeEvent(self,event):
        if self.busy():self.cancel_or_close();event.ignore()
        else:super().closeEvent(event)


class RecoveredBatchDialog(QDialog):
    """Select an archived discovery family by its exact registered ID."""
    def __init__(self,folder,parent=None):
        super().__init__(parent);self.folder=Path(folder);self.offset=0;self.total=0;self.batch_id=None
        self.setWindowTitle('Reuse recovered discovery plan');self.resize(570,220)
        layout=QVBoxLayout(self)
        note=QLabel('Register a new exploratory batch using the original trial settings and verified recovered datasets. The current exposure ledger is retained. Historical final-validation plans are never restarted.')
        note.setWordWrap(True);layout.addWidget(note)
        self.choices=QComboBox();layout.addWidget(self.choices)
        row=QHBoxLayout();self.previous=QPushButton('Previous');self.next=QPushButton('Next')
        self.page=QLabel();row.addWidget(self.previous);row.addWidget(self.next);row.addWidget(self.page,1);layout.addLayout(row)
        self.previous.clicked.connect(lambda:self.load_page(max(0,self.offset-100)))
        self.next.clicked.connect(lambda:self.load_page(self.offset+100))
        self.confirm=QCheckBox('Other workspace writers are stopped; reuse for exploratory research only.')
        layout.addWidget(self.confirm)
        self.status=QLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        row=QHBoxLayout();row.addStretch();close=QPushButton('Cancel');close.clicked.connect(self.reject);row.addWidget(close)
        self.register=QPushButton('Register new discovery plan');primary(self.register);self.register.clicked.connect(self.choose);row.addWidget(self.register);layout.addLayout(row)
        self.confirm.toggled.connect(self.update_controls);self.choices.currentIndexChanged.connect(self.update_controls)
        self.load_page(0)

    def update_controls(self,*_):
        self.register.setEnabled(self.choices.currentData() is not None and self.confirm.isChecked())

    def load_page(self,offset):
        from .recovered_discovery import recovered_batches
        self.choices.clear();self.status.clear()
        try:
            packet=recovered_batches(self.folder,offset=offset);self.offset=offset;self.total=packet['total']
            for row in packet['rows']:
                self.choices.addItem(row['created'][:19]+' | '+row['status']+' | '+row['id'],row['id'])
            self.page.setText(f'{min(self.total,self.offset+1)}–{min(self.total,self.offset+100)} of {self.total}')
            if not packet['rows']:self.status.setText('No eligible archived discovery plans.')
        except Exception as error:
            self.total=0;self.status.setText('Cannot read recovered history: '+str(error))
        self.previous.setEnabled(self.offset>0 and self.total>0);self.next.setEnabled(self.offset+100<self.total);self.update_controls()

    def choose(self):
        if self.register.isEnabled():
            self.batch_id=self.choices.currentData();self.accept()


class RecoveredExtractionDialog(QDialog):
    """Select a completed historical family and a verified reference bundle."""
    def __init__(self,folder,parent=None):
        super().__init__(parent);self.folder=Path(folder);self.plan_id=None;self.reference=None;self.offset=0;self.total=0
        self.setWindowTitle('Reuse recovered extraction plan');self.resize(570,250);layout=QVBoxLayout(self)
        self.note=QLabel('Register a new extraction with the original settings and same terminal/feed. Old attempts are never resumed. Archived exposure protections merge into the current workspace, and archived holdouts remain consumed. Review the new plan before running it.')
        self.note.setWordWrap(True);layout.addWidget(self.note)
        self.choices=QComboBox();layout.addWidget(self.choices)
        row=QHBoxLayout();self.previous=QPushButton('Previous');self.next=QPushButton('Next');self.page=QLabel()
        row.addWidget(self.previous);row.addWidget(self.next);row.addWidget(self.page,1);layout.addLayout(row)
        self.previous.clicked.connect(lambda:self.load_page(max(0,self.offset-100)));self.next.clicked.connect(lambda:self.load_page(self.offset+100))
        self.references=QComboBox();layout.addWidget(self.references)
        self.confirm=QCheckBox('Other workspace writers are stopped; register a new extraction without resuming old attempts.');layout.addWidget(self.confirm)
        self.status=QLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        row=QHBoxLayout();row.addStretch();close=QPushButton('Cancel');close.clicked.connect(self.reject);row.addWidget(close)
        self.register=QPushButton('Register new extraction');primary(self.register);self.register.clicked.connect(self.choose);row.addWidget(self.register);layout.addLayout(row)
        self.confirm.toggled.connect(self.update_controls);self.choices.currentIndexChanged.connect(self.update_controls);self.references.currentIndexChanged.connect(self.update_controls)
        try:
            from .workspace_backup import recovered_source_choices
            from .storage import load_bundle
            sources=recovered_source_choices(self.folder)
            if len(sources)>100:raise ValueError('More than 100 recovered references; use the bounded CLI selection')
            for source in sources:
                dataset=load_bundle(Path(source['path']))
                if dataset.dataset_id!=source['dataset_id']:raise ValueError('Recovered reference identity changed')
                self.references.addItem(dataset.manifest['symbol']+' | '+dataset.manifest['timeframe'],source['path'])
        except Exception as error:self.references.clear();self.status.setText('Cannot read recovered references: '+str(error))
        self.load_page(0)

    def update_controls(self,*_):
        self.register.setEnabled(self.choices.currentData() is not None and self.references.currentData() is not None and self.confirm.isChecked())

    def load_page(self,offset):
        from .recovered_extraction import recovered_extractions
        self.choices.clear()
        try:
            packet=recovered_extractions(self.folder,offset=offset);self.offset=offset;self.total=packet['total']
            for row in packet['rows']:self.choices.addItem(row['created'][:19]+' | completed',row['id'])
            self.page.setText(f'{min(self.total,self.offset+1)}–{min(self.total,self.offset+100)} of {self.total}')
        except Exception as error:self.total=0;self.status.setText('Cannot read recovered extraction plans: '+str(error))
        self.previous.setEnabled(self.offset>0 and self.total>0);self.next.setEnabled(self.offset+100<self.total);self.update_controls()

    def choose(self):
        if self.register.isEnabled():self.plan_id=self.choices.currentData();self.reference=self.references.currentData();self.accept()


class RecoveredWorkflowDialog(RecoveredExtractionDialog):
    def __init__(self,folder,parent=None):
        super().__init__(folder,parent)
        self.setWindowTitle('Reuse recovered workflow')
        self.note.setText('Register a new standalone workflow and extraction with their original settings and same terminal/feed. Old attempts are never resumed; archived exposure protections merge into the current workspace. Campaign workflows cannot be reopened. Review the new plan before running it.')
        self.confirm.setText('Other workspace writers are stopped; register a new workflow without resuming old attempts.')
        self.register.setText('Register new workflow')

    def load_page(self,offset):
        from .recovered_workflow import recovered_workflows
        self.choices.clear()
        try:
            packet=recovered_workflows(self.folder,offset=offset);self.offset=offset;self.total=packet['total']
            for row in packet['rows']:self.choices.addItem(row['created'][:19]+' | '+row['status'],row['id'])
            self.page.setText(f'{min(self.total,self.offset+1)}–{min(self.total,self.offset+100)} of {self.total}')
        except Exception as error:self.total=0;self.status.setText('Cannot read recovered workflows: '+str(error))
        self.previous.setEnabled(self.offset>0 and self.total>0);self.next.setEnabled(self.offset+100<self.total);self.update_controls()
