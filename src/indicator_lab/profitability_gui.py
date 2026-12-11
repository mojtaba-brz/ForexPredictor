"""First research-only fixed-horizon execution workspace."""
from pathlib import Path
import uuid

import pandas as pd
from PySide6.QtCore import QThread,Signal
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QLabel,QLineEdit,
    QSpinBox,QDoubleSpinBox,QPushButton,QCheckBox,QTableWidget,QTableWidgetItem,QTabWidget,QFileDialog,QProgressBar,QComboBox)

from .profitability import ContractAssumptions,CostAssumptions,ExecutionSpec,registered_execution,export_execution
from .ui import CollapsibleSection,primary,analysis_context
from .profitability_research import ProfitResearchSpec,research_execution,export_profit_research
from .statistics import ReliabilitySpec
from .storage import Dataset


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


class FXWorker(QThread):
    completed=Signal(object);failed=Signal(str)
    def __init__(self,terminal,dataset,from_currency,to_currency,parent=None,symbol=None):
        super().__init__(parent);self.values=(terminal,dataset,from_currency,to_currency,symbol);self.source=None
    def run(self):
        from .profitability_contracts import read_fx_subprocess
        from .fx_rates import ValuationQuoteCollector
        from .fx_history import history_bounds,history_chunks
        terminal,dataset,from_currency,to_currency,chosen=self.values
        try:
            if dataset.manifest.get('provenance',{}).get('utc_mapping_verified') is not True:
                raise ValueError('Historical FX requires verified UTC alignment for this dataset')
            matches=read_fx_subprocess(terminal['executable'],terminal['data_path'],from_currency=from_currency,to_currency=to_currency)['symbols']
            if chosen and chosen not in matches:raise ValueError('Selected FX symbol does not match the declared currencies')
            if not chosen and len(matches)!=1:raise ValueError('Historical FX requires one matching broker symbol; found '+(', '.join(matches[:10]) if matches else 'none')+'. Enter the exact symbol.')
            symbol=chosen or matches[0]
            start,end=history_bounds(dataset.bars,86400)
            manifest=dataset.manifest
            collector=None;snapshot=None
            for cursor,stop,part in history_chunks(terminal['executable'],terminal['data_path'],symbol,start,end,
                                                   cancelled=self.isInterruptionRequested):
                if part.get('symbol')!=symbol:raise ValueError('FX symbol identity changed during retrieval')
                if {part['base_currency'],part['quote_currency']}!={from_currency,to_currency}:raise ValueError('FX symbol metadata no longer matches the declared currencies')
                if snapshot is not None and (part['base_currency'],part['quote_currency'])!=(snapshot['base_currency'],snapshot['quote_currency']):raise ValueError('FX symbol metadata changed during retrieval')
                if collector is None:
                    collector=ValuationQuoteCollector(pd.concat([dataset.bars.bar_open_timestamp,dataset.bars.decision_timestamp]),
                        base_currency=part['base_currency'],quote_currency=part['quote_currency'],source_id=manifest['source_id']+':'+symbol,
                        clock_semantics=manifest['clock_semantics'],max_age_seconds=86400)
                snapshot=part
                ticks=pd.DataFrame(part['ticks'])
                if len(ticks) and ('time' not in ticks or not ticks.time.between(cursor,stop).all()):
                    raise ValueError('FX tick result lies outside its requested interval')
                collector.add(stop,ticks)
            quotes=collector.finish()
            from .fx_history import FXHistorySource
            self.source=FXHistorySource(str(terminal['executable']),str(terminal['data_path']),symbol,
                quotes.base_currency,quotes.quote_currency,quotes.clock_semantics,quotes.max_age_seconds)
            self.completed.emit(quotes)
        except Exception as error:self.failed.emit(str(error))


class MappedFXWorker(QThread):
    completed=Signal(object);failed=Signal(str)
    def __init__(self,path,dataset,currencies,evidence_folder,parent=None):
        super().__init__(parent);self.values=(path,dataset,currencies,evidence_folder);self.source=None
    def run(self):
        from .mapped_fx import load_mapped_fx,retain_mapped_evidence
        path,dataset,currencies,folder=self.values
        try:
            quotes,receipt,document=load_mapped_fx(path,dataset,cancelled=self.isInterruptionRequested)
            if {quotes.base_currency,quotes.quote_currency}!=set(currencies):
                raise ValueError('Mapped FX currencies do not match the execution scenario')
            if self.isInterruptionRequested():raise RuntimeError('Mapped FX cancelled')
            retained=retain_mapped_evidence(folder,receipt,document)
            self.completed.emit((quotes,str(retained)))
        except Exception as error:self.failed.emit(str(error))


