"""Saved-data discovery batches with visible budgets, failures, cache hits and resume."""
import json
from pathlib import Path
from PySide6.QtCore import QThread,Signal
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QPlainTextEdit,QComboBox,QSpinBox,QDoubleSpinBox,QFileDialog,QTableWidget,QProgressBar,QTabWidget,QLineEdit,QListWidget
from .batch import BatchStore
from .batch_history import batch_history,batch_detail
from .classification_gui import ForecastPage
from .ui import primary,CollapsibleSection
from .job_pager import JobPager
from .registry_views import job_page
from .resource_gui import ExecutionControls


class BatchWorker(QThread):
    completed=Signal(object);failed=Signal(str);progress=Signal(int,int)
    def __init__(self,operation,parent=None):super().__init__(parent);self.operation=operation
    def run(self):
        try:self.completed.emit(self.operation(self))
        except Exception as error:self.failed.emit(str(error))


class BatchPage(QWidget):
    def __init__(self,horizons,database,locks,parent=None):
        super().__init__(parent);self.horizons=horizons;self.store=BatchStore(database,locks);self.worker=None;self.batch_id=None;self.rules=[];self.history_page=0;self.history_query='';self.history_pages=1
        layout=QVBoxLayout(self);note=QLabel('Discovery screening on completed saved datasets. Reserve final data first: unreserved research loads are conservatively recorded as inspected. Jobs are registered before execution; every buffer, horizon, target and neutral-policy request remains visible. This analysis submits no MT5 extraction or final validation.');note.setWordWrap(True);layout.addWidget(note)
        self.setup=CollapsibleSection('New discovery batch',expanded=True);layout.addWidget(self.setup)
        self.paths=QPlainTextEdit();self.paths.setPlaceholderText('One completed dataset folder per line');self.paths.setMaximumHeight(90);self.setup.body.addWidget(self.paths)
        row=QHBoxLayout();add=QPushButton('Add dataset');add.clicked.connect(self.add_path);row.addWidget(add)
        self.target=QComboBox();self.target.addItems(['Close-to-close','Future candle body','Both targets']);row.addWidget(self.target)
        self.neutral=QComboBox();self.neutral.addItems(['Three-way','Binary (exclude neutral)','Both neutral policies']);row.addWidget(self.neutral)
        self.fraction=QDoubleSpinBox();self.fraction.setRange(.01,.99);self.fraction.setValue(.6);row.addWidget(QLabel('Discovery fraction'));row.addWidget(self.fraction)
        self.budget=QSpinBox();self.budget.setRange(1,10000);self.budget.setValue(100);row.addWidget(QLabel('Maximum jobs'));row.addWidget(self.budget);self.setup.body.addLayout(row)
        self.rule_section=CollapsibleSection('Optional feature / signal variants')
        note=QLabel('No variants means buffer-availability analysis. Each added variant multiplies the job count across every buffer. BUFFER denotes the selected buffer; approved expressions may also reference named buffers from the same configuration. These are discovery rules, not trading instructions.');note.setWordWrap(True);self.rule_section.body.addWidget(note)
        self.rule_feature=QLineEdit('BUFFER');self.rule_long=QLineEdit('BUFFER > 0');self.rule_short=QLineEdit('BUFFER < 0')
        for label,field in [('Feature',self.rule_feature),('Long condition',self.rule_long),('Short condition',self.rule_short)]:
            row=QHBoxLayout();row.addWidget(QLabel(label));row.addWidget(field,1);self.rule_section.body.addLayout(row)
        row=QHBoxLayout();self.rule_mode=QComboBox();self.rule_mode.addItems(['state','event']);row.addWidget(self.rule_mode)
        self.rule_conflict=QComboBox();self.rule_conflict.addItems(['ambiguous','long_priority','short_priority','neutral']);row.addWidget(self.rule_conflict)
        self.add_rule=QPushButton('Add variant');self.add_rule.clicked.connect(self.add_variant);row.addWidget(self.add_rule)
        self.remove_rule=QPushButton('Remove selected');self.remove_rule.clicked.connect(self.remove_variant);row.addWidget(self.remove_rule);self.rule_section.body.addLayout(row)
        self.rule_list=QListWidget();self.rule_list.setMaximumHeight(95);self.rule_section.body.addWidget(self.rule_list);self.setup.body.addWidget(self.rule_section)
        self.execution=ExecutionControls();self.setup.body.addWidget(self.execution)
        self.plan=QPushButton('Register discovery plan');self.plan.clicked.connect(self.plan_batch);self.setup.body.addWidget(self.plan)
        row=QHBoxLayout()
        self.run_button=QPushButton('Run / resume selected batch');primary(self.run_button);self.run_button.clicked.connect(self.run_batch);row.addWidget(self.run_button)
        self.pause=QPushButton('Pause');self.pause.clicked.connect(self.cancel_work);row.addWidget(self.pause);layout.addLayout(row)
        row=QHBoxLayout();self.saved=QComboBox();self.saved.currentIndexChanged.connect(self.select_batch);row.addWidget(self.saved,1)
        self.refresh_button=QPushButton('Refresh history');self.refresh_button.clicked.connect(self.refresh);row.addWidget(self.refresh_button);layout.addLayout(row)
        row=QHBoxLayout();self.history_search=QLineEdit();self.history_search.setMaxLength(160);self.history_search.setPlaceholderText('Find batch by ID or status');row.addWidget(self.history_search,1)
        self.history_find=QPushButton('Find');self.history_find.clicked.connect(self.search_history);self.history_search.returnPressed.connect(self.search_history);row.addWidget(self.history_find)
        self.history_prev=QPushButton('Previous');self.history_prev.clicked.connect(lambda:self.move_history(-1));row.addWidget(self.history_prev)
        self.history_next=QPushButton('Next');self.history_next.clicked.connect(lambda:self.move_history(1));row.addWidget(self.history_next)
        self.history_count=QLabel();row.addWidget(self.history_count);layout.addLayout(row)
        self.progress_bar=QProgressBar();layout.addWidget(self.progress_bar);self.status=QLabel('No batch selected. Horizons use the list at the top of the application.');self.status.setWordWrap(True);layout.addWidget(self.status)
        self.tabs=QTabWidget();self.job_pager=JobPager();self.jobs_table=self.job_pager.table;self.job_pager.selected.connect(self.open_job);self.job_pager.changed.connect(self.page_changed);self.tabs.addTab(self.job_pager,'All planned jobs / failures')
        self.summary=QTableWidget();self.tabs.addTab(self.summary,'Selected job result');self.details=QPlainTextEdit();self.details.setReadOnly(True);self.tabs.addTab(self.details,'Plan / result definitions');layout.addWidget(self.tabs,1)
        self.inputs=[add,self.paths,self.target,self.neutral,self.fraction,self.budget,self.plan,self.saved,self.refresh_button,self.history_search,self.history_find,self.history_prev,self.history_next,self.rule_feature,self.rule_long,self.rule_short,self.rule_mode,self.rule_conflict,self.add_rule,self.remove_rule,self.job_pager,self.setup.toggle,self.execution];self.viewed_batch=None;self.refresh()
    def add_variant(self):
        if len(self.rules)>=64:self.status.setText('At most 64 variants; remove one before adding another.');return
        rule={'feature':self.rule_feature.text(),'long':self.rule_long.text(),'short':self.rule_short.text(),'mode':self.rule_mode.currentText(),'conflict_policy':self.rule_conflict.currentText()}
        self.rules.append(rule);self.rule_list.addItem(f"{len(self.rules)}. {rule['mode']} | long: {rule['long']} | short: {rule['short']}")
    def remove_variant(self):
        index=self.rule_list.currentRow()
        if 0<=index<len(self.rules):self.rules.pop(index);self.rule_list.takeItem(index)
    def busy(self):return self.worker is not None and self.worker.isRunning()
    def cancel_work(self):
        if self.busy():self.worker.requestInterruption();self.status.setText('Pause requested; current calculation stops at a checkpoint. Registered attempts remain recorded.')
    def update_controls(self):
        for field in self.inputs:field.setEnabled(not self.busy())
        self.history_prev.setEnabled(not self.busy() and self.history_page>0)
        self.history_next.setEnabled(not self.busy() and self.history_page+1<self.history_pages)
        self.run_button.setEnabled(not self.busy() and self.batch_id is not None and getattr(self,'selected_status',None)!='rejected');self.pause.setEnabled(self.busy())
    def start(self,operation,completed,*,refresh_on_finish=True):
        if self.busy():return
        self.worker=BatchWorker(operation,self);self.worker.completed.connect(completed);self.worker.failed.connect(lambda text:self.status.setText('Batch: '+text));self.worker.finished.connect(self.refresh if refresh_on_finish else self.update_controls)
        self.worker.progress.connect(lambda done,total:self.progress_bar.setValue(int(100*done/max(1,total))));self.worker.start();self.update_controls()
    def add_path(self):
        selected=QFileDialog.getExistingDirectory(self,'Add completed saved dataset')
        if selected:self.paths.appendPlainText(selected)
    def plan_batch(self):
        try:
            paths=[Path(v.strip()) for v in self.paths.toPlainText().splitlines() if v.strip()];options=self.discovery_options()
            self.start(lambda worker:self.store.plan(paths,**options),self.planned)
        except Exception as error:self.status.setText('Planning: '+str(error))
    def discovery_options(self):
        return {'horizons':[int(v.strip()) for v in self.horizons.text().split(',')],
            'rules':[dict(rule) for rule in self.rules],'budget':self.budget.value(),'discovery_fraction':self.fraction.value(),'execution':self.execution.document(),
            'targets':('close','body') if self.target.currentIndex()==2 else ('close',) if self.target.currentIndex()==0 else ('body',),
            'neutral_modes':('three_way','conditional_binary') if self.neutral.currentIndex()==2 else ('three_way',) if self.neutral.currentIndex()==0 else ('conditional_binary',)}
    def planned(self,batch):self.batch_id=batch;self.clear_history_filter();self.status.setText('Plan saved. Review job count and scope, then Run. Every request remains registered; duplicate task identities reuse verified work.')
    def run_batch(self):
        if not self.batch_id:return
        batch=self.batch_id;self.progress_bar.setValue(0);self.status.setText('Executing the saved plan with its registered CPU and memory settings.')
        self.start(lambda worker:self.store.run(batch,cancelled=worker.isInterruptionRequested,progress=worker.progress.emit),lambda _:self.status.setText('Batch stopped. Inspect all job statuses, failures and cache hits below. Paused jobs can resume from this exact plan.'))
    def clear_history_filter(self):
        self.history_query='';self.history_search.clear();self.history_page=0
    def load_history(self,selected=None):
        packet=batch_history(self.store,self.history_query,self.history_page,selected=selected)
        self.history_page=packet['page'];self.history_pages=packet['pages'];self.saved.blockSignals(True)
        try:
            self.saved.clear()
            for row in packet['rows']:self.saved.addItem(row['created'][:19]+' | '+row['status']+' | '+row['id'][:10],row['id'])
            index=self.saved.findData(selected) if selected is not None else -1
            self.saved.setCurrentIndex(index if index>=0 else (0 if packet['rows'] else -1))
        finally:self.saved.blockSignals(False)
        self.history_count.setText(f"{packet['total']} batches | {packet['page']+1}/{packet['pages']}")
    def search_history(self):
        self.history_query=self.history_search.text();self.history_page=0;self.load_history();self.select_batch()
    def move_history(self,delta):
        self.history_page=max(0,self.history_page+delta);self.load_history();self.select_batch()
    def open_saved_batch(self,identity):
        if self.busy():return
        # A workflow handoff must open exactly its linked batch, not a filtered substitute.
        try:batch_detail(self.store,identity)
        except ValueError as error:self.status.setText(str(error));return
        self.clear_history_filter();self.batch_id=identity;self.refresh()
    def refresh(self,*_):
        # A selected batch's status can change during execution. Clear a filter
        # that no longer includes it rather than silently switching plans.
        selected=self.batch_id
        if selected and self.history_query:
            packet=batch_history(self.store,self.history_query,selected=selected)
            if not any(row['id']==selected for row in packet['rows']):self.clear_history_filter()
        self.load_history(selected);self.select_batch();self.update_controls()
    def select_batch(self,*_):
        self.batch_id=self.saved.currentData();batch=self.batch_id;self.selected_status=None;self.summary.setRowCount(0);self.details.clear()
        changed=batch!=self.viewed_batch
        self.job_pager.set_source((lambda query:job_page(self.store,'Discovery',batch,query)) if batch else None,reset=changed);self.viewed_batch=batch
        if self.batch_id:
            row=batch_detail(self.store,self.batch_id);self.selected_status=row['status'];self.details.setPlainText(json.dumps({**row,'visible_jobs':self.rows,'note':'Click a job to load its definition/result; page and filter to inspect every request.'},indent=2))
            if changed:self.setup.setExpanded(False);self.status.setText(row['error'] or 'Saved batch '+row['status']+'. Run resumes these registered settings. Expand New discovery batch to prepare another plan.')
        else:
            self.status.setText('No saved batch matches this history search. Register a batch or change the search.')
        self.update_controls()
    def page_changed(self,packet):self.rows=packet['rows']
    def open_result(self,row,*_):
        job=self.job_pager.record_at(row)
        if job is not None:self.open_job(job)
    def open_job(self,record):
        if self.busy():return
        batch=self.batch_id;ordinal=record['ordinal']
        def operation(worker):
            with self.store.db() as db:job=dict(db.execute('SELECT * FROM jobs WHERE batch=? AND ordinal=?',(batch,ordinal)).fetchone())
            result=self.store.load(job['path'],job['task_id']) if job['status'] in ('completed','cached') else None
            return job,result
        def completed(payload):
            job,result=payload
            if result is None:
                self.details.setPlainText(json.dumps(job,indent=2));self.tabs.setCurrentWidget(self.details);self.status.setText(job.get('error') or 'This registered job has no completed result.');return
            summary,metadata=result;ForecastPage.fill(self.summary,summary);self.details.setPlainText(json.dumps(metadata,indent=2));self.tabs.setCurrentWidget(self.summary);self.status.setText(f"Opened saved job {job['ordinal']} ({job['task_id'][:12]}).")
        self.start(operation,completed,refresh_on_finish=False)
