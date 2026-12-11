"""Bounded buffer inspection and explicit per-configuration buffer profiles."""
import json
from pathlib import Path
import uuid

import numpy as np
from PySide6.QtCore import Qt,QThread,Signal
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,QLineEdit,QComboBox,
    QSpinBox,QPushButton,QTableWidget,QTableWidgetItem,QFileDialog,QCheckBox,QPlainTextEdit,QWidget,QScrollArea)

from .configurations import BufferDefinition,ConfiguredExtractionRequest,ROLES
from .probing import BufferProfile,probe_buffers,observe_request,verify_configuration_location
from .bridge import submit,terminal_identity,terminal_mailbox
from .domain import TIMEFRAMES,canonical_json
from .storage import load_bundle
from .validation import open_research_bundle,default_locks
from .preview_plot import PreviewPlot
from .ui import CollapsibleSection,primary,fit_initial_window


class ProbeWorker(QThread):
    progress=Signal(object);completed=Signal(object);failed=Signal(str)
    def __init__(self,options,parent=None):super().__init__(parent);self.options=options
    def run(self):
        try:self.completed.emit(probe_buffers(**self.options,cancelled=self.isInterruptionRequested,progress=lambda value:self.progress.emit(json.loads(json.dumps(value)))))
        except Exception as error:self.failed.emit(str(error))


class ExtractionWorker(QThread):
    completed=Signal(object);progress=Signal(object);failed=Signal(str)
    def __init__(self,store,configuration,data,request,parent=None,resume_only=False):
        super().__init__(parent);self.store=store;self.configuration=configuration;self.data=data;self.request=request;self.resume_only=resume_only
    def run(self):
        try:
            root=terminal_mailbox(self.data)
            if self.resume_only:job=root/'jobs'/self.request.job_id
            else:
                verify_configuration_location(self.store,self.configuration,self.data)
                job=submit(root,self.request)
            self.progress.emit({'state':'submitted','job_id':self.request.job_id})
            status=observe_request(root,self.request.job_id,2*self.request.max_attempts+15,cancelled=self.isInterruptionRequested,progress=self.progress.emit)
            self.completed.emit({'status':status,'job':str(job)})
        except Exception as error:self.failed.emit(str(error))


class PreviewWorker(QThread):
    completed=Signal(object);failed=Signal(str)
    def __init__(self,path,definition,derived,parent=None,locks_path=None):
        super().__init__(parent);self.path=path;self.definition=definition;self.derived=derived;self.locks_path=locks_path
    def run(self):
        try:
            dataset=open_research_bundle(self.path,self.locks_path,loader=load_bundle);frame=dataset.bars.copy();column='buffer_'+str(self.definition.index)
            observed=next(b for b in dataset.manifest['indicator']['buffers'] if b['index']==self.definition.index)
            if observed['plot_shift']!=self.definition.plot_shift:
                raise ValueError('This probe used a different plot shift. Extract the selection with the declared shift for a compensated preview.')
            if self.derived:
                from .timing import causal_buffer_view
                frame=causal_buffer_view(dataset.bars,(self.definition,))
            self.completed.emit((self.path.name,frame,column))
        except Exception as error:self.failed.emit(str(error))


