"""First research-only fixed-horizon execution workspace."""
from pathlib import Path
import uuid

import pandas as pd
from PySide6.QtCore import QThread,Signal
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,QLineEdit,
    QSpinBox,QDoubleSpinBox,QPushButton,QCheckBox,QTableWidget,QTableWidgetItem,QTabWidget,QFileDialog,QProgressBar,QComboBox)

from .profitability import ContractAssumptions,CostAssumptions,ExecutionSpec,registered_execution,export_execution
from .ui import CollapsibleSection,primary,analysis_context


class ExecutionWorker(QThread):
    completed=Signal(object);failed=Signal(str);progress=Signal(int,int);audit_changed=Signal()
    def __init__(self,dataset,signals,spec,audit_path,parent=None):
        super().__init__(parent);self.values=(dataset,signals,spec,audit_path)
    def run(self):
        dataset,signals,spec,path=self.values
        try:
            self.completed.emit(registered_execution(dataset,signals,spec,path,cancelled=self.isInterruptionRequested,
                progress=lambda done,total:self.progress.emit(done,total),audit_changed=self.audit_changed.emit))
        except Exception as error:self.failed.emit(str(error))


class ContractWorker(QThread):
    completed=Signal(object);failed=Signal(str)
    def __init__(self,terminal,symbol,parent=None):super().__init__(parent);self.values=(terminal,symbol)
    def run(self):
        from .profitability_contracts import read_contract_snapshot
        terminal,symbol=self.values
        try:self.completed.emit(read_contract_snapshot(terminal['executable'],terminal['data_path'],symbol))
        except Exception as error:self.failed.emit(str(error))


