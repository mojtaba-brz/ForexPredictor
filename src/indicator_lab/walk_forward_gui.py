"""Walk-forward model previews with recorded plans, scores, folds and replay inputs."""
import json
from pathlib import Path
import uuid

import pandas as pd
from PySide6.QtCore import QThread,Signal
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,QComboBox,QSpinBox,
    QDoubleSpinBox,QLineEdit,QTabWidget,QTableWidget,QPlainTextEdit,QProgressBar,QScrollArea,QFileDialog)

from .ui import CollapsibleSection,primary,analysis_context
from .classification import LogisticSpec
from .classification_gui import ForecastPage
from .domain import canonical_json,digest
from .normalization import NormalizationSpec
from .research_audit import ResearchAudit
from .targets import TargetPolicy
from .walk_forward import WalkForwardSpec,fold_plan,walk_forward_results
from .walk_forward_plots import PLOTS,SCORES,draw_walk_forward


class WalkForwardWorker(QThread):
    completed=Signal(object);failed=Signal(str);progress=Signal(int,int);audit_changed=Signal()
    def __init__(self,data,horizons,walk_spec,normalization,model_spec,options,audit_path,parent=None):
        super().__init__(parent);self.values=(data,list(horizons),walk_spec,normalization,model_spec,options,audit_path)
    def run(self):
        data,horizons,walk_spec,normalization,model_spec,options,path=self.values;run_id=None;audit=ResearchAudit(path)
        try:
            settings={'engine':'walk-forward.v1','dataset_id':data.dataset_id,'configuration_id':data.configuration_id,
                'horizons':horizons,'walk_spec':walk_spec.to_dict(),'normalization':normalization.to_dict(),'model_spec':model_spec.to_dict(),
                'target_policy':options['target_policy'].to_dict(),'buffer_column':options['buffer_column'],'all_buffers':options['all_buffers'],
                'feature_definition':options['signals'][1].get('feature_definition') if options['signals'] is not None else None,
                'role':'exploratory walk-forward; no locked final or corrected adaptive-search claim'}
            run_id=audit.begin_pending(settings);self.audit_changed.emit()
            plan=fold_plan(data,horizons,walk_spec,model_spec)
            audit.bind_plan(run_id,plan,{'planned_folds':len({row['fold_id'] for row in plan}),'planning_state':'Fold/horizon plan bound before fitting'})
            self.audit_changed.emit()
            result=walk_forward_results(data,horizons,walk_spec,normalization,model_spec,**options,cancelled=self.isInterruptionRequested,
                progress=lambda done,total:self.progress.emit(done,total))
            if self.isInterruptionRequested():raise RuntimeError('Walk-forward cancelled')
            audit.finish(run_id,result=result);result['metadata']['audit_run_id']=run_id;self.completed.emit(result)
        except Exception as error:
            message=str(error)
            if run_id:
                try:audit.finish(run_id,error=message,cancelled=self.isInterruptionRequested())
                except Exception as audit_error:message+='; audit finalization failed: '+str(audit_error)
            self.failed.emit(message)
        finally:self.audit_changed.emit()


class SavedWalkForwardWorker(QThread):
    completed=Signal(object);failed=Signal(str)
    def __init__(self,path,locks,parent=None):super().__init__(parent);self.path=path;self.locks=locks
    def run(self):
        try:
            from .walk_forward_archive import load_walk_forward
            self.completed.emit(load_walk_forward(self.path,self.locks,cancelled=self.isInterruptionRequested))
        except Exception as error:self.failed.emit(str(error))


