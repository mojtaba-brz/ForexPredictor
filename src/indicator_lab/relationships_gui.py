"""Embedded transforms, fitted bins and paired feature/return diagnostics."""
import json
from pathlib import Path
import uuid

import pandas as pd
from PySide6.QtCore import QThread,Signal,Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,QComboBox,QSpinBox,
    QDoubleSpinBox,QLineEdit,QCheckBox,QTableWidget,QTableWidgetItem,QTabWidget,QFileDialog)

from .ui import CollapsibleSection,primary,analysis_context
from .domain import canonical_json,digest
from .normalization import METHODS,NormalizationSpec,BinningSpec
from .relationships import relationship_results
from .relationship_plots import PLOTS,ALL_BIN_PLOTS,draw_relationship
from .targets import TargetPolicy


class RelationshipWorker(QThread):
    completed=Signal(object);failed=Signal(str)
    def __init__(self,dataset,horizons,normalization,binning,options,parent=None):
        super().__init__(parent);self.values=(dataset,horizons,normalization,binning,options)
    def run(self):
        try:
            dataset,horizons,normalization,binning,options=self.values
            self.completed.emit(relationship_results(dataset,horizons,normalization,binning,**options,cancelled=self.isInterruptionRequested))
        except Exception as error:self.failed.emit(str(error))