class ProfitabilityPage(QWidget):
    audit_changed=Signal()
    def __init__(self,audit_path,parent=None,*,terminal_provider=lambda:None):
        super().__init__(parent);self.audit_path=Path(audit_path);self.dataset=None;self.signals=None;self.worker=None;self.result=None;self.revision=0
        self.figure=None;self.canvas=None
        self.terminal_provider=terminal_provider;self.contract_worker=None;self.contract_snapshot=None
        layout=QVBoxLayout(self);actions=QHBoxLayout()
        self.run=QPushButton('Simulate trades');primary(self.run);self.run.clicked.connect(self.compute);self.run.setEnabled(False);actions.addWidget(self.run)
        self.cancel=QPushButton('Cancel');self.cancel.setEnabled(False);self.cancel.clicked.connect(self.cancel_work);actions.addWidget(self.cancel)
        self.export=QPushButton('Export simulation');self.export.setEnabled(False);self.export.clicked.connect(self.choose_export);actions.addWidget(self.export);layout.addLayout(actions)
        self.context=QLabel('Load a dataset and preview signals first.');self.context.setWordWrap(True);layout.addWidget(self.context)
        self.contract_button=QPushButton('Load contract details from connected MT5');self.contract_button.clicked.connect(self.load_contract);layout.addWidget(self.contract_button)
        self.settings=CollapsibleSection('Execution and cost assumptions',expanded=True);form=QFormLayout();self.settings.body.addLayout(form);layout.addWidget(self.settings)
        self.horizon=QSpinBox();self.horizon.setRange(1,100000);form.addRow('Hold for actual bars',self.horizon)
        self.lots=QDoubleSpinBox();self.lots.setDecimals(4);self.lots.setRange(.0001,100000);self.lots.setValue(.01);form.addRow('Fixed lots',self.lots)
        self.capital=QDoubleSpinBox();self.capital.setRange(.01,1e12);self.capital.setValue(10000);form.addRow('Starting scenario equity',self.capital)
        self.gross=QCheckBox('Explicit zero-cost gross scenario (actual costs unknown)');form.addRow(self.gross)
        self.contract_details=CollapsibleSection('Contract details and provenance',expanded=False)
        contract_form=QFormLayout();self.contract_details.body.addLayout(contract_form)
        self.fields={}
        for key,label in [('point','Price point size'),('multiplier','Units per lot (linear contract)'),('profit_currency','Profit currency'),('account_currency','Scenario account currency'),
            ('volume_min','Minimum lots'),('volume_max','Maximum lots'),('volume_step','Lot increment'),('spread_points','Constant spread, points'),
            ('slippage_points_per_side','Adverse slippage, points per side'),('commission_account_per_lot_per_side','Commission per lot per side, account currency'),
            ('financing_long_account_per_lot_per_day','Long financing per lot per elapsed day, signed account currency'),
            ('financing_short_account_per_lot_per_day','Short financing per lot per elapsed day, signed account currency')]:
            control=QLineEdit();control.setPlaceholderText('Explicit assumption required');self.fields[key]=control
            (contract_form if key in ('point','multiplier','profit_currency','account_currency','volume_min','volume_max','volume_step') else form).addRow(label,control)
        self.declaration=QLineEdit('User-declared linear-contract and cost scenario; not historically verified')
        self.conversion=QLineEdit();self.conversion.setPlaceholderText('Required only when scenario and profit currencies differ')
        contract_form.addRow('Constant account units per profit-currency unit',self.conversion)
        contract_form.addRow('Assumption source',self.declaration);self.settings.body.addWidget(self.contract_details)
        self.policies=CollapsibleSection('Exits, position sizing and rollover policies',expanded=False);policy_form=QFormLayout();self.policies.body.addLayout(policy_form);self.settings.body.addWidget(self.policies)
        def choices(label,options):
            combo=QComboBox()
            for name,key in options:combo.addItem(name,key)
            policy_form.addRow(label,combo);combo.currentIndexChanged.connect(self.changed);return combo
        self.exit_policy=choices('Horizon exit',[('Next open after holding bars','next_open_after_holding_bars'),('Horizon bar close (approximation)','horizon_bar_close')])
        self.position_policy=choices('Position policy',[('One position at a time','one_position'),('Reverse on opposite signal','reverse'),('Independent hypothetical events (no portfolio equity)','independent')])
        self.sizing=choices('Position size',[('Fixed lots','fixed_lots'),('Fraction of current equity as notional','equity_notional'),('Nominal stop-risk fraction of equity','stop_risk')])
        self.stop=QLineEdit();self.take=QLineEdit()
        for label,control in [('Stop loss, points',self.stop),('Take profit, points',self.take)]:control.setPlaceholderText('No stop/target');control.textChanged.connect(self.changed);policy_form.addRow(label,control)
        self.ambiguity=choices('If both SL and TP are reached',[('Conservative: stop first','stop_first'),('Optimistic sensitivity only: target first','take_first'),('Withhold outcome; require tick ordering','require_ticks')])
        self.equity_fraction=QDoubleSpinBox();self.risk_fraction=QDoubleSpinBox()
        for label,control,value in [('Equity fraction for notional sizing',self.equity_fraction,.1),('Equity fraction for nominal stop risk',self.risk_fraction,.01)]:
            control.setDecimals(5);control.setRange(.00001,1.);control.setValue(value);control.valueChanged.connect(self.changed);policy_form.addRow(label,control)
        self.financing_policy=choices('Financing timing',[('Prorated elapsed source-clock days','elapsed_source_days'),('Declared calendar rollover schedule','calendar_rollover')])
        self.rollover_hour=QSpinBox();self.rollover_hour.setRange(0,23);self.rollover_hour.valueChanged.connect(self.changed);policy_form.addRow('Declared rollover hour, raw source clock',self.rollover_hour)
        self.rollover_weights=QLineEdit('1,1,3,1,1,0,0');self.rollover_weights.textChanged.connect(self.changed);policy_form.addRow('Charged-day weights, Monday through Sunday',self.rollover_weights)
        self.use_swap=QPushButton('Use current point-swap rates as a scenario');self.use_swap.clicked.connect(self.apply_swap_scenario);policy_form.addRow(self.use_swap)
        note=QLabel('Bid-OHLC linear-contract approximation. Gap stops use the first available quote; intrabar exits require an explicit ordering policy. Calendar financing uses your declared source-clock hour/weights, not a verified historical broker schedule. Independent events do not produce tradable portfolio equity. Risk sizing is nominal: gaps and financing can exceed it.');note.setWordWrap(True);form.addRow(note)
        self.progress=QProgressBar();self.progress.hide();layout.addWidget(self.progress)
        self.result_context=QLabel('No simulation calculated.');self.result_context.setWordWrap(True);layout.addWidget(self.result_context)
        self.results=QTabWidget();self.summary_table=QTableWidget();self.trades=QTableWidget();self.events=QTableWidget();self.chart_widget=QWidget();self.chart_layout=QVBoxLayout(self.chart_widget)
        for widget,title in [(self.chart_widget,'Equity and drawdown'),(self.summary_table,'Results'),(self.trades,'Trade log'),(self.events,'Signals and skipped entries')]:self.results.addTab(widget,title)
        layout.addWidget(self.results,1);self.status=QLabel('Costs never silently default to zero. Set assumptions or explicitly choose the gross scenario.');self.status.setWordWrap(True);layout.addWidget(self.status)
        for control in [self.horizon,self.lots,self.capital]:control.valueChanged.connect(self.changed)
        self.gross.toggled.connect(self.changed);self.declaration.textChanged.connect(self.changed)
        self.conversion.textChanged.connect(self.changed)
        for control in self.fields.values():control.textChanged.connect(self.changed)

    def busy(self):return bool(self.worker and self.worker.isRunning() or self.contract_worker and self.contract_worker.isRunning())
    def cancel_work(self):
        if self.worker and self.worker.isRunning():self.worker.requestInterruption()
    def changed(self,*_):
        self.revision+=1
        if self.result is not None:self.status.setText('Setup changed. The displayed simulation retains its original assumptions; run again to update.')
    def set_dataset(self,dataset,*_):
        self.dataset=dataset;self.signals=None;self.revision+=1;self.cancel_work();self.run.setEnabled(False)
        self.context.setText(analysis_context(dataset)+' | Preview signals before simulating.');self.run.setToolTip('Define and preview signals for this dataset first.')
    def set_signals(self,signals):
        trace,summary=signals
        if self.dataset is None or summary['dataset_id']!=self.dataset.dataset_id:return
        self.signals=(trace,summary);self.revision+=1;self.run.setEnabled(not self.busy());self.run.setToolTip('Simulate this previewed signal under explicit execution assumptions.')
        self.context.setText(analysis_context(self.dataset)+' | Signals ready; review execution assumptions.')
    def load_contract(self):
        if self.dataset is None or self.busy():return
        terminal=self.terminal_provider()
        if terminal is None:self.status.setText('Connect to the intended MT5 terminal first. Manual contract scenarios remain available.');return
        revision=self.revision;self.contract_worker=ContractWorker(terminal,self.dataset.manifest['symbol'],self)
        self.contract_worker.completed.connect(lambda value:self.apply_contract(value) if revision==self.revision else self.status.setText('Setup changed; contract snapshot was not applied.'))
        self.contract_worker.failed.connect(lambda text:self.status.setText('Contract details unavailable: '+text))
        self.contract_worker.finished.connect(lambda:(self.contract_button.setEnabled(True),self.run.setEnabled(self.signals is not None)))
        self.contract_button.setEnabled(False);self.run.setEnabled(False);self.status.setText('Reading current symbol details in an isolated read-only process...');self.contract_worker.start()
    def apply_contract(self,value):
        self.contract_snapshot=value
        contract=value['contract']
        for key in ('point','multiplier','profit_currency','account_currency','volume_min','volume_max','volume_step'):self.fields[key].setText(str(contract[key]))
        self.declaration.setText(contract['provenance']);self.status.setText(value['note']+' Enter costs or explicitly choose the gross scenario.')
    def apply_swap_scenario(self):
        try:
            swap=(self.contract_snapshot or {}).get('swap',{})
            if swap.get('mode') not in (0,1):raise ValueError('This swap unit is not automatically supported. Enter explicit signed account-currency rates; no zero was assumed.')
            contract=self.contract_specification()
            long=short=0.
            if swap['mode']==1:
                long=float(swap['long'])*contract.point*contract.multiplier*contract.fx
                short=float(swap['short'])*contract.point*contract.multiplier*contract.fx
            self.fields['financing_long_account_per_lot_per_day'].setText(format(long,'.17g'))
            self.fields['financing_short_account_per_lot_per_day'].setText(format(short,'.17g'))
            self.financing_policy.setCurrentIndex(self.financing_policy.findData('calendar_rollover'))
            self.declaration.setText(self.declaration.text()+'; current swap cash-rate scenario, not historical financing evidence')
            self.status.setText('Current rates loaded. Verify the source-clock rollover hour and all seven weekday weights; broker triple-day enum (Sunday=0): '+str(swap.get('triple_day_sunday_zero'))+'. No historical schedule was inferred.')
        except (ValueError,TypeError) as error:self.status.setText('Swap scenario unavailable: '+str(error))
    def contract_specification(self):
        value=lambda key:float(self.fields[key].text())
        return ContractAssumptions(self.dataset.manifest['symbol'],value('point'),value('multiplier'),self.fields['profit_currency'].text().strip(),
            self.fields['account_currency'].text().strip(),value('volume_min'),value('volume_max'),value('volume_step'),self.declaration.text(),
            conversion_rate=float(self.conversion.text()) if self.conversion.text().strip() else None,
            conversion_assumption='User-declared constant FX scenario; not historical FX evidence' if self.conversion.text().strip() else '')
    def specification(self):
        value=lambda key:float(self.fields[key].text())
        contract=self.contract_specification()
        costs=CostAssumptions.gross_only() if self.gross.isChecked() else CostAssumptions(**{k:value(k) for k in ('spread_points','slippage_points_per_side',
            'commission_account_per_lot_per_side','financing_long_account_per_lot_per_day','financing_short_account_per_lot_per_day')},declaration=self.declaration.text(),
            financing_policy=self.financing_policy.currentData(),rollover_hour=self.rollover_hour.value(),rollover_weekday_weights=tuple(float(v.strip()) for v in self.rollover_weights.text().split(',')))
        return ExecutionSpec(contract,costs,self.horizon.value(),self.lots.value(),self.capital.value(),
            overlap_policy=self.position_policy.currentData(),exit_policy=self.exit_policy.currentData(),
            stop_loss_points=float(self.stop.text()) if self.stop.text().strip() else None,take_profit_points=float(self.take.text()) if self.take.text().strip() else None,
            ambiguous_exit_policy=self.ambiguity.currentData(),sizing_policy=self.sizing.currentData(),
            equity_fraction=self.equity_fraction.value(),risk_fraction=self.risk_fraction.value())
    def compute(self):
        if self.dataset is None or self.signals is None or self.busy():return
        try:
            spec=self.specification();revision=self.revision
            self.worker=ExecutionWorker(self.dataset,self.signals,spec,self.audit_path,self)
            self.worker.completed.connect(lambda result:self.show_result(result) if revision==self.revision else self.status.setText('Setup changed during simulation; attempt retained in history. Run again for this setup.'))
            self.worker.failed.connect(lambda text:self.status.setText('Simulation failed: '+text))
            self.worker.progress.connect(lambda done,total:self.progress.setValue(int(100*done/max(1,total))))
            self.worker.audit_changed.connect(self.audit_changed);self.worker.finished.connect(lambda:(self.run.setEnabled(self.signals is not None),self.cancel.setEnabled(False),self.progress.hide()))
            self.run.setEnabled(False);self.cancel.setEnabled(True);self.progress.setValue(0);self.progress.show();self.status.setText('Recording scenario and simulating chronological fills...');self.worker.start()
        except (ValueError,TypeError) as error:self.status.setText('Review assumptions: '+str(error))
    @staticmethod
    def fill(table,frame):
        preview=frame.head(500);table.setRowCount(len(preview));table.setColumnCount(len(preview.columns));table.setHorizontalHeaderLabels([str(c).replace('_',' ') for c in preview.columns])
        for row,values in enumerate(preview.itertuples(index=False,name=None)):
            for column,value in enumerate(values):table.setItem(row,column,QTableWidgetItem('N/A' if pd.isna(value) else str(value)))
        table.resizeColumnsToContents()
    def show_result(self,result):
        self.result=result;self.export.setEnabled(True);self.settings.setExpanded(False);s=result['summary'];m=result['metadata'];costs=m['specification']['costs']
        self.result_context.setText(f"{m['specification']['contract']['symbol']} | {s['closed_trades']} closed, {s['open_trades']} open, {s.get('unresolved_trades',0)} unresolved | "+('Explicit zero-cost gross scenario' if costs['mode']=='explicit_zero_cost_gross' else 'Declared cost scenario')+' | OHLC approximation; not broker/tick validation')
        self.fill(self.summary_table,pd.DataFrame([{'metric':key,'value':value} for key,value in s.items()]));self.fill(self.trades,result['trades']);self.fill(self.events,result['events'])
        if self.figure is None:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg,NavigationToolbar2QT
            self.figure=Figure(layout='constrained');self.canvas=FigureCanvasQTAgg(self.figure);self.canvas.setMinimumSize(320,280);self.chart_layout.addWidget(NavigationToolbar2QT(self.canvas,self));self.chart_layout.addWidget(self.canvas)
        self.figure.clear();curve=result['equity']
        if m.get('portfolio_curve',True):
            top,bottom=self.figure.subplots(2,1,sharex=True);top.plot(curve.index,curve.liquidation_equity);top.set_ylabel('Liquidation equity');bottom.plot(curve.index,curve.drawdown_pct);bottom.set_ylabel('Drawdown %');bottom.set_xlabel('Actual successive bars; source clock')
        else:
            top,bottom=self.figure.subplots(2,1);top.plot(curve.index,curve.hypothetical_pnl_sum);top.set_ylabel('Event PnL sum');top.set_title('Independent events: not tradable portfolio equity')
            net=result['trades'].net_pnl.dropna()
            if len(net):bottom.hist(net,bins=min(30,max(5,int(len(net)**.5))))
            bottom.set_xlabel('Closed-event PnL, scenario currency');bottom.set_ylabel('Count')
        self.canvas.draw_idle()
        self.status.setText('Independent event results; no tradable portfolio equity/drawdown or annualized risk is produced.' if not m.get('portfolio_curve',True) else
            'Intrabar outcomes unresolved; full portfolio equity is withheld until an ordering policy or verified ticks resolve them.' if s.get('unresolved_trades',0) else
            'Simulation complete. Drawdown uses bar-close liquidation marks; no annualized risk or profitability significance is claimed.')
    def export_to(self,path):
        if self.result is None:raise ValueError('Run a simulation first')
        export_execution(self.result,path)
    def choose_export(self):
        selected=QFileDialog.getExistingDirectory(self,'Choose parent folder for a new simulation export')
        if selected:
            try:self.export_to(Path(selected)/('simulation-'+uuid.uuid4().hex));self.status.setText('Simulation exported with assumptions, trade log, equity and checksums.')
            except Exception as error:self.status.setText('Export failed: '+str(error))