class ProfitResearchWorker(QThread):
    completed=Signal(object);failed=Signal(str);progress=Signal(int,int);audit_changed=Signal()
    def __init__(self,base,plan,path,parent=None):super().__init__(parent);self.values=(base,plan,path)
    def run(self):
        base,plan,path=self.values;metadata=base['metadata']
        dataset=Dataset(base['input_bars'],metadata['source_manifest'],{},metadata['dataset_id'])
        try:self.completed.emit(research_execution(dataset,(base['input_signals'],metadata['signals']),ExecutionSpec.from_dict(metadata['specification']),plan,path,
            base=base,cancelled=self.isInterruptionRequested,progress=lambda done,total:self.progress.emit(done,total),audit_changed=self.audit_changed.emit))
        except Exception as error:self.failed.emit(str(error))


class ProfitabilityPage(QWidget):
    audit_changed=Signal()
    def __init__(self,audit_path,parent=None,*,terminal_provider=lambda:None):
        super().__init__(parent);self.audit_path=Path(audit_path);self.dataset=None;self.signals=None;self.worker=None;self.result=None;self.revision=0
        self.figure=None;self.canvas=None
        self.research_worker=None;self.research_result=None;self.cost_figure=None;self.cost_canvas=None
        self.terminal_provider=terminal_provider;self.contract_worker=None;self.contract_snapshot=None;self.fx_worker=None;self.fx_quotes=None;self.fx_source=None
        layout=QVBoxLayout(self);actions=QHBoxLayout()
        self.run=QPushButton('Simulate trades');primary(self.run);self.run.clicked.connect(self.compute);self.run.setEnabled(False);actions.addWidget(self.run)
        self.cancel=QPushButton('Cancel');self.cancel.setEnabled(False);self.cancel.clicked.connect(self.cancel_work);actions.addWidget(self.cancel)
        self.export=QPushButton('Export simulation');self.export.setEnabled(False);self.export.clicked.connect(self.choose_export);actions.addWidget(self.export);layout.addLayout(actions)
        self.research_button=QPushButton('Compare costs and benchmark');self.research_button.setEnabled(False);self.research_button.clicked.connect(self.research);actions.addWidget(self.research_button)
        self.context=QLabel('Load a dataset and preview signals first.');self.context.setWordWrap(True);layout.addWidget(self.context)
        self.contract_button=QPushButton('Load contract details from connected MT5');self.contract_button.clicked.connect(self.load_contract);layout.addWidget(self.contract_button)
        self.fx_button=QPushButton('Load historical currency conversion from MT5');self.fx_button.clicked.connect(self.load_fx);layout.addWidget(self.fx_button)
        self.fx_button.setToolTip('Requires verified UTC alignment. Uses available bid/ask quotes with a one-day maximum age; unknown intrabar exits use the quote available at the bar open.')
        self.mapped_fx_button=QPushButton('Import declared-clock FX scenario...');self.mapped_fx_button.clicked.connect(self.import_mapped_fx);layout.addWidget(self.mapped_fx_button)
        self.mapped_fx_button.setToolTip('Use independently declared clock maps and supplied historical ticks for exploratory scenarios only. No native UTC verification or frozen final source.')
        self.fx_symbol=QLineEdit();self.fx_symbol.setPlaceholderText('FX symbol (optional; automatic when unique)');layout.addWidget(self.fx_symbol)
        self.fx_symbol.textChanged.connect(self.changed);self.fx_symbol.textChanged.connect(self.clear_fx)
        self.clear_fx_button=QPushButton('Use constant currency conversion instead');self.clear_fx_button.clicked.connect(self.clear_fx);layout.addWidget(self.clear_fx_button)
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
        self.research_settings=CollapsibleSection('Cost comparisons and uncertainty',expanded=False);research_form=QFormLayout();self.research_settings.body.addLayout(research_form);layout.addWidget(self.research_settings)
        self.cost_grid_mode=QComboBox();self.cost_grid_mode.addItem('Additional spread points','add_spread_points');self.cost_grid_mode.addItem('Multiplier of entered costs and carry','multiplier');research_form.addRow('Cost-grid units',self.cost_grid_mode)
        self.cost_factors=QLineEdit('0,5,10,20,40');research_form.addRow('Grid values in the selected units',self.cost_factors)
        self.benchmark=QComboBox()
        for label,key in [('Buy on the same signal dates','long_opportunities'),('Sell on the same signal dates','short_opportunities'),('Zero-return cash scenario','cash_zero')]:self.benchmark.addItem(label,key)
        research_form.addRow('Matched benchmark',self.benchmark)
        self.confidence=QComboBox()
        for value in (.9,.95,.99):self.confidence.addItem(f'{value:.0%}',value)
        self.confidence.setCurrentIndex(1);research_form.addRow('Pointwise confidence',self.confidence)
        self.research_correction=QComboBox()
        for label,key in [('BY, conservative dependence correction','fdr_by'),('BH, assumes suitable dependence','fdr_bh'),('Holm, family-wise control','holm')]:self.research_correction.addItem(label,key)
        research_form.addRow('Two primary mean tests',self.research_correction)
        self.research_alpha=QDoubleSpinBox();self.research_alpha.setDecimals(3);self.research_alpha.setRange(.001,.5);self.research_alpha.setValue(.05);research_form.addRow('Hypothesis alpha',self.research_alpha)
        self.replicates=QSpinBox();self.replicates.setRange(99,10000);self.replicates.setValue(499);research_form.addRow('Block replicates',self.replicates)
        self.hac=QSpinBox();self.hac.setRange(0,100000);self.hac.setValue(12);research_form.addRow('HAC lags, actual bars',self.hac)
        self.blocks=QLineEdit('20,40');research_form.addRow('Block lengths, actual bars',self.blocks)
        self.support=QSpinBox();self.support.setRange(2,100000);self.support.setValue(20);research_form.addRow('Minimum support',self.support)
        self.minimum_blocks=QSpinBox();self.minimum_blocks.setRange(2,100);self.minimum_blocks.setValue(5);research_form.addRow('Minimum informative blocks',self.minimum_blocks)
        self.seed=QLineEdit('37129');research_form.addRow('Reproducible seed',self.seed)
        self.periods=QLineEdit();self.periods.setPlaceholderText('Optional; only for equally spaced positive portfolio marks');research_form.addRow('Declared periods per year',self.periods)
        self.risk_free=QDoubleSpinBox();self.risk_free.setDecimals(3);self.risk_free.setRange(-99.9,1000);self.risk_free.setSuffix('%');research_form.addRow('Annual reference return',self.risk_free)
        research_note=QLabel('Exploratory research of the displayed simulation. Cost grids do not remove search multiplicity; only the two base-scenario HAC mean tests form this correction family. Blocks preserve chronology/masks; they do not replay/refit the strategy. Fresh final validation is a separate reserved operation.');research_note.setWordWrap(True);research_form.addRow(research_note)
        self.progress=QProgressBar();self.progress.hide();layout.addWidget(self.progress)
        self.result_context=QLabel('No simulation calculated.');self.result_context.setWordWrap(True);layout.addWidget(self.result_context)
        self.results=QTabWidget();self.summary_table=QTableWidget();self.trades=QTableWidget();self.events=QTableWidget();self.chart_widget=QWidget();self.chart_layout=QVBoxLayout(self.chart_widget)
        for widget,title in [(self.chart_widget,'Equity and drawdown'),(self.summary_table,'Results'),(self.trades,'Trade log'),(self.events,'Signals and skipped entries')]:self.results.addTab(widget,title)
        self.cost_chart=QWidget();self.cost_chart_layout=QVBoxLayout(self.cost_chart)
        self.scenarios_table=QTableWidget();self.benchmark_table=QTableWidget();self.uncertainty_table=QTableWidget();self.risk_table=QTableWidget()
        for widget,title in [(self.cost_chart,'Cost response'),(self.scenarios_table,'Cost scenarios'),(self.benchmark_table,'Benchmark'),(self.uncertainty_table,'Uncertainty'),(self.risk_table,'Risk and fee allowance')]:self.results.addTab(widget,title)
        self.research_tabs=(self.cost_chart,self.scenarios_table,self.benchmark_table,self.uncertainty_table,self.risk_table)
        for widget in self.research_tabs:self.results.setTabEnabled(self.results.indexOf(widget),False)
        layout.addWidget(self.results,1);self.status=QLabel('Costs never silently default to zero. Set assumptions or explicitly choose the gross scenario.');self.status.setWordWrap(True);layout.addWidget(self.status)
        for control in [self.horizon,self.lots,self.capital]:control.valueChanged.connect(self.changed)
        self.gross.toggled.connect(self.changed);self.declaration.textChanged.connect(self.changed)
        self.conversion.textChanged.connect(self.changed)
        for control in self.fields.values():control.textChanged.connect(self.changed)
        for key in ('profit_currency','account_currency'):self.fields[key].textChanged.connect(self.clear_fx)
        for control in (self.cost_factors,self.blocks,self.seed,self.periods):control.textChanged.connect(self.changed)
        for control in (self.replicates,self.hac,self.support,self.minimum_blocks,self.research_alpha,self.risk_free):control.valueChanged.connect(self.changed)
        for control in (self.benchmark,self.confidence,self.research_correction,self.cost_grid_mode):control.currentIndexChanged.connect(self.changed)

    def busy(self):return bool(self.worker and self.worker.isRunning() or self.contract_worker and self.contract_worker.isRunning() or self.research_worker and self.research_worker.isRunning() or self.fx_worker and self.fx_worker.isRunning())
    def cancel_work(self):
        if self.worker and self.worker.isRunning():self.worker.requestInterruption()
        if self.research_worker and self.research_worker.isRunning():self.research_worker.requestInterruption()
        if self.fx_worker and self.fx_worker.isRunning():self.fx_worker.requestInterruption()
    def changed(self,*_):
        self.revision+=1
        if self.result is not None:self.status.setText('Setup changed. The displayed simulation retains its original assumptions; run again to update.')
    def clear_fx(self,*_):
        had_quotes=self.fx_quotes is not None;self.fx_quotes=None;self.fx_source=None;self.revision+=1
        if had_quotes:self.status.setText('Historical FX cleared. Enter an explicit constant conversion rate if currencies differ.')
    def set_dataset(self,dataset,*_):
        self.dataset=dataset;self.signals=None;self.fx_quotes=None;self.fx_source=None;self.revision+=1;self.cancel_work();self.run.setEnabled(False)
        self.context.setText(analysis_context(dataset)+' | Preview signals before simulating.');self.run.setToolTip('Define and preview signals for this dataset first.')
        if self.result is not None:self.status.setText('New data selected. The displayed simulation retains its original data and assumptions.')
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
    def load_fx(self):
        if self.dataset is None or self.busy():return
        if self.dataset.manifest.get('provenance',{}).get('utc_mapping_verified') is not True:
            self.status.setText('Historical FX is unavailable: this dataset does not have verified UTC clock alignment. Use an explicit constant conversion scenario.');return
        terminal=self.terminal_provider()
        if terminal is None:self.status.setText('Connect to the intended MT5 terminal first.');return
        source=self.fields['profit_currency'].text().strip();target=self.fields['account_currency'].text().strip()
        if not source or not target or source==target:self.status.setText('Choose different profit and account currencies first.');return
        revision=self.revision;self.fx_worker=FXWorker(terminal,self.dataset,source,target,self,symbol=self.fx_symbol.text().strip() or None)
        self.fx_worker.completed.connect(lambda value:self.apply_fx(value) if revision==self.revision else self.status.setText('Setup changed; FX quotes were not applied.'))
        self.fx_worker.failed.connect(lambda text:self.status.setText('Historical FX unavailable: '+text))
        self.fx_worker.finished.connect(lambda:(self.fx_button.setEnabled(True),self.run.setEnabled(self.signals is not None)))
        self.fx_button.setEnabled(False);self.run.setEnabled(False);self.status.setText('Loading historical FX quotes...');self.fx_worker.start()
    def import_mapped_fx(self):
        if self.dataset is None or self.busy():return
        source=self.fields['profit_currency'].text().strip();target=self.fields['account_currency'].text().strip()
        if not source or not target or source==target:
            self.status.setText('Choose different profit and account currencies first.');return
        path,_=QFileDialog.getOpenFileName(self,'Select declared-clock FX evidence',filter='JSON evidence (*.json)')
        if not path:return
        revision=self.revision
        self.fx_worker=MappedFXWorker(Path(path),self.dataset,(source,target),self.audit_path.parent/'mapped_fx_evidence',self)
        def apply(value):
            if revision!=self.revision:
                self.status.setText('Setup changed; mapped FX evidence retained but quotes not applied.');return
            self.fx_quotes,retained=value;self.fx_source=None
            self.status.setText('Declared-clock FX scenario loaded. Exploratory only; no native UTC or final-validation claim. Evidence: '+retained)
        self.fx_worker.completed.connect(apply)
        self.fx_worker.failed.connect(lambda error:self.status.setText('Mapped FX unavailable: '+error))
        self.fx_worker.finished.connect(lambda:(self.mapped_fx_button.setEnabled(True),self.run.setEnabled(self.signals is not None)))
        self.mapped_fx_button.setEnabled(False);self.run.setEnabled(False);self.status.setText('Checking clock evidence and causal quote coverage...');self.fx_worker.start()
    def apply_fx(self,value):
        self.fx_quotes=value;self.fx_source=self.fx_worker.source;self.status.setText('Historical FX loaded. Quotes are used only when available at each valuation time.')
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
            equity_fraction=self.equity_fraction.value(),risk_fraction=self.risk_fraction.value(),fx_quotes=self.fx_quotes)
    def compute(self):
        if self.dataset is None or self.signals is None or self.busy():return
        try:
            spec=self.specification();revision=self.revision
            self.worker=ExecutionWorker(self.dataset,self.signals,spec,self.audit_path,self)
            self.worker.completed.connect(lambda result:self.show_result(result) if revision==self.revision else self.status.setText('Setup changed during simulation; attempt retained in history. Run again for this setup.'))
            self.worker.failed.connect(lambda text:self.status.setText('Simulation failed: '+text))
            self.worker.progress.connect(lambda done,total:self.progress.setValue(int(100*done/max(1,total))))
            self.worker.audit_changed.connect(self.audit_changed);self.worker.finished.connect(lambda:(self.run.setEnabled(self.signals is not None),self.research_button.setEnabled(self.result is not None),self.cancel.setEnabled(False),self.progress.hide()))
            self.run.setEnabled(False);self.research_button.setEnabled(False);self.cancel.setEnabled(True);self.progress.setValue(0);self.progress.show();self.status.setText('Recording scenario and simulating chronological fills...');self.worker.start()
        except (ValueError,TypeError) as error:self.status.setText('Review assumptions: '+str(error))
    @staticmethod
    def fill(table,frame):
        preview=frame.head(500);table.setEditTriggers(QTableWidget.NoEditTriggers);table.setRowCount(len(preview));table.setColumnCount(len(preview.columns));table.setHorizontalHeaderLabels([str(c).replace('_',' ') for c in preview.columns])
        dates={'entry_timestamp','exit_timestamp','decision_timestamp','bar_open_timestamp','exit_time_lower','exit_time_upper'}
        for index,name in enumerate(preview.columns):table.setColumnHidden(index,name in ('trial_id','simulation_id'))
        for row,values in enumerate(preview.itertuples(index=False,name=None)):
            for column,value in enumerate(values):
                text='N/A' if pd.isna(value) else pd.to_datetime(int(value),unit='s').strftime('%Y-%m-%d %H:%M') if preview.columns[column] in dates else format(value,'.6g') if isinstance(value,float) else str(value)
                item=QTableWidgetItem(text);item.setToolTip(str(value)+(' — source clock, UTC/DST unverified' if preview.columns[column] in dates else ''));table.setItem(row,column,item)
        table.resizeColumnsToContents()
    def show_result(self,result):
        self.result=result;self.research_result=None;self.research_button.setEnabled(True);self.export.setText('Export simulation');self.export.setEnabled(True);self.settings.setExpanded(False);s=result['summary'];m=result['metadata'];costs=m['specification']['costs']
        for widget in self.research_tabs:self.results.setTabEnabled(self.results.indexOf(widget),False)
        self.results.setCurrentWidget(self.chart_widget)
        self.result_context.setText(f"{m['specification']['contract']['symbol']} {m['source_manifest'].get('timeframe','')} | hold up to {m['specification']['horizon']} bars | {s['closed_trades']} closed, {s['open_trades']} open, {s.get('unresolved_trades',0)} unresolved | "+('Explicit zero-cost gross scenario' if costs['mode']=='explicit_zero_cost_gross' else 'Declared cost scenario')+' | OHLC approximation; not broker/tick validation')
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
        if self.research_result is not None:export_profit_research(self.research_result,path)
        else:export_execution(self.result,path)

    def research_plan(self):
        reliability=ReliabilitySpec(confidence=self.confidence.currentData(),alpha=self.research_alpha.value(),correction=self.research_correction.currentData(),
            minimum_support=self.support.value(),minimum_blocks=self.minimum_blocks.value(),hac_lags=self.hac.value(),
            block_lengths=tuple(int(v.strip()) for v in self.blocks.text().split(',')),replicates=self.replicates.value(),seed=int(self.seed.text()))
        return ProfitResearchSpec(reliability,tuple(float(v.strip()) for v in self.cost_factors.text().split(',')),self.benchmark.currentData(),
            float(self.periods.text()) if self.periods.text().strip() else None,self.risk_free.value()/100,self.cost_grid_mode.currentData())
    def research(self):
        if self.result is None or self.busy():return
        try:
            plan=self.research_plan();revision=self.revision;self.research_worker=ProfitResearchWorker(self.result,plan,self.audit_path,self)
            self.research_worker.completed.connect(lambda value:self.show_research(value) if revision==self.revision else self.status.setText('Setup changed; comparison attempt retained in history. Run again to update.'))
            self.research_worker.failed.connect(lambda text:self.status.setText('Profitability research failed: '+text))
            self.research_worker.progress.connect(lambda done,total:self.progress.setValue(int(100*done/max(1,total))))
            self.research_worker.audit_changed.connect(self.audit_changed)
            self.research_worker.finished.connect(lambda:(self.run.setEnabled(self.signals is not None),self.research_button.setEnabled(self.result is not None),self.cancel.setEnabled(False),self.progress.hide()))
            self.run.setEnabled(False);self.research_button.setEnabled(False);self.cancel.setEnabled(True);self.progress.setValue(0);self.progress.show()
            self.status.setText('Recording scenarios; comparing the matched benchmark and joint chronological blocks...');self.research_worker.start()
        except (ValueError,TypeError) as error:self.status.setText('Review research settings: '+str(error))
    def show_research(self,result):
        self.research_result=result;self.export.setText('Export research');self.research_settings.setExpanded(False)
        for widget in self.research_tabs:self.results.setTabEnabled(self.results.indexOf(widget),True)
        self.fill(self.scenarios_table,result['scenarios']);self.fill(self.benchmark_table,pd.DataFrame([{'metric':k,'value':v} for k,v in result['benchmark_summary'].items()]))
        self.fill(self.uncertainty_table,result['intervals'].merge(result['summary'][['trial_id','estimate','n','units','raw_p','adjusted_p']],on='trial_id',how='left'))
        self.fill(self.risk_table,pd.DataFrame([{'metric':k,'value':v} for k,v in {**result['annualized_risk'],**result['break_even']}.items()]))
        if self.cost_figure is None:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg,NavigationToolbar2QT
            self.cost_figure=Figure(layout='constrained');self.cost_canvas=FigureCanvasQTAgg(self.cost_figure);self.cost_canvas.setMinimumSize(320,280)
            self.cost_chart_layout.addWidget(NavigationToolbar2QT(self.cost_canvas,self));self.cost_chart_layout.addWidget(self.cost_canvas)
        self.cost_figure.clear();axis=self.cost_figure.add_subplot(111);cases=result['scenarios'].sort_values('factor')
        axis.plot(cases.factor,cases.net_closed_pnl.astype(float),marker='o');axis.axhline(0,color='#777777',linewidth=.8)
        axis.set_xlabel('Additional spread points' if result['metadata']['specification']['cost_grid_mode']=='add_spread_points' else 'Multiplier of declared costs and carry');axis.set_ylabel('Closed-trade net PnL');axis.set_title('Re-simulated grid; lines are visual guides')
        self.results.setCurrentWidget(self.cost_chart);self.cost_canvas.draw_idle()
        family=result['metadata']['family'];self.status.setText(f"Exploratory research complete: {family['valid']}/{family['planned']} primary HAC tests estimable; {family['method']} within this preview only. Cost grid is descriptive; intervals do not establish market profitability.")
    def choose_export(self):
        selected=QFileDialog.getExistingDirectory(self,'Choose parent folder for a new simulation export')
        if selected:
            try:self.export_to(Path(selected)/('simulation-'+uuid.uuid4().hex));self.status.setText('Simulation exported with assumptions, trade log, equity and checksums.')
            except Exception as error:self.status.setText('Export failed: '+str(error))
