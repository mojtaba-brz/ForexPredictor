"""Bounded parameter planning UI; no extraction or statistical selection occurs."""
import itertools
import json
from pathlib import Path

from PySide6.QtCore import Qt,QThread,Signal
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QTableWidget,QTableWidgetItem,
    QComboBox,QSpinBox,QLineEdit,QPushButton,QPlainTextEdit,QFileDialog)

from .input_metadata import ParameterPlan,ParameterDimension
from .domain import canonical_json


class PlanWorker(QThread):
    completed=Signal(object);failed=Signal(str)
    def __init__(self,document,parent=None):super().__init__(parent);self.document=document
    def run(self):
        try:
            if self.isInterruptionRequested():raise RuntimeError('Parameter planning cancelled')
            plan=ParameterPlan.from_dict(self.document);estimate=plan.estimate()
            preview=[c.to_dict() for c in itertools.islice(plan.configurations(),5)] if estimate['within_budget'] else []
            if self.isInterruptionRequested():raise RuntimeError('Parameter planning cancelled')
            self.completed.emit((plan,estimate,preview,self.document))
        except Exception as error:self.failed.emit(str(error))


class ParameterPlanDialog(QDialog):
    def __init__(self,store,configuration,metadata,parent=None):
        super().__init__(parent);self.store=store;self.configuration=configuration;self.metadata=metadata;self.worker=None;self.result=None
        self.setWindowTitle('Parameter lists, ranges and plan budget');self.resize(1050,760)
        layout=QVBoxLayout(self);note=QLabel('Choose parameter axes explicitly. Unchecked inputs stay fixed. Estimates include every Cartesian combination; this plan submits no MT5 jobs and does not remove multiple-testing obligations.')
        note.setWordWrap(True);layout.addWidget(note)
        self.table=QTableWidget(len(configuration.parameters),7)
        self.table.setHorizontalHeaderLabels(['Vary / ordered input','Selection','Explicit JSON list','Start','Stop','Step','Declared bounds/choices'])
        for i,(parameter,spec) in enumerate(zip(configuration.parameters,metadata.parameters)):
            item=QTableWidgetItem(f'{i}: {spec.label or spec.name}');item.setFlags((item.flags()|Qt.ItemIsUserCheckable)&~Qt.ItemIsEditable);item.setCheckState(Qt.Unchecked);self.table.setItem(i,0,item)
            mode=QComboBox();mode.addItems(['list','range']);self.table.setCellWidget(i,1,mode)
            for column,text in [(2,json.dumps([parameter.value],ensure_ascii=False)),(3,json.dumps(parameter.value)),(4,json.dumps(parameter.value)),(5,'1')]:self.table.setItem(i,column,QTableWidgetItem(text))
            bounds='Native type bounds' if spec.minimum is None and spec.maximum is None else f'{spec.minimum} .. {spec.maximum}'
            item=QTableWidgetItem(', '.join(c.label for c in spec.choices) if spec.choices else bounds+' '+spec.unit)
            item.setFlags(item.flags()&~Qt.ItemIsEditable);self.table.setItem(i,6,item)
        layout.addWidget(self.table,1);self.table.resizeColumnsToContents()
        row=QHBoxLayout();row.addWidget(QLabel('Configuration budget'));self.budget=QSpinBox();self.budget.setRange(1,100000);self.budget.setValue(1000);row.addWidget(self.budget)
        self.alias=QLineEdit();self.alias.setPlaceholderText('Saved plan alias');row.addWidget(self.alias,1);layout.addLayout(row)
        self.report=QPlainTextEdit();self.report.setReadOnly(True);layout.addWidget(self.report,1)
        row=QHBoxLayout()
        for label,fn in [('Estimate and preview',self.estimate),('Save plan',self.save),('Import plan...',self.import_plan),('Export plan...',self.export_plan)]:
            button=QPushButton(label);button.clicked.connect(lambda checked=False,action=fn:self.attempt(action));row.addWidget(button)
        cancel=QPushButton('Cancel computation');cancel.clicked.connect(lambda:self.worker.requestInterruption() if self.worker and self.worker.isRunning() else None);row.addWidget(cancel)
        layout.addLayout(row);self.status=QLabel('No plan estimated. Ranges include only values reached within the inclusive bounds; explicit lists support booleans/strings/enums.');self.status.setWordWrap(True);layout.addWidget(self.status)

    def attempt(self,fn):
        try:fn()
        except Exception as error:self.status.setText('Could not apply parameter plan: '+str(error))

    def document(self):
        axes=[]
        for i in range(self.table.rowCount()):
            if self.table.item(i,0).checkState()!=Qt.Checked:continue
            mode=self.table.cellWidget(i,1).currentText()
            selection={'mode':'list','values':json.loads(self.table.item(i,2).text())} if mode=='list' else {
                'mode':'range',**{name:json.loads(self.table.item(i,column).text()) for name,column in [('start',3),('stop',4),('step',5)]}}
            axes.append({'position':i,'selection':selection})
        return {'schema_version':1,'configuration_id':self.configuration.configuration_id,'base_configuration':self.configuration.to_dict(),
                'input_metadata':self.metadata.to_dict(),'dimensions':axes,'configuration_budget':self.budget.value()}

    def estimate(self):
        if self.worker and self.worker.isRunning():return
        document=self.document();self.worker=PlanWorker(document,self);self.worker.completed.connect(self.show_result);self.worker.failed.connect(self.status.setText)
        self.status.setText('Validating typed axes and estimating the full Cartesian product...');self.worker.start()

    def show_result(self,value):
        self.result=value;plan,estimate,preview,_=value
        self.report.setPlainText(canonical_json({'plan_id':plan.plan_id,'estimate':estimate,'first_five_configurations':preview}).decode())
        self.status.setText(f"Planned {estimate['planned_configurations']} configurations; budget {estimate['configuration_budget']}; within budget: {estimate['within_budget']}. No jobs submitted.")

    def current_plan(self):
        if not self.result or self.document()!=self.result[3]:raise ValueError('Estimate the current edited plan first')
        return self.result[0]

    def save(self):
        plan=self.current_plan();self.store.save_research_definition('parameter_plan',plan.to_dict(),self.alias.text())
        self.status.setText('Saved immutable parameter plan '+plan.plan_id+'; base settings and metadata snapshot are embedded. No jobs submitted.')

    def export_plan(self):
        plan=self.current_plan();path,_=QFileDialog.getSaveFileName(self,'Export parameter plan',filter='JSON (*.json)')
        if path:Path(path).write_bytes(canonical_json(plan.to_dict()))

    def import_plan(self):
        path,_=QFileDialog.getOpenFileName(self,'Import matching parameter plan',filter='JSON (*.json)')
        if path:self.apply_plan(ParameterPlan.from_dict(json.loads(Path(path).read_text(encoding='utf-8'))))

    def apply_plan(self,plan):
        if plan.configuration.definition!=self.configuration.definition or plan.metadata!=self.metadata:raise ValueError('Load the plan matching this definition/metadata snapshot')
        if plan.configuration!=self.configuration:raise ValueError('Load the matching base settings before importing this plan')
        self.budget.setValue(plan.configuration_budget)
        axes={d.position:json.loads(d.selection_json) for d in plan.dimensions}
        for i in range(self.table.rowCount()):
            self.table.item(i,0).setCheckState(Qt.Checked if i in axes else Qt.Unchecked)
            if i not in axes:continue
            selection=axes[i];self.table.cellWidget(i,1).setCurrentText(selection['mode'])
            if selection['mode']=='list':self.table.item(i,2).setText(json.dumps(selection['values'],ensure_ascii=False))
            else:
                for name,column in [('start',3),('stop',4),('step',5)]:self.table.item(i,column).setText(json.dumps(selection[name]))
        self.estimate()

    def closeEvent(self,event):
        if self.worker and self.worker.isRunning():self.worker.requestInterruption();event.ignore();return
        event.accept()