class BufferWizard(QDialog):
    bundle_ready=Signal(str)
    def __init__(self,store,entry,dataset=None,parent=None,*,locks_path=None):
        super().__init__(parent);self.store=store;self.locks_path=Path(locks_path) if locks_path is not None else store.path.parent/'research_locks.sqlite3';self.entry=entry;self.worker=None;self.preview_worker=None;self.report=None;self.report_path=None
        self.last_extraction=None
        self.known_buffers={};self.known_origin='';self.generated_alias=''
        self.preview_revision=0;self.pending_preview=None;self.guided=False;self.research_profile_id=None;self.locked_fields=()
        self.setWindowTitle('Indicator outputs');fit_initial_window(self,1120,900)
        outer=QVBoxLayout(self);self.body_scroll=QScrollArea();self.body_scroll.setWidgetResizable(True)
        body=QWidget();layout=QVBoxLayout(body);self.body_scroll.setWidget(body);outer.addWidget(self.body_scroll,1)
        label=QLabel(entry['relative_path']+'\nAn unsuccessful read does not prove that an output is absent. Roles and timing need explicit declarations.');label.setWordWrap(True);layout.addWidget(label)
        self.context_summary=QLabel();self.context_summary.setWordWrap(True);self.context_summary.hide();layout.addWidget(self.context_summary)
        self.advanced=CollapsibleSection('Advanced output settings',expanded=True)
        form=QFormLayout();self.configuration=QComboBox()
        for value in store.configuration_aliases(entry['definition_id']):self.configuration.addItem(value['alias'],value['configuration_id'])
        form.addRow('Saved configuration',self.configuration)
        native=Path(entry['root']);initial=str(native.parent.parent) if native.name=='Indicators' and native.parent.name=='MQL5' else ''
        self.data=QLineEdit(initial);form.addRow('Selected terminal data directory',self.data)
        self.symbol=QLineEdit(dataset.manifest['symbol'] if dataset else '');self.timeframe=QComboBox();self.timeframe.addItems(list(TIMEFRAMES));self.timeframe.setCurrentText(dataset.manifest['timeframe'] if dataset else 'H1')
        fields=QHBoxLayout();fields.addWidget(self.symbol);fields.addWidget(self.timeframe);form.addRow('Exact broker symbol / timeframe',fields)
        self.start=QLineEdit(str(int(dataset.bars.bar_open_timestamp.iloc[0])) if dataset else '')
        self.stop=QLineEdit(str(int(dataset.bars.bar_open_timestamp.iloc[-1])) if dataset else '')
        fields=QHBoxLayout();fields.addWidget(self.start);fields.addWidget(self.stop);form.addRow('Inclusive source-clock start / stop integers',fields)
        self.indices=QLineEdit('0,1,2,3');self.budget=QSpinBox();self.budget.setRange(1,512);self.budget.setValue(16)
        fields=QHBoxLayout();fields.addWidget(self.indices);fields.addWidget(QLabel('Candidate budget'));fields.addWidget(self.budget);form.addRow('Candidate indices',fields)
        self.attempts=QSpinBox();self.attempts.setRange(1,300);self.attempts.setValue(3)
        self.timeout=QSpinBox();self.timeout.setRange(1,3600);self.timeout.setValue(20)
        self.warmup=QSpinBox();self.warmup.setRange(0,100000);self.warmup.setValue(dataset.manifest['warmup_rows'] if dataset else 20)
        fields=QHBoxLayout()
        for text,control in [('Attempts',self.attempts),('Observe seconds/job',self.timeout),('Exclude warmup rows',self.warmup)]:fields.addWidget(QLabel(text));fields.addWidget(control)
        form.addRow('Explicit budgets',fields);self.advanced.body.addLayout(form);layout.addWidget(self.advanced)
        actions=QHBoxLayout();self.probe=QPushButton('Find readable outputs');primary(self.probe);self.probe.clicked.connect(lambda:self.attempt(self.start_probe));actions.addWidget(self.probe)
        self.resume=QPushButton('Resume same probe observation');self.resume.setEnabled(False);self.resume.clicked.connect(lambda:self.attempt(lambda:self.start_probe(True)));actions.addWidget(self.resume)
        self.cancel=QPushButton('Cancel active work');self.cancel.setEnabled(False);self.cancel.clicked.connect(self.cancel_work);actions.addWidget(self.cancel);outer.insertLayout(0,actions)
        self.observe=QPushButton('Observe retained extraction (same job)');self.observe.setEnabled(False);self.observe.clicked.connect(lambda:self.attempt(self.observe_extraction));actions.addWidget(self.observe)
        self.table=QTableWidget(0,8);self.table.setHorizontalHeaderLabels(['Select / index','Observation','Name / interpretation','Role','Custom sentinels (comma list)','Plot shift','Availability lag','Raw diagnostics'])
        self.table.itemSelectionChanged.connect(self.preview_selected);layout.addWidget(self.table,1)
        self.table.cellChanged.connect(lambda row,column:self.preview_selected() if column in (2,4) and row==self.table.currentRow() else None)
        manual=QHBoxLayout();self.manual=QSpinBox();self.manual.setRange(0,511);manual.addWidget(QLabel('Manual index (including unprobed)'));manual.addWidget(self.manual)
        add=QPushButton('Add manual buffer');add.clicked.connect(lambda:self.add_buffer(self.manual.value(),None));manual.addWidget(add)
        self.derived=QCheckBox('Preview declared sentinels and availability delay (raw preserved)');self.derived.toggled.connect(self.preview_selected);manual.addWidget(self.derived);self.advanced.body.addLayout(manual)
        self.chart=PreviewPlot();layout.addWidget(self.chart,1)
        self.preview=QPlainTextEdit();self.preview.setReadOnly(True);self.preview.setMaximumHeight(100);layout.addWidget(self.preview)
        saved=QHBoxLayout();self.saved=QComboBox();saved.addWidget(self.saved,1)
        load=QPushButton('Load saved buffer profile');load.clicked.connect(lambda:self.attempt(lambda:self.apply_profile(BufferProfile.from_dict(self.saved.currentData()))));saved.addWidget(load);layout.addLayout(saved)
        final=QHBoxLayout();self.alias=QLineEdit();self.alias.setPlaceholderText('Buffer profile alias');final.addWidget(self.alias)
        for text,fn in [('Save profile',self.save_profile),('Import profile...',self.import_profile),('Export profile...',self.export_profile),('Extract selection',self.extract_selection)]:
            button=QPushButton(text);button.clicked.connect(lambda checked=False,action=fn:self.attempt(action));final.addWidget(button)
        self.advanced.body.addLayout(final);self.use_profile=QPushButton('Save outputs and continue');primary(self.use_profile);self.use_profile.clicked.connect(lambda:self.attempt(self.save_and_continue));self.use_profile.hide();outer.addWidget(self.use_profile)
        self.status=QLabel('Choose typed settings and an actual historical range. Probes run sequentially through the one worker. UTC mapping is not assumed.');self.status.setWordWrap(True);outer.addWidget(self.status)
        self.fields=[self.configuration,self.data,self.symbol,self.timeframe,self.start,self.stop,self.indices,self.attempts,self.timeout,self.warmup,self.budget]
        self.configuration.currentIndexChanged.connect(self.configuration_changed);self.reload_profiles()

    def set_guided_context(self,context):
        index=self.configuration.findData(context['configuration_id'])
        if index<0:raise ValueError('Selected configuration is not available for this indicator')
        self.guided=True;self.configuration.setCurrentIndex(index)
        self.data.setText(str(context['data_path']));self.symbol.setText(context['symbol'])
        self.timeframe.setCurrentText(context['timeframe'])
        self.start.setText(str(context['start']));self.stop.setText(str(context['stop']))
        self.warmup.setValue(context['warmup']);self.indices.setText('0,1,2,3')
        from pathlib import PureWindowsPath
        self.generated_alias=PureWindowsPath(self.entry['relative_path']).stem[:116]+' outputs'
        self.alias.setText(self.generated_alias)
        self.context_summary.setText(f"{self.configuration.currentText()} | {context['symbol']} {context['timeframe']} | {context['range_label']}. Find outputs, click a row to preview it against price, then check those to use.")
        self.context_summary.show();self.advanced.setExpanded(False)
        self.preview.hide();self.use_profile.show()
        for column in (4,5,6,7):self.table.setColumnHidden(column,True)
        self.advanced.toggle.toggled.connect(lambda expanded:([self.table.setColumnHidden(i,not expanded) for i in (4,5,6,7)],self.preview.setVisible(expanded)))
        self.locked_fields=(self.configuration,self.data,self.symbol,self.timeframe,self.start,self.stop,self.warmup)
        for field in self.locked_fields:field.setEnabled(False)
        self.status.setText('Find outputs 0–3 automatically. More indices are available in Advanced. This is a bounded search, not proof of total output count. Preview is discovery data, not untouched validation data.')

    def save_and_continue(self):
        if self.busy() or (self.preview_worker and self.preview_worker.isRunning()):
            raise ValueError('Finish or cancel the current output operation first')
        profile=self.profile()
        if self.guided:
            if not self.report or self.report['state']!='complete':raise ValueError('Complete the output search before continuing')
            readable={e['index'] for e in self.report['entries'] if e['state']=='readable' and not e.get('all_missing',False)}
            if any(b.index not in readable for b in profile.buffers):raise ValueError('Select only outputs read successfully in this search. Use the advanced profile editor for an explicit unprobed output.')
        from PySide6.QtWidgets import QMessageBox
        known=bool(self.known_buffers) and all(self.known_buffers.get(b.index)==b for b in profile.buffers)
        if not known and QMessageBox.question(self,'Confirm output settings',
            'Confirm the selected outputs and timing declarations. Readability alone does not establish timing. Use Advanced for exceptions.\n\n'+'\n'.join(f'{b.index}: {b.name}; {b.role}; shift={b.plot_shift}; delay={b.availability_lag_bars}; missing codes={b.sentinels or "none declared"}' for b in profile.buffers))!=QMessageBox.Yes:return
        if self.alias.text()==self.generated_alias:
            aliases={r['alias']:r['id'] for r in self.store.research_definitions('buffers',profile.configuration_id)}
            alias=self.generated_alias;number=1
            while alias in aliases and aliases[alias]!=profile.profile_id:
                number+=1;alias=self.generated_alias+f' ({number})'
            self.alias.setText(alias)
        self.research_profile_id=self.save_profile()
        self.accept()

    def reload_profiles(self):
        self.saved.clear()
        key=self.configuration.currentData()
        if key:
            for value in self.store.research_definitions('buffers',key):self.saved.addItem(value['alias'],value['document'])

    def configuration_changed(self,*_):
        self.invalidate_preview()
        self.known_buffers={};self.known_origin=''
        self.report=None;self.report_path=None;self.table.setRowCount(0);self.chart.frame=None;self.chart.update();self.preview.clear();self.resume.setEnabled(False);self.reload_profiles()

    def invalidate_preview(self):
        self.preview_revision+=1;self.pending_preview=None
        self.chart.frame=None;self.chart.update()

    def attempt(self,fn):
        try:fn()
        except Exception as error:self.status.setText('Could not apply buffer plan: '+str(error))

    def busy(self):return self.worker is not None and self.worker.isRunning()

    def values(self):
        if not self.configuration.currentData():raise ValueError('Save a typed configuration for this indicator first')
        return self.store.load_configuration(self.configuration.currentData()),Path(self.data.text()),self.symbol.text(),self.timeframe.currentText(),int(self.start.text()),int(self.stop.text())

    def start_probe(self,resume=False):
        if self.busy():return
        configuration,data,symbol,timeframe,start,stop=self.values()
        from .profile_templates import known_output_profile
        known=known_output_profile(configuration)
        self.known_buffers={b.index:b for b in known[0].buffers} if known else {}
        self.known_origin=known[1] if known else ''
        indices=tuple(int(i.strip()) for i in self.indices.text().split(','))
        if not resume:self.report_path=self.store.path.parent/'probes'/(uuid.uuid4().hex+'.json')
        if self.report_path is None:raise ValueError('No previous probe to observe')
        if not resume:
            self.invalidate_preview()
            self.report=None;self.chart.frame=None;self.chart.update();self.preview.clear()
            for row in range(self.table.rowCount()):self.table.item(row,1).setText('Unprobed in new run');self.table.item(row,7).setText('')
        self.observed_data=data
        options=dict(store=self.store,configuration=configuration,data_path=data,symbol=symbol,timeframe=timeframe,start=start,stop=stop,indices=indices,
                     report_path=self.report_path,warmup_rows=self.warmup.value(),max_attempts=self.attempts.value(),timeout_per_job=self.timeout.value(),candidate_budget=self.budget.value(),locks_path=self.locks_path)
        self.status.setText(f"Planned {len(indices)} one-buffer jobs; nominal retry time {len(indices)*2*self.attempts.value()} seconds plus I/O/history. Each observation is bounded to {self.timeout.value()} seconds. Failed jobs are retained.")
        self.worker=ProbeWorker(options,self);self.worker.progress.connect(self.show_report);self.worker.completed.connect(self.show_report);self.connect_worker()

    def connect_worker(self):
        self.probe.setEnabled(False);self.resume.setEnabled(False);self.cancel.setEnabled(True)
        for field in self.fields:field.setEnabled(False)
        self.worker.failed.connect(self.status.setText);self.worker.finished.connect(lambda:(self.probe.setEnabled(True),self.cancel.setEnabled(False)))
        self.worker.finished.connect(lambda:[field.setEnabled(field not in self.locked_fields) for field in self.fields])
        self.worker.start()

    def cancel_work(self):
        if self.busy():self.worker.requestInterruption();self.status.setText('Cancellation requested; active job is retained until its final status or observation timeout.')

    def add_buffer(self,index,observation):
        if any(self.table.item(row,0).data(Qt.UserRole)==index for row in range(self.table.rowCount())):return
        row=self.table.rowCount();self.table.insertRow(row)
        item=QTableWidgetItem(str(index));item.setData(Qt.UserRole,index);item.setFlags(item.flags()|Qt.ItemIsUserCheckable)
        item.setFlags(item.flags()&~Qt.ItemIsEditable)
        item.setCheckState(Qt.Checked if self.preselect_output(index,observation) else Qt.Unchecked);self.table.setItem(row,0,item)
        self.table.setItem(row,1,QTableWidgetItem(observation.get('state','unprobed') if observation else 'unprobed'))
        self.table.setItem(row,2,QTableWidgetItem('Buffer '+str(index)))
        roles=QComboBox();roles.addItems(sorted(ROLES));roles.setCurrentText('unknown_numeric');self.table.setCellWidget(row,3,roles)
        roles.currentTextChanged.connect(lambda value,r=row:self.preview_selected() if r==self.table.currentRow() else None)
        self.table.setItem(row,4,QTableWidgetItem(''))
        for column,low in [(5,-100000),(6,0)]:
            spin=QSpinBox();spin.setRange(low,100000);self.table.setCellWidget(row,column,spin)
            spin.valueChanged.connect(lambda value,r=row:self.preview_selected() if r==self.table.currentRow() else None)
        self.table.setItem(row,7,QTableWidgetItem(''))
        known=self.known_buffers.get(index)
        if known is not None:
            self.table.item(row,2).setText(known.name);roles.setCurrentText(known.role)
            self.table.item(row,4).setText(','.join(format(v,'.17g') for v in known.sentinels))
            self.table.cellWidget(row,5).setValue(known.plot_shift)
            self.table.cellWidget(row,6).setValue(known.availability_lag_bars)
        for column in (1,7):self.table.item(row,column).setFlags(self.table.item(row,column).flags()&~Qt.ItemIsEditable)
        self.table.resizeColumnsToContents()

    def preselect_output(self,index,observation):
        if not observation or observation.get('state')!='readable' or observation.get('all_missing',False):return False
        if self.known_buffers and index not in self.known_buffers:return False
        known=self.known_buffers.get(index)
        unique=observation.get('unique_values_preview',[])
        if known and unique and len(unique)<20 and all(v in known.sentinels for v in unique):return False
        return True

    def show_report(self,report):
        self.report=report
        for entry in report['entries']:
            self.add_buffer(entry['index'],entry)
            row=next(i for i in range(self.table.rowCount()) if self.table.item(i,0).data(Qt.UserRole)==entry['index'])
            previous=self.table.item(row,1).text()
            self.table.item(row,1).setText(entry['state'])
            if self.guided:
                if previous!='readable' and self.preselect_output(entry['index'],entry):self.table.item(row,0).setCheckState(Qt.Checked)
                elif not self.preselect_output(entry['index'],entry):self.table.item(row,0).setCheckState(Qt.Unchecked)
            if entry['state']=='readable':
                self.table.item(row,7).setText(f"rows={entry['rows']}, missing={entry['missing_rows']}, constant={entry['constant']}, integer-valued={entry['integer_valued']}")
            else:self.table.item(row,7).setText(entry.get('worker_status',{}).get('detail',''))
        self.resume.setEnabled(report['state']=='waiting')
        readable=sum(e['state']=='readable' and not e.get('all_missing',False) for e in report['entries'])
        self.status.setText(f"Search {report['state']}: {readable} readable outputs; {len(report['entries'])}/{len(report['plan']['indices'])} attempts retained. "+
            ('Known output names, missing codes and timing come from the matching bundled source contract. ' if self.known_buffers else 'Roles and timing remain explicit declarations. ')+
            'Unsuccessful reads do not establish absence.')
        self.status.setToolTip(self.known_origin+'\nRetained report: '+str(self.report_path))

    def profile(self):
        configuration,*_=self.values();buffers=[]
        for row in range(self.table.rowCount()):
            if self.table.item(row,0).checkState()!=Qt.Checked:continue
            sentinels=tuple(float(v.strip()) for v in self.table.item(row,4).text().split(',') if v.strip())
            buffers.append(BufferDefinition(configuration.configuration_id,self.table.item(row,0).data(Qt.UserRole),self.table.item(row,2).text(),self.table.cellWidget(row,3).currentText(),sentinels,self.table.cellWidget(row,5).value(),self.table.cellWidget(row,6).value()))
        return BufferProfile(configuration.configuration_id,tuple(buffers))

    def save_profile(self):
        profile=self.profile();key=self.store.save_research_definition('buffers',profile.to_dict(),self.alias.text());self.reload_profiles();self.status.setText('Saved output profile');return key

    def import_profile(self):
        path,_=QFileDialog.getOpenFileName(self,'Import explicit buffer profile',filter='JSON (*.json)')
        if path:self.apply_profile(BufferProfile.from_dict(json.loads(Path(path).read_text(encoding='utf-8'))))

    def apply_profile(self,profile):
        configuration,*_=self.values()
        if profile.configuration_id!=configuration.configuration_id:raise ValueError('Buffer profile belongs to another configuration')
        self.invalidate_preview();self.table.setRowCount(0)
        for b in profile.buffers:
            self.add_buffer(b.index,None);row=self.table.rowCount()-1;self.table.item(row,0).setCheckState(Qt.Checked)
            self.table.item(row,2).setText(b.name);self.table.cellWidget(row,3).setCurrentText(b.role);self.table.item(row,4).setText(','.join(format(v,'.17g') for v in b.sentinels))
            self.table.cellWidget(row,5).setValue(b.plot_shift);self.table.cellWidget(row,6).setValue(b.availability_lag_bars)

    def export_profile(self):
        profile=self.profile();path,_=QFileDialog.getSaveFileName(self,'Export explicit buffer profile',filter='JSON (*.json)')
        if path:Path(path).write_bytes(canonical_json(profile.to_dict()))

    def preview_selected(self,*_):
        self.invalidate_preview()
        if not self.report:return
        row=self.table.currentRow()
        if row<0:return
        index=self.table.item(row,0).data(Qt.UserRole);entry=next((e for e in self.report['entries'] if e['index']==index and e['state']=='readable'),None)
        if entry is None:return
        data=self.observed_data;path=terminal_mailbox(data)/'jobs'/entry['job_id']
        try:
            sentinels=tuple(float(v.strip()) for v in self.table.item(row,4).text().split(',') if v.strip()) if self.derived.isChecked() else ()
            definition=BufferDefinition(self.configuration.currentData(),index,sentinels=sentinels,
                plot_shift=self.table.cellWidget(row,5).value(),availability_lag_bars=self.table.cellWidget(row,6).value())
        except ValueError as error:self.status.setText('Could not preview declared sentinels: '+str(error));return
        self.preview.setPlainText(json.dumps(entry,indent=2))
        self.pending_preview=(self.preview_revision,path,definition,self.derived.isChecked())
        self.start_preview()

    def start_preview(self):
        if self.pending_preview is None or self.preview_worker and self.preview_worker.isRunning():return
        revision,path,definition,derived=self.pending_preview;self.pending_preview=None
        self.preview_worker=PreviewWorker(path,definition,derived,self,locks_path=self.locks_path)
        self.preview_worker.completed.connect(lambda value:self.show_preview(revision,value,derived))
        self.preview_worker.failed.connect(lambda message:self.status.setText(message) if revision==self.preview_revision else None)
        self.preview_worker.finished.connect(self.start_preview);self.preview_worker.start()

    def show_preview(self,revision,value,derived):
        if revision==self.preview_revision:
            row=self.table.currentRow()
            name=self.table.item(row,2).text() if row>=0 else value[2]
            role=self.table.cellWidget(row,3).currentText() if row>=0 else 'unknown_numeric'
            self.chart.set_series(value[1],value[2],name+(' — causal declared view' if derived else ' — raw calculation-bar values'),role=role)

    def extract_selection(self):
        if self.busy():raise ValueError('Wait for or cancel active work first')
        configuration,data,symbol,timeframe,start,stop=self.values();profile=self.profile()
        request=ConfiguredExtractionRequest(uuid.uuid4().hex,terminal_identity(data),symbol,timeframe,start,stop,configuration,profile.buffers,self.warmup.value(),self.attempts.value())
        self.worker=ExtractionWorker(self.store,configuration,data,request,self)
        self.last_extraction=(configuration,data,request);self.observe.setEnabled(False)
        self.worker.progress.connect(lambda status:self.status.setText('Extraction '+status['state']+'; job '+request.job_id))
        self.worker.completed.connect(self.extracted);self.connect_worker()

    def extracted(self,value):
        state=value['status']['state'];self.status.setText('Extraction '+state+'; retained job '+value['job'])
        self.observe.setEnabled(state=='observation_timeout')
        if state=='complete':self.bundle_ready.emit(value['job'])

    def observe_extraction(self):
        if self.busy() or self.last_extraction is None:return
        configuration,data,request=self.last_extraction
        self.worker=ExtractionWorker(self.store,configuration,data,request,self,resume_only=True)
        self.worker.completed.connect(self.extracted);self.worker.progress.connect(lambda status:self.status.setText('Observing same job '+request.job_id+': '+status['state']));self.connect_worker()

    def closeEvent(self,event):
        if self.busy():self.cancel_work();event.ignore();return
        if self.preview_worker and self.preview_worker.isRunning():self.status.setText('Wait for the bounded preview load to finish');event.ignore();return
        event.accept()
