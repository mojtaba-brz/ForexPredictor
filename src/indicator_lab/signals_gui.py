"""Visual AND/OR/NOT rules, restricted expressions and causal trace inspection."""
import json
from pathlib import Path

import pandas as pd
from PySide6.QtCore import Qt,QThread,Signal,QSignalBlocker
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QComboBox,QPushButton,
    QTreeWidget,QTreeWidgetItem,QTabWidget,QScrollArea,QPlainTextEdit,QTableWidget,QTableWidgetItem,QFileDialog,QSplitter)

from .ui import CollapsibleSection,primary,analysis_context
from .domain import canonical_json
from .features import compile_expression,validate_expression,FeatureDefinition,FeatureCancelled,FUNCTION_ARITY
from .signals import SignalDefinition,evaluate_signals,definitions_from_schema
from .library import LibraryStore
from .preview_plot import PreviewPlot


def expression_text(node):
    op=node['op']
    if op=='const':return repr(node['value'])
    if op=='column':return node['name']
    args=[expression_text(a) for a in node['args']]
    symbols={'add':'+','sub':'-','mul':'*','div':'/','mod':'%','pow':'**','gt':'>','ge':'>=','lt':'<','le':'<=','eq':'==','ne':'!=','and':'and','or':'or'}
    if op in symbols:return '('+(' '+symbols[op]+' ').join(args)+')'
    if op in ('not','neg'):return ('not ' if op=='not' else '-')+'('+args[0]+')'
    return op+'('+', '.join(args)+')'


class RuleBuilder(QWidget):
    changed=Signal()
    def __init__(self,parent=None):
        super().__init__(parent)
        self.columns=set()
        layout=QVBoxLayout(self);self.tabs=QTabWidget();layout.addWidget(self.tabs)
        visual=QWidget();v=QVBoxLayout(visual)
        self.tree=QTreeWidget();self.tree.setHeaderLabels(['Condition/group']);self.tree.setMinimumHeight(115);v.addWidget(self.tree,1)
        fields=QHBoxLayout();self.left=QLineEdit('buffer_0');self.operator=QComboBox();self.operator.addItems(['>','>=','<','<=','==','!=']);self.right=QLineEdit('0')
        fields.addWidget(self.left);fields.addWidget(self.operator);fields.addWidget(self.right);v.addLayout(fields)
        actions=QHBoxLayout()
        for caption,handler in [('Add condition',self.add_condition),('AND',lambda:self.add_group('and')),('OR',lambda:self.add_group('or')),('NOT',lambda:self.add_group('not')),('Remove',self.remove)]:
            button=QPushButton(caption);button.clicked.connect(lambda checked=False,fn=handler:self.attempt(fn));actions.addWidget(button)
        v.addLayout(actions);self.message=QLabel();self.message.setWordWrap(True);v.addWidget(self.message)
        self.advanced=QPlainTextEdit('False');self.advanced.setPlaceholderText('Approved causal expression; no Python execution')
        self.tabs.addTab(visual,'Visual groups');self.tabs.addTab(self.advanced,'Restricted expression')
        self.set_node({'op':'const','value':False})
        self.advanced.textChanged.connect(self.changed)
        self.tabs.currentChanged.connect(self.changed)
        for event in (self.tree.model().rowsInserted,self.tree.model().rowsRemoved,self.tree.model().dataChanged):
            event.connect(self.changed)

    def attempt(self,fn):
        try:fn();self.message.clear()
        except Exception as error:self.message.setText(str(error))

    def parent_group(self):
        item=self.tree.currentItem() or self.tree.topLevelItem(0)
        while item is not None and item.data(0,Qt.UserRole).get('op') not in ('and','or','not'):item=item.parent()
        return item or self.tree.topLevelItem(0)

    def add_group(self,op):
        if op not in ('and','or','not'):raise ValueError('Choose AND, OR or NOT')
        with QSignalBlocker(self):
            item=QTreeWidgetItem(self.parent_group(),[op.upper()]);item.setData(0,Qt.UserRole,{'op':op});item.setExpanded(True);self.tree.setCurrentItem(item)
        self.changed.emit()

    def add_condition(self):
        node=compile_expression('('+self.left.text()+') '+self.operator.currentText()+' ('+self.right.text()+')',self.columns)
        validate_expression(node,self.columns,required_type='bool')
        with QSignalBlocker(self):
            item=QTreeWidgetItem(self.parent_group(),[expression_text(node)]);item.setData(0,Qt.UserRole,node)
            self.tree.expandAll()
        self.changed.emit()

    def remove(self):
        item=self.tree.currentItem()
        if item and item.parent():
            with QSignalBlocker(self):item.parent().removeChild(item)
            self.changed.emit()

    def set_node(self,node):
        validate_expression(node,required_type='bool')
        def append(parent,value):
            if value['op'] in ('and','or','not'):
                item=QTreeWidgetItem(parent,[value['op'].upper()]);item.setData(0,Qt.UserRole,{'op':value['op']})
                for child in value['args']:append(item,child)
            else:
                item=QTreeWidgetItem(parent,[expression_text(value)]);item.setData(0,Qt.UserRole,value)
        # Notify consumers only after the tree and its node metadata are coherent.
        with QSignalBlocker(self):
            self.tree.clear()
            root=QTreeWidgetItem(self.tree,['AND']);root.setData(0,Qt.UserRole,{'op':'and'})
            # A fresh builder is neutral; explicit additions must not be ANDed with False.
            if node!={'op':'const','value':False}:append(root,node)
            self.tree.expandAll();self.tree.setCurrentItem(root);self.advanced.setPlainText(expression_text(node))
        self.changed.emit()

    def node(self):
        if self.tabs.currentIndex()==1:node=compile_expression(self.advanced.toPlainText(),self.columns)
        else:
            def read(item,root=False):
                if item is None:raise ValueError('Rule tree is incomplete')
                value=item.data(0,Qt.UserRole)
                if not isinstance(value,dict) or 'op' not in value:raise ValueError('Rule node metadata is incomplete')
                if value['op'] not in ('and','or','not'):
                    if item.childCount():raise ValueError('Conditions cannot contain child rules')
                    return value
                children=[read(item.child(i)) for i in range(item.childCount())]
                if root and not children:return {'op':'const','value':False}
                if value['op'] in ('and','or') and len(children)==1:return children[0]
                return {'op':value['op'],'args':children}
            node=read(self.tree.topLevelItem(0),True)
        validate_expression(node,self.columns,required_type='bool')
        return node


