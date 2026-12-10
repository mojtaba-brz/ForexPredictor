"""Direction and probability results embedded in their research tab."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from PySide6.QtCore import QThread,Signal,Qt
from PySide6.QtGui import QColor,QPainter,QPen
from PySide6.QtWidgets import (QApplication,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QComboBox,
    QDoubleSpinBox,QTableWidget,QTableWidgetItem,QTabWidget,QScrollArea,QFileDialog)

from .ui import primary,analysis_context
from .domain import canonical_json,digest
from .research import direction_results
from .targets import TargetPolicy


class ProbabilityPlot(QWidget):
    def __init__(self):super().__init__();self.rows=None;self.setMinimumSize(700,300)
    def set_rows(self,rows):self.rows=rows;self.setMinimumHeight(max(300,65+len(rows)*25));self.update()
    def paintEvent(self,event):
        painter=QPainter(self);painter.fillRect(self.rect(),Qt.white);painter.setPen(Qt.black)
        painter.drawText(12,20,'Direction distribution: green up, grey flat, red down. Black marker: matched baseline P(up).')
        if self.rows is None:return
        left=190;width=max(100,self.width()-left-95)
        for i,row in self.rows.iterrows():
            y=40+i*25;painter.setPen(Qt.black);painter.drawText(10,y+13,f"h={int(row.horizon)}  {row['group']}")
            if not row.n:painter.drawText(left,y+13,'N/A — no eligible observations');continue
            x=float(left)
            for value,color in [(row.p_up,'#359f68'),(row.p_flat,'#b1b8bf'),(row.p_down,'#d56868')]:
                painter.fillRect(int(x),y,int(width*value),17,QColor(color));x+=width*value
            if pd.notna(row.baseline_p_up):
                marker=left+int(width*row.baseline_p_up);painter.setPen(QPen(Qt.black,2));painter.drawLine(marker,y-2,marker,y+19)
            painter.setPen(Qt.black);painter.drawText(left+width+8,y+13,f'N={int(row.n)}')


class ResearchWorker(QThread):
    completed=Signal(object);failed=Signal(str)
    def __init__(self,dataset,horizons,policy,options,parent=None):super().__init__(parent);self.values=(dataset,horizons,policy,options)
    def run(self):
        try:
            dataset,horizons,policy,options=self.values
            self.completed.emit(direction_results(dataset,horizons,policy,**options,cancelled=self.isInterruptionRequested))
        except Exception as error:self.failed.emit(str(error))


class ResearchPage(QWidget):
    def __init__(self,horizons,parent=None):
        super().__init__(parent);self.horizons=horizons;self.dataset=None;self.signals=None;self.worker=None;self.result=None;self.revision=0
        layout=QVBoxLayout(self);self.context=QLabel('Load a dataset to research future direction.');self.context.setWordWrap(True);layout.addWidget(self.context)
        row=QHBoxLayout();self.target=QComboBox();self.target.addItem('Close-to-close direction','close');self.target.addItem('Future candle-body direction','body');row.addWidget(self.target)
        self.neutral=QComboBox();self.neutral.addItem('Three-way: up / down / flat','three_way');self.neutral.addItem('Binary: exclude neutral outcomes','conditional_binary');row.addWidget(self.neutral)
        row.addWidget(QLabel('Neutral threshold (%)'));self.threshold=QDoubleSpinBox();self.threshold.setDecimals(6);self.threshold.setRange(0,100000);row.addWidget(self.threshold)
        self.source=QComboBox();self.source.addItem('Selected buffer availability',False);self.source.addItem('Last computed signal rules',True);row.addWidget(self.source);layout.addLayout(row)
        self.formula=QLabel('Return: 100*(close[t+h]/close[t]-1). Future body uses open[t+h]. Windows count actual bars.');self.formula.setWordWrap(True);layout.addWidget(self.formula)
        row=QHBoxLayout();self.run=QPushButton('Calculate direction and probability');primary(self.run);self.run.clicked.connect(self.compute);row.addWidget(self.run)
        self.cancel=QPushButton('Cancel');self.cancel.setEnabled(False);self.cancel.clicked.connect(lambda:self.worker.requestInterruption() if self.worker and self.worker.isRunning() else None);row.addWidget(self.cancel)
        self.export_button=QPushButton('Export results and targets...');self.export_button.clicked.connect(self.export);row.addWidget(self.export_button)
        self.status=QLabel('Descriptive probabilities. Open Reliability to estimate uncertainty and adjust for multiple tests.');self.status.setWordWrap(True);row.addWidget(self.status,1);layout.addLayout(row)
        self.tabs=QTabWidget();self.table=QTableWidget();self.table.setSortingEnabled(True);self.tabs.addTab(self.table,'Probabilities and returns')
        scroll=QScrollArea();scroll.setWidgetResizable(True);self.plot=ProbabilityPlot();scroll.setWidget(self.plot);self.tabs.addTab(scroll,'Direction chart');layout.addWidget(self.tabs,1)
        self.details=QLabel('No result yet.');self.details.setWordWrap(True);layout.addWidget(self.details)
        for field in (self.target,self.neutral,self.source):field.currentIndexChanged.connect(self.stale)
        self.threshold.valueChanged.connect(self.stale);self.run.setEnabled(False);self.export_button.setEnabled(False)
        horizons.textChanged.connect(self.stale)

    def set_dataset(self,dataset,column):
        if self.dataset is None or self.dataset.dataset_id!=dataset.dataset_id:
            self.signals=None;self.source.setCurrentIndex(0)
        self.dataset=dataset;self.column=column;self.revision+=1;self.result=None;self.table.setRowCount(0);self.plot.set_rows(pd.DataFrame());self.export_button.setEnabled(False)
        self.context.setText(analysis_context(dataset,column));self.context.setToolTip('Configuration: '+dataset.configuration_id)
        self.run.setEnabled(not self.worker or not self.worker.isRunning())
        self.status.setText('Choose the target and neutral policy, then calculate. All baseline comparisons use matched eligible dates.')

    def set_signals(self,result):
        if self.dataset and result[1]['dataset_id']==self.dataset.dataset_id:
            self.signals=result;self.source.setCurrentIndex(1);self.stale()

    def stale(self,*_):
        self.revision+=1
        if self.result:self.status.setText('Settings changed. Display/export retains the last computed settings; calculate again to update.')

    def compute(self):
        if self.dataset is None or self.worker and self.worker.isRunning():return
        try:
            horizons=[int(v.strip()) for v in self.horizons.text().split(',')]
            policy=TargetPolicy(self.threshold.value(),self.neutral.currentData())
            signals=self.signals if self.source.currentData() else None
            if self.source.currentData() and signals is None:raise ValueError('Compute rules in Features & Signals first')
            options={'target':self.target.currentData(),'buffer_column':self.column,'signals':signals}
            revision=self.revision;self.worker=ResearchWorker(self.dataset,horizons,policy,options,self)
            self.worker.completed.connect(lambda result:self.show_result(result) if revision==self.revision else None)
            self.worker.failed.connect(lambda text:self.status.setText('Research failed: '+text+'. Last successful result is retained.' if self.result else 'Research failed: '+text) if revision==self.revision else None)
            self.worker.finished.connect(lambda:(self.run.setEnabled(True),self.cancel.setEnabled(False)));self.run.setEnabled(False);self.cancel.setEnabled(True);self.status.setText('Calculating targets and matched samples...');self.worker.start()
        except Exception as error:self.status.setText(str(error))

    def show_result(self,result):
        self.result=result;rows,targets,metadata=result;self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows));self.table.setColumnCount(len(rows.columns));self.table.setHorizontalHeaderLabels(rows.columns)
        for i,row in rows.iterrows():
            for j,value in enumerate(row):
                item=QTableWidgetItem()
                if pd.isna(value):item.setText('N/A');item.setToolTip('Undefined for this sample: no observations, too few observations, or a zero denominator. See N and baseline probability.')
                else:item.setData(Qt.DisplayRole,value)
                item.setFlags(item.flags()&~Qt.ItemIsEditable);self.table.setItem(i,j,item)
        self.table.resizeColumnsToContents();self.table.setSortingEnabled(True);self.plot.set_rows(rows)
        self.details.setText(f"Computed target: {metadata['target']}; neutral policy: {metadata['target_policy']['neutral_mode']}, threshold {metadata['target_policy']['neutral_threshold_pct']}%. "
            +'Probabilities and coverage are fractions (0–1); lift is percentage points. Return/body percentages remain distinct. '
            +'Future volatility: population standard deviation of next h one-bar simple percentage returns. Future range % uses abs(current close). '
            +(f"Computed rules: {metadata['signals']['mode']}; {metadata['signals']['signal_id'][:16]}. " if metadata['signals'] else '')
            +'Missing/warm-up and neutral exclusions are counted. No significance or profitability claim.')
        self.status.setText('Calculated. Open Reliability for confidence intervals, dependence-aware tests, and multiple-test adjustment.')
        self.export_button.setEnabled(True)

    def export_to(self,path):
        if self.result is None:raise ValueError('Calculate results first')
        self.tabs.setCurrentIndex(1);QApplication.processEvents()
        path=Path(path);path.mkdir(parents=True,exist_ok=False)
        rows,targets,metadata=self.result
        rows.to_csv(path/'probabilities.csv',index=False,na_rep='NA',float_format='%.17g')
        targets.to_parquet(path/'targets.parquet',index=True);(path/'research.json').write_bytes(canonical_json(metadata))
        if not self.plot.grab().save(str(path/'probabilities.png')):raise ValueError('Probability chart could not be exported')
        files={name:digest((path/name).read_bytes()) for name in ('probabilities.csv','targets.parquet','research.json','probabilities.png')}
        (path/'COMPLETE').write_bytes(canonical_json({'members':files,'dataset_id':metadata['dataset_id']}))

    def export(self):
        parent=QFileDialog.getExistingDirectory(self,'Choose a parent folder for a new research export')
        if parent:
            try:self.export_to(Path(parent)/('research-'+__import__('uuid').uuid4().hex[:12]));self.status.setText('Exported results, targets, settings and chart.')
            except Exception as error:self.status.setText('Export failed: '+str(error))
