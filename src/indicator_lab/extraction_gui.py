"""Typed extraction plans using saved feed/profile references and durable attempts."""
import json
from pathlib import Path
from dataclasses import replace
from PySide6.QtCore import Signal,QDateTime,QTimeZone
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QPushButton,QComboBox,QSpinBox,QCheckBox,QTableWidget,QPlainTextEdit,QFileDialog,QDateTimeEdit
from .batch_gui import BatchWorker
from .extraction_batches import ExtractionStore
from .input_metadata import ParameterPlan
from .graph_family import GraphFamily,load_graph_family
from .configurations import IndicatorConfiguration,BufferDefinition
from .library import LibraryStore
from .storage import load_bundle
from .bridge import terminal_identity
from .ui import primary,CollapsibleSection
from .job_pager import JobPager
from .registry_views import job_page


class ExtractionPage(QWidget):
    paths_ready=Signal(object)
    def __init__(self,library,parent=None):
        super().__init__(parent);self.store=ExtractionStore(Path(library).parent/'extractions.sqlite3',library);self.worker=None;self.reference=None;self.parameter_plan=None;self.plan_id=None
        layout=QVBoxLayout(self);note=QLabel('Plan serial MT5 historical extractions from a saved parameter plan. A configured reference snapshot binds feed identity and buffer declarations. No orders are submitted. Retained snapshot reuse is explicit and does not mean a fresh broker read.');note.setWordWrap(True);layout.addWidget(note)
        self.setup=CollapsibleSection('New MT5 extraction plan',expanded=True);layout.addWidget(self.setup)
        row=QHBoxLayout();self.reference_button=QPushButton('1. Choose reference snapshot');self.reference_button.clicked.connect(self.choose_reference);row.addWidget(self.reference_button)
        self.saved_parameters=QComboBox();self.saved_parameters.setPlaceholderText('Saved parameter plans');row.addWidget(self.saved_parameters,1);self.load_parameters=QPushButton('2. Use saved plan');self.load_parameters.clicked.connect(self.use_saved);row.addWidget(self.load_parameters)
        self.import_parameters=QPushButton('Import parameter plan');self.import_parameters.clicked.connect(self.choose_parameter_plan);row.addWidget(self.import_parameters);self.setup.body.addLayout(row)
        self.import_graphs=QPushButton('Import source graph family...');self.import_graphs.clicked.connect(self.choose_graph_family);self.setup.body.addWidget(self.import_graphs)
        self.reference_note=QLabel('Choose a configured native snapshot first; prices are not displayed here.');self.reference_note.setWordWrap(True);self.setup.body.addWidget(self.reference_note)
        row=QHBoxLayout();row.addWidget(QLabel('Terminal data folder'));self.data_path=QLineEdit();row.addWidget(self.data_path,1);self.setup.body.addLayout(row)
        row=QHBoxLayout();self.symbols=QLineEdit();self.timeframes=QLineEdit('H1');self.warmup=QSpinBox();self.warmup.setRange(0,99999);self.warmup.setValue(100);self.budget=QSpinBox();self.budget.setRange(1,10000);self.budget.setValue(100)
        for label,field in [('Symbols (comma separated)',self.symbols),('Timeframes',self.timeframes),('Warm-up',self.warmup),('Job budget',self.budget)]:row.addWidget(QLabel(label));row.addWidget(field)
        self.setup.body.addLayout(row);row=QHBoxLayout();self.start=QDateTimeEdit();self.stop=QDateTimeEdit()
        for label,field in [('From',self.start),('Through',self.stop)]:field.setTimeZone(QTimeZone.UTC);field.setCalendarPopup(True);field.setDisplayFormat('yyyy-MM-dd HH:mm:ss');row.addWidget(QLabel(label));row.addWidget(field)
        self.setup.body.addLayout(row);date_note=QLabel('Dates include both endpoints and use the source clock; conversion to UTC has not been verified.');date_note.setWordWrap(True);self.setup.body.addWidget(date_note)
        self.invariant=QCheckBox('I declare these buffer roles, shifts and availability lags valid for every chosen parameter setting');self.setup.body.addWidget(self.invariant)
        self.reuse=QCheckBox('Reuse checked retained exact snapshots (not a fresh broker read)');self.setup.body.addWidget(self.reuse)
        self.plan_button=QPushButton('3. Register extraction plan');self.plan_button.clicked.connect(self.plan_extractions);self.setup.body.addWidget(self.plan_button)
        row=QHBoxLayout()
        self.run_button=QPushButton('Run / resume observations');primary(self.run_button);self.run_button.clicked.connect(self.run_plan);row.addWidget(self.run_button)
        self.pause=QPushButton('Stop observing (retain MT5 job)');self.pause.clicked.connect(self.cancel_work);row.addWidget(self.pause);layout.addLayout(row)
        row=QHBoxLayout();self.saved=QComboBox();self.saved.currentIndexChanged.connect(self.select_plan);row.addWidget(self.saved,1)
        self.refresh_button=QPushButton('Refresh plans');self.refresh_button.clicked.connect(self.refresh);row.addWidget(self.refresh_button)
        self.send=QPushButton('Send all completed snapshots to discovery');self.send.clicked.connect(self.send_completed);row.addWidget(self.send);layout.addLayout(row)
        self.status=QLabel('No extraction submitted. Prepare the research worker in Data & MT5 before running.');self.status.setWordWrap(True);layout.addWidget(self.status)
        self.job_pager=JobPager();self.table=self.job_pager.table;self.job_pager.changed.connect(self.page_changed);self.job_pager.selected.connect(self.show_job);layout.addWidget(self.job_pager,1);self.details=QPlainTextEdit();self.details.setReadOnly(True);self.details.setMaximumHeight(130);layout.addWidget(self.details)
        self.inputs=[self.reference_button,self.saved_parameters,self.load_parameters,self.import_parameters,self.import_graphs,self.data_path,self.symbols,self.timeframes,self.warmup,self.budget,self.start,self.stop,self.invariant,self.reuse,self.plan_button,self.saved,self.refresh_button,self.job_pager,self.setup.toggle];self.viewed_plan=None;self.refresh()
    def busy(self):return self.worker is not None and self.worker.isRunning()
    def controls(self):
        for field in self.inputs:field.setEnabled(not self.busy())
        self.run_button.setEnabled(not self.busy() and self.plan_id is not None and getattr(self,'plan_status',None) in ('ready','running','paused','waiting','completed'));self.pause.setEnabled(self.busy());self.send.setEnabled(not self.busy() and any(self.job_pager.packet['counts'].get(s,0) for s in ('completed','cached')))
        for field in [self.start,self.stop]:field.setEnabled(not self.busy() and self.reference is not None)
    def cancel_work(self):
        if self.busy():self.worker.requestInterruption();self.status.setText('Stopping observation at the next bounded checkpoint; the original MT5 job remains retained.')
    def work(self,operation,completed):
        if self.busy():return
        self.worker=BatchWorker(operation,self);self.worker.completed.connect(completed);self.worker.failed.connect(lambda text:self.status.setText('Extraction: '+text));self.worker.finished.connect(self.refresh)
        self.worker.progress.connect(lambda done,total:self.status.setText(f'Extraction observation: {done}/{total} jobs reached a checkpoint. Native attempt IDs remain retained.'))
        self.worker.start();self.controls()
    def choose_reference(self):
        path=QFileDialog.getExistingDirectory(self,'Choose configured native reference snapshot')
        if path:self.read_reference(Path(path))
    def read_reference(self,path):
        def operation(worker):
            data=load_bundle(path,native_only=True)
            if not data.buffer_definitions:raise ValueError('Choose a configured native reference with explicit buffers')
            return data.manifest
        def completed(manifest):
            self.reference=manifest;self.parameter_plan=None;self.invariant.setChecked(False);self.symbols.setText(manifest['symbol']);self.timeframes.setText(manifest['timeframe']);self.warmup.setValue(manifest['warmup_rows'])
            for field,key in [(self.start,'requested_start'),(self.stop,'requested_stop')]:field.setDateTime(QDateTime.fromSecsSinceEpoch(manifest['provenance'][key],QTimeZone.UTC))
            resolved=Path(path).resolve()
            if len(resolved.parents)>5 and resolved.parent.name=='jobs' and terminal_identity(resolved.parents[5])==manifest['provenance']['terminal_id']:self.data_path.setText(str(resolved.parents[5]))
            self.saved_parameters.clear()
            for row in LibraryStore(self.store.library).research_definitions('parameter_plan',manifest['indicator']['configuration_id']):self.saved_parameters.addItem(row['alias'],row['document'])
            if self.saved_parameters.count():self.saved_parameters.setCurrentIndex(0)
            self.reference_note.setText(f"Reference {manifest['symbol']} {manifest['timeframe']} | feed {manifest['source_id'][:12]} | {len(manifest['indicator']['buffers'])} explicit buffers | synthetic: {manifest['synthetic']}")
            self.status.setText('Reference loaded. Choose a saved parameter plan or import one, then review the settings below.')
        self.work(operation,completed)
    def use_saved(self):
        try:
            if self.saved_parameters.currentData() is None:raise ValueError('Save a parameter plan in Indicators first, or import one')
            self.parameter_plan=ParameterPlan.from_dict(self.saved_parameters.currentData());self.status.setText('Parameter plan loaded: '+str(self.parameter_plan.estimate()))
        except Exception as error:self.status.setText(str(error))
    def choose_parameter_plan(self):
        path,_=QFileDialog.getOpenFileName(self,'Import saved parameter plan',filter='JSON (*.json)')
        if path:
            try:
                if Path(path).stat().st_size>1048576:raise ValueError('Parameter plan exceeds 1 MiB')
                self.parameter_plan=ParameterPlan.from_dict(json.loads(Path(path).read_text(encoding='utf-8')));self.status.setText('Parameter plan loaded: '+str(self.parameter_plan.estimate()))
            except Exception as error:self.status.setText(str(error))
    def choose_graph_family(self):
        path,_=QFileDialog.getOpenFileName(self,'Import explicit source graph variants',filter='JSON (*.json)')
        if path:
            try:
                family=load_graph_family(path)
                if self.reference is not None:family.verify_reference(self.reference)
                self.parameter_plan=family
                self.invariant.setChecked(False)
                self.status.setText(f'{len(family.variants)} graph variants loaded; verify buffer timing and register.')
            except Exception as error:self.status.setText(str(error))
    def plan_extractions(self):
        try:
            if self.reference is None or self.parameter_plan is None:raise ValueError('Choose a reference and parameter plan first')
            if not self.invariant.isChecked():raise ValueError('Confirm buffer timing/role invariance before registering parameter variants')
            parameter=self.parameter_plan;reference=self.reference
            if isinstance(parameter,GraphFamily):parameter.verify_reference(reference)
            elif IndicatorConfiguration.from_dict(reference['indicator']['configuration']).definition!=parameter.configuration.definition:raise ValueError('Reference belongs to a different indicator definition')
            buffers=tuple(BufferDefinition(**{**b,'configuration_id':parameter.configuration.configuration_id,'sentinels':tuple(b['sentinels'])}) for b in reference['indicator']['buffers'])
            args=(parameter,Path(self.data_path.text()),reference,buffers,[s.strip() for s in self.symbols.text().split(',') if s.strip()],[s.strip() for s in self.timeframes.text().split(',') if s.strip()],int(self.start.dateTime().toSecsSinceEpoch()),int(self.stop.dateTime().toSecsSinceEpoch()))
            options={'warmup_rows':self.warmup.value(),'budget':self.budget.value(),'reuse_snapshots':self.reuse.isChecked(),'buffer_declaration':'Owner explicitly declares buffer roles, shifts and availability invariant for all chosen parameter settings'}
            self.work(lambda worker:self.store.plan(*args,**options),self.planned)
        except Exception as error:self.status.setText(str(error))
    def planned(self,plan):self.plan_id=plan;self.status.setText('All extraction requests registered. Review the saved plan, then Run. This does not open research/final data.')
    def run_plan(self):
        if not self.plan_id:return
        plan=self.plan_id;self.work(lambda worker:self.store.run(plan,cancelled=worker.isInterruptionRequested,progress=worker.progress.emit),lambda _:self.status.setText('Observation stopped or completed. Inspect statuses; Run resumes retained IDs and never restarts merely on a timeout.'))
    def refresh(self,*_):
        previous=self.plan_id;self.saved.blockSignals(True);self.saved.clear()
        for row in self.store.recent():self.saved.addItem(row['id'][:12]+' | '+row['status'],row['id'])
        self.saved.setCurrentIndex(max(0,self.saved.findData(previous)));self.saved.blockSignals(False);self.select_plan();self.controls()
    def select_plan(self,*_):
        self.plan_id=self.saved.currentData();plan_id=self.plan_id
        if plan_id and plan_id!=self.viewed_plan:self.setup.setExpanded(False)
        self.job_pager.set_source((lambda query:job_page(self.store,'Extraction',plan_id,query)) if plan_id else None,reset=plan_id!=self.viewed_plan);self.viewed_plan=plan_id
        self.plan_status=None;self.details.clear()
        if self.plan_id:
            plan=next(r for r in self.store.recent() if r['id']==self.plan_id);self.plan_status=plan['status'];self.details.setPlainText(json.dumps({'plan':plan,'visible_jobs':self.rows},indent=2))
        self.controls()
    def page_changed(self,packet):self.rows=packet['rows']
    def show_job(self,record):
        with self.store.db() as db:job=dict(db.execute('SELECT * FROM jobs WHERE plan=? AND ordinal=?',(self.plan_id,record['ordinal'])).fetchone())
        self.details.setPlainText(json.dumps(job,indent=2))
    def send_completed(self):
        with self.store.db() as db:paths=[r['path'] for r in db.execute("SELECT path FROM jobs WHERE plan=? AND status IN ('completed','cached') ORDER BY ordinal",(self.plan_id,))]
        if paths:self.paths_ready.emit(paths)
