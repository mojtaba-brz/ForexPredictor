"""Reserve unseen data, freeze finalists, and open their final period once."""
import json
import math
from copy import deepcopy
from pathlib import Path

from PySide6.QtCore import QDateTime,QTimeZone,QThread,Signal,Qt
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,QLineEdit,
    QComboBox,QDateTimeEdit,QCheckBox,QSpinBox,QDoubleSpinBox,QListWidget,QListWidgetItem,QTabWidget,
    QPlainTextEdit,QScrollArea,QFileDialog,QMessageBox,QTableWidget,QTableWidgetItem,QAbstractItemView)

from .model_validation import freeze_models,evaluate_models,load_model_result
from .profitability_validation import freeze_profitability,evaluate_profitability,load_profitability_result
from .classification import LogisticSpec
from .normalization import NormalizationSpec
from .ui import CollapsibleSection
from .forecast_inference_gui import ForecastLossPage
from .reliability_gui import ReliabilityPage,LABELS
from .statistics import ReliabilitySpec,NULLS
from .storage import load_bundle
from .targets import TargetPolicy
from .validation import ValidationStore,freeze_family,evaluate_frozen,load_frozen_result


def visible_plan_metadata(entry):
    """Keep raw provenance internally; never display full-period diagnostics pre-open."""
    view=deepcopy(entry);view.pop('plan_json',None);view.pop('frozen_json',None)
    manifest=view.get('plan',{}).get('source_manifest')
    if manifest:
        allowed={'protocol_version','source_id','symbol','timeframe','clock_semantics','snapshot_time','indicator','warmup_rows','row_count','data_sha256','synthetic','extracted_at'}
        safe={key:value for key,value in manifest.items() if key in allowed}
        safe['provenance']={key:value for key,value in manifest.get('provenance',{}).items() if key in ('terminal_id','terminal_build','bridge_version','buffer_alignment','utc_mapping_verified','requested_start','requested_stop')}
        view['plan']['source_manifest']=safe
    return view


class ValidationWorker(QThread):
    completed=Signal(object);failed=Signal(str);progress=Signal(int,int)
    def __init__(self,operation,parent=None):super().__init__(parent);self.operation=operation
    def run(self):
        try:self.completed.emit(self.operation(self))
        except Exception as error:self.failed.emit(str(error))


class FrozenResults(ReliabilityPage):
    def __init__(self,horizons,audit_path,parent=None):
        super().__init__(horizons,audit_path,parent)
        self.workspace.removeTab(0);self.run.hide();self.cancel.hide();self.progress_bar.hide()
        for field in [self.group_choice,self.plot_group]:field.setMinimumContentsLength(12);field.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.notes.setText('This final period is consumed. Adjusted p-values cover only the previously frozen primary family. Other metrics are exploratory. '
            'Approximate intervals do not establish economic usefulness or universal coverage.')

    def result_context(self,metadata):
        source=metadata['source'];target='close-to-close' if source['target']=='close' else 'future candle body'
        return f"{source['cohort']['symbol']} {source['cohort']['timeframe']} | {target} | {metadata['specification']['confidence']:.0%} pointwise confidence | frozen primary family / exploratory diagnostics"

    def plot_caption(self,metric):
        role='Frozen primary hypothesis' if metric in self.result['metadata']['frozen_family']['primary_metrics'] else 'Exploratory diagnostic outside the primary family'
        return role+'; approximate pointwise uncertainty'

    def show_result(self,result):
        super().show_result(result)
        family=result['metadata']['family'];self.context.setText('ONE-TIME FROZEN FINAL RESULT | '+self.context.text())
        self.status.setText(f"Consumed final period. Frozen primary tests: {family['planned']} planned, {family['valid']} estimable, {family['excluded']} unavailable. "+'; '.join(result['metadata']['warnings']))


