"""One saved run for extraction and predeclared discovery; final tests stay manual."""
import json,time
from pathlib import Path
from PySide6.QtCore import Signal,QTimer
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QComboBox,QTableWidget,QPlainTextEdit,QProgressBar
from .batch_gui import BatchWorker
from .ui import CollapsibleSection,primary
from .workflows import WorkflowStore
from .job_pager import JobPager
from .registry_views import workflow_job_page,workflow_trial_page


class WorkflowPage(QWidget):
    discovery_requested=Signal(str)
    setup_requested=Signal()
    extraction_requested=Signal()

    def __init__(self,extractions,batch,parent=None):
        super().__init__(parent);self.extractions=extractions;self.batch=batch;self.worker=None;self.workflow_id=None
        self.store=WorkflowStore(Path(extractions.store.path).parent/'workflows.sqlite3',extractions.store,batch.store)
        layout=QVBoxLayout(self)
        note=QLabel('Run predeclared discovery alongside MT5 extractions. Final validation remains a separate operation.');note.setWordWrap(True);layout.addWidget(note)
        self.setup=CollapsibleSection('New automated workflow',expanded=True);layout.addWidget(self.setup)
        row=QHBoxLayout();self.extraction_setup=QPushButton('1. Prepare extraction plan');self.extraction_setup.clicked.connect(self.extraction_requested.emit);row.addWidget(self.extraction_setup)
        self.discovery_setup=QPushButton('2. Choose discovery settings');self.discovery_setup.clicked.connect(self.setup_requested.emit);row.addWidget(self.discovery_setup);row.addStretch();self.setup.body.addLayout(row)
        row=QHBoxLayout();row.addWidget(QLabel('Extraction plan'));self.extraction_plans=QComboBox();row.addWidget(self.extraction_plans,1)
        self.refresh_button=QPushButton('Refresh plans');self.refresh_button.clicked.connect(self.refresh);row.addWidget(self.refresh_button);self.setup.body.addLayout(row)
        self.settings=QLabel();self.settings.setWordWrap(True);self.setup.body.addWidget(self.settings)
        self.register=QPushButton('3. Save combined workflow');self.register.clicked.connect(self.plan_workflow);self.setup.body.addWidget(self.register)
        row=QHBoxLayout()
        self.run_button=QPushButton('Run / resume workflow');primary(self.run_button);self.run_button.clicked.connect(self.run_workflow);row.addWidget(self.run_button)
        self.pause=QPushButton('Pause');self.pause.clicked.connect(self.cancel_work);row.addWidget(self.pause);layout.addLayout(row)
        row=QHBoxLayout();self.saved=QComboBox();self.saved.currentIndexChanged.connect(self.select_workflow);row.addWidget(self.saved,1)
        self.open_results=QPushButton('Open discovery jobs');self.open_results.clicked.connect(self.open_discovery);row.addWidget(self.open_results);layout.addLayout(row)
        self.progress_bar=QProgressBar();layout.addWidget(self.progress_bar)
        self.plan_summary=QLabel('');self.plan_summary.setWordWrap(True);layout.addWidget(self.plan_summary)
        self.status=QLabel('No combined workflow selected. Final data must be reserved before research.');self.status.setWordWrap(True);layout.addWidget(self.status)
        self.view_mode=QComboBox();self.view_mode.addItems(['Execution jobs','Predeclared discovery family']);self.view_mode.currentIndexChanged.connect(self.change_view)
        self.job_pager=JobPager(columns=[('stage','Step'),('ordinal','Job'),('status','Status'),('job_id','Native request'),('elapsed','Seconds'),('error','Error')]);self.job_pager.toolbar.insertWidget(0,self.view_mode);self.table=self.job_pager.table;self.job_pager.changed.connect(self.page_changed);self.job_pager.selected.connect(self.show_job);layout.addWidget(self.job_pager,1)
        self.definitions=CollapsibleSection('Saved plan, stages and all trial definitions')
        self.details=QPlainTextEdit();self.details.setReadOnly(True);self.definitions.body.addWidget(self.details);layout.addWidget(self.definitions)
        self.timer=QTimer(self);self.timer.setInterval(1000);self.timer.timeout.connect(self.elapsed_update);self.started=None
        self.inputs=[self.extraction_setup,self.discovery_setup,self.extraction_plans,self.refresh_button,self.register,self.saved,self.view_mode,self.job_pager,self.setup.toggle];self.viewed_workflow=None;self.discovery_count=0
        self.refresh()

    def showEvent(self,event):
        super().showEvent(event)
        if not self.busy():self.refresh()

    def busy(self):return self.worker is not None and self.worker.isRunning()

    def controls(self):
        for field in self.inputs:field.setEnabled(not self.busy())
        self.run_button.setEnabled(not self.busy() and self.workflow_id is not None and not getattr(self,'owned',False) and getattr(self,'selected_status',None) in ('ready','running','paused','waiting','needs_attention','completed'))
        self.pause.setEnabled(self.busy());self.open_results.setEnabled(not self.busy() and self.discovery_count>0)

    def elapsed_update(self):
        if self.started is not None:self.progress_bar.setFormat(f'%v / %m checkpoints | {time.monotonic()-self.started:.0f}s elapsed')

    def work(self,operation,completed):
        if self.busy():return
        self.worker=BatchWorker(operation,self);self.worker.completed.connect(completed);self.worker.failed.connect(lambda text:self.status.setText('Workflow: '+text));self.worker.finished.connect(self.finished)
        self.worker.progress.connect(lambda done,total:(self.progress_bar.setRange(0,total),self.progress_bar.setValue(done)))
        self.started=time.monotonic();self.timer.start();self.worker.start();self.controls()

    def finished(self):
        self.elapsed_update();self.timer.stop();self.refresh();self.extractions.refresh();self.batch.refresh()

    def plan_workflow(self):
        try:
            extraction=self.extraction_plans.currentData()
            if not extraction:raise ValueError('Register an extraction plan first')
            options=self.batch.discovery_options()
            self.work(lambda worker:self.store.plan(extraction,**options),self.planned)
        except Exception as error:self.status.setText(str(error))

    def planned(self,workflow):
        self.workflow_id=workflow;self.status.setText('Combined plan saved. Review extraction and discovery counts below, then Run. Every request remains in the family.')

    def run_workflow(self):
        if not self.workflow_id:return
        workflow=self.workflow_id;self.progress_bar.setValue(0);self.status.setText('Running the saved workflow. Pausing retains the current native attempt and completed analysis jobs.')
        self.work(lambda worker:self.store.run(workflow,cancelled=worker.isInterruptionRequested,progress=worker.progress.emit),self.stopped)

    def stopped(self,_):
        row=self.store.get(self.workflow_id)
        self.status.setText('Workflow '+row['status'].replace('_',' ')+'. '+(row['error'] or 'Inspect all extraction and discovery jobs below.'))

    def cancel_work(self):
        if self.busy():self.worker.requestInterruption();self.status.setText('Pausing at the next checkpoint. The original MT5 job remains retained.')

    def refresh(self,*_):
        previous=self.extraction_plans.currentData() or self.extractions.plan_id
        self.extraction_plans.clear()
        for row in self.extractions.store.recent():
            if row['status'] in ('ready','running','paused','waiting','completed'):self.extraction_plans.addItem(row['created'][:19]+' | '+row['id'][:10]+' | '+row['status'],row['id'])
        self.extraction_plans.setCurrentIndex(max(0,self.extraction_plans.findData(previous)))
        try:
            options=self.batch.discovery_options()
            execution=options['execution'];mode='inline serial' if execution['mode']=='inline' else f"{execution['workers']} CPU workers, {execution['worker_memory_mib']} MiB each"
            self.settings.setText(f"Current discovery settings: horizons {options['horizons']} | {', '.join(options['targets'])} | {', '.join(options['neutral_modes'])} | prefix {options['discovery_fraction']:.0%} | {len(options['rules']) or 'availability-only'} rule variants | maximum {options['budget']} jobs | {mode}. Settings are frozen when you save the workflow.")
        except Exception as error:self.settings.setText('Discovery settings need attention: '+str(error))
        previous=self.workflow_id;self.saved.blockSignals(True);self.saved.clear()
        for row in self.store.recent():self.saved.addItem(row['created'][:19]+' | '+row['status'].replace('_',' ')+' | '+row['id'][:10],row['id'])
        self.saved.setCurrentIndex(max(0,self.saved.findData(previous)));self.saved.blockSignals(False);self.select_workflow();self.controls()

    def select_workflow(self,*_):
        self.workflow_id=self.saved.currentData();self.selected_status=None;self.discovery_rows=[];self.discovery_count=0;self.owned=False;self.details.clear();self.plan_summary.clear()
        if self.workflow_id:
            row=self.store.get(self.workflow_id);request=json.loads(row['request']);self.selected_status=row['status']
            self.owned=bool(request.get('owner_context'))
            if self.viewed_workflow is None or self.viewed_workflow[0]!=self.workflow_id:
                self.setup.setExpanded(False);self.status.setText(row['error'] or 'Saved workflow '+row['status'].replace('_',' ')+'. Run resumes the registered settings.')
            self.plan_summary.setText(f"Saved workflow: {request.get('planned_extractions','N/A')} extractions + {request.get('planned_discovery_jobs','N/A')} discovery jobs | {row['status'].replace('_',' ')} | failures and duplicate requests retained")
            if self.owned:self.plan_summary.setText(self.plan_summary.text()+' | Run through Research stages')
            with self.batch.store.db() as db:self.discovery_count=db.execute('SELECT COUNT(*) FROM jobs WHERE batch=?',(row['discovery_id'],)).fetchone()[0]
            workflow=self.workflow_id
            loader=(lambda query:workflow_trial_page(self.store,workflow,query)) if self.view_mode.currentIndex()==1 else (lambda query:workflow_job_page(self.extractions.store,request['extraction_id'],self.batch.store,row['discovery_id'],query))
            self.job_pager.set_source(loader,reset=self.viewed_workflow!=(workflow,self.view_mode.currentIndex()),order_by='stage_rank')
            self.details.setPlainText(json.dumps({'workflow':row,'visible_jobs':self.job_pager.rows,'note':'Choose a row to inspect one full definition. All predeclared trials are available in the family view.'},indent=2))
        else:self.job_pager.set_source(None)
        self.viewed_workflow=(self.workflow_id,self.view_mode.currentIndex());self.controls()

    def change_view(self,*_):self.select_workflow()

    def page_changed(self,packet):self.discovery_rows=[r for r in packet['rows'] if r['stage']=='Discovery']

    def show_job(self,record):
        row=self.store.get(self.workflow_id);request=json.loads(row['request'])
        if record['stage']=='Predeclared':
            store=self.store;sql='SELECT * FROM trials WHERE workflow=? AND ordinal=?';identity=self.workflow_id
        elif record['stage']=='Extraction':
            store=self.extractions.store;sql='SELECT * FROM jobs WHERE plan=? AND ordinal=?';identity=request['extraction_id']
        else:
            store=self.batch.store;sql='SELECT * FROM jobs WHERE batch=? AND ordinal=?';identity=row['discovery_id']
        with store.db() as db:job=dict(db.execute(sql,(identity,record['ordinal'])).fetchone())
        self.details.setPlainText(json.dumps({'workflow':row,'selected':job},indent=2));self.definitions.setExpanded(True)

    def open_discovery(self):
        if self.workflow_id:self.discovery_requested.emit(self.store.get(self.workflow_id)['discovery_id'])
