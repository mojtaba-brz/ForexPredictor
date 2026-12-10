"""Explicit closed-source timeframe alignment; work stays off the GUI thread."""
from pathlib import Path
import uuid

from PySide6.QtCore import QThread,Signal
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLineEdit,QPushButton,QComboBox,
    QCheckBox,QSpinBox,QLabel,QFileDialog,QPlainTextEdit)

from .alignment import AlignmentPolicy,write_alignment
from .domain import canonical_json
from .validation import ValidationStore,default_locks
from .storage import load_bundle


class AlignmentWorker(QThread):
    completed=Signal(object);failed=Signal(str);progress=Signal(object)
    def __init__(self,price,indicator,output,policy,parent=None):
        super().__init__(parent);self.options=(price,indicator,output,policy)
    def run(self):
        try:
            locks=getattr(self.parent().parent(),'locks_path',default_locks()) if self.parent() is not None else default_locks()
            for path in self.options[:2]:ValidationStore(locks).observe(load_bundle(Path(path)),'alignment source/diagnostics')
            dataset,path=write_alignment(*self.options,cancelled=self.isInterruptionRequested,progress=self.progress.emit)
            self.completed.emit({'path':str(path),'dataset_id':dataset.dataset_id,'diagnostics':dataset.diagnostics})
        except Exception as error:self.failed.emit(str(error))


class AlignmentDialog(QDialog):
    dataset_ready=Signal(str)
    def __init__(self,current_path=None,parent=None):
        super().__init__(parent);self.worker=None
        self.setWindowTitle('Align fully closed source observations');self.resize(950,620)
        layout=QVBoxLayout(self)
        note=QLabel('One configured indicator supplies buffers. The target input supplies only prices. Both raw native bundles are retained; source observations must be fully closed before the target decision. Exact feed, symbol and clock must match.')
        note.setWordWrap(True);layout.addWidget(note);form=QFormLayout()
        self.price=QLineEdit(str(current_path) if current_path else '');self.indicator=QLineEdit()
        self.output=QLineEdit(str(Path('data/alignments')/uuid.uuid4().hex));self.choose_buttons=[]
        for label,field in [('Target price bundle',self.price),('Configured source bundle',self.indicator),('New alignment directory',self.output)]:
            row=QHBoxLayout();row.addWidget(field);button=QPushButton('Choose...')
            button.clicked.connect(lambda checked=False,control=field:self.choose(control));row.addWidget(button);form.addRow(label,row)
            self.choose_buttons.append(button)
        self.holding=QComboBox();self.holding.addItem('Hold last fully closed observation until the next publication','last_closed')
        self.holding.addItem('Only decisions exactly at a source publication','at_close_only');form.addRow('Holding policy',self.holding)
        row=QHBoxLayout();self.expiry=QCheckBox('Limit publication age in seconds');row.addWidget(self.expiry)
        self.age=QSpinBox();self.age.setRange(0,2000000000);self.age.setValue(14400);row.addWidget(self.age);form.addRow('Expiry',row)
        self.coverage=QComboBox();self.coverage.addItem('Keep missing rows and report coverage exclusions','missing')
        self.coverage.addItem('Reject decisions after source coverage end','error');form.addRow('Coverage',self.coverage)
        layout.addLayout(form)
        label=QLabel('A newly missing source value stays missing; it never falls back to an older valid value. Source warm-up and publication delays remain in force. No UTC conversion, future HTF candle, interpolation or cross-indicator rule is introduced.')
        label.setWordWrap(True);layout.addWidget(label)
        self.report=QPlainTextEdit();self.report.setReadOnly(True);layout.addWidget(self.report,1)
        row=QHBoxLayout();self.run=QPushButton('Create immutable alignment');self.run.clicked.connect(self.start);row.addWidget(self.run)
        self.cancel=QPushButton('Cancel');self.cancel.setEnabled(False);self.cancel.clicked.connect(self.cancel_work);row.addWidget(self.cancel)
        close=QPushButton('Close');close.clicked.connect(self.close);row.addWidget(close);layout.addLayout(row)
        self.status=QLabel('Choose completed native bundles. Global UTC mapping may remain unverified; alignment requires the same source clock.');self.status.setWordWrap(True);layout.addWidget(self.status)
        self.fields=[self.price,self.indicator,self.output,self.holding,self.expiry,self.age,self.coverage,*self.choose_buttons]

    def choose(self,field):
        path=QFileDialog.getExistingDirectory(self,'Choose native bundle or new output parent')
        if path:field.setText(str(Path(path)/('alignment-'+uuid.uuid4().hex)) if field is self.output else path)

    def busy(self):return self.worker is not None and self.worker.isRunning()

    def start(self):
        if self.busy():return
        try:
            if not all(field.text().strip() for field in (self.price,self.indicator,self.output)):raise ValueError('Choose both native inputs and a new output directory')
            policy=AlignmentPolicy(self.holding.currentData(),self.age.value() if self.expiry.isChecked() else None,self.coverage.currentData())
            self.worker=AlignmentWorker(Path(self.price.text()),Path(self.indicator.text()),Path(self.output.text()),policy,self)
            self.worker.completed.connect(self.completed);self.worker.failed.connect(self.status.setText)
            self.worker.progress.connect(lambda value:self.status.setText(f"Aligning source buffer {value['index']}; {value['rows']} target rows"))
            self.worker.finished.connect(self.work_finished)
            for field in self.fields:field.setEnabled(False)
            self.run.setEnabled(False);self.cancel.setEnabled(True);self.status.setText('Loading inputs, checking closed-bar availability and preserving immutable evidence...');self.worker.start()
        except Exception as error:self.status.setText('Could not align inputs: '+str(error))

    def completed(self,value):
        self.report.setPlainText(canonical_json(value).decode())
        self.status.setText('Alignment verified and saved: '+value['dataset_id']);self.dataset_ready.emit(value['path'])

    def work_finished(self):
        for field in self.fields:field.setEnabled(True)
        self.run.setEnabled(True);self.cancel.setEnabled(False)

    def cancel_work(self):
        if self.busy():self.worker.requestInterruption();self.status.setText('Cancellation requested; native inputs remain retained.')

    def closeEvent(self,event):
        if self.busy():self.cancel_work();event.ignore();return
        event.accept()