class FrozenModelResults(ForecastLossPage):
    def __init__(self,horizons,audit_path,parent=None):
        super().__init__(horizons,audit_path,parent)
        self.workspace.removeTab(0);self.run.hide();self.cancel.hide();self.progress_bar.hide()
        self.notes.setText('Final period consumed. Static discovery-fitted models were not refitted. Positive baseline-minus-model loss is better; scoring units are not returns. Approximate intervals retain the documented dependence/calibration limitations.')
    def result_context(self,metadata):
        plan=metadata['plan']
        return f"ONE-TIME FROZEN MODEL FINAL | {plan['market']['symbol']} {plan['timeframe']} | {metadata['specification']['confidence']:.0%} pointwise confidence"
    def show_result(self,result):
        super().show_result(result)
        self.status.setText('Consumed final period. All frozen model/horizon/loss tests are pooled; unavailable tests remain in the family.')
    def export_to(self,path):
        ReliabilityPage.export_to(self,path);path=Path(path)
        from .domain import canonical_json,digest
        marker=json.loads((path/'COMPLETE').read_text())
        for name in ['predictions','model_inputs']:
            self.result[name].to_parquet(path/(name+'.parquet'),index=False);marker['members'][name+'.parquet']=digest((path/(name+'.parquet')).read_bytes())
        (path/'COMPLETE').write_bytes(canonical_json(marker))