class WalkForwardPage(QWidget):
    audit_changed=Signal()
    def __init__(self,horizons,audit_path,parent=None,*,locks_path=None):
        super().__init__(parent);self.horizons=horizons;self.audit_path=Path(audit_path);self.locks_path=Path(locks_path) if locks_path is not None else self.audit_path.parent/'research_locks.sqlite3';self.dataset=None;self.column=None;self.signals=None
        self.worker=None;self.result=None;self.revision=0;self.figure=None
        outer=QVBoxLayout(self);self.context=QLabel('Load a dataset or protected research prefix for walk-forward model evaluation.');self.context.setWordWrap(True);outer.addWidget(self.context)
        self.workspace=QTabWidget();outer.addWidget(self.workspace,1);scroll=QScrollArea();scroll.setWidgetResizable(True);setup=QWidget();setup.setObjectName('SetupSurface');layout=QVBoxLayout(setup);scroll.setWidget(setup);self.workspace.addTab(scroll,'Settings')
        note=QLabel('Exploratory walk-forward. Each training window fits its own scaler/categories, logistic coefficients and class-frequency baseline. '
            'Training labels crossing the cutoff are purged; test chunks do not overlap. Pending outcomes are not used to fit or score. '
            'Repeated previews may be used for selection and are not an independent final holdout.')
        note.setWordWrap(True);layout.addWidget(note)
        self.source=QComboBox();self.source.addItem('Selected buffer',False);self.source.addItem('Last computed feature',True)
        self.inputs_choice=QComboBox();self.inputs_choice.addItem('One input',False);self.inputs_choice.addItem('All buffers of this configuration',True)
        self.method=QComboBox()
        for label,key in [('Raw','raw'),('Fixed range','fixed_range'),('Training-window min/max','discovery_minmax'),('Rolling z-score','rolling_zscore'),
                ('Rolling min/max','rolling_minmax'),('Rolling percentile','rolling_percentile'),('Price distance (%)','price_distance_pct'),('ATR feature scale','atr_scale'),('Discrete one-hot','discrete_one_hot')]:self.method.addItem(label,key)
        self.feature_window=QSpinBox();self.feature_window.setRange(1,100000);self.feature_window.setValue(20)
        self.min_periods=QSpinBox();self.min_periods.setRange(1,100000);self.min_periods.setValue(20)
        self.zero=QComboBox();self.zero.addItems(['missing','zero']);self.low=QDoubleSpinBox();self.high=QDoubleSpinBox()
        for field,value in [(self.low,-1),(self.high,1)]:field.setRange(-1e100,1e100);field.setDecimals(8);field.setValue(value)
        self.window_mode=QComboBox();self.window_mode.addItem('Expanding','expanding');self.window_mode.addItem('Rolling','rolling')
        self.initial_train=QSpinBox();self.initial_train.setRange(2,1000000);self.initial_train.setValue(200)
        self.train_window=QSpinBox();self.train_window.setRange(2,1000000);self.train_window.setValue(200)
        self.test_rows=QSpinBox();self.test_rows.setRange(1,1000000);self.test_rows.setValue(50)
        self.support=QSpinBox();self.support.setRange(2,1000000);self.support.setValue(20)
        self.embargo=QSpinBox();self.embargo.setRange(0,100000)
        self.target=QComboBox();self.target.addItem('Binary (neutral excluded)','conditional_binary');self.target.addItem('Three-way','three_way')
        self.neutral_threshold=QDoubleSpinBox();self.neutral_threshold.setRange(0,100000);self.neutral_threshold.setDecimals(6);self.neutral_threshold.setSuffix('%')
        self.regularization=QDoubleSpinBox();self.regularization.setRange(.000001,1000000);self.regularization.setDecimals(6);self.regularization.setValue(1)
        self.probability_threshold=QDoubleSpinBox();self.probability_threshold.setRange(0,1);self.probability_threshold.setDecimals(4);self.probability_threshold.setValue(.5)
        self.iterations=QSpinBox();self.iterations.setRange(1,10000);self.iterations.setValue(1000)
        self.calibration_bins=QSpinBox();self.calibration_bins.setRange(2,50);self.calibration_bins.setValue(10);self.seed=QLineEdit('1729')
        self.max_folds=QSpinBox();self.max_folds.setRange(1,1000);self.max_folds.setValue(1000)
        controls=[('Input',self.source),('Input matrix',self.inputs_choice),('Normalization',self.method),('Feature window',self.feature_window),
            ('Minimum periods',self.min_periods),('Zero variance',self.zero),('Fixed low',self.low),('Fixed high',self.high),('Training mode',self.window_mode),
            ('Initial history rows',self.initial_train),('Rolling training rows',self.train_window),('Test origins per fold',self.test_rows),
            ('Minimum eligible training',self.support),('Embargo (actual bars)',self.embargo),('Close-to-close direction',self.target),
            ('Neutral threshold',self.neutral_threshold),('Inverse L2 penalty C',self.regularization),('Fixed binary P(up) threshold',self.probability_threshold),
            ('Solver iterations',self.iterations),('Calibration bins',self.calibration_bins),('Seed',self.seed),('Maximum planned folds',self.max_folds)]
        basic=[self.source,self.inputs_choice,self.method,self.window_mode,self.initial_train,self.train_window,self.test_rows,self.target,self.neutral_threshold]
        grid=QGridLayout();advanced_grid=QGridLayout();self.advanced=CollapsibleSection('Advanced model, normalization, and validation settings')
        for fields,holder in [([item for item in controls if item[1] in basic],grid),([item for item in controls if item[1] not in basic],advanced_grid)]:
            for i,(label,field) in enumerate(fields):
                row,column=divmod(i,2);holder.addWidget(QLabel(label),row,column*2);holder.addWidget(field,row,column*2+1)
        self.setting_controls=[field for _,field in controls]
        layout.addLayout(grid);self.advanced.body.addLayout(advanced_grid)
        note=QLabel('Lengths count actual source bars, including missing rows. Each fold fits only on earlier data; training labels crossing the cutoff are purged. '
            'Advanced settings control embargo, eligible support, solver, and normalization details. All settings are recorded with the results.')
        note.setWordWrap(True);layout.addWidget(note);layout.addWidget(self.advanced);layout.addStretch()
        row=QHBoxLayout();self.run=QPushButton('Run walk-forward');primary(self.run);self.run.clicked.connect(self.compute);row.addWidget(self.run)
        self.cancel=QPushButton('Cancel');self.cancel.clicked.connect(self.cancel_work);self.cancel.setEnabled(False);row.addWidget(self.cancel)
        self.export_button=QPushButton('Export...');self.export_button.clicked.connect(self.export);self.export_button.setEnabled(False);row.addWidget(self.export_button)
        self.open_saved=QPushButton('Open saved run');self.open_saved.clicked.connect(self.choose_saved);row.addWidget(self.open_saved)
        self.status=QLabel('No folds evaluated. No trade execution or profitability is inferred.');self.status.setWordWrap(True);row.addWidget(self.status,1);outer.addLayout(row)
        self.progress_bar=QProgressBar();self.progress_bar.setRange(0,100);outer.addWidget(self.progress_bar)
        self.result_page=QWidget();r=QVBoxLayout(self.result_page);self.workspace.addTab(self.result_page,'Results')
        self.search=QLineEdit();self.search.setPlaceholderText('Filter result tables (first 1,000 matches displayed; all rows exported)');r.addWidget(self.search)
        self.tabs=QTabWidget();self.tables={}
        for key,title in [('aggregate','Aggregate matched scores'),('fold_metrics','Fold scores'),('folds','Boundaries / support / failures'),('stability','Fold stability')]:
            table=QTableWidget();table.setSortingEnabled(True);self.tables[key]=table;self.tabs.addTab(table,title)
        chart=QWidget();c=QVBoxLayout(chart);row=QHBoxLayout();self.plot_type=QComboBox();self.plot_type.addItems(PLOTS);self.plot_horizon=QComboBox();self.plot_fold=QComboBox();self.which_class=QComboBox()
        for name,value in [('Up',1),('Down',-1),('Flat',0)]:self.which_class.addItem(name,value)
        self.metric_choice=QComboBox()
        for key,label in SCORES.items():self.metric_choice.addItem(label,key)
        for field in [self.plot_type,self.plot_horizon,self.plot_fold,self.which_class,self.metric_choice]:row.addWidget(field)
        c.addLayout(row);self.plot_holder=QVBoxLayout();c.addLayout(self.plot_holder,1);self.tabs.addTab(chart,'Plots')
        self.details=QPlainTextEdit();self.details.setReadOnly(True);self.tabs.addTab(self.details,'Fits / policies / provenance');r.addWidget(self.tabs,1)
        note=QLabel('Model/baseline scores use exactly matched test origins. Available-baseline rows are separate when a model cannot fit. '
            'Fold scores are dependent; no significance, locked final validation or economic usefulness follows from these plots.')
        note.setWordWrap(True);r.addWidget(note)
        for _,field in controls:
            if isinstance(field,QComboBox):field.currentIndexChanged.connect(self.stale)
            elif isinstance(field,QLineEdit):field.textChanged.connect(self.stale)
            else:field.valueChanged.connect(self.stale)
        for field in [self.method,self.window_mode,self.inputs_choice,self.target]:field.currentIndexChanged.connect(self.update_options)
        self.feature_window.valueChanged.connect(self.min_periods.setMaximum);horizons.textChanged.connect(self.stale);self.search.textChanged.connect(self.refresh_tables)
        for field in [self.plot_type,self.plot_horizon,self.plot_fold,self.which_class,self.metric_choice]:field.currentIndexChanged.connect(self.draw_plot)
        from .forecast_inference_gui import ForecastLossPage
        self.loss=ForecastLossPage(horizons,audit_path,self)
        self.loss.audit_changed.connect(self.audit_changed);self.workspace.addTab(self.loss,'Loss uncertainty')
        self.run.setEnabled(False);self.update_options()

    def choose_saved(self):
        path=QFileDialog.getExistingDirectory(self,'Open completed walk-forward export')
        if path:self.load_saved(Path(path))
    def load_saved(self,path):
        if self.busy():return
        self.worker=SavedWalkForwardWorker(path,self.locks_path,self)
        revision=self.revision
        self.worker.completed.connect(lambda result:self.show_saved(result) if revision==self.revision else self.status.setText('Active data/settings changed during import; the current view was retained. Reopen the archive to inspect it.'));self.worker.failed.connect(lambda text:self.status.setText('Saved-run import failed: '+text+'. Previous successful view is retained.'))
        self.worker.finished.connect(lambda:(self.open_saved.setEnabled(True),self.cancel.setEnabled(False),self.run.setEnabled(self.dataset is not None)))
        self.run.setEnabled(False);self.open_saved.setEnabled(False);self.cancel.setEnabled(True);self.status.setText('Checking saved arrays, replay, chronology and final-period protection...');self.worker.start()
    def show_saved(self,result):
        metadata=result['metadata'];walk=metadata['walk_spec'];norm=metadata['normalization_spec'];model=metadata['model_spec']
        for field,key in [(self.initial_train,'initial_train_rows'),(self.train_window,'rolling_train_rows'),(self.test_rows,'test_rows'),(self.support,'minimum_train_samples'),(self.max_folds,'max_folds')]:field.setValue(walk[key])
        for field,key in [(self.feature_window,'window'),(self.min_periods,'min_periods'),(self.low,'low'),(self.high,'high')]:field.setValue(norm[key])
        for field,key in [(self.regularization,'regularization_c'),(self.probability_threshold,'probability_threshold'),(self.iterations,'max_iterations'),(self.calibration_bins,'calibration_bins'),(self.embargo,'embargo_rows')]:field.setValue(model[key])
        self.seed.setText(str(model['seed']));self.zero.setCurrentText(norm['zero_variance'])
        for field,value in [(self.method,norm['method']),(self.window_mode,walk['window']),(self.target,metadata['target_policy']['neutral_mode'])]:field.setCurrentIndex(field.findData(value))
        self.neutral_threshold.setValue(metadata['target_policy']['neutral_threshold_pct']);self.inputs_choice.setCurrentIndex(int(metadata['all_buffers_same_configuration']));self.source.setCurrentIndex(int(metadata['feature_definition'] is not None))
        self.show_result(result)
        view=metadata.get('exported_view',{})
        if isinstance(view,dict):
            for field,key in [(self.plot_type,'plot'),(self.plot_horizon,'horizon'),(self.plot_fold,'fold_id'),(self.which_class,'class'),(self.metric_choice,'metric')]:
                field.blockSignals(True)
                index=field.findText(view[key]) if field is self.plot_type and isinstance(view.get(key),str) else field.findData(view.get(key))
                if index>=0:field.setCurrentIndex(index)
                field.blockSignals(False)
            if isinstance(view.get('table_search'),str):self.search.setText(view['table_search'][:1000])
            self.draw_plot()
        self.dataset=None;self.signals=None
        for field in self.setting_controls:field.setEnabled(False)
        self.run.setEnabled(False);self.context.setText('SAVED RUN | '+self.context.text()+f" | horizons {metadata['horizons']}")
        self.status.setText('Saved forecasts verified and reopened without fitting. Settings describe this archive. Load a dataset to start a new analysis; the global input/horizon controls were not changed.')
    def busy(self):return (self.worker is not None and self.worker.isRunning()) or (hasattr(self,'loss') and self.loss.busy())
    def stale(self,*_):
        self.revision+=1
        if self.result:self.status.setText('Settings changed. Display/export keeps the previous walk-forward plan and fits; run again to update.')
    def update_options(self,*_):
        self.source.setEnabled(not self.inputs_choice.currentData());self.train_window.setEnabled(self.window_mode.currentData()=='rolling')
        self.probability_threshold.setEnabled(self.target.currentData()=='conditional_binary')
        method=self.method.currentData();self.low.setEnabled(method=='fixed_range');self.high.setEnabled(method=='fixed_range')
        self.feature_window.setEnabled(method in ['rolling_zscore','rolling_minmax','rolling_percentile','atr_scale']);self.min_periods.setEnabled(self.feature_window.isEnabled())
    def set_dataset(self,dataset,column):
        for field in self.setting_controls:field.setEnabled(True)
        self.update_options()
        self.loss.forecast=None;self.loss.revision+=1;self.loss.run.setEnabled(False)
        self.dataset=dataset;self.column=column;self.signals=None;self.source.setCurrentIndex(0);self.revision+=1;self.result=None
        for table in self.tables.values():table.setRowCount(0)
        self.export_button.setEnabled(False);self.run.setEnabled(not self.busy())
        n=len(dataset.bars);initial=max(2,min(n-1,int(n*.6)));self.initial_train.setValue(initial);self.train_window.setValue(initial);self.test_rows.setValue(max(1,min(50,int(n*.2))))
        access=dataset.manifest.get('research_access');scope=f"protected prefix; {access['hidden_rows']} final rows hidden" if access else 'exploratory loaded history; no final holdout reserved here'
        self.context.setText(analysis_context(dataset,column)+f" | {n} source bars | {scope}")
        self.context.setToolTip('Configuration: '+dataset.configuration_id)
        self.status.setText('Choose training/test windows and model settings; each fold is recorded before fitting.')
        if self.figure:self.figure.clear();self.canvas.draw_idle()
    def set_signals(self,result):
        if self.dataset and result[1]['dataset_id']==self.dataset.dataset_id:self.signals=result;self.source.setCurrentIndex(1);self.stale()
    def cancel_work(self):
        if self.loss.busy():self.loss.cancel_work();return
        if self.busy():self.worker.requestInterruption();self.status.setText('Cancellation requested at the next safe checkpoint; the current bounded solver call must finish.')
    def compute(self):
        if self.dataset is None or self.busy():return
        try:
            if self.source.currentData() and self.signals is None and not self.inputs_choice.currentData():raise ValueError('Compute the selected feature in Features & Signals first')
            walk_spec=WalkForwardSpec(self.window_mode.currentData(),self.initial_train.value(),self.test_rows.value(),self.train_window.value(),self.support.value(),self.max_folds.value())
            normalization=NormalizationSpec(self.method.currentData(),self.feature_window.value(),self.min_periods.value(),self.low.value(),self.high.value(),self.zero.currentText())
            model_spec=LogisticSpec(regularization_c=self.regularization.value(),max_iterations=self.iterations.value(),probability_threshold=self.probability_threshold.value(),
                calibration_bins=self.calibration_bins.value(),embargo_rows=self.embargo.value(),seed=int(self.seed.text()))
            options={'target_policy':TargetPolicy(self.neutral_threshold.value(),self.target.currentData()),'buffer_column':self.column,
                'signals':self.signals if self.source.currentData() and not self.inputs_choice.currentData() else None,'all_buffers':self.inputs_choice.currentData()}
            horizons=[int(value.strip()) for value in self.horizons.text().split(',')];revision=self.revision
            self.worker=WalkForwardWorker(self.dataset,horizons,walk_spec,normalization,model_spec,options,self.audit_path,self)
            self.worker.completed.connect(lambda result:self.show_result(result) if revision==self.revision else self.status.setText('Settings changed during fitting. Attempt retained in history; run again to update.'))
            self.worker.failed.connect(lambda text:self.status.setText('Walk-forward failed: '+text+'. Previous successful result is retained.') if revision==self.revision else None)
            self.worker.progress.connect(lambda done,total:self.progress_bar.setValue(int(100*done/max(1,total))))
            self.worker.audit_changed.connect(self.audit_changed);self.worker.finished.connect(lambda:(self.run.setEnabled(True),self.cancel.setEnabled(False)))
            self.run.setEnabled(False);self.cancel.setEnabled(True);self.progress_bar.setValue(0);self.status.setText('Registering fold plan and fitting past-only training windows...');self.worker.start()
        except Exception as error:self.status.setText(str(error))
    def show_result(self,result):
        self.loss.set_forecast(result)
        self.result=result;metadata=result['metadata'];self.details.setPlainText(json.dumps(metadata,indent=2));self.refresh_tables()
        for field in [self.plot_horizon,self.plot_fold]:field.blockSignals(True);field.clear()
        for h in metadata['horizons']:self.plot_horizon.addItem(f'h={h}',h)
        self.plot_fold.addItem('All unique test origins',-1)
        for fold_id in result['folds'].fold_id.unique():self.plot_fold.addItem(f'Fold {fold_id}',int(fold_id))
        for field in [self.plot_horizon,self.plot_fold]:field.blockSignals(False)
        inputs=', '.join(metadata.get('input_buffers',[])) or ('all configuration buffers' if metadata['all_buffers_same_configuration'] else 'computed feature' if metadata['feature_definition'] else metadata['buffer_column'])
        normalization=self.method.itemText(self.method.findData(metadata['normalization_spec']['method']))
        target='binary, neutral excluded' if metadata['target_policy']['neutral_mode']=='conditional_binary' else 'three-way'
        folds=result['folds'];self.context.setText(f"Computed {metadata['walk_spec']['window']} walk-forward | {metadata['source_manifest']['symbol']} {metadata['source_manifest']['timeframe']} | {inputs} | {normalization} | {target} | {len(folds)} fold/horizon fits | exploratory, not final holdout")
        self.status.setText(f"Complete: {len(folds)} planned fits; {int(folds.trial_status.eq('valid').sum())} scored, {int(folds.trial_status.eq('excluded').sum())} excluded, {int(folds.trial_status.eq('empty').sum())} without scored targets. All attempts/folds retained.")
        self.workspace.setCurrentWidget(self.result_page);self.draw_plot();self.export_button.setEnabled(True)
    def refresh_tables(self,*_):
        if self.result is None:return
        frames={'aggregate':self.result['metrics'].loc[lambda data:data.scope.eq('aggregate')],
            'fold_metrics':self.result['metrics'].loc[lambda data:data.scope.eq('fold')],'folds':self.result['folds'],'stability':self.result['stability']}
        text=self.search.text().strip()
        for key,rows in frames.items():
            if text:rows=rows.loc[rows.astype(str).apply(lambda values:values.str.contains(text,case=False,regex=False)).any(axis=1)]
            ForecastPage.fill(self.tables[key],rows.head(1000).reset_index(drop=True))
    def draw_plot(self,*_):
        if self.result is None or self.plot_horizon.currentData() is None:return
        if self.figure is None:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg,NavigationToolbar2QT
            self.figure=Figure(layout='constrained');self.canvas=FigureCanvasQTAgg(self.figure);self.canvas.setMinimumSize(640,400);self.toolbar=NavigationToolbar2QT(self.canvas,self)
            self.plot_holder.addWidget(self.toolbar);self.plot_holder.addWidget(self.canvas,1)
        mode=self.plot_type.currentText();self.plot_fold.setEnabled(mode in PLOTS[:4]);self.which_class.setEnabled(mode in PLOTS[:4])
        self.metric_choice.setEnabled(mode in ['Fold scores','Fold improvement','Cumulative loss improvement'])
        for i in range(self.metric_choice.count()):self.metric_choice.model().item(i).setEnabled(mode!='Cumulative loss improvement' or self.metric_choice.itemData(i) in ['brier','log_loss'])
        metric=self.metric_choice.currentData()
        if mode=='Cumulative loss improvement' and metric not in ['brier','log_loss']:
            self.metric_choice.blockSignals(True);self.metric_choice.setCurrentIndex(self.metric_choice.findData('brier'));self.metric_choice.blockSignals(False);metric='brier'
        draw_walk_forward(self.figure,self.result,mode,horizon=self.plot_horizon.currentData(),fold_id=self.plot_fold.currentData(),label=self.which_class.currentData(),metric=metric)
        self.toolbar.update();self.canvas.draw_idle()
    def export_to(self,path):
        if self.result is None:raise ValueError('Run walk-forward first')
        path=Path(path);path.mkdir(parents=True,exist_ok=False);names=[]
        for key in ['summary','folds','predictions','metrics','classes','roc','calibration','fold_inputs','stability','input_bars']:
            name=key+'.parquet';self.result[key].to_parquet(path/name,index=False);names.append(name)
        view={'plot':self.plot_type.currentText(),'horizon':self.plot_horizon.currentData(),'fold_id':self.plot_fold.currentData(),
            'class':self.which_class.currentData(),'metric':self.metric_choice.currentData(),'table_search':self.search.text()}
        (path/'walk-forward.json').write_bytes(canonical_json({**self.result['metadata'],'exported_view':view}));names.append('walk-forward.json')
        self.figure.savefig(path/'walk-forward.png',dpi=180);self.figure.savefig(path/'walk-forward.svg');names+=['walk-forward.png','walk-forward.svg']
        (path/'COMPLETE').write_bytes(canonical_json({'members':{name:digest((path/name).read_bytes()) for name in names},'preview_id':self.result['metadata']['preview_id']}))
    def export(self):
        parent=QFileDialog.getExistingDirectory(self,'Choose a parent folder for a new walk-forward export')
        if parent:
            try:self.export_to(Path(parent)/('walk-forward-'+uuid.uuid4().hex[:12]));self.status.setText('Exported all folds, unique forecasts/losses, coefficients, normalization states and replay matrices.')
            except Exception as error:self.status.setText('Export failed: '+str(error))
