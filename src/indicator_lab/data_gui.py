"""Integrated terminal selection, extraction and retained-job controls."""
from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

from PySide6.QtCore import QDateTime, QThread, Signal, Qt, QTimeZone
from PySide6.QtWidgets import (QComboBox,QDateTimeEdit,QFileDialog,QFormLayout,QGroupBox,QHBoxLayout,
    QLabel,QLineEdit,QPlainTextEdit,QProgressBar,QPushButton,QSpinBox,QVBoxLayout,QWidget,QScrollArea)

from .ui import CollapsibleSection,primary
from .bridge import cancel,discover_terminal,submit,terminal_identity,terminal_mailbox
from .configurations import BufferDefinition,ConfiguredExtractionRequest
from .domain import TIMEFRAMES
from .library import LibraryStore
from .probing import BufferProfile,observe_request,verify_configuration_location
from .terminal_jobs import list_jobs,read_job,recent_closed_range
from .default_setup import discover_defaults_automatically


class DataWorker(QThread):
    completed=Signal(object);failed=Signal(str);progress=Signal(object)
    def __init__(self,action,parent=None):super().__init__(parent);self.action=action
    def run(self):
        try:self.completed.emit(self.action(self.progress.emit,self.isInterruptionRequested))
        except Exception as error:self.failed.emit(str(error))