class SignalWorker(QThread):
    completed=Signal(object);failed=Signal(str)
    def __init__(self,dataset,feature,signal,parent=None):
        super().__init__(parent);self.dataset=dataset;self.feature=feature;self.signal=signal
    def run(self):
        try:self.completed.emit(evaluate_signals(self.dataset,self.feature,self.signal,cancelled=self.isInterruptionRequested))
        except Exception as error:self.failed.emit(str(error))


class SignalsPage(QWidget):
    preview_ready=Signal(object)
    def __init__(self,database=Path('data/library.sqlite3'),parent=None):
        super().__init__(parent);self.database=database;self.dataset=None;self.worker=None;self.result=None
        layout=QVBoxLayout(self);self.context=QLabel('Load a validated dataset to build rules for one configuration.');self.context.setWordWrap(True);layout.addWidget(self.context)
        self.workspace=QTabWidget();layout.addWidget(self.workspace,1)
        define=QWidget();define.setObjectName('SetupSurface');d=QVBoxLayout(define)
        row=QHBoxLayout();row.addWidget(QLabel('Start with a rule template:'));self.template=QComboBox()
        self.template.addItem('Positive / negative buffer values','sign');self.template.addItem('Rising / falling buffer values','slope')
        self.template.setToolTip('Templates use the first buffer, state mode, and ambiguous conflicts. Applying one replaces the current feature/rules; it does not calculate results.')
        row.addWidget(self.template,1);self.apply_template_button=QPushButton('Use template');self.apply_template_button.clicked.connect(lambda:self.attempt(self.apply_template));row.addWidget(self.apply_template_button);d.addLayout(row)
        self.feature=QLineEdit();self.feature.setPlaceholderText('Feature expression, e.g. change(buffer_0,1)');d.addWidget(self.feature)
        rules=QHBoxLayout();self.long=RuleBuilder();self.short=RuleBuilder()
        for label,builder in [('Long condition',self.long),('Short condition',self.short)]:
            column=QVBoxLayout();column.addWidget(QLabel(label));column.addWidget(builder,1);rules.addLayout(column)
        d.addLayout(rules,1)
        self.rule_options=CollapsibleSection('Rule behavior and saved definitions (state mode; ambiguous conflicts by default)')
        options=QHBoxLayout();self.mode=QComboBox();self.mode.addItems(['state','event']);options.addWidget(QLabel('Mode'));options.addWidget(self.mode)
        self.conflicts=QComboBox();self.conflicts.addItems(['ambiguous','long_priority','short_priority','neutral']);options.addWidget(QLabel('Conflict'));options.addWidget(self.conflicts)
        self.alias=QLineEdit();self.alias.setPlaceholderText('Saved rule/feature alias');options.addWidget(self.alias);self.rule_options.body.addLayout(options)
        self.saved_feature=QComboBox();self.saved_signal=QComboBox();saved=QHBoxLayout();saved.addWidget(self.saved_feature);saved.addWidget(self.saved_signal)
        load=QPushButton('Load saved');load.clicked.connect(lambda:self.attempt(self.load_saved));saved.addWidget(load);self.rule_options.body.addLayout(saved);d.addWidget(self.rule_options)
        preview=QWidget();p=QVBoxLayout(preview)
        self.trace=QComboBox();self.trace.currentIndexChanged.connect(self.change_trace);p.addWidget(self.trace)
        split=QSplitter();self.chart=PreviewPlot();self.chart.selected.connect(self.inspect);split.addWidget(self.chart)
        self.inspector=QPlainTextEdit();self.inspector.setReadOnly(True);self.inspector.setMaximumWidth(360);split.addWidget(self.inspector);p.addWidget(split,2)
        self.table=QTableWidget();self.table.cellClicked.connect(self.inspect);p.addWidget(self.table,1)
        define_scroll=QScrollArea();define_scroll.setWidgetResizable(True);define_scroll.setWidget(define)
        self.workspace.addTab(define_scroll,'Define feature and rules');self.workspace.addTab(preview,'Causal preview and traces')
        actions=QHBoxLayout()
        self.run_button=QPushButton('Compute preview');primary(self.run_button);self.run_button.clicked.connect(lambda:self.attempt(self.compute));actions.addWidget(self.run_button)
        self.cancel=QPushButton('Cancel');self.cancel.setEnabled(False);self.cancel.clicked.connect(self.cancel_work);actions.addWidget(self.cancel)
        tools=QHBoxLayout()
        for label,fn in [('Save rules',self.save),('Import rules...',self.import_schema)]:
            button=QPushButton(label);button.clicked.connect(lambda checked=False,action=fn:self.attempt(action));tools.addWidget(button)
        self.rule_options.body.addLayout(tools)
        self.export_button=QPushButton('Export preview...');self.export_button.clicked.connect(lambda:self.attempt(self.export));actions.addWidget(self.export_button)
        self.export_button.setEnabled(False);self.export_button.setToolTip('Compute a preview before exporting its values, definitions and plot.')
        layout.insertLayout(1,actions);self.status=QLabel('No computed signals. Undefined inputs remain unknown; conflicts default to ambiguous/no trade.');self.status.setWordWrap(True);layout.addWidget(self.status)
        self.setToolTip('Operators: '+', '.join(FUNCTION_ARITY)+'; strict missing propagation. All lags are past-only; rolling std uses ddof=0; slope/divergence use trailing OLS.')
        self.run_button.setEnabled(False);self.apply_template_button.setEnabled(False)
        self.feature.textChanged.connect(self.mark_stale)
        self.long.changed.connect(self.mark_stale);self.short.changed.connect(self.mark_stale)
        self.mode.currentTextChanged.connect(self.mark_stale);self.conflicts.currentTextChanged.connect(self.mark_stale)
        for field in [self.mode,self.conflicts]:field.currentTextChanged.connect(lambda *_:self.rule_options.toggle.setText(f'Rule behavior and saved definitions ({self.mode.currentText()}; conflicts: {self.conflicts.currentText()})'))

    def attempt(self,fn):
        try:fn()
        except Exception as error:self.status.setText('Could not apply rule: '+str(error))

    def set_dataset(self,dataset):
        if self.worker and self.worker.isRunning():self.cancel_work();return
        if self.dataset and self.dataset.dataset_id==dataset.dataset_id:return
        self.dataset=dataset;self.result=None
        self.export_button.setEnabled(False)
        self.run_button.setEnabled(True);self.apply_template_button.setEnabled(True)
        self.context.setText(analysis_context(dataset)+f" | {len(dataset.buffer_columns)} output(s)")
        self.context.setToolTip(f"Configuration: {dataset.configuration_id} | {dataset.manifest['clock_semantics']}")
        if dataset.buffer_definitions:
            units='source bars before alignment' if dataset.manifest.get('dataset_format')=='causal_alignment' else 'bars'
            delays=', '.join(f"buffer_{b['index']}: {b['availability_lag_bars']} {units}" for b in dataset.manifest['indicator']['buffers'])
            self.context.setText(self.context.text()+' | causal availability lags: '+delays)
        self.feature.setText(dataset.buffer_columns[0])
        for builder in (self.long,self.short):
            builder.columns=set(dataset.bars.columns);builder.left.setText(dataset.buffer_columns[0]);builder.set_node({'op':'const','value':False})
        self.reload_saved();self.chart.frame=None;self.chart.update();self.table.setRowCount(0);self.inspector.clear();self.trace.clear()
        self.status.setText('New dataset loaded. Compute a preview for these settings.')

    def apply_template(self):
        if self.dataset is None:raise ValueError('Load a dataset first')
        column=self.dataset.buffer_columns[0];expression=column if self.template.currentData()=='sign' else f'change({column},1)'
        self.feature.setText(expression)
        for builder,operator in [(self.long,'>'),(self.short,'<')]:
            builder.set_node(compile_expression(f'({expression}) {operator} 0',set(self.dataset.bars.columns)))
            builder.tabs.setCurrentIndex(0)
        self.mode.setCurrentText('state');self.conflicts.setCurrentText('ambiguous')
        self.status.setText('Template applied to the first buffer. Review both conditions, then Compute preview. Previous computed results remain unchanged.')

    def mark_stale(self,*_):
        if not self.result:return
        try:current=self.definitions()==self.computed_definitions
        except ValueError:current=False
        if not current:
            self.status.setText('Settings changed. Chart and exports retain the last successful computed schemas; compute again to update the preview.')

    def definitions(self):
        if self.dataset is None:raise ValueError('Load a dataset first')
        feature=FeatureDefinition.from_expression(self.dataset.configuration_id,compile_expression(self.feature.text(),self.dataset.bars.columns))
        signal=SignalDefinition.from_expressions(self.dataset.configuration_id,self.long.node(),self.short.node(),self.mode.currentText(),self.conflicts.currentText())
        return feature,signal

    def compute(self):
        if self.worker and self.worker.isRunning():return
        feature,signal=self.definitions();self.pending_definitions=(feature,signal)
        self.run_button.setEnabled(False);self.cancel.setEnabled(True);self.status.setText('Computing causal rules and exact intermediate traces...')
        self.worker=SignalWorker(self.dataset,feature,signal,self);self.worker.completed.connect(self.show_result);self.worker.failed.connect(self.show_failure)
        self.worker.finished.connect(lambda:(self.run_button.setEnabled(True),self.cancel.setEnabled(False)));self.worker.start()

    def cancel_work(self):
        if self.worker and self.worker.isRunning():self.worker.requestInterruption()

    def show_result(self,result):
        self.computed_definitions=self.pending_definitions
        self.result=result;frame,summary=result
        self.export_button.setEnabled(True)
        self.trace.blockSignals(True);self.trace.clear();self.trace.addItem('Feature value','feature_value')
        for name in ['long_state','short_state','long_rule','short_rule','signal_action']:self.trace.addItem(name,name)
        for key,node in summary['node_traces'].items():self.trace.addItem(expression_text(node),key)
        self.trace.blockSignals(False);self.change_trace()
        columns=['bar_open_timestamp','feature_value','long_rule','short_rule','signal_action','signal_ambiguous','signal_eligible']
        self.table.setColumnCount(len(columns));self.table.setHorizontalHeaderLabels(columns);self.table.setRowCount(min(500,len(frame)))
        for i,(_,row) in enumerate(frame.iloc[:500].iterrows()):
            for j,name in enumerate(columns):
                value=row[name];item=QTableWidgetItem('N/A' if pd.isna(value) else str(value));item.setFlags(item.flags()&~Qt.ItemIsEditable);self.table.setItem(i,j,item)
        self.table.resizeColumnsToContents();self.workspace.setCurrentIndex(1)
        self.status.setText(f"{summary['mode']}: eligible {summary['n_eligible']}, long {summary['n_long']}, short {summary['n_short']}, neutral {summary['n_neutral']}, ambiguous {summary['n_ambiguous']}, unknown {summary['n_missing']}. Warmup excluded. First 500 table rows; chart/inspection/export use full values. No inference or trading.")
        self.inspect(max(0,len(frame)-1))
        self.mark_stale()
        self.preview_ready.emit((frame,{**summary,'feature_definition':self.computed_definitions[0].to_dict(),
            'signal_definition':self.computed_definitions[1].to_dict()}))

    def show_failure(self,message):
        self.status.setText('Preview failed: '+message+('. Last successful preview and its original schemas are retained.' if self.result else ''))

    def change_trace(self,*_):
        if self.result and self.trace.currentData():self.chart.set_series(self.result[0],self.trace.currentData(),self.trace.currentText())

    def inspect(self,row,*_):
        if not self.result or not 0<=row<len(self.result[0]):return
        values=self.result[0].iloc[row].to_dict()
        self.inspector.setPlainText(json.dumps({key:None if pd.isna(value) else value for key,value in values.items()},indent=2,default=str))

    def reload_saved(self):
        self.saved_feature.clear();self.saved_signal.clear()
        if self.dataset:
            store=LibraryStore(self.database)
            for kind,combo in [('feature',self.saved_feature),('signal',self.saved_signal)]:
                for row in store.research_definitions(kind,self.dataset.configuration_id):combo.addItem(row['alias'],row['document'])

    def save(self):
        feature,signal=self.definitions();store=LibraryStore(self.database)
        store.save_research_definition('feature',feature.to_dict(),self.alias.text())
        store.save_research_definition('signal',signal.to_dict(),self.alias.text())
        self.reload_saved();self.status.setText('Saved immutable feature/signal schemas for this configuration; other versions remain retained.')

    def load_saved(self):
        feature=self.saved_feature.currentData();signal=self.saved_signal.currentData()
        if not feature or not signal:raise ValueError('Choose saved feature and signal aliases')
        self.apply_schema({'schema_version':1,'feature':feature,'signal':signal})

    def apply_schema(self,value):
        if self.dataset is None:raise ValueError('Load a matching dataset first')
        feature,signal=definitions_from_schema(value)
        if feature.configuration_id!=self.dataset.configuration_id or signal.configuration_id!=self.dataset.configuration_id:raise ValueError('Schema belongs to another indicator configuration')
        self.feature.setText(expression_text(json.loads(feature.expression_json)))
        self.long.set_node(json.loads(signal.long_json));self.short.set_node(json.loads(signal.short_json))
        self.mode.setCurrentText(signal.mode);self.conflicts.setCurrentText(signal.conflict_policy)

    def import_schema(self):
        path,_=QFileDialog.getOpenFileName(self,'Import one-configuration feature/signal schema',filter='JSON (*.json)')
        if path:self.apply_schema(json.loads(Path(path).read_text(encoding='utf-8')))

    def export(self):
        if not self.result:raise ValueError('Compute a preview before exporting')
        path=QFileDialog.getExistingDirectory(self,'Choose parent directory for a new immutable result export')
        if not path:return
        self.export_to(Path(path)/('signals-'+self.computed_definitions[1].signal_id[:16]))

    def export_to(self,path):
        if not self.result:raise ValueError('Compute a preview first')
        self.workspace.setCurrentIndex(1)
        from PySide6.QtWidgets import QApplication
        QApplication.processEvents()
        if self.chart.width()<10 or self.chart.height()<10:raise ValueError('Open the preview tab before exporting its plot')
        path=Path(path);path.mkdir(parents=True,exist_ok=False)
        feature,signal=self.computed_definitions
        (path/'schemas.json').write_bytes(canonical_json({'schema_version':1,'feature':feature.to_dict(),'signal':signal.to_dict()}))
        self.result[0].to_parquet(path/'traces.parquet',index=False)
        (path/'summary.json').write_bytes(canonical_json(self.result[1]))
        if not self.chart.grab().save(str(path/'preview.png')):raise RuntimeError('Plot export failed')
        from .domain import digest
        members={name:digest((path/name).read_bytes()) for name in ('schemas.json','traces.parquet','summary.json','preview.png')}
        (path/'COMPLETE').write_bytes(canonical_json({'members':members,'dataset_id':self.dataset.dataset_id}))
        self.status.setText('Exported exact traces, schemas, summary and current plot to '+str(path))
