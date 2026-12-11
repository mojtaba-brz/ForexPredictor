"""Pin independent selections, compare matching markets, retain every attempt."""
import json
from pathlib import Path,PureWindowsPath
import uuid

import pandas as pd
from PySide6.QtCore import QDateTime,QTimeZone,QThread,Signal,Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,QComboBox,
    QLineEdit,QSpinBox,QDoubleSpinBox,QDateTimeEdit,QCheckBox,QTableWidget,QTableWidgetItem,QTabWidget,
    QFileDialog,QInputDialog,QPlainTextEdit)

from .classification_gui import ForecastPage
from .comparison import ComparisonSelection,ComparisonSpec,comparison_trial_plan,comparison_results,RANK_METRICS
from .comparison_plots import COMPARISON_PLOTS,COMPARISON_METRICS,PAIR_METRICS,draw_comparison
from .comparison_inference_gui import ComparisonInferencePage
from .domain import canonical_json,digest
from .features import FeatureDefinition
from .horizons import GROUPS
from .research_audit import ResearchAudit
from .signals import SignalDefinition
from .ui import primary,analysis_context
from .storage import load_bundle
from .validation import ValidationStore,open_research_bundle
from .targets import TargetPolicy


class ComparisonWorker(QThread):
    completed=Signal(object);failed=Signal(str);audit_changed=Signal()
    def __init__(self,selections,horizons,spec,references,audit_path,parent=None):
        super().__init__(parent);self.values=(list(selections),list(horizons),spec,dict(references),audit_path)
    def run(self):
        selections,horizons,spec,references,path=self.values;audit=ResearchAudit(path);run_id=None
        try:
            plan=comparison_trial_plan(selections,horizons,spec,references)
            settings={'engine':'comparison.v1','selections':[s.to_dict() for s in selections],'horizons':horizons,
                'specification':spec.to_dict(),'references':references,'role':'exploratory; no frozen inferential family'}
            run_id=audit.begin(settings,plan);self.audit_changed.emit()
            result=comparison_results(selections,horizons,spec,references=references,cancelled=self.isInterruptionRequested)
            if self.isInterruptionRequested():raise RuntimeError('Comparison cancelled')
            audit.finish(run_id,result=result);result['metadata']['audit_run_id']=run_id;self.completed.emit(result)
        except Exception as error:
            message=str(error)
            if run_id:
                try:audit.finish(run_id,error=message,cancelled=self.isInterruptionRequested())
                except Exception as audit_error:message+='; audit finalization failed: '+str(audit_error)
            self.failed.emit(message)
        finally:self.audit_changed.emit()


class ComparisonLoadWorker(QThread):
    completed=Signal(object);failed=Signal(str)
    def __init__(self,path,parent=None,locks_path=None):super().__init__(parent);self.path=Path(path);self.locks_path=locks_path
    def run(self):
        try:
            data=open_research_bundle(self.path,self.locks_path) if self.locks_path else load_bundle(self.path)
            if self.isInterruptionRequested():raise RuntimeError('Bundle loading cancelled')
            self.completed.emit(data)
        except Exception as error:self.failed.emit(str(error))


