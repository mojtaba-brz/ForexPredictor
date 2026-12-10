"""Explicit source contracts and immutable calculation-graph editing."""
from dataclasses import replace
import json

from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel,
    QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout)

from .configurations import TypedParameter
from .domain import canonical_json
from .source_graph import SourceBinding, SourceGraphConfiguration, SourceNode


class SourceGraphDialog(QDialog):
    def __init__(self, store, configuration, parent=None):
        super().__init__(parent)
        self.store=store;self.definition=configuration.definition;self.result_configuration=None
        self.initial=configuration if isinstance(configuration,SourceGraphConfiguration) else SourceGraphConfiguration((
            SourceNode('CUSTOM',configuration.parameters,configuration.definition),))
        self.setWindowTitle('Indicator calculation sources');self.resize(1000,760)
        layout=QVBoxLayout(self)
        note=QLabel('Sources calculate the selected root indicator. They share its symbol and timeframe. Native Apply to reads buffer 0. '
            'Declare short OnCalculate only from supplied source or verified documentation; MT5 cannot discover this capability. '
            'Upstream data must be unshifted and available on closed bars. Hidden timing or other buffers require a validated adapter.')
        note.setWordWrap(True);layout.addWidget(note)
        row=QHBoxLayout();self.source=QComboBox();self.source.addItem('Built-in SMA of close',None)
        for item in store.configuration_aliases():self.source.addItem(item['alias'],item['configuration_id'])
        row.addWidget(self.source,1);self.period=QSpinBox();self.period.setRange(1,10000);self.period.setValue(3)
        row.addWidget(QLabel('SMA period'));row.addWidget(self.period);layout.addLayout(row)
        row=QHBoxLayout();self.contract=QComboBox();self.contract.addItem('short_apply_to')
        row.addWidget(QLabel('Root input contract'));row.addWidget(self.contract)
        self.append=QCheckBox('Append the extra Apply to input');self.append.setChecked(self.initial.nodes[-1].input_contract!='short_apply_to')
        row.addWidget(self.append);self.position=QSpinBox();self.position.setRange(0,62)
        self.position.setValue(max(0,len(self.initial.parameters)-1));row.addWidget(QLabel('Existing input position'));row.addWidget(self.position)
        button=QPushButton('Replace dependencies with this source');button.clicked.connect(self.build_source);row.addWidget(button);layout.addLayout(row)
        layout.addWidget(QLabel('Advanced graph: ordered nodes, typed inputs and explicit links. Runtime handle numbers must not be saved.'))
        self.editor=QPlainTextEdit(canonical_json(self.initial.to_dict()).decode());layout.addWidget(self.editor,1)
        self.message=QLabel('Edit, then validate and apply. This dialog does not submit MT5 jobs.');self.message.setWordWrap(True);layout.addWidget(self.message)
        row=QHBoxLayout();button=QPushButton('Validate and apply graph');button.clicked.connect(self.apply_graph);row.addWidget(button)
        button=QPushButton('Cancel');button.clicked.connect(self.reject);row.addWidget(button);layout.addLayout(row)

    def parsed_graph(self):
        text=self.editor.toPlainText()
        if len(text.encode())>1048576:raise ValueError('Graph exceeds 1 MiB')
        graph=SourceGraphConfiguration.from_dict(json.loads(text))
        if graph.definition!=self.definition:raise ValueError('Root belongs to a different indicator path/hash/scope')
        return graph

    def build_source(self):
        try:
            current=self.parsed_graph();key=self.source.currentData()
            if key is None:
                parents=(SourceNode('MA',tuple(TypedParameter(7,v) for v in (self.period.value(),0,0,1))),)
            else:
                source=self.store.load_configuration(key)
                parents=source.nodes if isinstance(source,SourceGraphConfiguration) else (SourceNode('CUSTOM',source.parameters,source.definition),)
            root=current.nodes[-1];parameters=list(root.parameters)
            if self.append.isChecked():
                parameters.append(TypedParameter(7,0,'Apply to'));position=len(parameters)-1
            else:
                position=self.position.value()
                if position>=len(parameters):raise ValueError('Select an existing integer source position, or explicitly append Apply to')
                if parameters[position].mql_type!=7:raise ValueError('A source input must have MQL int type')
                parameters[position]=replace(parameters[position],value=0)
            # The button explicitly replaces the root's previous dependency
            # graph. Never retain links pointing into a different node list.
            root=replace(root,parameters=tuple(parameters),bindings=(SourceBinding(position,len(parents)-1),),input_contract=self.contract.currentText())
            graph=SourceGraphConfiguration((*parents,root))
            self.editor.setPlainText(canonical_json(graph.to_dict()).decode())
            self.message.setText('Prepared '+str(len(parents))+' upstream node(s). Validate and apply, then save an alias in the configuration editor.')
        except Exception as error:self.message.setText(str(error))

    def apply_graph(self):
        try:
            self.result_configuration=self.parsed_graph();self.accept()
        except Exception as error:self.message.setText(str(error))