class DataPage(QWidget):
    bundle_ready=Signal(str);terminal_ready=Signal(str);library_requested=Signal();open_requested=Signal();defaults_ready=Signal(object,object)
    def __init__(self,database,table,parent=None):
        super().__init__(parent)
        self.database=Path(database);self.worker=None;self.terminal=None;self.last_job=None;self.offset=0;self.history_total=0;self.pending_defaults=None;self.pending_buffer_context=None;self.pending_saved_settings=None;self.pending_after_worker=None;self.resuming_after_worker=False
        outer=QVBoxLayout(self);outer.setContentsMargins(8,8,8,8)
        scroll=QScrollArea();scroll.setWidgetResizable(True);setup=QWidget();setup.setObjectName('SetupSurface');layout=QVBoxLayout(setup);scroll.setWidget(setup);outer.addWidget(scroll,2)
        row=QHBoxLayout();intro=QLabel('Already have data?');row.addWidget(intro)
        self.open_saved=QPushButton('Open saved dataset');self.open_saved.clicked.connect(self.open_requested.emit);row.addWidget(self.open_saved)
        self.sample_button=QPushButton('Try synthetic sample');self.sample_button.setToolTip('Learn the workflow with 36 explicitly synthetic bars. No MT5 connection required.')
        self.sample_button.clicked.connect(self.open_sample);row.addWidget(self.sample_button);row.addStretch();layout.addLayout(row)
        box=QGroupBox('1. Connect to MetaTrader 5');connection_layout=QVBoxLayout(box);row=QHBoxLayout()
        default=Path(os.environ.get('PROGRAMFILES','C:/Program Files'))/'MetaTrader 5/terminal64.exe'
        self.executable=QLineEdit(str(default) if default.is_file() else '')
        self.executable.setPlaceholderText('Select terminal64.exe')
        self.connect_button=QPushButton('Connect to MT5');primary(self.connect_button);self.connect_button.clicked.connect(self.connect_terminal);row.addWidget(self.connect_button)
        hint=QLabel('Uses your installed terminal');hint.setObjectName('Muted');row.addWidget(hint);row.addStretch();connection_layout.addLayout(row)
        self.terminal_settings=CollapsibleSection('Terminal path and worker setup',expanded=not default.is_file());row=QHBoxLayout()
        row.addWidget(self.executable,1);browse=QPushButton('Browse...');browse.clicked.connect(self.browse_terminal);row.addWidget(browse);self.terminal_settings.body.addLayout(row)
        row=QHBoxLayout();row.addWidget(QLabel('Worker chart'));self.chart=QLineEdit();self.chart.setPlaceholderText('Automatic: active MT5 chart');self.chart.setToolTip('Leave blank to use the active MT5 chart, or enter an exact existing chart caption.');self.chart.setMaximumWidth(320);row.addWidget(self.chart)
        self.setup_button=QPushButton('Prepare worker');self.setup_button.clicked.connect(self.prepare_worker);row.addWidget(self.setup_button);row.addStretch();self.terminal_settings.body.addLayout(row)
        connection_layout.addWidget(self.terminal_settings);layout.addWidget(box)
        self.connection=QLabel('Connect to your terminal to select its symbols and saved indicator settings.');self.connection.setWordWrap(True);layout.addWidget(self.connection)

        box=QGroupBox('2. Select data and indicator settings');form=QFormLayout(box)
        row=QHBoxLayout();self.configuration=QComboBox();self.configuration.setPlaceholderText('Choose saved indicator settings');self.configuration.setMinimumWidth(210);row.addWidget(self.configuration,1)
        self.refresh_button=QPushButton('Refresh presets');self.refresh_button.clicked.connect(self.refresh_presets);row.addWidget(self.refresh_button)
        self.edit_button=QPushButton('Edit settings...');self.edit_button.clicked.connect(self.edit_settings);row.addWidget(self.edit_button)
        library=QPushButton('Indicator library');library.clicked.connect(self.library_requested.emit);row.addWidget(library);form.addRow('Saved configuration',row)
        row=QHBoxLayout();self.symbol=QComboBox();self.symbol.setEditable(True);row.addWidget(self.symbol,1)
        self.timeframe=QComboBox();self.timeframe.addItems(TIMEFRAMES);self.timeframe.setCurrentText('H1');row.addWidget(self.timeframe)
        self.range_mode=QComboBox();self.range_mode.addItems(['Last closed bars','Date range']);row.addWidget(self.range_mode)
        self.count=QSpinBox();self.count.setRange(2,100000);self.count.setValue(1000);self.count.setSuffix(' bars');self.count.setToolTip('Total actual closed bars to extract, including warm-up.');row.addWidget(self.count)
        form.addRow('Symbol / timeframe / range',row)
        self.date_row=QWidget();dates=QHBoxLayout(self.date_row);dates.setContentsMargins(0,0,0,0)
        self.start=QDateTimeEdit();self.stop=QDateTimeEdit()
        for field in (self.start,self.stop):
            field.setTimeZone(QTimeZone.utc());field.setDisplayFormat('yyyy-MM-dd HH:mm');field.setCalendarPopup(True);dates.addWidget(field)
        self.start.setDateTime(QDateTime.currentDateTimeUtc().addDays(-30));self.stop.setDateTime(QDateTime.currentDateTimeUtc())
        dates.addWidget(QLabel('Terminal/source clock; UTC mapping unverified'))
        self.dates_label=QLabel('Inclusive dates');form.addRow(self.dates_label,self.date_row);self.date_row.hide();self.dates_label.hide()
        self.range_mode.currentIndexChanged.connect(lambda index:(self.date_row.setVisible(index==1),self.dates_label.setVisible(index==1),self.count.setVisible(index==0)))
        row=QHBoxLayout();self.profile=QComboBox();row.addWidget(self.profile,1)
        self.indices=QLineEdit('0');self.indices.setPlaceholderText('Explicit indices, e.g. 0,1,2');self.indices.setMaximumWidth(190);row.addWidget(self.indices)
        self.indices.hide()
        self.find_outputs=QPushButton('Find / preview outputs');self.find_outputs.clicked.connect(lambda:self.prepare_output_preview());row.addWidget(self.find_outputs)
        self.warmup=QSpinBox();self.warmup.setRange(0,99999);self.warmup.setValue(100);row.addWidget(QLabel('Exclude warm-up'));row.addWidget(self.warmup)
        form.addRow('Buffer profile',row);layout.addWidget(box)
        self.configuration.currentIndexChanged.connect(self.load_profiles)
        self.profile.currentIndexChanged.connect(lambda:self.indices.setVisible(self.profile.currentData()=='manual'))
        row=QHBoxLayout();self.run_button=QPushButton('Start research');primary(self.run_button);self.run_button.clicked.connect(self.start_research);row.addWidget(self.run_button)
        self.cancel_button=QPushButton('Cancel current job');self.cancel_button.clicked.connect(self.cancel_work);row.addWidget(self.cancel_button)
        self.progress=QProgressBar();self.progress.setMaximumWidth(160);self.progress.hide();row.addWidget(self.progress)
        self.status=QLabel('Select a saved configuration and its buffer profile.');self.status.setWordWrap(True);row.addWidget(self.status,1);outer.addLayout(row)

        self.recovery=CollapsibleSection('Saved extractions and recovery')
        row=QHBoxLayout();self.jobs=QComboBox();self.jobs.setMinimumWidth(260);row.addWidget(self.jobs,1)
        self.jobs_refresh=QPushButton('Refresh jobs');self.jobs_refresh.clicked.connect(self.refresh_jobs);row.addWidget(self.jobs_refresh)
        self.newer=QPushButton('Newer');self.newer.clicked.connect(lambda:self.change_page(-30));row.addWidget(self.newer)
        self.older=QPushButton('Older');self.older.clicked.connect(lambda:self.change_page(30));row.addWidget(self.older)
        self.job_action=QPushButton('Open / observe');self.job_action.clicked.connect(self.open_job);row.addWidget(self.job_action)
        self.retry=QPushButton('Retry as new job');self.retry.clicked.connect(self.retry_job);row.addWidget(self.retry)
        self.jobs.currentIndexChanged.connect(self.update_controls)
        self.recovery.body.addLayout(row);self.job_count=QLabel();self.recovery.body.addWidget(self.job_count);layout.addWidget(self.recovery)
        self.operation_details=CollapsibleSection('Operation details')
        self.log=QPlainTextEdit();self.log.setReadOnly(True);self.log.setMaximumHeight(95);self.operation_details.body.addWidget(self.log);layout.addWidget(self.operation_details)
        layout.addStretch();self.preview_section=CollapsibleSection('Data preview - first 500 rows');table.setMinimumHeight(170);table.setMaximumHeight(250);self.preview_section.body.addWidget(table);outer.addWidget(self.preview_section)
        self.inputs=[self.executable,browse,self.connect_button,self.setup_button,self.chart,self.configuration,self.refresh_button,
                     self.edit_button,library,self.symbol,self.timeframe,self.range_mode,self.count,self.start,self.stop,
                     self.profile,self.indices,self.find_outputs,self.warmup,self.run_button,self.jobs,self.jobs_refresh,self.newer,self.older,self.job_action,self.retry]
        self.update_controls()

    def open_sample(self):
        try:
            from .fixtures import create_synthetic_bundle
            folder=self.database.parent/'synthetic-sample-v1'
            if not folder.exists():create_synthetic_bundle(folder)
            self.bundle_ready.emit(str(folder))
        except Exception as error:self.fail(str(error))

    def busy(self):return self.worker is not None and self.worker.isRunning()

    def update_controls(self):
        for field in self.inputs:field.setEnabled(not self.busy())
        connected=self.terminal is not None and not self.busy()
        for field in (self.setup_button,self.refresh_button,self.run_button,self.jobs_refresh,self.job_action,self.retry):field.setEnabled(connected)
        self.run_button.setEnabled(connected and bool(self.configuration.currentData()))
        self.run_button.setToolTip('Connect to MT5 first.' if not connected else 'Choose an indicator or saved settings first.' if not self.configuration.currentData() else 'Extract the selected closed history; discover outputs if needed.')
        self.find_outputs.setEnabled(connected and bool(self.configuration.currentData()))
        self.edit_button.setEnabled(not self.busy() and bool(self.configuration.currentData()))
        self.newer.setEnabled(connected and self.offset>0)
        self.older.setEnabled(connected and self.offset+30<self.history_total)
        self.job_action.setEnabled(connected and bool(self.jobs.currentData()))
        self.retry.setEnabled(connected and self.jobs.currentData() is not None
                              and self.jobs.currentText().split(' | ',1)[0] in ('failed','cancelled'))
        self.cancel_button.setEnabled(self.busy() and self.last_job is not None)

    def message(self,text):self.status.setText(text);self.log.appendPlainText(text)

    def fail(self,text):
        self.message('Could not complete: '+text);self.operation_details.setExpanded(True)

    def launch_task(self,action,completed,*,job=False):
        if self.busy():return
        self.worker=DataWorker(action,self);self.worker.progress.connect(self.show_progress)
        def apply_result(value):
            try:completed(value)
            except Exception as error:self.fail(str(error))
        self.worker.completed.connect(apply_result);self.worker.failed.connect(self.fail);self.worker.finished.connect(self.finished)
        for field in self.inputs:field.setEnabled(False)
        self.cancel_button.setEnabled(job);self.progress.setRange(0,0);self.progress.show();self.worker.start()

    def finished(self):
        self.progress.hide();self.update_controls()
        pending=self.pending_defaults;self.pending_defaults=None
        if pending is not None:self.defaults_ready.emit(*pending)
        context=self.pending_buffer_context;self.pending_buffer_context=None
        if context is not None:self.open_output_preview(context)
        saved=self.pending_saved_settings;self.pending_saved_settings=None
        if saved is not None:self.open_saved_settings(*saved)
        continuation=self.pending_after_worker;self.pending_after_worker=None
        if continuation is not None:continuation()

    def ensure_worker(self,continuation):
        from .worker_status import worker_running
        try:
            if worker_running(self.terminal['data_path']):return True
            if self.resuming_after_worker:
                self.fail('The research worker stopped after preparation. Check the MT5 chart and try again.');return False
            self.prepare_worker(on_ready=continuation);return False
        except Exception as error:self.fail('Could not check the research worker: '+str(error));return False

    def resume_after_worker(self,continuation):
        self.resuming_after_worker=True
        try:continuation()
        finally:self.resuming_after_worker=False

    def browse_terminal(self):
        path,_=QFileDialog.getOpenFileName(self,'Select MetaTrader 5 terminal',filter='MT5 terminal (terminal64.exe)')
        if path:self.executable.setText(path)

    def connect_terminal(self):
        if self.busy():return
        executable=Path(self.executable.text())
        if not executable.is_file():
            self.terminal_settings.setExpanded(True);self.executable.setFocus();self.fail('Choose an existing terminal64.exe first');return
        self.terminal=None;self.last_job=None;self.message('Connecting to MT5 and refreshing the indicator library...')
        def action(progress,interrupted):
            info=discover_terminal(executable,timeout_ms=20000)
            if interrupted():raise RuntimeError('Connection cancelled before library refresh')
            LibraryStore(self.database).refresh(Path(info['data_path'])/'MQL5/Indicators',cancelled=interrupted)
            return info
        self.launch_task(action,self.connected)

    def connected(self,info):
        self.terminal=info;self.terminal['executable']=self.executable.text();previous=self.symbol.currentText()
        self.symbol.clear()
        for item in info['symbols']:
            self.symbol.addItem(item['name']);self.symbol.setItemData(self.symbol.count()-1,item['description'],Qt.ToolTipRole)
        if previous:self.symbol.setCurrentText(previous)
        else:
            match=self.symbol.findText('EURUSD')
            if match>=0:self.symbol.setCurrentIndex(match)
        state='connected' if info['connected'] else 'terminal available; broker connection offline'
        self.connection.setText(f"MT5 {info['terminal_build']} — {state} — {info['data_path']}")
        self.terminal_ready.emit(info['data_path']);self.populate_presets();self.populate_jobs(list_jobs(Path(info['data_path']),0))
        project=Path(__file__).resolve().parents[2]
        for path in sorted((project/'artifacts/worker-ui').glob('*.json'),reverse=True):
            try:
                value=json.loads(path.read_text())
                selected_data=value.get('terminal_data')
                if selected_data is None:
                    selected_data=json.loads(path.with_name(path.stem+'-navigator.json').read_text())['terminal_data']
                if value.get('success') and Path(selected_data).resolve()==Path(info['data_path']).resolve():self.chart.setText(value['chart']);break
            except (ValueError,KeyError,OSError):pass
        self.message('Choose an indicator or saved settings, then click Start research. The lab worker must be running in MT5.')

    def populate_presets(self):
        previous=self.configuration.currentData();previous_alias=self.configuration.currentText();store=LibraryStore(self.database)
        root=Path(self.terminal['data_path'])/'MQL5/Indicators' if self.terminal else None
        self.configuration.blockSignals(True);self.configuration.clear()
        for item in store.configuration_aliases():
            try:
                config=store.load_configuration(item['configuration_id']);row=store.active_location(config)
                if root is not None and Path(row['root']).resolve()!=root.resolve():continue
                self.configuration.addItem(item['alias'],item['configuration_id'])
                self.configuration.setItemData(self.configuration.count()-1,row['relative_path'],Qt.ToolTipRole)
            except ValueError:continue
        index=self.configuration.findText(previous_alias)
        if index<0:index=self.configuration.findData(previous)
        self.configuration.setCurrentIndex(index if index>=0 else (0 if self.configuration.count() else -1))
        self.configuration.blockSignals(False);self.load_profiles()

    def refresh_presets(self):
        if self.busy():return
        try:self.populate_presets();self.update_controls()
        except Exception as error:self.fail(str(error))

    def load_profiles(self):
        previous=self.profile.currentData();key=self.configuration.currentData();self.profile.clear()
        if key:
            for item in LibraryStore(self.database).research_definitions('buffers',key):self.profile.addItem(item['alias'],item['document'])
        self.profile.addItem('Find outputs automatically (recommended)',None)
        self.profile.addItem('Manual indices (advanced)','manual')
        if isinstance(previous,dict) and previous.get('configuration_id')==key:
            index=self.profile.findData(previous)
            if index>=0:self.profile.setCurrentIndex(index)
        self.indices.setVisible(self.profile.currentData()=='manual')
        self.run_button.setEnabled(self.terminal is not None and bool(key) and not self.busy())
        self.find_outputs.setEnabled(self.terminal is not None and bool(key) and not self.busy())

    def edit_settings(self):
        if self.busy():return
        try:
            store=LibraryStore(self.database);config=store.load_configuration(self.configuration.currentData());row=store.active_location(config)
            alias=self.configuration.currentText()
            from .native_input_metadata import needs_saved_input_names,recover_saved_input_names,NativeDialogCleanupError
            if self.terminal and needs_saved_input_names(store,config):
                if not self.ensure_worker(self.edit_settings):return
                data=Path(self.terminal['data_path']);executable=self.terminal['executable'];chart=self.chart.text().strip() or None
                symbol=self.symbol.currentText().strip();timeframe=self.timeframe.currentText()
                def action(progress,interrupted):
                    try:
                        recover_saved_input_names(store,config,executable,data,symbol,timeframe,chart,
                            cancelled=interrupted,progress=progress)
                        return ''
                    except InterruptedError:return None
                    except NativeDialogCleanupError:raise
                    except Exception as error:return str(error)
                def completed(warning):
                    if warning is not None:self.pending_saved_settings=(config,alias,warning)
                    else:self.message('Input-name refresh cancelled; saved settings unchanged.')
                self.message('Retrieving parameter names. Your saved values will be retained.')
                self.launch_task(action,completed,job=True)
            else:self.open_saved_settings(config,alias)
        except Exception as error:self.fail(str(error))

    def open_saved_settings(self,config,alias,warning=''):
        try:
            from .configuration_gui import ConfigurationDialog
            store=LibraryStore(self.database);row=store.active_location(config)
            dialog=ConfigurationDialog(store,row,self);dialog.set_saved_configuration(config);dialog.alias.setText(alias)
            if warning:dialog.status.setText('Saved values retained. Automatic parameter names: '+warning)
            dialog.exec()
            if dialog.research_configuration_id:self.select_research_configuration(dialog.research_configuration_id)
            else:self.refresh_presets()
        except Exception as error:self.fail(str(error))

    def read_default_inputs(self,entry):
        if self.busy():self.fail('Finish or cancel the current MT5 operation first');return
        if not self.terminal:
            self.message('Connect to MT5, then return to Indicators and choose Read MT5 defaults. No configuration file is needed.')
            return
        if not self.ensure_worker(lambda:self.read_default_inputs(entry)):return
        data=Path(self.terminal['data_path']);executable=self.terminal['executable']
        symbol=self.symbol.currentText().strip();timeframe=self.timeframe.currentText()
        chart=self.chart.text().strip() or None
        store=LibraryStore(self.database);self.last_job=None
        def action(progress,interrupted):
            value=discover_defaults_automatically(store,entry,executable,data,symbol,timeframe,
                                     cancelled=interrupted,progress=progress)
            if interrupted():return {'status':{'state':'cancelled'},'configuration':None}
            if value['configuration'] is not None:
                from .native_input_metadata import discover_native_metadata,NativeDialogCleanupError
                progress({'state':'reading_input_names','detail':'Reading actual parameter names from MT5'})
                try:
                    discover_native_metadata(store,value['configuration'],executable,data,chart,cancelled=interrupted)
                except InterruptedError:
                    return {'status':{'state':'cancelled'},'configuration':None}
                except NativeDialogCleanupError as error:
                    return {'status':{'state':'failed','detail':str(error)},'configuration':None}
                except Exception as error:
                    value['input_name_warning']=str(error)
            return value
        def completed(value):
            state=value['status']['state']
            self.populate_jobs(list_jobs(data,0))
            if value['configuration'] is not None:
                self.message('Default inputs read. Review their types and values, then save. Buffer timing and meaning are not inferred.')
                self.pending_defaults=({**entry,'input_name_warning':value.get('input_name_warning','')},value['configuration'])
            elif state=='observation_timeout':
                self.recovery.setExpanded(True);self.message('Original defaults job retained. Observe it in saved extractions; do not submit a duplicate.')
            else:
                self.fail(value['status'].get('detail',state)+'. Check that the indicator is installed and the MT5 worker is running. This indicator may require a specialized adapter.')
        self.message('Reading indicator settings automatically from MT5. No file or input definitions are needed.')
        self.launch_task(action,completed,job=True)

    def select_research_configuration(self,key):
        if self.busy():self.fail('Finish the current operation before selecting a configuration');return
        self.refresh_presets()
        index=self.configuration.findData(key)
        if index<0:
            self.fail('The selected configuration is unavailable for this terminal. Connect to its terminal and enable its current EX5.')
            return
        self.configuration.setCurrentIndex(index);self.load_profiles()
        self.message('Configuration selected. Choose the market and history, then Start research. The app guides you through finding outputs when needed.')
        if not self.terminal:self.message('Configuration selected. Connect to its MT5 terminal before extraction.')

    def start_research(self):
        if self.busy() or not self.terminal or not self.configuration.currentData():return
        if not self.ensure_worker(self.start_research):return
        if self.profile.currentData() is None:
            self.prepare_output_preview(auto_run=True)
        else:self.run_extraction()

    def prepare_output_preview(self,*,auto_run=False):
        if self.busy() or not self.terminal:return
        if not self.ensure_worker(lambda:self.prepare_output_preview(auto_run=auto_run)):return
        try:
            store=LibraryStore(self.database);config=store.load_configuration(self.configuration.currentData());entry=store.active_location(config)
            data=Path(self.terminal['data_path']);symbol=self.symbol.currentText().strip();timeframe=self.timeframe.currentText()
            count=self.count.value();warmup=self.warmup.value();recent=self.range_mode.currentIndex()==0
            start=self.start.dateTime().toSecsSinceEpoch();stop=self.stop.dateTime().toSecsSinceEpoch()
            if recent and warmup>=count:raise ValueError('Warm-up must leave bars for research')
            ConfiguredExtractionRequest('0'*32,terminal_identity(data),symbol,timeframe,1 if recent else start,2 if recent else stop,config,(BufferDefinition(config.configuration_id,0),),warmup)
        except Exception as error:self.fail(str(error));return
        executable=self.terminal['executable'];self.last_job=None
        def action(progress,interrupted):
            verify_configuration_location(store,config,data)
            if interrupted():return None
            first,last=recent_closed_range(executable,data,symbol,timeframe,count) if recent else (start,stop)
            if interrupted():return None
            return {'entry':entry,'configuration_id':config.configuration_id,'data_path':data,
                'symbol':symbol,'timeframe':timeframe,'start':first,'stop':last,'warmup':warmup,
                'range_label':f'{count} closed bars' if recent else 'selected dates','auto_run':auto_run}
        self.message('Preparing the selected market and history for output discovery...')
        self.launch_task(action,lambda value:setattr(self,'pending_buffer_context',value))

    def open_output_preview(self,context):
        try:
            from .buffer_wizard import BufferWizard
            wizard=BufferWizard(LibraryStore(self.database),context['entry'],parent=self,locks_path=getattr(self.window(),'locks_path',None))
            wizard.set_guided_context(context)
            wizard.exec()
            if wizard.research_profile_id:
                self.use_discovered_profile(context['configuration_id'],wizard.research_profile_id)
                if context['auto_run']:self.run_extraction(resolved_range=(context['start'],context['stop']))
        except Exception as error:self.fail(str(error))

    def use_discovered_profile(self,key,profile_id):
        # Selection is by immutable IDs, never the first available preset.
        if self.configuration.currentData()!=key:raise ValueError('Selected indicator changed during output setup')
        self.load_profiles()
        for index in range(self.profile.count()):
            value=self.profile.itemData(index)
            if isinstance(value,dict) and BufferProfile.from_dict(value).profile_id==profile_id:
                self.profile.setCurrentIndex(index)
                self.message('Outputs saved. Click Start research to extract the chosen history and open results.')
                return
        raise ValueError('Saved output profile was not found')

    def selected_buffers(self,config):
        document=self.profile.currentData()
        if isinstance(document,dict):return BufferProfile.from_dict(document).buffers
        if document!='manual':raise ValueError('Find and confirm the indicator outputs first')
        return tuple(BufferDefinition(config.configuration_id,int(value.strip())) for value in self.indices.text().split(','))

    def run_extraction(self,*,resolved_range=None):
        if self.busy() or not self.terminal:return
        if not self.ensure_worker(lambda:self.run_extraction(resolved_range=resolved_range)):return
        try:
            store=LibraryStore(self.database);config=store.load_configuration(self.configuration.currentData());buffers=self.selected_buffers(config)
            data=Path(self.terminal['data_path']);symbol=self.symbol.currentText().strip();timeframe=self.timeframe.currentText()
            warmup=self.warmup.value();count=self.count.value();recent=self.range_mode.currentIndex()==0
            start=self.start.dateTime().toSecsSinceEpoch();stop=self.stop.dateTime().toSecsSinceEpoch()
            if recent and warmup>=count:raise ValueError('Warm-up must leave at least one requested bar for analysis')
            if resolved_range is not None:start,stop=resolved_range;recent=False
            # Validate typed settings and selection before running any terminal call.
            ConfiguredExtractionRequest('0'*32,terminal_identity(data),symbol,timeframe,1 if recent else start,2 if recent else stop,config,buffers,warmup)
        except Exception as error:self.fail(str(error));return
        executable=self.terminal['executable'];self.last_job=None
        def action(progress,interrupted):
            nonlocal start,stop
            if recent:start,stop=recent_closed_range(executable,data,symbol,timeframe,count)
            if interrupted():return {'status':{'state':'cancelled'},'job':None}
            request=ConfiguredExtractionRequest(uuid.uuid4().hex,terminal_identity(data),symbol,timeframe,start,stop,config,buffers,warmup)
            verify_configuration_location(store,config,data)
            folder=submit(terminal_mailbox(data),request)
            progress({'state':'submitted','job_id':request.job_id,'start':start,'stop':stop})
            status=observe_request(terminal_mailbox(data),request.job_id,75,cancelled=interrupted,progress=progress)
            return {'status':status,'job':str(folder)}
        self.message('Loading selected closed bars and extracting indicator values...');self.launch_task(action,self.extracted,job=True)

    def show_progress(self,state):
        if state.get('job_id'):
            self.last_job=state['job_id'];self.cancel_button.setEnabled(True)
        if 'start' in state:
            self.start.setDateTime(QDateTime.fromSecsSinceEpoch(state['start'],QTimeZone.utc()));self.stop.setDateTime(QDateTime.fromSecsSinceEpoch(state['stop'],QTimeZone.utc()))
        self.status.setText(state.get('state','working').replace('_',' ').capitalize()+
            (f" — attempt {state['attempt']}/{state['max_attempts']}" if 'attempt' in state else ''))
        if state.get('detail'):self.log.appendPlainText(state['detail'])

    def extracted(self,value):
        state=value['status']['state'];self.message(state.replace('_',' ').capitalize()+': '+value['status'].get('detail',''))
        if self.terminal:self.populate_jobs(list_jobs(Path(self.terminal['data_path']),0))
        if state=='complete':self.bundle_ready.emit(value['job'])
        elif state=='observation_timeout':
            self.recovery.setExpanded(True);self.message('The original job is retained. Use Open / observe to continue; no duplicate was submitted.')

    def cancel_work(self):
        if self.busy():self.worker.requestInterruption();self.message('Cancellation requested; waiting for the current operation to finish safely.')

    def refresh_jobs(self):
        if not self.terminal or self.busy():return
        data=Path(self.terminal['data_path']);offset=self.offset
        self.launch_task(lambda *_:list_jobs(data,offset),self.populate_jobs)

    def populate_jobs(self,value):
        previous=self.last_job or self.jobs.currentData();self.offset=value['offset'];self.history_total=value['total'];self.jobs.clear()
        for item in value['rows']:
            self.jobs.addItem(f"{item['state']} | {item['description']} | {item['job_id'][:8]}",item['job_id'])
            self.jobs.setItemData(self.jobs.count()-1,item['detail'],Qt.ToolTipRole)
        index=self.jobs.findData(previous)
        if index>=0:self.jobs.setCurrentIndex(index)
        self.job_count.setText(f"Jobs {self.offset+1 if value['rows'] else 0}–{self.offset+len(value['rows'])} of {value['total']}. Failed and cancelled jobs are retained.")

    def change_page(self,step):
        self.offset=max(0,self.offset+step);self.refresh_jobs()

    def open_job(self):
        if self.busy() or not self.terminal or not self.jobs.currentData():return
        data=Path(self.terminal['data_path']);key=self.jobs.currentData();self.last_job=key
        def action(progress,interrupted):
            _,folder=read_job(data,key)
            status=observe_request(terminal_mailbox(data),key,30,cancelled=interrupted,progress=progress)
            return {'status':status,'job':str(folder)}
        self.launch_task(action,self.extracted,job=True)

    def retry_job(self):
        if self.busy() or not self.terminal or not self.jobs.currentData():return
        data=Path(self.terminal['data_path']);key=self.jobs.currentData()
        def action(progress,interrupted):
            previous,folder=read_job(data,key)
            status=json.loads((folder/'status.json').read_text())
            if status['state'] not in ('failed','cancelled'):raise ValueError('Retry is available only for failed/cancelled jobs. Observe an unfinished job instead.')
            if interrupted():return {'status':{'state':'cancelled'},'job':None}
            request=replace(previous,job_id=uuid.uuid4().hex)
            if hasattr(request,'configuration'):verify_configuration_location(LibraryStore(self.database),request.configuration,data)
            folder=submit(terminal_mailbox(data),request);progress({'state':'submitted','job_id':request.job_id})
            result=observe_request(terminal_mailbox(data),request.job_id,75,cancelled=interrupted,progress=progress)
            return {'status':result,'job':str(folder)}
        self.last_job=None;self.launch_task(action,self.extracted,job=True)

    def prepare_worker(self,_checked=False,*,on_ready=None):
        if self.busy() or not self.terminal:return
        project=Path(__file__).resolve().parents[2];chart=self.chart.text().strip();data=Path(self.terminal['data_path'])
        local_project=project.parent.parent.name=='MQL5' and project.parent.parent.parent.resolve()==data.resolve()
        def action(progress,interrupted):
            if chart:selected_chart=chart
            else:
                from .chart_selection import resolve_active_chart
                selected_chart=resolve_active_chart(self.terminal['executable'],data)
            if interrupted():raise RuntimeError('Worker preparation cancelled')
            mailbox=terminal_mailbox(data)
            if not mailbox.resolve().is_relative_to((data/'MQL5'/'Files').resolve()):raise ValueError('Lab mailbox escapes the selected terminal')
            mailbox.mkdir(parents=True,exist_ok=True)
            if (mailbox/'request.csv').exists():raise RuntimeError('An extraction is active; observe or cancel it before preparing the worker')
            commands=[]
            reload=['powershell','-NoProfile','-ExecutionPolicy','Bypass','-File',str(project/'scripts/reload-worker.ps1'),
                    '-Chart',selected_chart,'-ExpectedBridge','0.16']
            if local_project:
                binary=project/'build/mt5/IndicatorLabWorker.ex5'
                installed=data/'MQL5/Experts/Shared Projects/ForexPredictor/mt5/IndicatorLabWorker.ex5'
                sources=[project/'mt5'/name for name in ('IndicatorLabWorker.mq5','ConfiguredProtocol.mqh','SourceProtocol.mqh')]
                if (not binary.is_file() or not installed.is_file() or binary.read_bytes()!=installed.read_bytes()
                        or any(path.stat().st_mtime_ns>binary.stat().st_mtime_ns for path in sources)):
                    commands.append(['powershell','-NoProfile','-ExecutionPolicy','Bypass','-File',str(project/'scripts/compile.ps1'),
                                     '-Sources','IndicatorLabWorker','-MetaEditor',str(Path(self.terminal['executable']).parent/'metaeditor64.exe')])
            else:
                from .portable_worker import compile_portable
                progress({'state':'compiling','detail':'Compiling the research worker for the selected terminal'})
                relative=compile_portable(project,data,Path(self.terminal['executable']).parent/'metaeditor64.exe',cancelled=interrupted)
                reload+=['-TerminalData',str(data),'-SourceRelative',str(relative)]
            commands.append(reload)
            for command in commands:
                if interrupted():raise RuntimeError('Worker preparation cancelled')
                process=subprocess.run(command,cwd=project,capture_output=True,text=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                if interrupted():raise RuntimeError('Worker preparation cancelled')
                if process.returncode:raise RuntimeError((process.stderr or process.stdout).strip())
            return {'prepared':True,'chart':selected_chart,'detail':'Lab worker verified on '+selected_chart+'. Terminal permissions were left unchanged.'}
        def prepared(value):
            self.chart.setText(value['chart']);self.message(value['detail'])
            if on_ready is not None:self.pending_after_worker=lambda:self.resume_after_worker(on_ready)
        self.message('Preparing the lab worker in MT5...');self.launch_task(action,prepared,job=True)