class ComparisonPage(QWidget):
    audit_changed=Signal()
    def __init__(self,horizons,audit_path,parent=None,*,locks_path=None):
        super().__init__(parent);self.horizons=horizons;self.audit_path=Path(audit_path);self.locks_path=Path(locks_path) if locks_path is not None else self.audit_path.parent/'research_locks.sqlite3';self.dataset=None;self.signals=None;self.source_path=None
        self.selections=[];self.included={};self.references={};self.worker=None;self.result=None;self.revision=0;self.figure=None;self.dates_initialized=False
        outer=QVBoxLayout(self);self.context=QLabel('Open an extraction bundle to pin a buffer, computed feature or signal rules. Pinned selections survive loading another dataset.');self.context.setWordWrap(True);outer.addWidget(self.context)
        self.workspace=QTabWidget();setup=QWidget();layout=QVBoxLayout(setup);self.workspace.addTab(setup,'Selections & settings');outer.addWidget(self.workspace,1)
        row=QHBoxLayout();self.source_kind=QComboBox();self.source_kind.addItem('Current buffer','buffer');self.source_kind.addItem('Last computed feature','feature');self.source_kind.addItem('Last computed rules','rules');row.addWidget(self.source_kind)
        self.condition=QComboBox();self.condition.addItems(GROUPS);self.condition.setEnabled(False);row.addWidget(self.condition)
        self.alias=QLineEdit();self.alias.setMaxLength(160);self.alias.setPlaceholderText('Optional label for this selection');row.addWidget(self.alias,1)
        self.add=QPushButton('Pin current selection');self.add.clicked.connect(self.add_current);row.addWidget(self.add)
        self.add_bundle=QPushButton('Add extraction bundle...');self.add_bundle.clicked.connect(self.choose_bundle);row.addWidget(self.add_bundle);layout.addLayout(row)
        self.selection_table=QTableWidget();self.selection_table.setMaximumHeight(190);self.selection_table.itemChanged.connect(self.inclusion_changed);layout.addWidget(self.selection_table)
        row=QHBoxLayout();button=QPushButton('Pin selected row as reference');button.clicked.connect(self.pin_reference);row.addWidget(button)
        button=QPushButton('Remove selected row');button.clicked.connect(self.remove_selected);row.addWidget(button)
        self.selection_note=QLabel('References apply within the same feed/symbol/timeframe/clock. Other markets are evaluated independently.');self.selection_note.setWordWrap(True);row.addWidget(self.selection_note,1);layout.addLayout(row)
        grid=QGridLayout();self.scope=QComboBox();self.scope.addItem('Post-discovery preview','post_discovery');self.scope.addItem('All dates (exploratory)','all');self.scope.addItem('Discovery (purged)','discovery')
        self.split_time=QDateTimeEdit();self.start_time=QDateTimeEdit();self.stop_time=QDateTimeEdit()
        for field in [self.split_time,self.start_time,self.stop_time]:
            field.setTimeZone(QTimeZone.UTC);field.setCalendarPopup(True);field.setDisplayFormat('yyyy-MM-dd HH:mm:ss')
        self.use_range=QCheckBox('Limit source-clock dates');self.target=QComboBox();self.target.addItem('Close-to-close','close');self.target.addItem('Future candle body','body')
        self.neutral=QComboBox();self.neutral.addItem('Three-way','three_way');self.neutral.addItem('Binary (exclude neutral)','conditional_binary')
        self.threshold=QDoubleSpinBox();self.threshold.setRange(0,100000);self.threshold.setDecimals(6);self.threshold.setSuffix('%')
        self.rank_metric=QComboBox()
        for key in RANK_METRICS:self.rank_metric.addItem(COMPARISON_METRICS[key],key)
        self.rank_metric.setCurrentIndex(self.rank_metric.findData('pearson'))
        self.minimum=QSpinBox();self.minimum.setRange(2,100000);self.minimum.setValue(20)
        self.stability_window=QSpinBox();self.stability_window.setRange(2,100000);self.stability_window.setValue(100)
        self.stability_stride=QSpinBox();self.stability_stride.setRange(1,100000);self.stability_stride.setValue(50)
        controls=[('Sample',self.scope),('Split (source clock)',self.split_time),('Target',self.target),('Neutral policy',self.neutral),
            ('Neutral threshold',self.threshold),('Rank by',self.rank_metric),('Rank minimum N',self.minimum),('Rank window (bars)',self.stability_window),('Rank stride (bars)',self.stability_stride)]
        for i,(label,field) in enumerate(controls):r,c=divmod(i,3);grid.addWidget(QLabel(label),r,c*2);grid.addWidget(field,r,c*2+1)
        layout.addLayout(grid);row=QHBoxLayout();row.addWidget(self.use_range);row.addWidget(self.start_time);row.addWidget(QLabel('through'));row.addWidget(self.stop_time)
        row.addWidget(QLabel('Source clock; UTC/DST mapping unverified'),1);layout.addLayout(row);layout.addStretch()
        row=QHBoxLayout();self.run=QPushButton('Compare selections');primary(self.run);self.run.clicked.connect(self.compute);row.addWidget(self.run)
        self.cancel=QPushButton('Cancel');self.cancel.setEnabled(False);self.cancel.clicked.connect(self.cancel_work);row.addWidget(self.cancel)
        self.export_button=QPushButton('Export comparison...');self.export_button.setEnabled(False);self.export_button.clicked.connect(self.export);row.addWidget(self.export_button)
        self.status=QLabel('Pin at least two selections. Common samples match availability and actual endpoints; price-history conflicts are reported.');self.status.setWordWrap(True);row.addWidget(self.status,1);outer.insertLayout(1,row)
        self.result_page=QWidget();layout=QVBoxLayout(self.result_page);self.workspace.addTab(self.result_page,'Results')
        row=QHBoxLayout();self.result_filter=QLineEdit();self.result_filter.setPlaceholderText('Filter result rows...');row.addWidget(self.result_filter,1)
        self.result_sample=QComboBox();self.result_sample.addItem('Own and common estimates','both');self.result_sample.addItem('Own estimates','own');self.result_sample.addItem('Common estimates','common');row.addWidget(self.result_sample);layout.addLayout(row)
        self.tabs=QTabWidget();self.table=QTableWidget();self.table.setSortingEnabled(True);self.tabs.addTab(self.table,'Own / common estimates')
        self.pair_table=QTableWidget();self.pair_table.setSortingEnabled(True);self.tabs.addTab(self.pair_table,'Differences from reference')
        self.rank_table=QTableWidget();self.rank_table.setSortingEnabled(True);self.tabs.addTab(self.rank_table,'Rank stability summary')
        chart=QWidget();c=QVBoxLayout(chart);row=QHBoxLayout();self.plot_type=QComboBox();self.plot_type.addItems(COMPARISON_PLOTS);row.addWidget(self.plot_type)
        self.cohort_choice=QComboBox();row.addWidget(self.cohort_choice);self.sample_choice=QComboBox()
        for label,key in [('Common available dates','common'),('Own available dates','own'),('Overlay own/common','both')]:self.sample_choice.addItem(label,key)
        row.addWidget(self.sample_choice);self.plot_horizon=QComboBox();row.addWidget(self.plot_horizon);c.addLayout(row)
        row=QHBoxLayout();self.metric_choice=QComboBox()
        for key,label in COMPARISON_METRICS.items():self.metric_choice.addItem(label,key)
        row.addWidget(self.metric_choice);self.pair_metric=QComboBox()
        for key,label in PAIR_METRICS.items():self.pair_metric.addItem(label,key)
        row.addWidget(self.pair_metric);c.addLayout(row)
        self.plot_holder=QVBoxLayout();c.addLayout(self.plot_holder,1);self.tabs.addTab(chart,'Plots')
        self.details=QPlainTextEdit();self.details.setReadOnly(True);self.tabs.addTab(self.details,'Definitions / samples');layout.addWidget(self.tabs,1)
        self.uncertainty=ComparisonInferencePage(horizons,audit_path,self,can_start=lambda:not(self.worker and self.worker.isRunning()))
        self.uncertainty.audit_changed.connect(self.audit_changed);self.workspace.addTab(self.uncertainty,'Uncertainty')
        self.notes=QLabel('Conditional means can use different event dates. Paired forecast differences require simultaneous usable predictions. Open Uncertainty for HAC, block-bootstrap and paired-reference intervals; event returns are not executable P&L.');self.notes.setWordWrap(True);layout.addWidget(self.notes)
        self.source_kind.currentIndexChanged.connect(lambda:self.condition.setEnabled(self.source_kind.currentData()=='rules'))
        self.use_range.toggled.connect(self.update_options);self.scope.currentIndexChanged.connect(self.update_options)
        for field in [self.scope,self.target,self.neutral,self.rank_metric]:field.currentIndexChanged.connect(self.stale)
        for field in [self.minimum,self.stability_window,self.stability_stride,self.threshold]:field.valueChanged.connect(self.stale)
        for field in [self.split_time,self.start_time,self.stop_time]:field.dateTimeChanged.connect(self.stale)
        self.use_range.toggled.connect(self.stale);horizons.textChanged.connect(self.stale)
        self.workspace.currentChanged.connect(self.refresh_context)
        self.result_filter.textChanged.connect(self.refresh_tables);self.result_sample.currentIndexChanged.connect(self.refresh_tables)
        for field in [self.plot_type,self.cohort_choice,self.sample_choice,self.plot_horizon,self.metric_choice,self.pair_metric]:field.currentIndexChanged.connect(self.draw_plot)
        self.update_options();self.add.setEnabled(False)

    def update_options(self,*_):
        self.split_time.setEnabled(self.scope.currentData()!='all')
        self.start_time.setEnabled(self.use_range.isChecked());self.stop_time.setEnabled(self.use_range.isChecked())
    def busy(self):return (self.worker is not None and self.worker.isRunning()) or self.uncertainty.busy()
    def stale(self,*_):
        self.revision+=1
        if self.result:self.status.setText('Settings/selections changed. Display/export retains the last computed comparison; compare again to update.')
    def cancel_work(self):
        if self.uncertainty.busy():self.uncertainty.cancel_work()
        if self.worker and self.worker.isRunning():self.worker.requestInterruption();self.status.setText('Cancellation requested at the next safe checkpoint.')

    def set_dataset(self,dataset,column,source_path=None):
        if self.dataset is None or self.dataset.dataset_id!=dataset.dataset_id:self.signals=None
        self.dataset=dataset;self.column=column;self.source_path=str(source_path) if source_path else None;self.add.setEnabled(True)
        self.refresh_context()
        if not self.dates_initialized:
            self.dates_initialized=True;n=len(dataset.bars)
            for field,value in [(self.start_time,int(dataset.bars.decision_timestamp.iloc[0])),(self.stop_time,int(dataset.bars.decision_timestamp.iloc[-1])),
                    (self.split_time,int(dataset.bars.decision_timestamp.iloc[max(0,int(n*.6)-1)]))]:field.setDateTime(QDateTime.fromSecsSinceEpoch(value,QTimeZone.UTC))

    def set_signals(self,result):
        if self.dataset and result[1]['dataset_id']==self.dataset.dataset_id:self.signals=result

    def refresh_context(self,*_):
        if self.workspace.currentWidget()==self.result_page and self.result:
            metadata=self.result['metadata'];markets=', '.join(dict.fromkeys(f"{v['symbol']} {v['timeframe']}" for v in metadata['cohorts'].values()))
            target='close-to-close' if metadata['specification']['target']=='close' else 'future candle body'
            self.context.setText(f"Computed comparison: {len(metadata['selections'])} pinned selections | {markets} | {target}. Selections & settings retains the exact input definitions.")
        elif self.dataset:
            self.context.setText('Available to pin: '+analysis_context(self.dataset,self.column)+'. Pinned comparisons keep their original definitions.')
            self.context.setToolTip('Configuration: '+self.dataset.configuration_id)

    def add_current(self):
        if self.dataset is None:return
        try:
            kind=self.source_kind.currentData();feature=signal=None
            if kind!='buffer' and self.signals is None:raise ValueError('Compute a preview in Features & Signals first')
            if kind=='feature':feature=FeatureDefinition.from_dict(self.signals[1]['feature_definition'])
            elif kind=='rules':signal=SignalDefinition.from_dict(self.signals[1]['signal_definition'])
            group=self.condition.currentText() if kind=='rules' else 'All eligible'
            m=self.dataset.manifest;name=PureWindowsPath(m['indicator'].get('relative_path','')).name or m['indicator']['kind']
            label=(self.alias.text().strip() or f"{name} {self.dataset.configuration_id[:6]} | {self.column if kind=='buffer' else kind} | {group}")[:160]
            self.add_selection(ComparisonSelection(self.dataset,label,self.column,feature,signal,group,self.source_path))
        except Exception as error:self.status.setText(str(error))

    def add_selection(self,selection):
        ValidationStore(self.locks_path).observe(selection.dataset,'pin comparison input')
        if selection.selection_id in {s.selection_id for s in self.selections}:raise ValueError('This exact selection is already pinned')
        if len(self.selections)>=16:raise ValueError('At most 16 pinned selections; remove a selection first')
        if not self.selections:
            metric='direction_accuracy' if selection.kind=='rules' else 'pearson'
            self.rank_metric.setCurrentIndex(self.rank_metric.findData(metric));self.metric_choice.setCurrentIndex(self.metric_choice.findData(metric))
        self.selections.append(selection);self.included[selection.selection_id]=True;self.references.setdefault(selection.cohort_id,selection.selection_id)
        self.refresh_selections();self.stale();self.status.setText(f'{len(self.selections)} pinned selections. Choose sample/ranking settings, then compare.')

    def refresh_selections(self):
        table=self.selection_table;table.blockSignals(True);table.setSortingEnabled(False)
        columns=['Include','Label','Symbol','Timeframe','Input','Condition','Rows','Reference','Selection ID']
        table.setColumnCount(len(columns));table.setHorizontalHeaderLabels(columns);table.setRowCount(len(self.selections))
        for row,s in enumerate(self.selections):
            item=QTableWidgetItem();item.setFlags(Qt.ItemIsEnabled|Qt.ItemIsSelectable|Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if self.included[s.selection_id] else Qt.Unchecked);item.setData(Qt.UserRole,s.selection_id);table.setItem(row,0,item)
            values=[s.label,s.cohort['symbol'],s.cohort['timeframe'],s.kind,s.group,len(s.dataset.bars),'Pinned' if self.references.get(s.cohort_id)==s.selection_id else '',s.selection_id[:12]]
            for column,value in enumerate(values,1):
                item=QTableWidgetItem();item.setData(Qt.DisplayRole,value);item.setData(Qt.UserRole,s.selection_id);item.setFlags(Qt.ItemIsEnabled|Qt.ItemIsSelectable);table.setItem(row,column,item)
        table.resizeColumnsToContents();table.setSortingEnabled(True);table.blockSignals(False)

    def inclusion_changed(self,item):
        if item.column()==0:self.included[item.data(Qt.UserRole)]=item.checkState()==Qt.Checked;self.stale()

    def selected_id(self):
        row=self.selection_table.currentRow();item=self.selection_table.item(row,0) if row>=0 else None
        return item.data(Qt.UserRole) if item else None

    def pin_reference(self):
        sid=self.selected_id()
        if sid:
            s=next(v for v in self.selections if v.selection_id==sid);self.references[s.cohort_id]=sid;self.refresh_selections();self.stale()

    def remove_selected(self):
        sid=self.selected_id()
        if sid:
            self.selections=[s for s in self.selections if s.selection_id!=sid];self.included.pop(sid,None)
            self.references={cohort:ref for cohort,ref in self.references.items() if ref!=sid}
            for s in self.selections:self.references.setdefault(s.cohort_id,s.selection_id)
            self.refresh_selections();self.stale()

    def choose_bundle(self):
        path=QFileDialog.getExistingDirectory(self,'Select an extraction bundle to add independently')
        if path:self.load_external(Path(path))

    def load_external(self,path):
        if self.busy():return
        self.worker=ComparisonLoadWorker(path,self,locks_path=self.locks_path);self.worker.completed.connect(lambda data:self.external_loaded(data,path))
        self.worker.failed.connect(lambda text:self.status.setText('Could not load comparison input: '+text))
        self.worker.finished.connect(lambda:(self.run.setEnabled(True),self.cancel.setEnabled(False),self.add_bundle.setEnabled(True)))
        self.run.setEnabled(False);self.cancel.setEnabled(True);self.add_bundle.setEnabled(False);self.status.setText('Validating the independent extraction bundle...');self.worker.start()

    def external_loaded(self,data,path):
        column,accepted=QInputDialog.getItem(self,'Select an independent input','Buffer',data.buffer_columns,0,False)
        if accepted:
            try:
                if not self.dates_initialized:self.set_dataset(data,column,path)
                name=PureWindowsPath(data.manifest['indicator'].get('relative_path','')).name or data.manifest['indicator']['kind']
                self.add_selection(ComparisonSelection(data,f'{name} {data.configuration_id[:6]} | {column}',column,source_path=str(path)))
            except Exception as error:self.status.setText(str(error))

    def specification(self):
        return ComparisonSpec(self.scope.currentData(),int(self.split_time.dateTime().toSecsSinceEpoch()) if self.scope.currentData()!='all' else None,
            int(self.start_time.dateTime().toSecsSinceEpoch()) if self.use_range.isChecked() else None,
            int(self.stop_time.dateTime().toSecsSinceEpoch()) if self.use_range.isChecked() else None,
            self.target.currentData(),TargetPolicy(self.threshold.value(),self.neutral.currentData()),self.rank_metric.currentData(),
            self.minimum.value(),self.stability_window.value(),self.stability_stride.value())

    def compute(self):
        if self.busy():return
        try:
            selections=[s for s in self.selections if self.included[s.selection_id]];ids={s.selection_id for s in selections};cohorts={s.cohort_id for s in selections}
            refs={key:value for key,value in self.references.items() if key in cohorts}
            if set(refs.values())-ids:raise ValueError('Include the pinned reference or pin another included row as reference')
            horizons=[int(v.strip()) for v in self.horizons.text().split(',')];spec=self.specification();revision=self.revision
            self.worker=ComparisonWorker(selections,horizons,spec,refs,self.audit_path,self)
            self.worker.completed.connect(lambda result:self.show_result(result) if revision==self.revision else self.status.setText('Settings changed while computing. Attempt retained in history; compare again to update.'))
            self.worker.failed.connect(lambda text:self.status.setText('Comparison failed: '+text+'. Previous successful result, if any, is retained.') if revision==self.revision else None)
            self.worker.audit_changed.connect(self.audit_changed)
            self.worker.finished.connect(lambda:(self.run.setEnabled(True),self.cancel.setEnabled(False)))
            self.run.setEnabled(False);self.cancel.setEnabled(True);self.status.setText('Comparing independent selections and realized-time rank windows...');self.worker.start()
        except Exception as error:self.status.setText(str(error))

    def show_result(self,result):
        self.result=result;metadata=result['metadata']
        self.uncertainty.set_comparison(result)
        self.refresh_tables()
        self.cohort_choice.blockSignals(True);self.cohort_choice.clear()
        for key,value in metadata['cohorts'].items():self.cohort_choice.addItem(f"{value['symbol']} {value['timeframe']} | {value['source_id'][:10]}",key)
        self.cohort_choice.blockSignals(False);self.plot_horizon.blockSignals(True);self.plot_horizon.clear()
        for h in metadata['horizons']:self.plot_horizon.addItem(f'h={h}',h)
        self.plot_horizon.blockSignals(False);self.details.setPlainText(json.dumps(metadata,indent=2));self.workspace.setCurrentWidget(self.result_page);self.draw_plot();self.export_button.setEnabled(True)
        conflicts=sum(len(value['price_conflict_timestamps']) for value in metadata['cohorts'].values())
        self.status.setText(f"Computed {metadata['planned_slices']} slices/windows; {metadata['empty_slices']} empty, {len(metadata['cohorts'])} independent cohorts. "
            +(f'{conflicts} conflicting price bars excluded from common samples; own results retained. ' if conflicts else '')+'This comparison and its planned slices are saved in history.')

    def refresh_tables(self,*_):
        if self.result is None:return
        text=self.result_filter.text().strip()
        for table,name in [(self.table,'estimates'),(self.pair_table,'pairs'),(self.rank_table,'rank_summary')]:
            rows=self.result[name]
            if name=='estimates' and self.result_sample.currentData()!='both':rows=rows.loc[rows['sample'].eq(self.result_sample.currentData())]
            if text:rows=rows.loc[rows.astype(str).apply(lambda values:values.str.contains(text,case=False,regex=False)).any(axis=1)]
            first={'estimates':['label','symbol','timeframe','horizon','sample','selection_kind','condition_group','n','baseline_n','own_base_n','common_base_n',
                'common_base_coverage','coverage','p_up','p_down','p_flat','lift_up_pp','mean_return_pct','mean_excess_return_pct','direction_accuracy','accuracy_n','pearson','spearman','rank'],
                'pairs':['label','reference_label','symbol','timeframe','horizon','n','selected_n','reference_selected_n','paired_prediction_n','paired_accuracy_gap_pp','paired_signed_event_gap_pct','conditional_mean_gap_pct','conditional_up_gap_pp','paired_reason'],
                'rank_summary':['label','symbol','timeframe','horizon','supported_windows','total_windows','mean_rank','std_rank','minimum_rank','maximum_rank','last_supported_rank']}[name]
            order=[key for key in first if key in rows]+[key for key in rows if key not in first];rows=rows[order]
            ForecastPage.fill(table,rows.reset_index(drop=True))

    def draw_plot(self,*_):
        if self.result is None or self.cohort_choice.currentData() is None:return
        if self.figure is None:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg,NavigationToolbar2QT
            self.figure=Figure(layout='constrained');self.canvas=FigureCanvasQTAgg(self.figure);self.canvas.setMinimumSize(640,400);self.toolbar=NavigationToolbar2QT(self.canvas,self)
            self.plot_holder.addWidget(self.toolbar);self.plot_holder.addWidget(self.canvas,1)
        mode=self.plot_type.currentText();self.cohort_choice.setEnabled(mode!='By market / timeframe')
        self.pair_metric.setEnabled(mode=='Differences from reference');self.metric_choice.setEnabled(mode in ('Effects across horizons','By market / timeframe','Selection / horizon heatmap'))
        self.sample_choice.setEnabled(mode in ('Effects across horizons','By market / timeframe','Selection / horizon heatmap') or mode.startswith('Conditional return '))
        self.plot_horizon.setEnabled(mode not in ('Effects across horizons','Selection / horizon heatmap'))
        draw_comparison(self.figure,self.result,mode,cohort_id=self.cohort_choice.currentData(),sample=self.sample_choice.currentData(),
            metric=self.metric_choice.currentData(),pair_metric=self.pair_metric.currentData(),horizon=self.plot_horizon.currentData())
        self.toolbar.update();self.canvas.draw_idle()

    def export_to(self,path):
        if self.result is None:raise ValueError('Compare selections first')
        path=Path(path);path.mkdir(parents=True,exist_ok=False);names=[]
        for name in ['samples','paired_predictions','stability']:
            self.result[name].to_parquet(path/(name+'.parquet'),index=False);names.append(name+'.parquet')
        for name in ['summary','estimates','pairs','rank_summary']:
            self.result[name].to_csv(path/(name+'.csv'),index=False,na_rep='NA',float_format='%.17g');names.append(name+'.csv')
        for dataset_id,data in self.result['inputs'].items():
            directory=path/'inputs'/dataset_id;directory.mkdir(parents=True)
            data['bars'].to_parquet(directory/'bars.parquet',index=False)
            (directory/'source.json').write_bytes(canonical_json({'manifest':data['manifest'],'diagnostics':data['diagnostics'],'dataset_id':dataset_id}))
            names.extend([f'inputs/{dataset_id}/bars.parquet',f'inputs/{dataset_id}/source.json'])
        view={'plot':self.plot_type.currentText(),'cohort_id':self.cohort_choice.currentData(),'sample':self.sample_choice.currentData(),
            'table_search':self.result_filter.text(),'table_sample':self.result_sample.currentData(),
            'metric':self.metric_choice.currentData(),'pair_metric':self.pair_metric.currentData(),'horizon':self.plot_horizon.currentData(),
            'display_parameters':{'histogram_bins':30,'histogram_edges':'all displayed condition and availability baseline outcomes; no trimming',
                'box_whisker_iqr':1.5,'box_all_outliers':True,'violin_bandwidth':'scott','label_max_chars':40,'palette':'tab20 in original selection order'},
            'axes_limits':[{'x':list(ax.get_xlim()),'y':list(ax.get_ylim())} for ax in self.figure.axes]}
        uncertainty={'status':'not calculated for this comparison'}
        if self.uncertainty.result is not None and self.uncertainty.result['metadata']['source']['comparison']['preview_id']==self.result['metadata']['preview_id']:
            self.uncertainty.export_to(path/'uncertainty')
            names.extend(str(file.relative_to(path)).replace('\\','/') for file in (path/'uncertainty').rglob('*') if file.is_file())
            uncertainty={'status':'included','preview_id':self.uncertainty.result['metadata']['preview_id']}
        (path/'comparison.json').write_bytes(canonical_json({**self.result['metadata'],'exported_view':view,'uncertainty_export':uncertainty}))
        self.figure.savefig(path/'comparison.png',dpi=180);self.figure.savefig(path/'comparison.svg');names+=['comparison.json','comparison.png','comparison.svg']
        (path/'COMPLETE').write_bytes(canonical_json({'members':{name:digest((path/name).read_bytes()) for name in names},'preview_id':self.result['metadata']['preview_id']}))

    def export(self):
        parent=QFileDialog.getExistingDirectory(self,'Choose a parent folder for a new comparison export')
        if parent:
            try:self.export_to(Path(parent)/('comparison-'+uuid.uuid4().hex[:12]));self.status.setText('Exported full samples, paired masks, rank windows, inputs, definitions and plot.')
            except Exception as error:self.status.setText('Export failed: '+str(error))
