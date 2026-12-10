"""Integrated causal horizon/regime research and retained slice audits."""
from pathlib import Path
import uuid

import pandas as pd
from PySide6.QtCore import QThread,Signal,Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,QComboBox,
    QSpinBox,QDoubleSpinBox,QLineEdit,QTabWidget,QTableWidget,QFileDialog,QPlainTextEdit)

from .ui import CollapsibleSection,primary,analysis_context
from .classification_gui import ForecastPage
from .domain import canonical_json,digest
from .horizons import horizon_regime_results,horizon_trial_plan
from .horizon_plots import HORIZON_PLOTS,METRICS,draw_horizons
from .regimes import RegimeSpec,parse_sessions
from .research_audit import ResearchAudit
from .targets import TargetPolicy


class HorizonWorker(QThread):
    completed=Signal(object);failed=Signal(str);audit_changed=Signal()
    def __init__(self,dataset,horizons,spec,options,audit_path,parent=None):
        super().__init__(parent);self.values=(dataset,horizons,spec,options,audit_path)
    def run(self):
        run_id=None;data,horizons,spec,options,path=self.values;audit=ResearchAudit(path)
        try:
            settings={'engine':'horizons.v1','dataset_id':data.dataset_id,'configuration_id':data.configuration_id,
                'source_id':data.manifest['source_id'],'symbol':data.manifest['symbol'],'timeframe':data.manifest['timeframe'],
                'horizons':horizons,'regime_spec':spec.to_dict(),'role':'exploratory; no frozen inferential family',
                **{key:(value.to_dict() if key=='target_policy' else value) for key,value in options.items() if key!='signals'},
                'signals':options['signals'][1] if options['signals'] is not None else None}
            run_id=audit.begin(settings,horizon_trial_plan(horizons,spec,options['signals'] is not None));self.audit_changed.emit()
            result=horizon_regime_results(data,horizons,spec,**options,cancelled=self.isInterruptionRequested)
            if self.isInterruptionRequested():raise RuntimeError('Horizon research cancelled')
            audit.finish(run_id,result=result);result['metadata']['audit_run_id']=run_id;self.completed.emit(result)
        except Exception as error:
            message=str(error)
            if run_id:
                try:audit.finish(run_id,error=message,cancelled=self.isInterruptionRequested())
                except Exception as audit_error:message+='; audit finalization failed: '+str(audit_error)
            self.failed.emit(message)
        finally:self.audit_changed.emit()