class LockedValidationPage(QWidget):
    prefix_requested=Signal(str)
    def __init__(self,horizons,locks_path,audit_path,selections,parent=None):
        super().__init__(parent);self.store=ValidationStore(locks_path);self.get_selections=selections;self.horizons=horizons
        self.worker=None;self.source=None;self.model_candidates=[];self.candidates=[];self.plan_id=None;self.candidate_plan_id=None
        outer=QVBoxLayout(self);self.context=QLabel('Reserve before displaying the final period. Existing inspected history cannot become a fresh holdout.');self.context.setWordWrap(True);outer.addWidget(self.context)
        row=QHBoxLayout();self.plan_choice=QComboBox();self.plan_choice.setMinimumContentsLength(15);self.plan_choice.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        row.addWidget(self.plan_choice,1);refresh=QPushButton('Refresh plans');refresh.clicked.connect(self.refresh);row.addWidget(refresh);outer.addLayout(row)
        self.tabs=QTabWidget();outer.addWidget(self.tabs,1)
        scroll=QScrollArea();scroll.setWidgetResizable(True);setup=QWidget();layout=QVBoxLayout(setup);scroll.setWidget(setup);self.tabs.addTab(scroll,'Reserve / freeze')
        self.choose=QPushButton('Choose unopened native bundle...');self.choose.clicked.connect(self.choose_source);layout.addWidget(self.choose)
        self.source_note=QLabel('Only source identity and dates are shown during reservation. Normal opens show the safe prefix after reservation.');self.source_note.setWordWrap(True);layout.addWidget(self.source_note)
        self.discovery_end=QDateTimeEdit();self.validation_end=QDateTimeEdit();self.research_end=QDateTimeEdit();grid=QGridLayout()
        for i,(label,field) in enumerate([('Discovery ends',self.discovery_end),('Validation ends',self.validation_end),('Research ends',self.research_end)]):
            field.setTimeZone(QTimeZone.UTC);field.setCalendarPopup(True);field.setDisplayFormat('yyyy-MM-dd HH:mm:ss');grid.addWidget(QLabel(label+' (source clock)'),i,0);grid.addWidget(field,i,1)
        layout.addLayout(grid);self.fresh=QCheckBox('I confirm no prior outside inspection of the final period');layout.addWidget(self.fresh)
        note=QLabel('Clock-to-UTC/DST mapping remains unverified. Tracking includes declared feed/symbol time ranges across configurations and timeframes. '
            'External files/windows and correlated other markets cannot be attested by software. Synthetic demonstrations are not fresh market evidence.')
        note.setWordWrap(True);layout.addWidget(note)
        self.reserve=QPushButton('Reserve final period and open safe prefix');self.reserve.clicked.connect(self.reserve_source);layout.addWidget(self.reserve)
        self.prefix=QPushButton('Open safe research prefix');self.prefix.clicked.connect(self.open_prefix);layout.addWidget(self.prefix)
        self.add=QPushButton('Add included pinned Comparison selections');self.add.clicked.connect(self.add_candidates);layout.addWidget(self.add)
        self.candidate_list=QListWidget();self.candidate_list.setMaximumHeight(100);layout.addWidget(self.candidate_list)
        self.remove=QPushButton('Remove selected finalist');self.remove.clicked.connect(self.remove_candidate);layout.addWidget(self.remove)
        self.frozen_horizons=QLineEdit(horizons.text());self.confidence=QComboBox()
        for value in [.9,.95,.99]:self.confidence.addItem(f'{value:.0%}',value)
        self.confidence.setCurrentIndex(1);self.alpha=QDoubleSpinBox();self.alpha.setRange(.000001,.999999);self.alpha.setDecimals(6);self.alpha.setValue(.05)
        self.correction=QComboBox()
        for label,key in [('BY','fdr_by'),('Holm','holm'),('BH (assumptions required)','fdr_bh')]:self.correction.addItem(label,key)
        self.blocks=QLineEdit('20');self.replicates=QSpinBox();self.replicates.setRange(99,10000);self.replicates.setValue(499)
        self.minimum=QSpinBox();self.minimum.setRange(2,100000);self.minimum.setValue(20)
        self.min_blocks=QSpinBox();self.min_blocks.setRange(2,100);self.min_blocks.setValue(5)
        self.lags=QSpinBox();self.lags.setRange(0,100000);self.lags.setValue(12);self.seed=QLineEdit('1729')
        self.target=QComboBox();self.target.addItem('Close-to-close','close');self.target.addItem('Future candle body','body')
        self.neutral=QComboBox();self.neutral.addItem('Three-way','three_way');self.neutral.addItem('Binary (exclude neutral)','conditional_binary')
        self.threshold=QDoubleSpinBox();self.threshold.setRange(0,100000);self.threshold.setDecimals(6);self.threshold.setSuffix('%')
        controls=[('Horizons',self.frozen_horizons),('Nominal confidence',self.confidence),('Alpha',self.alpha),('Correction',self.correction),
            ('Block lengths',self.blocks),('Replicates',self.replicates),('Minimum support',self.minimum),('Minimum blocks',self.min_blocks),
            ('HAC lags (>= h-1)',self.lags),('Seed',self.seed),('Target',self.target),('Neutral policy',self.neutral),('Neutral threshold',self.threshold)]
        grid=QGridLayout()
        for i,(label,field) in enumerate(controls):row,column=divmod(i,2);grid.addWidget(QLabel(label),row,column*2);grid.addWidget(field,row,column*2+1)
        layout.addLayout(grid);self.primary_label=QLabel('Primary HAC family (all other computed metrics remain exploratory):');layout.addWidget(self.primary_label)
        self.primary=QListWidget();self.primary.setMaximumHeight(105)
        for metric in NULLS:
            item=QListWidgetItem(LABELS[metric]);item.setData(Qt.UserRole,metric);item.setFlags(item.flags()|Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if metric in ('lift_up_pp','mean_excess_return_pct') else Qt.Unchecked);self.primary.addItem(item)
        layout.addWidget(self.primary);self.freeze=QPushButton('Freeze finalists, horizons and test settings');self.freeze.clicked.connect(self.freeze_plan);layout.addWidget(self.freeze)
        layout.addStretch();self.frozen_fields=[field for _,field in controls]+[self.primary,self.add,self.remove]
        self.plan_kind=QComboBox();self.plan_kind.addItem('Fixed features / rules','rules');self.plan_kind.addItem('Static logistic models','models');self.plan_kind.addItem('Profitability of selected rules','profitability')
        layout.insertWidget(0,self.plan_kind)
        self.model_settings=CollapsibleSection('Model finalist settings (frozen view shows the first finalist; all definitions are retained)');form=QGridLayout()
        self.model_norm=QComboBox()
        for method in ['raw','fixed_range','discovery_minmax','rolling_zscore','rolling_minmax','rolling_percentile','price_distance_pct','atr_scale','discrete_one_hot']:self.model_norm.addItem(method)
        self.model_all=QCheckBox('All buffers of this configuration');self.model_buffer=QLineEdit('buffer_0')
        self.model_c=QDoubleSpinBox();self.model_c.setDecimals(6);self.model_c.setRange(.000001,1000000);self.model_c.setValue(1)
        self.model_threshold=QDoubleSpinBox();self.model_threshold.setRange(0,1);self.model_threshold.setValue(.5)
        self.model_window=QSpinBox();self.model_window.setRange(1,100000);self.model_window.setValue(20)
        self.model_min=QSpinBox();self.model_min.setRange(1,100000);self.model_min.setValue(20)
        self.model_low=QDoubleSpinBox();self.model_high=QDoubleSpinBox()
        for field,value in [(self.model_low,-1),(self.model_high,1)]:field.setRange(-1e100,1e100);field.setDecimals(8);field.setValue(value)
        self.model_zero=QComboBox();self.model_zero.addItems(['missing','zero'])
        self.model_iterations=QSpinBox();self.model_iterations.setRange(1,10000);self.model_iterations.setValue(1000)
        self.model_bins=QSpinBox();self.model_bins.setRange(2,50);self.model_bins.setValue(10)
        self.model_embargo=QSpinBox();self.model_embargo.setRange(0,100000)
        self.model_fields=[self.model_norm,self.model_all,self.model_buffer,self.model_c,self.model_threshold,self.model_window,self.model_min,self.model_low,self.model_high,self.model_zero,self.model_iterations,self.model_bins,self.model_embargo]
        for i,(label,field) in enumerate(zip(['Normalization','Input matrix','Single buffer','Inverse penalty C','Binary P(up) threshold','Feature window','Minimum periods','Fixed low','Fixed high','Zero variance','Solver iterations','Calibration bins','Embargo bars'],self.model_fields)):
            row,col=divmod(i,2);form.addWidget(QLabel(label),row,col*2);form.addWidget(field,row,col*2+1)
        self.model_settings.body.addLayout(form);self.add_model=QPushButton('Add model finalist');self.add_model.clicked.connect(self.add_model_candidate);self.model_settings.body.addWidget(self.add_model)
        self.model_note=QLabel('Models train only on purged discovery rows before freezing; validation may guide selection. No final refitting. Both Brier and log-loss improvements are primary for every horizon. Each Add captures the seed above for that model. Later seed edits affect future additions and resampling, not models already added. Duplicate aliases are rejected.');self.model_note.setWordWrap(True);self.model_settings.body.addWidget(self.model_note)
        layout.insertWidget(1,self.model_settings);self.frozen_fields.extend([self.plan_kind,self.add_model,*self.model_fields])
        self.plan_kind.currentIndexChanged.connect(self.kind_changed);self.kind_changed()
        self.details=QPlainTextEdit();self.details.setReadOnly(True);self.tabs.addTab(self.details,'Frozen definitions / status')
        self.results=FrozenResults(horizons,audit_path,self);self.tabs.addTab(self.results,'Final result')
        self.model_results=FrozenModelResults(horizons,audit_path,self);self.tabs.addTab(self.model_results,'Model final result')
        self.profit_results=QTableWidget();self.profit_results.setEditTriggers(QAbstractItemView.NoEditTriggers);self.tabs.addTab(self.profit_results,'Profitability final result')
        row=QHBoxLayout();self.open_final=QPushButton('Open final holdout once');self.open_final.clicked.connect(self.evaluate);row.addWidget(self.open_final)
        self.saved=QPushButton('Open saved result');self.saved.clicked.connect(self.open_saved);row.addWidget(self.saved)
        self.release=QPushButton('Declare consumed / release');self.release.clicked.connect(self.release_plan);row.addWidget(self.release)
        self.cancel=QPushButton('Cancel work');self.cancel.clicked.connect(self.cancel_work);row.addWidget(self.cancel);outer.addLayout(row)
        self.status=QLabel('No final period opened. Walk-forward, power/MDE and economic acceptance remain separate work.');self.status.setWordWrap(True);outer.addWidget(self.status)
        self.plan_choice.currentIndexChanged.connect(self.select_plan);self.refresh()

    def busy(self):return self.worker is not None and self.worker.isRunning()
    def cancel_work(self):
        if self.busy():self.worker.requestInterruption();self.status.setText('Cancellation requested. An opened final period stays consumed even on failure/cancellation.')

    def work(self,operation,completed):
        if self.busy():return
        self.worker=ValidationWorker(operation,self);self.worker.completed.connect(completed)
        self.worker.failed.connect(lambda text:self.status.setText('Validation: '+text))
        self.worker.finished.connect(self.refresh);self.worker.start();self.update_controls()

    def refresh(self,*_):
        selected=self.plan_id;self.plan_choice.blockSignals(True);self.plan_choice.clear();self.plan_choice.addItem('New reservation',None)
        for row in self.store.recent():self.plan_choice.addItem(row['plan_id'][:12]+' | '+row['status'],row['plan_id'])
        index=self.plan_choice.findData(selected);self.plan_choice.setCurrentIndex(max(0,index));self.plan_choice.blockSignals(False);self.select_plan()

    def select_plan(self,*_):
        self.plan_id=self.plan_choice.currentData()
        if self.candidate_plan_id!=self.plan_id:
            self.candidates=[];self.model_candidates=[];self.candidate_list.clear();self.candidate_plan_id=self.plan_id
            if self.plan_id is None:self.fresh.setChecked(False)
        if self.plan_id:
            entry=self.store.detail(self.plan_id);self.details.setPlainText(json.dumps(visible_plan_metadata(entry),indent=2));self.context.setText('Plan '+self.plan_id[:12]+' | '+entry['status']+' | '+entry['plan']['market']['symbol']+' '+entry['plan']['timeframe']+
                (' | SYNTHETIC demonstration' if entry['plan']['synthetic'] else ' | freshness limited to ledger/declaration'))
            split=entry['plan']['split']
            for field,key in [(self.discovery_end,'discovery_end'),(self.validation_end,'validation_end'),(self.research_end,'research_end')]:field.setDateTime(QDateTime.fromSecsSinceEpoch(split[key],QTimeZone.UTC))
            self.fresh.setChecked(bool(entry['plan']['freshness_declaration']))
            if entry['frozen'] and entry['frozen']['engine']!='frozen-profitability.v1':
                frozen=entry['frozen'];settings=frozen['specification'];self.frozen_horizons.setText(','.join(map(str,frozen['horizons'])))
                for field,key in [(self.confidence,'confidence'),(self.correction,'correction')]:field.setCurrentIndex(field.findData(settings[key]))
                for field,key in [(self.alpha,'alpha'),(self.minimum,'minimum_support'),(self.min_blocks,'minimum_blocks'),(self.lags,'hac_lags'),(self.replicates,'replicates')]:field.setValue(settings[key])
                self.blocks.setText(','.join(map(str,settings['block_lengths'])));self.seed.setText(str(settings['seed']))
                self.target.setCurrentIndex(self.target.findData(frozen.get('target','close')));self.neutral.setCurrentIndex(self.neutral.findData(frozen['target_policy']['neutral_mode']))
                self.threshold.setValue(frozen['target_policy']['neutral_threshold_pct'])
                for i in range(self.primary.count()):self.primary.item(i).setCheckState(Qt.Checked if self.primary.item(i).data(Qt.UserRole) in frozen.get('primary_metrics',[]) else Qt.Unchecked)
            if entry['frozen']:
                self.candidate_list.clear();model_mode=entry['frozen']['engine']=='frozen-logistic.v1';profit_mode=entry['frozen']['engine']=='frozen-profitability.v1'
                self.plan_kind.blockSignals(True);self.plan_kind.setCurrentIndex(2 if profit_mode else 1 if model_mode else 0);self.plan_kind.blockSignals(False);self.kind_changed();self.candidate_list.clear()
                if model_mode:
                    candidate=entry['frozen']['candidates'][0];normalization=next(iter(candidate['normalization'].values()))['specification'];model=candidate['model_spec']
                    self.model_norm.setCurrentText(normalization['method']);self.model_buffer.setText(candidate['input_buffers'][0]);self.model_all.setChecked(len(candidate['input_buffers'])>1);self.model_zero.setCurrentText(normalization['zero_variance'])
                    for field,key in [(self.model_window,'window'),(self.model_min,'min_periods'),(self.model_low,'low'),(self.model_high,'high')]:field.setValue(normalization[key])
                    for field,key in [(self.model_c,'regularization_c'),(self.model_threshold,'probability_threshold'),(self.model_iterations,'max_iterations'),(self.model_bins,'calibration_bins'),(self.model_embargo,'embargo_rows')]:field.setValue(model[key])
                for candidate in entry['frozen']['candidates']:self.candidate_list.addItem(('Profitability ' if profit_mode else 'Model ')+candidate['candidate_id'][:12] if model_mode or profit_mode else candidate['label']+' | '+candidate['group'])
        else:self.context.setText('Reserve before inspecting the final period. An already observed period cannot become a fresh holdout.')
        self.update_controls()

    def update_controls(self):
        busy=self.busy();entry=self.store.detail(self.plan_id) if self.plan_id else None;state=entry['status'] if entry else None
        self.plan_choice.setEnabled(not busy);self.choose.setEnabled(not busy and state is None)
        self.reserve.setEnabled(not busy and state is None and self.source is not None);self.prefix.setEnabled(not busy and state in ('reserved','frozen','completed','failed'))
        linked=False
        if self.plan_id:
            with self.store.transaction() as db:linked=db.execute("SELECT 1 FROM validation_events WHERE plan_id=? AND event='research_campaign' LIMIT 1",(self.plan_id,)).fetchone() is not None
        self.freeze.setEnabled(not busy and state=='reserved' and not linked);self.freeze.setToolTip('Finalize selected cases through Research stages.' if linked else '')
        self.open_final.setEnabled(not busy and state=='frozen');self.saved.setEnabled(not busy and state=='completed')
        self.release.setEnabled(not busy and state in ('reserved','frozen','completed','failed'));self.cancel.setEnabled(busy)
        for field in self.frozen_fields:field.setEnabled(not busy and state=='reserved')
        if self.plan_kind.currentData()=='models':self.target.setEnabled(False)
        for field in [self.discovery_end,self.validation_end,self.research_end,self.fresh]:field.setEnabled(not busy and state is None)

    def choose_source(self):
        path=QFileDialog.getExistingDirectory(self,'Choose a native bundle without displaying its values')
        if path:self.read_source(Path(path))

    def read_source(self,path):
        def operation(worker):
            data=load_bundle(path);return {'path':str(path),'dataset_id':data.dataset_id,'manifest':data.manifest,'dates':data.bars.decision_timestamp.tolist()}
        def completed(source):
            self.source=source;self.fresh.setChecked(False);dates=source['dates'];n=len(dates)
            for field,index in [(self.discovery_end,max(0,int(n*.6)-1)),(self.validation_end,max(0,int(n*.8)-1)),(self.research_end,n-1)]:field.setDateTime(QDateTime.fromSecsSinceEpoch(int(dates[index]),QTimeZone.UTC))
            self.source_note.setText(f"{source['manifest']['symbol']} {source['manifest']['timeframe']} | {n} dated rows; no prices/indicator values displayed. Synthetic: {source['manifest']['synthetic']}.")
        self.work(operation,completed)

    def reserve_source(self):
        if self.source is None:return
        if not self.fresh.isChecked():self.status.setText('Confirm no prior outside inspection, or use fresh data. Existing ledger exposure cannot be overridden.');return
        source=dict(self.source);dates=[int(field.dateTime().toSecsSinceEpoch()) for field in [self.discovery_end,self.validation_end,self.research_end]]
        def operation(worker):
            data=load_bundle(Path(source['path']))
            if data.dataset_id!=source['dataset_id']:raise ValueError('Chosen source changed before reservation')
            return self.store.reserve(data,source['path'],*dates,declaration='Owner confirms no prior outside inspection of the final period; workspace exposure checks still apply')
        def completed(plan_id):self.plan_id=plan_id;self.status.setText('Reserved. Only the safe research prefix will open. Develop rules/pin finalists there, then freeze.');self.prefix_requested.emit(source['path'])
        self.work(operation,completed)

    def open_prefix(self):
        if self.plan_id:self.prefix_requested.emit(self.store.detail(self.plan_id)['plan']['source_path'])

    def add_candidates(self):
        try:
            selections=self.get_selections()
            if not selections:raise ValueError('Pin and include selections in Comparison first, using the safe research prefix')
            for selection in selections:
                if selection.selection_id not in {candidate.selection_id for candidate in self.candidates}:self.candidates.append(selection);self.candidate_list.addItem(selection.label+' | '+selection.group)
        except Exception as error:self.status.setText(str(error))

    def kind_changed(self,*_):
        model=self.plan_kind.currentData()=='models';profit=self.plan_kind.currentData()=='profitability';self.primary_label.setText('Primary family: Brier and log-loss improvements for every frozen model/horizon.' if model else 'Profitability uses the current settings on the Profitability page; mean net and benchmark-relative returns are primary.' if profit else 'Primary HAC family (all other computed metrics remain exploratory):');self.model_settings.setVisible(model);self.primary.setVisible(not model and not profit);self.add.setVisible(not model)
        self.target.setEnabled(not model)
        if model:self.target.setCurrentIndex(self.target.findData('close'))
        if hasattr(self,'candidate_list'):
            self.candidate_list.clear()
            for i,c in enumerate(self.model_candidates if model else self.candidates):self.candidate_list.addItem(f'Model finalist {i+1}' if model else c.label+' | '+c.group)

    def add_model_candidate(self):
        try:
            normalization=NormalizationSpec(self.model_norm.currentText(),self.model_window.value(),self.model_min.value(),self.model_low.value(),self.model_high.value(),self.model_zero.currentText())
            model=LogisticSpec(regularization_c=self.model_c.value(),max_iterations=self.model_iterations.value(),probability_threshold=self.model_threshold.value(),calibration_bins=self.model_bins.value(),embargo_rows=self.model_embargo.value(),seed=int(self.seed.text()))
            if len(self.model_candidates)>=16:raise ValueError('At most 16 model finalists')
            self.model_candidates.append({'normalization':normalization,'model':model,'all_buffers':self.model_all.isChecked(),'buffer_column':self.model_buffer.text().strip()})
            self.candidate_list.addItem(f'Model {len(self.model_candidates)} | {normalization.method} | C={model.regularization_c:g}')
        except Exception as error:self.status.setText(str(error))

    def remove_candidate(self):
        if self.plan_kind.currentData()=='models':
            index=self.candidate_list.currentRow()
            if 0<=index<len(self.model_candidates):self.model_candidates.pop(index);self.candidate_list.takeItem(index)
            return
        index=self.candidate_list.currentRow()
        if 0<=index<len(self.candidates):self.candidates.pop(index);self.candidate_list.takeItem(index)

    def freeze_parameters(self):
        settings=ReliabilitySpec(confidence=self.confidence.currentData(),alpha=self.alpha.value(),correction=self.correction.currentData(),
                minimum_support=self.minimum.value(),minimum_blocks=self.min_blocks.value(),hac_lags=self.lags.value(),
                block_lengths=tuple(int(value.strip()) for value in self.blocks.text().split(',')),replicates=self.replicates.value(),seed=int(self.seed.text()))
        return {'horizons':[int(value.strip()) for value in self.frozen_horizons.text().split(',')],'spec':settings,
            'primary_metrics':[self.primary.item(i).data(Qt.UserRole) for i in range(self.primary.count()) if self.primary.item(i).checkState()==Qt.Checked],
            'target':self.target.currentData(),'target_policy':TargetPolicy(self.threshold.value(),self.neutral.currentData())}

    def freeze_plan(self):
        try:
            options=self.freeze_parameters();horizons=options['horizons'];settings=options['spec'];primary=options['primary_metrics'];target=options['target'];policy=options['target_policy'];plan_id=self.plan_id;candidates=list(self.candidates)
            if self.plan_kind.currentData()=='profitability':
                from .features import FeatureDefinition,compile_expression
                provider=getattr(self,'profitability_provider',None)
                if provider is None:raise ValueError('Profitability settings are unavailable')
                supplied=provider();execution,research=supplied[:2];fx_source=supplied[2] if len(supplied)>2 else None
                if any(c.signal is None for c in candidates):raise ValueError('Select signal rules in Comparison for profitability validation')
                finalists=[{'feature':FeatureDefinition.from_expression(c.dataset.configuration_id,compile_expression(c.buffer_column)),'signal':c.signal,'execution':execution} for c in candidates]
                if fx_source is not None:
                    for finalist in finalists:finalist['fx_source']=fx_source
                self.work(lambda worker:freeze_profitability(self.store,plan_id,finalists,research),lambda family:self.status.setText(f"Frozen {len(family['tests'])} profitability tests."));return
            if self.plan_kind.currentData()=='models':
                models=list(self.model_candidates)
                self.work(lambda worker:freeze_models(self.store,plan_id,models,horizons,settings,target_policy=policy,cancelled=worker.isInterruptionRequested),lambda family:self.status.setText(f"Frozen {len(family['tests'])} model loss tests; no final refitting."));return
            self.work(lambda worker:freeze_family(self.store,plan_id,candidates,horizons,settings,primary_metrics=primary,target=target,target_policy=policy),
                lambda family:self.status.setText(f"Frozen {len(family['tests'])} primary tests. Settings and finalists cannot change for this final period."))
        except Exception as error:self.status.setText(str(error))

    def evaluate(self):
        if not self.plan_id or self.busy():return
        entry=self.store.detail(self.plan_id)
        if entry['status']!='frozen':return
        if QMessageBox.question(self,'Consume final holdout once',
            f"Evaluate all {len(entry['frozen']['tests'])} frozen primary tests once? This permanently consumes the final period, including cancellation or failure. No tuning/reopening under another family is allowed.")!=QMessageBox.Yes:return
        plan_id=self.plan_id
        if entry['frozen']['engine']=='frozen-profitability.v1':
            self.work(lambda worker:evaluate_profitability(self.store,plan_id,cancelled=worker.isInterruptionRequested),self.show_final);return
        evaluator=evaluate_models if entry['frozen']['engine']=='frozen-logistic.v1' else evaluate_frozen
        self.work(lambda worker:evaluator(self.store,plan_id,cancelled=worker.isInterruptionRequested,
            progress=lambda done,total:worker.progress.emit(done,total)),self.show_final)
        self.worker.progress.connect(lambda done,total:self.status.setText(f'One-time frozen evaluation: {done}/{total} block replicates. Final period consumed.'))

    def show_final(self,result):
        if result['metadata'].get('frozen_family',{}).get('engine')=='frozen-profitability.v1':
            frame=result['summary'].copy();ids=[c['candidate_id'] for c in result['metadata']['frozen_family']['candidates']];frame['candidate_id']=frame['candidate_id'].map({value:f'Finalist {i+1}' for i,value in enumerate(ids)})
            frame['metric']=frame['metric'].map({'mean_net_pct':'Mean net return','mean_excess_pct':'Mean return vs benchmark'}).fillna(frame['metric'])
            frame=frame.rename(columns={'candidate_id':'Finalist','metric':'Measure','estimate':'Estimate','raw_p':'Raw p-value','adjusted_p':'Adjusted p-value'})
            self.profit_results.setRowCount(len(frame));self.profit_results.setColumnCount(len(frame.columns));self.profit_results.setHorizontalHeaderLabels(list(frame.columns))
            for row,values in enumerate(frame.itertuples(index=False,name=None)):
                for col,value in enumerate(values):self.profit_results.setItem(row,col,QTableWidgetItem('N/A' if value is None or isinstance(value,float) and not math.isfinite(value) else str(value)))
            self.profit_results.resizeColumnsToContents();self.tabs.setCurrentWidget(self.profit_results);self.status.setText('Final profitability result saved. The final period is consumed; uncertainty remains approximate.');return
        page=self.model_results if result['metadata']['engine']=='frozen-logistic.v1' else self.results
        page.show_result(result);self.tabs.setCurrentWidget(page);self.status.setText('Final result saved. The period is consumed; future independent validation needs fresh data.')

    def open_saved(self):
        plan_id=self.plan_id
        if plan_id:
            engine=self.store.detail(plan_id)['frozen']['engine'];loader=load_profitability_result if engine=='frozen-profitability.v1' else load_model_result if engine=='frozen-logistic.v1' else load_frozen_result
            self.work(lambda worker:loader(self.store,plan_id),self.show_final)

    def release_plan(self):
        if not self.plan_id or self.busy():return
        if QMessageBox.question(self,'Declare period consumed','Release this period for exploration? It will remain permanently marked consumed. Future independent validation requires fresh data.')!=QMessageBox.Yes:return
        try:self.store.release(self.plan_id,declaration='Owner explicitly declares final period consumed and releases it for exploration');self.refresh()
        except Exception as error:self.status.setText(str(error))
