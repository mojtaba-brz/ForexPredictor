"""Guided coarse/refinement registration and explicit frozen-final handoff."""
import json,time
from pathlib import Path
from PySide6.QtCore import Signal,QTimer,QDateTime,QTimeZone
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QComboBox,QSpinBox,QPushButton,QPlainTextEdit,QProgressBar,QTabWidget
from .batch_gui import BatchWorker
from .job_pager import JobPager
from .ui import CollapsibleSection,primary
from .research_stages import ResearchStages
from .campaign_history import campaign_history


def ordinals(text):return [int(value.strip()) for value in text.split(',') if value.strip()]


class ResearchStagesPage(QWidget):
    validation_requested=Signal(object)
    discovery_requested=Signal()
    extraction_requested=Signal()
    case_requested=Signal(object)
    def __init__(self,workflows,batch,locked,parent=None):
        super().__init__(parent);self.flows=workflows;self.batch=batch;self.locked=locked;self.worker=None;self.campaign_id=None;self.stage_id=None;self.chosen=None;self.viewed=None;self.tunable=False;self.final_state=None;self.stage_state=None
        self.history_page=0;self.history_query=''
        self.store=ResearchStages(workflows.store.path.parent/'research_stages.sqlite3',workflows.store,locked.store)
        layout=QVBoxLayout(self);note=QLabel('Coarse discovery → declared refinement → frozen final validation. One native market/timeframe cohort per campaign. No automatic winner or significance selection.');note.setWordWrap(True);layout.addWidget(note)
        row=QHBoxLayout();self.saved=QComboBox();self.saved.currentIndexChanged.connect(self.select_campaign);row.addWidget(self.saved,1);self.refresh_button=QPushButton('Refresh');self.refresh_button.clicked.connect(self.refresh);row.addWidget(self.refresh_button);layout.addLayout(row)
        row=QHBoxLayout();self.history_search=QLineEdit();self.history_search.setMaxLength(160);self.history_search.setPlaceholderText('Find campaign by name or full ID');row.addWidget(self.history_search,1)
        self.history_find=QPushButton('Find');self.history_find.clicked.connect(self.search_history);self.history_search.returnPressed.connect(self.search_history);row.addWidget(self.history_find)
        self.history_prev=QPushButton('Previous');self.history_prev.clicked.connect(lambda:self.move_history(-1));row.addWidget(self.history_prev)
        self.history_next=QPushButton('Next');self.history_next.clicked.connect(lambda:self.move_history(1));row.addWidget(self.history_next)
        self.history_count=QLabel();row.addWidget(self.history_count);layout.addLayout(row)
        self.context=QLabel('Choose a reserved final period. Historical data already inspected cannot be declared fresh.');self.context.setWordWrap(True);layout.addWidget(self.context)
        self.workspace=QTabWidget();self.setup_page=QWidget();setup_layout=QVBoxLayout(self.setup_page);self.run_page=QWidget();run_layout=QVBoxLayout(self.run_page);self.final_page=QWidget();final_layout=QVBoxLayout(self.final_page);definition_page=QWidget();definition_layout=QVBoxLayout(definition_page)
        self.workspace.addTab(self.setup_page,'Campaign / stage setup');self.workspace.addTab(self.run_page,'Run & cases');self.workspace.addTab(self.final_page,'Finalists');self.workspace.addTab(definition_page,'Definitions');layout.addWidget(self.workspace,1)
        self.create_section=CollapsibleSection('New research campaign',expanded=True);self.reservations=QComboBox();self.create_section.body.addWidget(self.reservations)
        row=QHBoxLayout();reserve=QPushButton('Reserve final data first');reserve.clicked.connect(lambda:self.validation_requested.emit(None));row.addWidget(reserve);self.label=QLineEdit();self.label.setPlaceholderText('Research family name');row.addWidget(self.label,1);self.create_section.body.addLayout(row)
        self.question=QLineEdit();self.question.setPlaceholderText('Declare the research question and selection policy before discovery');self.create_section.body.addWidget(self.question)
        row=QHBoxLayout();row.addWidget(QLabel('Total case budget'));self.budget=QSpinBox();self.budget.setRange(1,10000);self.budget.setValue(1000);row.addWidget(self.budget);self.create=QPushButton('Create campaign');self.create.clicked.connect(self.create_campaign);row.addWidget(self.create);self.create_section.body.addLayout(row);setup_layout.addWidget(self.create_section)
        self.stage_section=CollapsibleSection('Register discovery / refinement stage');row=QHBoxLayout();self.extractions=QComboBox();row.addWidget(self.extractions,1);self.kind=QComboBox();self.kind.addItem('Coarse: predeclared defaults','coarse');self.kind.addItem('Refinement: selected discovery cases','refinement');row.addWidget(self.kind);self.stage_section.body.addLayout(row)
        row=QHBoxLayout();inputs=QPushButton('Extraction plans');inputs.clicked.connect(self.extraction_requested.emit);row.addWidget(inputs);settings=QPushButton('Discovery settings');settings.clicked.connect(self.discovery_requested.emit);row.addWidget(settings);self.stage_section.body.addLayout(row)
        note=QLabel('Uses current discovery horizons/rules/targets/CPU settings, with the reserved discovery end instead of the fractional prefix. Register broad indicator defaults before running.');note.setWordWrap(True);self.stage_section.body.addWidget(note)
        self.parents=QLineEdit();self.parents.setPlaceholderText('Selected parent case numbers, comma separated (refinement only)');self.stage_section.body.addWidget(self.parents)
        self.reason=QLineEdit();self.reason.setPlaceholderText('Why are these discovery inputs / parent cases selected?');self.stage_section.body.addWidget(self.reason)
        self.exclusion=QLineEdit('Not selected for this refinement');self.exclusion.setToolTip('Recorded separately for every other case of the selected parent stages');self.stage_section.body.addWidget(self.exclusion)
        self.register=QPushButton('Register stage and every planned case');self.register.clicked.connect(self.register_stage);self.stage_section.body.addWidget(self.register);setup_layout.addWidget(self.stage_section);setup_layout.addStretch()
        row=QHBoxLayout();self.stage_choice=QComboBox();self.stage_choice.currentIndexChanged.connect(self.select_stage);row.addWidget(self.stage_choice,1);self.run_button=QPushButton('Run / resume stage');primary(self.run_button);self.run_button.clicked.connect(self.run_stage);row.addWidget(self.run_button);self.pause=QPushButton('Pause');self.pause.clicked.connect(self.cancel_work);row.addWidget(self.pause);self.abandon=QPushButton('Abandon with reason');self.abandon.clicked.connect(self.abandon_stage);row.addWidget(self.abandon)
        self.run_all=QPushButton('Run all');self.run_all.setToolTip('Run / resume all registered discovery stages; never opens final validation');self.run_all.clicked.connect(self.run_pending);row.addWidget(self.run_all);run_layout.addLayout(row)
        self.progress_bar=QProgressBar();run_layout.addWidget(self.progress_bar);self.status=QLabel('Final validation never opens while running discovery stages.');self.status.setWordWrap(True);run_layout.addWidget(self.status)
        self.pager=JobPager(columns=[('ordinal','Case'),('indicator','Indicator'),('buffer_column','Buffer'),('horizon','h'),('target','Target'),('stage','Step'),('status','Status'),('elapsed','Seconds'),('error','Error')]);self.pager.selected.connect(self.select_case);run_layout.addWidget(self.pager,1)
        row=QHBoxLayout();self.open_case=QPushButton('Open selected result');self.open_case.clicked.connect(self.inspect_case);row.addWidget(self.open_case);refine=QPushButton('Refine selected case');refine.clicked.connect(self.refine_case);row.addWidget(refine);finalist=QPushButton('Add selected finalist');finalist.clicked.connect(self.add_finalist);row.addWidget(finalist);run_layout.addLayout(row)
        self.final_section=CollapsibleSection('Freeze fixed feature / rule finalists',expanded=True);self.final_cases=QLineEdit();self.final_cases.setPlaceholderText('Finalist case numbers, comma separated; choose one case per distinct finalist');self.final_section.body.addWidget(self.final_cases)
        row=QHBoxLayout();self.group=QComboBox();self.group.addItems(['Long','Short','All eligible','Neutral','Ambiguous','Feature only']);row.addWidget(self.group);configure=QPushButton('Fixed-rule validation settings');configure.clicked.connect(self.open_validation);row.addWidget(configure);self.final_section.body.addLayout(row)
        self.final_reason=QLineEdit();self.final_reason.setPlaceholderText('Finalist selection / practical criteria declaration');self.final_section.body.addWidget(self.final_reason)
        self.final_exclusion=QLineEdit('Not shortlisted for frozen final family');self.final_section.body.addWidget(self.final_exclusion)
        self.freeze=QPushButton('Freeze selected cases with validation settings');self.freeze.clicked.connect(self.freeze_final);self.final_section.body.addWidget(self.freeze);final_layout.addWidget(self.final_section)
        self.final_screen=QPushButton('Open validation / saved final');self.final_screen.clicked.connect(self.open_validation);final_layout.addWidget(self.final_screen);final_layout.addStretch()
        self.definitions=CollapsibleSection('Stage definitions / decisions',expanded=True);self.details=QPlainTextEdit();self.details.setReadOnly(True);self.definitions.body.addWidget(self.details);definition_layout.addWidget(self.definitions)
        self.timer=QTimer(self);self.timer.setInterval(1000);self.timer.timeout.connect(self.tick);self.started=None
        self.inputs=[self.saved,self.refresh_button,self.history_search,self.history_find,self.history_prev,self.history_next,self.create_section,self.stage_section,self.stage_choice,self.run_button,self.run_all,self.abandon,self.pager,self.final_section,self.final_screen,self.open_case,refine,finalist]
        self.queue_mode=False
        self.refresh()
    def busy(self):return self.worker is not None and self.worker.isRunning()
    def controls(self):
        for field in self.inputs:field.setEnabled(not self.busy())
        self.history_prev.setEnabled(not self.busy() and self.history_page>0)
        self.history_next.setEnabled(not self.busy() and self.history_page+1<getattr(self,'history_pages',1))
        self.stage_section.setEnabled(not self.busy() and self.tunable);self.final_section.setEnabled(not self.busy() and self.final_state=='reserved')
        self.run_button.setEnabled(not self.busy() and self.tunable and self.stage_state in ('planning','ready','paused','waiting','running','needs_attention'));self.pause.setEnabled(self.busy());self.final_screen.setEnabled(not self.busy() and self.campaign_id is not None)
        self.abandon.setEnabled(not self.busy() and self.tunable and self.stage_state in ('ready','paused','waiting','needs_attention'))
        self.run_all.setEnabled(not self.busy() and self.tunable and self.stage_id is not None)
    def showEvent(self,event):
        super().showEvent(event)
        if not self.busy():self.refresh()
    def work(self,operation,completed):
        if self.busy():return
        self.worker=BatchWorker(operation,self);self.worker.completed.connect(completed);self.worker.failed.connect(lambda error:self.status.setText('Research stage: '+error));self.worker.finished.connect(self.finished)
        self.worker.progress.connect(lambda done,total:(self.progress_bar.setRange(0,total),self.progress_bar.setValue(done)));self.started=time.monotonic();self.timer.start();self.worker.start();self.controls()
    def tick(self):
        unit='stages' if self.queue_mode else 'checkpoints';self.progress_bar.setFormat(f'%v / %m {unit} | {time.monotonic()-self.started:.0f}s elapsed');self.pager.reload()
    def finished(self):
        self.timer.stop();self.refresh();self.flows.refresh();self.batch.refresh();self.locked.refresh()
    def cancel_work(self):
        if self.busy():self.worker.requestInterruption();self.status.setText('Pausing at a checkpoint; original native attempts remain retained.')
    def create_campaign(self):
        reservation=self.reservations.currentData();label=self.label.text();question=self.question.text();budget=self.budget.value()
        self.work(lambda worker:self.store.create(reservation,label,question,budget=budget),self.created)
    def created(self,campaign):self.campaign_id=campaign;self.history_query='';self.history_search.clear();self.history_page=0;self.create_section.setExpanded(False);self.stage_section.setExpanded(True);self.status.setText('Campaign created. Register all broad coarse stages before running discovery.')
    def register_stage(self):
        try:
            campaign=self.campaign_id;extraction=self.extractions.currentData();kind=self.kind.currentData();options=self.batch.discovery_options();parents=ordinals(self.parents.text()) if kind=='refinement' else [];reason=self.reason.text();excluded=self.exclusion.text()
            self.work(lambda worker:self.store.register_stage(campaign,extraction,kind,options,selected_parents=parents,declaration=reason,exclusion_reason=excluded),self.registered)
        except Exception as error:self.status.setText(str(error))
    def registered(self,stage):self.stage_id=stage;self.stage_section.setExpanded(False);self.workspace.setCurrentWidget(self.run_page);self.status.setText('Stage registered. Discovery ends at the reserved chronological boundary; review cases before Run.')
    def run_stage(self):
        if not self.stage_id:return
        self.queue_mode=False;stage=self.stage_id;self.work(lambda worker:self.store.run_stage(stage,cancelled=worker.isInterruptionRequested,progress=worker.progress.emit),lambda _:self.status.setText('Stage stopped. Inspect all statuses and record selections before refinement or freezing.'))
    def run_pending(self):
        if self.campaign_id:
            self.queue_mode=True;campaign=self.campaign_id;self.work(lambda worker:self.store.run_pending(campaign,cancelled=worker.isInterruptionRequested,progress=worker.progress.emit),lambda _:self.status.setText('Discovery queue stopped. Every failure remains visible; final validation remains unopened.'))
    def abandon_stage(self):
        if self.stage_id:
            stage=self.stage_id;reason=self.reason.text();self.work(lambda worker:self.store.abandon(stage,reason),lambda _:self.status.setText('Stage explicitly abandoned; native attempts retained, not cancelled.'))
    def load_history(self,selected=None):
        packet=campaign_history(self.store,self.history_query,self.history_page,selected=selected)
        self.history_page=packet['page'];self.history_pages=packet['pages'];self.saved.blockSignals(True)
        try:
            self.saved.clear()
            for row in packet['rows']:self.saved.addItem(row['label']+' | '+row['id'][:10],row['id'])
            index=self.saved.findData(selected) if selected is not None else -1
            self.saved.setCurrentIndex(index if index>=0 else (0 if packet['rows'] else -1))
        finally:self.saved.blockSignals(False)
        self.history_count.setText(f"{packet['total']} campaigns | {packet['page']+1}/{packet['pages']}")
    def search_history(self):
        self.history_query=self.history_search.text();self.history_page=0;self.load_history();self.select_campaign()
    def move_history(self,delta):
        self.history_page=max(0,self.history_page+delta);self.load_history();self.select_campaign()
    def refresh(self,*_):
        self.load_history(self.campaign_id)
        previous=self.reservations.currentData();self.reservations.clear()
        for row in self.locked.store.recent():
            if row['status']=='reserved':self.reservations.addItem(row['plan_id'][:12]+' | unopened reservation',row['plan_id'])
        self.reservations.setCurrentIndex(max(0,self.reservations.findData(previous)))
        previous=self.extractions.currentData() or self.flows.extractions.plan_id;self.extractions.clear()
        for row in self.flows.extractions.store.recent():
            if row['status'] in ('ready','running','paused','waiting','completed'):self.extractions.addItem(row['id'][:12]+' | '+row['status'],row['id'])
        self.extractions.setCurrentIndex(max(0,self.extractions.findData(previous)));self.select_campaign();self.controls()
    def select_campaign(self,*_):
        self.campaign_id=self.saved.currentData();changed=self.campaign_id!=self.viewed;self.final_state=None;self.tunable=False
        if changed:self.parents.clear();self.final_cases.clear();self.chosen=None
        self.stage_choice.blockSignals(True);self.stage_choice.clear()
        if self.campaign_id:
            row=self.store.get(self.campaign_id);entry=self.locked.store.detail(row['validation_id']);split=entry['plan']['split'];request=json.loads(row['request'])
            self.final_state=entry['status']
            with self.store.db() as db:has_intent=db.execute('SELECT 1 FROM finals WHERE campaign=?',(self.campaign_id,)).fetchone() is not None
            self.tunable=entry['status']=='reserved' and not has_intent;stages=self.store.stages(self.campaign_id);requested=sum(json.loads(s['request'])['estimated_jobs'] for s in stages)
            provenance='SYNTHETIC DEMONSTRATION' if entry['plan']['synthetic'] else 'freshness limited to ledger/declaration'
            end=QDateTime.fromSecsSinceEpoch(split['discovery_end'],QTimeZone.UTC).toString('yyyy-MM-dd HH:mm:ss')
            self.context.setText(f"{row['label']} | {entry['plan']['market']['symbol']} {entry['plan']['timeframe']} | discovery through {end} (source clock) | final {entry['status']} | {requested}/{request['budget']} requested cases (rejections retained) | {provenance}");self.context.setToolTip('Raw discovery boundary: '+str(split['discovery_end'])+'; UTC mapping unverified.')
            if changed:self.workspace.setCurrentWidget(self.run_page if stages else self.setup_page)
            for stage in stages:self.stage_choice.addItem(f"{stage['ordinal']+1}. {stage['kind']} | {stage['state']}",stage['id'])
            campaign=self.campaign_id;self.pager.set_source(lambda query:self.store.page(campaign,query),reset=changed);self.create_section.setExpanded(False)
        else:
            self.pager.set_source(None);self.context.setText('No saved campaign matches this history search. Create a campaign or change the search.')
        self.stage_choice.setCurrentIndex(max(0,self.stage_choice.findData(self.stage_id)));self.stage_choice.blockSignals(False);self.select_stage();self.viewed=self.campaign_id;self.controls()
    def select_stage(self,*_):
        self.stage_id=self.stage_choice.currentData();self.details.clear();self.stage_state=None
        if self.stage_id:
            row=self.store.stage(self.stage_id)
            self.stage_state=row['state']
            with self.store.db() as db:count=db.execute('SELECT COUNT(*),COALESCE(SUM(selected),0) FROM decisions WHERE stage_id=?',(self.stage_id,)).fetchone()
            self.details.setPlainText(json.dumps({'stage':row,'parent_decision_count':count[0],'selected_parent_count':count[1],'note':'Each decision references the immutable stage declaration or exclusion reason. Select a case to inspect its definition.'},indent=2))
        self.controls()
    def select_case(self,record):
        self.chosen=record['ordinal'];case=self.store.case(self.campaign_id,self.chosen)
        with self.store.db() as db:decision=db.execute('SELECT * FROM decisions WHERE stage_id=? AND case_ordinal=?',(self.stage_id,self.chosen)).fetchone()
        selected=dict(decision) if decision else None
        if selected:
            request=json.loads(self.store.stage(self.stage_id)['request']);selected['resolved_reason']=request['declaration'] if selected['selected'] else request['exclusion_reason']
        self.details.setPlainText(json.dumps({'case':case,'parent_decision_for_selected_stage':selected},indent=2));self.status.setText(f"Selected case {self.chosen}: {record['stage']} / {record['status']}. Open its result, refine it, or add it as a finalist.")
    def inspect_case(self):
        if self.chosen is not None:self.case_requested.emit(self.store.case(self.campaign_id,self.chosen))
    def refine_case(self):
        if self.chosen is not None:self.kind.setCurrentIndex(1);self.parents.setText(str(self.chosen));self.stage_section.setExpanded(True);self.workspace.setCurrentWidget(self.setup_page)
    def add_finalist(self):
        if self.chosen is not None:
            values=ordinals(self.final_cases.text())
            if self.chosen not in values:values.append(self.chosen)
            self.final_cases.setText(','.join(map(str,values)));self.final_section.setExpanded(True)
            self.workspace.setCurrentWidget(self.final_page)
    def open_validation(self):
        self.validation_requested.emit(self.store.get(self.campaign_id)['validation_id'] if self.campaign_id else None)
    def freeze_final(self):
        try:
            if self.locked.plan_kind.currentData()!='rules':raise ValueError('Use fixed-rule validation settings for these staged cases; model-family stage adapters remain separate work')
            campaign=self.campaign_id;cases=ordinals(self.final_cases.text());options=self.locked.freeze_parameters();group=self.group.currentText();reason=self.final_reason.text();excluded=self.final_exclusion.text()
            self.work(lambda worker:self.store.freeze_final(campaign,cases,group=group,declaration=reason,exclusion_reason=excluded,**options),lambda _:self.open_validation())
        except Exception as error:self.status.setText(str(error))