class HorizonsPage(QWidget):
    audit_changed=Signal()
    def __init__(self,horizons,audit_path,parent=None):
        super().__init__(parent);self.horizons=horizons;self.audit_path=Path(audit_path)
        self.dataset=None;self.signals=None;self.worker=None;self.result=None;self.revision=0;self.figure=None
        layout=QVBoxLayout(self);self.context=QLabel('Load a dataset to compare actual-bar horizons and causal price regimes.');self.context.setWordWrap(True);layout.addWidget(self.context)
        grid=QGridLayout();self.source=QComboBox();self.source.addItem('Selected buffer availability',False);self.source.addItem('Last computed signal rules',True)
        self.target=QComboBox();self.target.addItem('Close-to-close','close');self.target.addItem('Future candle body','body')
        self.scope=QComboBox();self.scope.addItem('Post-discovery preview','post_discovery');self.scope.addItem('Discovery (exploratory)','discovery');self.scope.addItem('All dates (exploratory)','all')
        self.discovery=QSpinBox();self.discovery.setRange(1,99);self.discovery.setValue(60);self.discovery.setSuffix('%')
        self.neutral=QComboBox();self.neutral.addItem('Three-way','three_way');self.neutral.addItem('Binary (exclude neutral)','conditional_binary')
        self.threshold=QDoubleSpinBox();self.threshold.setRange(0,100000);self.threshold.setDecimals(6);self.threshold.setSuffix('%')
        self.trend_window=QSpinBox();self.trend_window.setRange(1,100000);self.trend_window.setValue(20)
        self.trend_quantile=QDoubleSpinBox();self.trend_quantile.setRange(.01,.99);self.trend_quantile.setValue(.6);self.trend_quantile.setDecimals(4)
        self.vol_window=QSpinBox();self.vol_window.setRange(1,100000);self.vol_window.setValue(20)
        self.vol_low=QDoubleSpinBox();self.vol_high=QDoubleSpinBox()
        for field,value in [(self.vol_low,1/3),(self.vol_high,2/3)]:field.setRange(.000001,.999999);field.setDecimals(6);field.setValue(value)
        self.baseline=QComboBox();self.baseline.addItem('Within each regime','within_regime');self.baseline.addItem('All eligible in this axis','all_eligible')
        fields=[('Input',self.source),('Target',self.target),('Sample',self.scope),('Discovery prefix',self.discovery),
            ('Neutral policy',self.neutral),('Neutral threshold',self.threshold),('Trend window',self.trend_window),('Trend quantile',self.trend_quantile),
            ('Volatility window',self.vol_window),('Low quantile',self.vol_low),('High quantile',self.vol_high),('Baseline',self.baseline)]
        self.advanced=CollapsibleSection('Advanced regimes, sessions, and rolling stability');advanced_grid=QGridLayout()
        for values,holder in [(fields[:6],grid),(fields[6:],advanced_grid)]:
            for i,(label,field) in enumerate(values):row,col=divmod(i,2);holder.addWidget(QLabel(label),row,col*2);holder.addWidget(field,row,col*2+1)
        layout.addLayout(grid);self.advanced.body.addLayout(advanced_grid);row=QHBoxLayout();row.addWidget(QLabel('Sessions (source clock)'))
        self.sessions=QLineEdit('Early=00:00-08:00; Middle=08:00-16:00; Late=16:00-24:00');row.addWidget(self.sessions,1);self.advanced.body.addLayout(row)
        self.sessions.setToolTip('Named [start,end) windows; overnight and overlap allowed. No timezone/DST conversion or geographic session meaning is inferred.')
        row=QHBoxLayout();self.rolling_window=QSpinBox();self.rolling_window.setRange(1,100000);self.rolling_window.setValue(100)
        self.rolling_minimum=QSpinBox();self.rolling_minimum.setRange(1,100);self.rolling_minimum.setValue(10)
        row.addWidget(QLabel('Rolling window (actual bars)'));row.addWidget(self.rolling_window);row.addWidget(QLabel('Minimum known outcomes'));row.addWidget(self.rolling_minimum);self.advanced.body.addLayout(row);layout.addWidget(self.advanced);row=QHBoxLayout()
        self.run=QPushButton('Calculate horizons and regimes');primary(self.run);self.run.clicked.connect(self.compute);row.addWidget(self.run)
        self.cancel=QPushButton('Cancel');self.cancel.setEnabled(False);self.cancel.clicked.connect(self.cancel_work);row.addWidget(self.cancel)
        self.export_button=QPushButton('Export...');self.export_button.setEnabled(False);self.export_button.clicked.connect(self.export);row.addWidget(self.export_button);layout.addLayout(row)
        self.status=QLabel('Thresholds fit only discovery prices. All slices, including empty/failed attempts, are retained in preview history.');self.status.setWordWrap(True);layout.addWidget(self.status)
        row=QHBoxLayout();self.axis=QComboBox()
        for label,key in [('Trend / range','trend'),('Volatility','volatility'),('Declared sessions','session'),('Hour of day','hour'),('All regimes','overall')]:self.axis.addItem(label,key)
        self.group=QComboBox();self.group.addItem('All eligible');self.category=QComboBox();self.category.addItem('All categories',None)
        self.search=QLineEdit();self.search.setPlaceholderText('Filter result rows...')
        for label,field in [('Regime axis',self.axis),('Condition',self.group),('Category',self.category)]:row.addWidget(QLabel(label));row.addWidget(field)
        row.addWidget(self.search,1);layout.addLayout(row)
        self.tabs=QTabWidget();self.table=QTableWidget();self.table.setSortingEnabled(True);self.tabs.addTab(self.table,'Slice results')
        chart=QWidget();c=QVBoxLayout(chart);row=QHBoxLayout();self.plot_type=QComboBox();self.plot_type.addItems(HORIZON_PLOTS);row.addWidget(self.plot_type)
        self.metric_choice=QComboBox() # QWidget.metric is a native virtual method; never shadow it.
        for key,label in METRICS.items():self.metric_choice.addItem(label,key)
        row.addWidget(self.metric_choice);self.plot_horizon=QComboBox();row.addWidget(self.plot_horizon);row.addStretch();c.addLayout(row)
        self.plot_holder=QVBoxLayout();c.addLayout(self.plot_holder,1);self.tabs.addTab(chart,'Plots')
        self.details=QPlainTextEdit();self.details.setReadOnly(True);self.tabs.addTab(self.details,'Definitions / fit');layout.addWidget(self.tabs,1)
        self.notes=QLabel('Descriptive effects and counts. Use Reliability for uncertainty and protected final validation. Rolling stability uses only labels realized by the plotted time; curves are not equity.');self.notes.setWordWrap(True);layout.addWidget(self.notes)
        for field in [self.source,self.target,self.scope,self.neutral,self.baseline]:field.currentIndexChanged.connect(self.stale)
        for field in [self.discovery,self.threshold,self.trend_window,self.trend_quantile,self.vol_window,self.vol_low,self.vol_high,self.rolling_window,self.rolling_minimum]:field.valueChanged.connect(self.stale)
        self.rolling_window.valueChanged.connect(self.rolling_minimum.setMaximum);self.sessions.textChanged.connect(self.stale);horizons.textChanged.connect(self.stale)
        self.axis.currentIndexChanged.connect(self.refresh_categories)
        for field in [self.group,self.category]:field.currentIndexChanged.connect(self.refresh_view)
        self.search.textChanged.connect(self.refresh_table)
        for field in [self.plot_type,self.metric_choice,self.plot_horizon]:field.currentIndexChanged.connect(self.draw_plot)
        self.run.setEnabled(False)

    def busy(self):return self.worker is not None and self.worker.isRunning()
    def cancel_work(self):
        if self.busy():self.worker.requestInterruption();self.status.setText('Cancellation requested at the next safe checkpoint.')
    def stale(self,*_):
        self.revision+=1
        if self.result:self.status.setText('Settings changed. Display/export retains the last computed settings; calculate again to update.')

    def set_dataset(self,dataset,column):
        if self.dataset is None or self.dataset.dataset_id!=dataset.dataset_id:self.signals=None;self.source.setCurrentIndex(0)
        self.dataset=dataset;self.column=column;self.revision+=1;self.result=None;self.table.setRowCount(0);self.export_button.setEnabled(False)
        self.context.setText(analysis_context(dataset,column));self.context.setToolTip('Configuration: '+dataset.configuration_id)
        self.run.setEnabled(not self.busy());self.details.clear();self.status.setText('Choose discovery, regimes and sample scope, then calculate.')
        if self.figure:self.figure.clear();self.canvas.draw_idle()

    def set_signals(self,result):
        if self.dataset and result[1]['dataset_id']==self.dataset.dataset_id:self.signals=result;self.source.setCurrentIndex(1);self.stale()

    def compute(self):
        if self.dataset is None or self.busy():return
        try:
            horizons=[int(v.strip()) for v in self.horizons.text().split(',')]
            spec=RegimeSpec(self.trend_window.value(),self.trend_quantile.value(),self.vol_window.value(),
                (self.vol_low.value(),self.vol_high.value()),parse_sessions(self.sessions.text()))
            if self.source.currentData() and self.signals is None:raise ValueError('Compute signal rules in Features & Signals first')
            options={'discovery_rows':max(1,int(len(self.dataset.bars)*self.discovery.value()/100)),
                'scope':self.scope.currentData(),'target':self.target.currentData(),'target_policy':TargetPolicy(self.threshold.value(),self.neutral.currentData()),
                'buffer_column':self.column,'signals':self.signals if self.source.currentData() else None,'baseline_mode':self.baseline.currentData(),
                'rolling_window':self.rolling_window.value(),'rolling_minimum':self.rolling_minimum.value()}
            revision=self.revision;self.worker=HorizonWorker(self.dataset,horizons,spec,options,self.audit_path,self)
            self.worker.completed.connect(lambda value:self.show_result(value) if revision==self.revision else self.status.setText('Settings changed while computing. Attempt retained in history; calculate again for current settings.'))
            self.worker.failed.connect(lambda text:self.status.setText('Horizon research failed: '+text+'. Previous successful result, if any, is retained.') if revision==self.revision else None)
            self.worker.audit_changed.connect(self.audit_changed)
            self.worker.finished.connect(lambda:(self.run.setEnabled(True),self.cancel.setEnabled(False)))
            self.run.setEnabled(False);self.cancel.setEnabled(True);self.status.setText('Fitting discovery regimes and calculating all requested slices...');self.worker.start()
        except Exception as error:self.status.setText(str(error))

    def show_result(self,result):
        import json
        self.result=result;metadata=result['metadata'];self.group.blockSignals(True);self.group.clear();self.group.addItems(metadata['groups'])
        self.group.setCurrentText('Long' if 'Long' in metadata['groups'] else 'All eligible');self.group.blockSignals(False)
        self.plot_horizon.blockSignals(True);self.plot_horizon.clear()
        for h in metadata['horizons']:self.plot_horizon.addItem(f'h={h}',h)
        self.plot_horizon.blockSignals(False)
        self.details.setPlainText(json.dumps(metadata,indent=2));self.refresh_categories();self.export_button.setEnabled(True)
        warnings=metadata['regime_fit']['state']['warnings']
        self.status.setText(f"Computed {metadata['planned_slices']} slices: {metadata['valid_slices']} valid, {metadata['empty_slices']} empty. History retained. "+'; '.join(warnings))

    def refresh_categories(self,*_):
        previous=self.category.currentData();self.category.blockSignals(True);self.category.clear();self.category.addItem('All categories',None)
        if self.result:
            for value in self.result['metadata']['categories']:
                if value['axis']==self.axis.currentData():self.category.addItem(value['label'],value['category'])
        self.category.setCurrentIndex(max(0,self.category.findData(previous)));self.category.blockSignals(False);self.refresh_view()

    def refresh_view(self,*_):self.refresh_table();self.draw_plot()

    def refresh_table(self,*_):
        if self.result is None:return
        rows=self.result['summary'];rows=rows.loc[rows.axis.eq(self.axis.currentData())&rows.group.eq(self.group.currentText())]
        if self.category.currentData() is not None:rows=rows.loc[rows.category.eq(self.category.currentData())]
        text=self.search.text().strip()
        if text:rows=rows.loc[rows.astype(str).apply(lambda col:col.str.contains(text,case=False,regex=False)).any(axis=1)]
        ForecastPage.fill(self.table,rows.reset_index(drop=True))

    def draw_plot(self,*_):
        if self.result is None:return
        if self.figure is None:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg,NavigationToolbar2QT
            self.figure=Figure(layout='constrained');self.canvas=FigureCanvasQTAgg(self.figure);self.canvas.setMinimumSize(640,400);self.toolbar=NavigationToolbar2QT(self.canvas,self)
            self.plot_holder.addWidget(self.toolbar);self.plot_holder.addWidget(self.canvas,1)
        mode=self.plot_type.currentText();slice_plot=mode in ('Horizon heatmap','Forward return curves','Up probability curves')
        self.axis.setEnabled(slice_plot);self.category.setEnabled(slice_plot);self.group.setEnabled(mode!='Regime traces')
        self.metric_choice.setEnabled(mode in ('Horizon heatmap','Rolling stability'));self.plot_horizon.setEnabled(mode=='Rolling stability')
        draw_horizons(self.figure,self.result,mode,axis=self.axis.currentData(),group=self.group.currentText(),
            category=self.category.currentData(),metric=self.metric_choice.currentData(),horizon=self.plot_horizon.currentData())
        self.toolbar.update();self.canvas.draw_idle()

    def export_to(self,path):
        if self.result is None:raise ValueError('Calculate horizons and regimes first')
        path=Path(path);path.mkdir(parents=True,exist_ok=False)
        for name in ['input_bars','paired','regimes','rolling']:self.result[name].to_parquet(path/(name+'.parquet'),index=False)
        self.result['summary'].to_csv(path/'slices.csv',index=False,na_rep='NA',float_format='%.17g')
        view={'plot':self.plot_type.currentText(),'axis':self.axis.currentData(),'group':self.group.currentText(),
            'category':self.category.currentData(),'metric':self.metric_choice.currentData(),'horizon':self.plot_horizon.currentData(),
            'table_search':self.search.text(),'axes_limits':[{'x':list(ax.get_xlim()),'y':list(ax.get_ylim())} for ax in self.figure.axes]}
        (path/'horizons.json').write_bytes(canonical_json({**self.result['metadata'],'exported_view':view}))
        self.figure.savefig(path/'horizons.png',dpi=180);self.figure.savefig(path/'horizons.svg')
        members={name:digest((path/name).read_bytes()) for name in ['input_bars.parquet','paired.parquet','regimes.parquet','rolling.parquet','slices.csv','horizons.json','horizons.png','horizons.svg']}
        (path/'COMPLETE').write_bytes(canonical_json({'members':members,'preview_id':self.result['metadata']['preview_id']}))

    def export(self):
        parent=QFileDialog.getExistingDirectory(self,'Choose a parent folder for a new horizon/regime export')
        if parent:
            try:self.export_to(Path(parent)/('horizons-'+uuid.uuid4().hex[:12]));self.status.setText('Exported every requested slice, full grids, fitted definitions and plot.')
            except Exception as error:self.status.setText('Export failed: '+str(error))


