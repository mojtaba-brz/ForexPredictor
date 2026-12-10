"""Chronological model validation embedded in Returns & Relationships."""
from pathlib import Path
import uuid

import pandas as pd
from PySide6.QtCore import QThread,Signal,Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,QComboBox,QSpinBox,
    QDoubleSpinBox,QTableWidget,QTableWidgetItem,QTabWidget,QFileDialog)

from .ui import CollapsibleSection,primary
from .classification import LogisticSpec,logistic_preview
from .normalization import NormalizationSpec
from .targets import TargetPolicy
from .domain import canonical_json,digest


class ForecastWorker(QThread):
    completed=Signal(object);failed=Signal(str)
    def __init__(self,dataset,horizons,normalization,spec,options,parent=None):
        super().__init__(parent);self.values=(dataset,horizons,normalization,spec,options)
    def run(self):
        try:
            data,horizons,normalization,spec,options=self.values
            self.completed.emit(logistic_preview(data,horizons,normalization,spec,**options,cancelled=self.isInterruptionRequested))
        except Exception as error:self.failed.emit(str(error))


class ForecastPage(QWidget):
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.worker=None;self.result=None;self.revision=0;self.figure=None
        layout=QVBoxLayout(self)
        label=QLabel('Uses the discovery prefix and normalization above. Labels crossing the training boundary are purged; scores use later validation rows only. '
            'Chart sample scope does not change this split. Binary excludes declared neutral outcomes. This preview is not a locked final holdout.')
        label.setWordWrap(True);layout.addWidget(label)
        row=QHBoxLayout();self.inputs=QComboBox();self.inputs.addItem('Current feature above',False);self.inputs.addItem('All buffers of this configuration',True);row.addWidget(self.inputs)
        self.target=QComboBox();self.target.addItem('Binary: down / up (neutral excluded)','conditional_binary');self.target.addItem('Three-way: down / flat / up','three_way');row.addWidget(self.target)
        self.regularization=QDoubleSpinBox();self.regularization.setRange(.000001,1000000);self.regularization.setDecimals(6);self.regularization.setValue(1)
        self.advanced=CollapsibleSection('Advanced logistic model and validation settings');grid=QGridLayout()
        grid.addWidget(QLabel('C (inverse L2 penalty)'),0,0);grid.addWidget(self.regularization,0,1)
        self.threshold=QDoubleSpinBox();self.threshold.setRange(0,1);self.threshold.setDecimals(4);self.threshold.setValue(.5);grid.addWidget(QLabel('Binary P(up) threshold'),0,2);grid.addWidget(self.threshold,0,3)
        layout.addLayout(row)
        row=QHBoxLayout();self.embargo=QSpinBox();self.embargo.setRange(0,100000);grid.addWidget(QLabel('Embargo (actual bars)'),1,0);grid.addWidget(self.embargo,1,1)
        self.iterations=QSpinBox();self.iterations.setRange(1,10000);self.iterations.setValue(1000);grid.addWidget(QLabel('Max iterations'),1,2);grid.addWidget(self.iterations,1,3)
        self.calibration_bins=QSpinBox();self.calibration_bins.setRange(2,50);self.calibration_bins.setValue(10);grid.addWidget(QLabel('Calibration bins'),2,0);grid.addWidget(self.calibration_bins,2,1)
        self.advanced.body.addLayout(grid);layout.addWidget(self.advanced)
        self.run=QPushButton('Train and validate');primary(self.run);self.run.clicked.connect(self.compute);row.addWidget(self.run)
        self.cancel=QPushButton('Cancel');self.cancel.setEnabled(False);self.cancel.clicked.connect(self.cancel_work);row.addWidget(self.cancel)
        self.export_button=QPushButton('Export validation...');self.export_button.setEnabled(False);self.export_button.clicked.connect(self.export);row.addWidget(self.export_button)
        layout.addLayout(row);self.status=QLabel('No fitted model. Baseline probabilities will come only from the same eligible discovery training rows.');self.status.setWordWrap(True);layout.addWidget(self.status)
        self.details=QLabel();self.details.setWordWrap(True);layout.addWidget(self.details)
        self.tabs=QTabWidget();self.metrics=QTableWidget();self.metrics.setSortingEnabled(True);self.tabs.addTab(self.metrics,'Validation scores')
        self.classes=QTableWidget();self.classes.setSortingEnabled(True);self.tabs.addTab(self.classes,'Confusion / class metrics')
        chart=QWidget();chart_layout=QVBoxLayout(chart);row=QHBoxLayout();self.horizon=QComboBox();row.addWidget(self.horizon)
        self.plot_type=QComboBox();self.plot_type.addItems(['ROC','Calibration','Validation probabilities','Confusion matrix']);row.addWidget(self.plot_type)
        self.which_class=QComboBox();self.which_class.addItem('Up',1);self.which_class.addItem('Down',-1);self.which_class.addItem('Flat',0);row.addWidget(self.which_class);row.addStretch();chart_layout.addLayout(row)
        self.plot_holder=QVBoxLayout();chart_layout.addLayout(self.plot_holder,1);self.tabs.addTab(chart,'Validation plots');layout.addWidget(self.tabs,1)
        for field in [self.inputs,self.target]:field.currentIndexChanged.connect(self.mark_stale)
        for field in [self.regularization,self.threshold,self.embargo,self.iterations,self.calibration_bins]:field.valueChanged.connect(self.mark_stale)
        self.target.currentIndexChanged.connect(lambda:self.threshold.setEnabled(self.target.currentData()=='conditional_binary'))
        for field in [self.horizon,self.plot_type,self.which_class]:field.currentIndexChanged.connect(self.draw_plot)
        self.run.setEnabled(False)

    def busy(self):return self.worker is not None and self.worker.isRunning()

    def mark_stale(self,*_):
        self.revision+=1
        if self.result:self.status.setText('Settings changed. Scores/exports retain the previous fitted model; train again to update.')

    def reset_dataset(self):
        self.revision+=1;self.result=None;self.metrics.setRowCount(0);self.classes.setRowCount(0);self.export_button.setEnabled(False)
        self.run.setEnabled(self.owner.dataset is not None and not self.busy());self.status.setText('New data loaded. Train on discovery and score later validation rows.')
        if self.figure:self.figure.clear();self.canvas.draw_idle()

    def compute(self):
        owner=self.owner
        if owner.dataset is None or self.busy():return
        try:
            horizons=[int(v.strip()) for v in owner.horizons.text().split(',')]
            normalization=NormalizationSpec(owner.method.currentData(),owner.window.value(),owner.minimum.value(),owner.low.value(),owner.high.value(),owner.zero.currentText())
            if owner.source.currentData() and owner.signals is None and not self.inputs.currentData():raise ValueError('Compute the selected feature in Features & Signals first')
            spec=LogisticSpec(regularization_c=self.regularization.value(),max_iterations=self.iterations.value(),
                probability_threshold=self.threshold.value(),calibration_bins=self.calibration_bins.value(),embargo_rows=self.embargo.value())
            options={'discovery_rows':max(1,int(len(owner.dataset.bars)*owner.discovery.value()/100)),
                'target_policy':TargetPolicy(owner.threshold.value(),self.target.currentData()),'buffer_column':owner.column,
                'signals':owner.signals if owner.source.currentData() else None,'all_buffers':self.inputs.currentData()}
            revision=self.revision;self.worker=ForecastWorker(owner.dataset,horizons,normalization,spec,options,self)
            self.worker.completed.connect(lambda result:self.show_result(result) if revision==self.revision else self.status.setText('Settings changed while fitting. Train again for the current settings.'))
            self.worker.failed.connect(lambda text:self.status.setText('Validation failed: '+text+'. Previous successful result, if present, is retained.') if revision==self.revision else None)
            self.worker.finished.connect(lambda:(self.run.setEnabled(True),self.cancel.setEnabled(False)))
            self.run.setEnabled(False);self.cancel.setEnabled(True);self.status.setText('Fitting purged discovery samples and scoring later validation...');self.worker.start()
        except Exception as error:self.status.setText(str(error))

    def cancel_work(self):
        if self.busy():self.worker.requestInterruption();self.status.setText('Cancellation requested; waiting for the current solver call to finish safely.')

    @staticmethod
    def fill(table,frame):
        table.setSortingEnabled(False);table.setRowCount(len(frame));table.setColumnCount(len(frame.columns));table.setHorizontalHeaderLabels(frame.columns)
        for i,row in frame.iterrows():
            for j,value in enumerate(row):
                item=QTableWidgetItem()
                if pd.isna(value):item.setText('N/A');item.setToolTip('Undefined denominator, missing class, empty validation sample, or unsuccessful fit; see status/reason.')
                else:item.setData(Qt.DisplayRole,value)
                item.setFlags(item.flags()&~Qt.ItemIsEditable);table.setItem(i,j,item)
        table.resizeColumnsToContents();table.setSortingEnabled(True)

    def show_result(self,result):
        self.result=result;self.fill(self.metrics,result['metrics']);self.fill(self.classes,result['classes'])
        self.horizon.blockSignals(True);self.horizon.clear()
        for h in result['metadata']['horizons']:self.horizon.addItem(f'h={h}',h)
        self.horizon.blockSignals(False);self.draw_plot();self.export_button.setEnabled(True)
        failed=[f"h={h}: {state['reason']}" for h,state in result['metadata']['models'].items() if state['status']!='fitted']
        self.status.setText('Chronological validation computed. '+('Unfitted/invalid models: '+'; '.join(failed) if failed else 'All requested models fitted; scores are validation-only.'))
        self.details.setText('Lower Brier/log loss is better. Binary Brier is mean squared P(up) error; three-way Brier sums class errors (0–2). '
            'Undefined class metrics/AUC remain N/A. Baseline uses training class frequencies; calibration bins retain empty cells. '
            'No locked holdout, statistical significance or profitability claim.')

    def draw_plot(self,*_):
        if self.result is None or self.horizon.currentData() is None:return
        if self.figure is None:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg,NavigationToolbar2QT
            self.figure=Figure(layout='constrained');self.canvas=FigureCanvasQTAgg(self.figure);self.canvas.setMinimumSize(640,400);self.toolbar=NavigationToolbar2QT(self.canvas,self)
            self.plot_holder.addWidget(self.toolbar);self.plot_holder.addWidget(self.canvas,1)
        from .classification_plots import draw_forecast_scores
        draw_forecast_scores(self.figure,self.result,self.plot_type.currentText(),self.horizon.currentData(),self.which_class.currentData())
        self.toolbar.update();self.canvas.draw_idle()

    def export_to(self,path):
        if self.result is None:raise ValueError('Train a model preview first')
        path=Path(path);path.mkdir(parents=True,exist_ok=False)
        for name in ['predictions','inputs','calibration','roc','classes']:self.result[name].to_parquet(path/(name+'.parquet'),index=False)
        self.result['metrics'].to_csv(path/'metrics.csv',index=False,na_rep='NA',float_format='%.17g')
        view={'horizon':self.horizon.currentData(),'class':self.which_class.currentData(),'plot':self.plot_type.currentText()}
        (path/'models.json').write_bytes(canonical_json({**self.result['metadata'],'exported_view':view}))
        self.figure.savefig(path/'validation.png',dpi=180);self.figure.savefig(path/'validation.svg')
        names=['predictions.parquet','inputs.parquet','calibration.parquet','roc.parquet','classes.parquet','metrics.csv','models.json','validation.png','validation.svg']
        (path/'COMPLETE').write_bytes(canonical_json({'members':{name:digest((path/name).read_bytes()) for name in names},'preview_id':self.result['metadata']['preview_id']}))

    def export(self):
        parent=QFileDialog.getExistingDirectory(self,'Choose a parent folder for a new validation export')
        if parent:
            try:self.export_to(Path(parent)/('validation-'+uuid.uuid4().hex[:12]));self.status.setText('Exported validation rows, scores, coefficients, split/fit settings and plot.')
            except Exception as error:self.status.setText('Export failed: '+str(error))