class RelationshipsPage(QWidget):
    def __init__(self,horizons,raw_table,parent=None):
        super().__init__(parent);self.horizons=horizons;self.dataset=None;self.signals=None;self.worker=None;self.result=None;self.revision=0;self.figure=None
        layout=QVBoxLayout(self);self.context=QLabel('Load a dataset to compare a feature with future percentage returns.');self.context.setWordWrap(True);layout.addWidget(self.context)
        self.source=QComboBox();self.source.addItem('Selected buffer',False);self.source.addItem('Last computed feature',True)
        self.method=QComboBox()
        for label,key in [('Raw','raw'),('Fixed range','fixed_range'),('Discovery min/max','discovery_minmax'),('Rolling z-score','rolling_zscore'),
                          ('Rolling min/max','rolling_minmax'),('Rolling percentile','rolling_percentile'),('Price distance (%)','price_distance_pct'),
                          ('Divide by ATR (SMA)','atr_scale'),('Discrete one-hot','discrete_one_hot')]:self.method.addItem(label,key)
        self.window=QSpinBox();self.window.setRange(1,100000);self.window.setValue(20)
        self.minimum=QSpinBox();self.minimum.setRange(1,100000);self.minimum.setValue(20)
        self.zero=QComboBox();self.zero.addItems(['missing','zero']);self.low=QDoubleSpinBox();self.high=QDoubleSpinBox()
        for field,value in [(self.low,-1),(self.high,1)]:field.setRange(-1e100,1e100);field.setDecimals(8);field.setValue(value)
        self.category=QComboBox();self.category.addItem('category_0',0);self.discrete=QCheckBox('Discrete feature for MI')
        self.binning=QComboBox()
        for label,key in [('Quantile (discovery)','quantile'),('Fixed width (discovery)','fixed_width'),('Manual boundaries','manual')]:self.binning.addItem(label,key)
        self.bin_count=QSpinBox();self.bin_count.setRange(1,100);self.bin_count.setValue(5)
        self.edges=QLineEdit('-1,0,1');self.edges.setPlaceholderText('Manual boundaries, comma-separated')
        self.discovery=QSpinBox();self.discovery.setRange(1,99);self.discovery.setValue(60);self.discovery.setSuffix('%')
        self.scope=QComboBox();self.scope.addItem('Post-discovery preview (not locked holdout)','post_discovery');self.scope.addItem('Discovery (exploratory)','discovery');self.scope.addItem('All dates (exploratory)','all')
        self.scope.setMinimumContentsLength(18);self.scope.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.neutral=QComboBox();self.neutral.addItem('Three-way: up / down / flat','three_way');self.neutral.addItem('Binary: exclude neutral','conditional_binary')
        self.threshold=QDoubleSpinBox();self.threshold.setRange(0,100000);self.threshold.setDecimals(6);self.threshold.setSuffix('%')
        grid=QGridLayout()
        for i,(label,field) in enumerate([('Input',self.source),('Normalization',self.method),('Discovery prefix',self.discovery),('Sample',self.scope),('Neutral policy',self.neutral),('Neutral threshold',self.threshold)]):
            row,col=divmod(i,2);grid.addWidget(QLabel(label),row,col*2);grid.addWidget(field,row,col*2+1)
        layout.addLayout(grid);self.advanced=CollapsibleSection('Advanced normalization, bins, and mutual information');grid=QGridLayout()
        for i,(label,field) in enumerate([('Feature window',self.window),('Minimum periods',self.minimum),('Zero variance',self.zero),('Fixed low',self.low),('Fixed high',self.high),('Encoded column',self.category),('MI input',self.discrete),('Binning',self.binning),('Number of bins',self.bin_count),('Manual boundaries',self.edges)]):
            row,col=divmod(i,2);grid.addWidget(QLabel(label),row,col*2);grid.addWidget(field,row,col*2+1)
        self.advanced.body.addLayout(grid);layout.addWidget(self.advanced)
        row=QHBoxLayout();self.run=QPushButton('Calculate relationships');primary(self.run);self.run.clicked.connect(self.compute);row.addWidget(self.run)
        self.cancel=QPushButton('Cancel');self.cancel.setEnabled(False);self.cancel.clicked.connect(lambda:self.worker.requestInterruption() if self.worker and self.worker.isRunning() else None);row.addWidget(self.cancel)
        self.export_button=QPushButton('Export...');self.export_button.clicked.connect(self.export);row.addWidget(self.export_button);row.addStretch();layout.addLayout(row)
        self.status=QLabel('Fit categories/scalers/bin boundaries on discovery only. Rolling transforms use current and past known bars.');self.status.setWordWrap(True);layout.addWidget(self.status)
        self.diagnostics=QLabel();self.diagnostics.setWordWrap(True);layout.addWidget(self.diagnostics)
        self.tabs=QTabWidget();chart=QWidget();chart_layout=QVBoxLayout(chart);row=QHBoxLayout()
        self.horizon=QComboBox();row.addWidget(self.horizon);self.plot_type=QComboBox();self.plot_type.addItems(PLOTS);row.addWidget(self.plot_type)
        self.group=QComboBox();self.group.addItem('All paired observations',None);row.addWidget(self.group,1);chart_layout.addLayout(row)
        self.plot_holder=QVBoxLayout();chart_layout.addLayout(self.plot_holder,1);self.tabs.addTab(chart,'Plots')
        self.table=QTableWidget();self.table.setSortingEnabled(True);self.tabs.addTab(self.table,'Bin results');self.tabs.addTab(raw_table,'Raw close targets');layout.addWidget(self.tabs,1)
        from .classification_gui import ForecastPage
        self.forecast=ForecastPage(self);self.tabs.addTab(self.forecast,'Forecast validation')
        self.notes=QLabel('All rows and overflow/empty bins are retained. MI is an estimate in nats, not a significance test. Return targets are never ATR-normalized.');self.notes.setWordWrap(True);layout.addWidget(self.notes)
        for field in [self.source,self.method,self.zero,self.category,self.binning,self.scope,self.neutral]:field.currentIndexChanged.connect(self.stale)
        for field in [self.window,self.minimum,self.low,self.high,self.bin_count,self.discovery,self.threshold]:field.valueChanged.connect(self.stale)
        self.edges.textChanged.connect(self.stale);self.discrete.toggled.connect(self.stale);horizons.textChanged.connect(self.stale)
        self.window.valueChanged.connect(self.minimum.setMaximum)
        self.method.currentIndexChanged.connect(self.update_options);self.binning.currentIndexChanged.connect(self.update_options)
        for field in [self.horizon,self.plot_type,self.group]:field.currentIndexChanged.connect(self.draw_plot)
        self.update_options();self.run.setEnabled(False);self.export_button.setEnabled(False)

    def update_options(self,*_):
        method=self.method.currentData();self.low.setEnabled(method=='fixed_range');self.high.setEnabled(method=='fixed_range')
        self.window.setEnabled(method in ('rolling_zscore','rolling_minmax','rolling_percentile','atr_scale'))
        self.minimum.setEnabled(self.window.isEnabled());self.category.setEnabled(method=='discrete_one_hot')
        manual=self.binning.currentData()=='manual';self.edges.setEnabled(manual);self.bin_count.setEnabled(not manual)

    def stale(self,*_):
        self.revision+=1
        if hasattr(self,'forecast'):self.forecast.mark_stale()
        if self.result:self.status.setText('Settings changed. Charts/exports retain the last computed fit and sample; calculate again to update.')

    def set_dataset(self,dataset,column):
        if self.dataset is None or self.dataset.dataset_id!=dataset.dataset_id:self.signals=None;self.source.setCurrentIndex(0)
        self.dataset=dataset;self.column=column;self.revision+=1;self.result=None;self.table.setRowCount(0);self.export_button.setEnabled(False)
        self.context.setText(analysis_context(dataset,column));self.context.setToolTip('Configuration: '+dataset.configuration_id)
        self.diagnostics.clear();self.run.setEnabled(not self.worker or not self.worker.isRunning())
        self.status.setText('New dataset loaded. Choose transforms and an explicit discovery prefix, then calculate.')
        if self.figure:self.figure.clear();self.canvas.draw_idle()
        self.forecast.reset_dataset()

    def set_signals(self,result):
        if self.dataset and result[1]['dataset_id']==self.dataset.dataset_id:self.signals=result;self.source.setCurrentIndex(1);self.stale()

    def compute(self):
        if self.dataset is None or self.worker and self.worker.isRunning():return
        try:
            horizons=[int(v.strip()) for v in self.horizons.text().split(',')]
            normalization=NormalizationSpec(self.method.currentData(),self.window.value(),self.minimum.value(),self.low.value(),self.high.value(),self.zero.currentText())
            boundaries=tuple(float(v.strip()) for v in self.edges.text().split(',')) if self.binning.currentData()=='manual' else ()
            binning=BinningSpec(self.binning.currentData(),self.bin_count.value(),boundaries)
            if self.source.currentData() and self.signals is None:raise ValueError('Compute a feature in Features & Signals first')
            options={'discovery_rows':max(1,int(len(self.dataset.bars)*self.discovery.value()/100)),
                'scope':self.scope.currentData(),'buffer_column':self.column,'signals':self.signals if self.source.currentData() else None,
                'category_index':self.category.currentData() if normalization.method=='discrete_one_hot' else 0,
                'discrete':self.discrete.isChecked(),'target_policy':TargetPolicy(self.threshold.value(),self.neutral.currentData())}
            revision=self.revision;self.worker=RelationshipWorker(self.dataset,horizons,normalization,binning,options,self)
            self.worker.completed.connect(lambda result:self.show_result(result) if revision==self.revision else self.status.setText('Settings changed while calculating; calculate again for the current settings.'))
            self.worker.failed.connect(lambda text:self.status.setText('Calculation failed: '+text+'. Previous successful result, if present, is retained.') if revision==self.revision else None)
            self.worker.finished.connect(lambda:(self.run.setEnabled(True),self.cancel.setEnabled(False)))
            self.run.setEnabled(False);self.cancel.setEnabled(True);self.status.setText('Fitting discovery-only transforms and calculating paired samples...');self.worker.start()
        except Exception as error:self.status.setText(str(error))

    def show_result(self,result):
        self.result=result;frame,summary,metadata=result
        self.table.setSortingEnabled(False);self.table.setRowCount(len(summary));self.table.setColumnCount(len(summary.columns));self.table.setHorizontalHeaderLabels(summary.columns)
        for i,row in summary.iterrows():
            for j,value in enumerate(row):
                item=QTableWidgetItem()
                if pd.isna(value):item.setText('N/A');item.setToolTip('Undefined for an empty/insufficient sample or zero denominator')
                else:item.setData(Qt.DisplayRole,value)
                item.setFlags(item.flags()&~Qt.ItemIsEditable);self.table.setItem(i,j,item)
        self.table.resizeColumnsToContents();self.table.setSortingEnabled(True)
        for field in [self.horizon,self.group,self.category]:field.blockSignals(True)
        self.horizon.clear()
        for h in metadata['horizons']:self.horizon.addItem(f'h={h}',h)
        self.group.clear();self.group.addItem('All paired observations',None)
        for _,row in summary.loc[summary.horizon.eq(metadata['horizons'][0])].iterrows():self.group.addItem(row['bin'],int(row.bin_id))
        self.category.clear()
        categories=metadata['normalization']['state']['parameters'].get('categories')
        for index,name in enumerate(metadata['encoded_columns']):self.category.addItem(f'Value {categories[index]:g}' if categories else name,index)
        self.category.setCurrentIndex(metadata['encoded_columns'].index(metadata['encoded_column']))
        for field in [self.horizon,self.group,self.category]:field.blockSignals(False)
        self.draw_plot();self.export_button.setEnabled(True)
        self.status.setText(f"Computed {metadata['normalization']['specification']['method']}; discovery prefix {metadata['discovery_rows']} bars; sample {metadata['scope']}. No inference or locked holdout claim.")

    def draw_plot(self,*_):
        if self.result is None or self.horizon.currentData() is None:return
        if self.figure is None:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg,NavigationToolbar2QT
            self.figure=Figure(layout='constrained');self.canvas=FigureCanvasQTAgg(self.figure);self.canvas.setMinimumSize(640,400)
            self.toolbar=NavigationToolbar2QT(self.canvas,self)
            self.plot_holder.addWidget(self.toolbar);self.plot_holder.addWidget(self.canvas,1)
        self.group.setEnabled(self.plot_type.currentText() not in ALL_BIN_PLOTS)
        draw_relationship(self.figure,self.result,self.horizon.currentData(),self.plot_type.currentText(),self.group.currentData() if self.group.isEnabled() else None);self.toolbar.update();self.canvas.draw_idle()
        row=next(v for v in self.result[2]['correlations'] if v['horizon']==self.horizon.currentData())
        def display(name):return 'N/A' if row[name] is None else f'{row[name]:.6g}'
        self.diagnostics.setText(f"All paired observations N={row['n']} | Pearson {display('pearson')} | Spearman {display('spearman')} | Kendall tau-b {display('kendall_tau_b')} | MI {display('mutual_information_nats')} nats. "+'; '.join(row['warnings']))

    def export_to(self,path):
        if self.result is None:raise ValueError('Calculate relationships first')
        path=Path(path);path.mkdir(parents=True,exist_ok=False);frame,summary,metadata=self.result
        frame.to_parquet(path/'paired.parquet',index=False);summary.to_csv(path/'bins.csv',index=False,na_rep='NA',float_format='%.17g')
        view={'horizon':self.horizon.currentData(),'plot':self.plot_type.currentText(),'selected_bin':self.group.currentData() if self.group.isEnabled() else None,
              'axes_limits':[{'x':[float(v) for v in axis.get_xlim()],'y':[float(v) for v in axis.get_ylim()]} for axis in self.figure.axes],
              'display_parameters':{'hexbin_gridsize':35,'histogram_bins':30,'box_whisker_iqr':1.5,'box_all_fliers_shown':True,'violin_bandwidth':'Scott'}}
        (path/'relationships.json').write_bytes(canonical_json({**metadata,'exported_view':view}))
        self.figure.savefig(path/'plot.png',dpi=180);self.figure.savefig(path/'plot.svg')
        members={name:digest((path/name).read_bytes()) for name in ('paired.parquet','bins.csv','relationships.json','plot.png','plot.svg')}
        (path/'COMPLETE').write_bytes(canonical_json({'members':members,'dataset_id':metadata['dataset_id']}))

    def export(self):
        parent=QFileDialog.getExistingDirectory(self,'Choose a parent folder for a new relationship export')
        if parent:
            try:self.export_to(Path(parent)/('relationships-'+uuid.uuid4().hex[:12]));self.status.setText('Exported exact paired rows, bins, fitted settings and PNG/SVG plot.')
            except Exception as error:self.status.setText('Export failed: '+str(error))