class PreviewHistoryPage(QWidget):
    def __init__(self,audit_path,parent=None):
        super().__init__(parent);self.audit=ResearchAudit(audit_path);self.trials=[];self.offset=0
        layout=QVBoxLayout(self);row=QHBoxLayout();button=QPushButton('Refresh preview history');button.clicked.connect(self.refresh);row.addWidget(button)
        label=QLabel('Latest 100 recorded previews; all requested slices are retained. A saved running status does not confirm a live process.');label.setWordWrap(True);row.addWidget(label,1);layout.addLayout(row)
        self.runs=QTableWidget();self.runs.cellClicked.connect(self.select_run);layout.addWidget(self.runs,1)
        row=QHBoxLayout();self.previous=QPushButton('Previous 500 slices');self.previous.clicked.connect(lambda:self.page(-500));row.addWidget(self.previous)
        self.next=QPushButton('Next 500 slices');self.next.clicked.connect(lambda:self.page(500));row.addWidget(self.next);self.count=QLabel();row.addWidget(self.count);row.addStretch();layout.addLayout(row)
        self.table=QTableWidget();layout.addWidget(self.table,2);self.settings=QPlainTextEdit();self.settings.setReadOnly(True);self.settings.setMaximumHeight(150);layout.addWidget(self.settings)
        self.refresh()

    def refresh(self):
        try:ForecastPage.fill(self.runs,pd.DataFrame(self.audit.recent()))
        except Exception as error:self.count.setText('History could not be read: '+str(error))

    def select_run(self,row,*_):
        import json
        item=self.runs.item(row,0)
        if item is None:return
        try:
            run,self.trials=self.audit.detail(item.text());self.offset=0
            self.settings.setPlainText(json.dumps({**run,'settings_json':json.loads(run['settings_json'])},indent=2));self.show_page()
        except Exception as error:self.count.setText('History could not be read: '+str(error))

    def page(self,offset):self.offset=max(0,min(self.offset+offset,max(0,((len(self.trials)-1)//500)*500)));self.show_page()
    def show_page(self):
        ForecastPage.fill(self.table,pd.DataFrame(self.trials[self.offset:self.offset+500]))
        self.previous.setEnabled(self.offset>0);self.next.setEnabled(self.offset+500<len(self.trials))
        self.count.setText(f'{self.offset+1 if self.trials else 0}-{min(self.offset+500,len(self.trials))} of {len(self.trials)} retained slices')
