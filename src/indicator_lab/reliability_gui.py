"""Exploratory statistical reliability with explicit methods, support and limitations."""
import json
from pathlib import Path
import uuid

import numpy as np
import pandas as pd
from PySide6.QtCore import QDateTime,QTimeZone,QThread,Signal
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,QComboBox,QSpinBox,
    QDoubleSpinBox,QLineEdit,QTabWidget,QScrollArea,QTableWidget,QPlainTextEdit,QProgressBar,QCheckBox,QDateTimeEdit,QFileDialog)

from .ui import CollapsibleSection,primary,analysis_context
from .classification_gui import ForecastPage
from .domain import canonical_json,digest
from .research_audit import ResearchAudit
from .reliability import prepare_reliability,finish_reliability
from .statistics import ReliabilitySpec,METRICS,descriptor_plan,preview_family_plan
from .targets import TargetPolicy


LABELS={'p_up':'P(up)','baseline_p_up':'Baseline P(up)','lift_up_pp':'Upward lift (percentage points)',
    'relative_lift_up':'Relative upward lift (ratio)','mean_return_pct':'Mean forward return (%)',
    'baseline_mean_return_pct':'Baseline mean return (%)','mean_excess_return_pct':'Mean minus baseline (%)',
    'median_return_pct':'Median forward return (%)','correlation':'Feature / future-return correlation'}


class ReliabilityWorker(QThread):
    completed=Signal(object);failed=Signal(str);progress=Signal(int,int);audit_changed=Signal()
    def __init__(self,dataset,horizons,spec,options,audit_path,parent=None):
        super().__init__(parent);self.values=(dataset,list(horizons),spec,options,audit_path)
    def run(self):
        data,horizons,spec,options,path=self.values;run_id=None;audit=ResearchAudit(path)
        try:
            intent={'engine':'reliability.v1','dataset_id':data.dataset_id,'configuration_id':data.configuration_id,'horizons':horizons,
                'specification':spec.to_dict(),'options':{key:(value.to_dict() if key=='target_policy' else value) for key,value in options.items() if key!='signals'},
                'signals':options['signals'][1] if options['signals'] is not None else None,
                'planning_state':'Descriptor hashes pending preparation; no tests evaluated',
                'estimated_descriptors':len(METRICS)*len(horizons)*(5 if options['signals'] is not None else 1)}
            run_id=audit.begin_pending(intent);self.audit_changed.emit()
            samples,recipe=prepare_reliability(data,horizons,**options,cancelled=self.isInterruptionRequested)
            plan=descriptor_plan(samples)
            audit.bind_plan(run_id,plan,{'source':recipe,'planning_state':'Plan bound before statistical estimates',
                'family_plan':preview_family_plan(plan,spec),'role':'exploratory preview only; not a locked final evaluation'})
            self.audit_changed.emit()
            result=finish_reliability(data,samples,recipe,spec,cancelled=self.isInterruptionRequested,
                progress=lambda done,total:self.progress.emit(done,total))
            if self.isInterruptionRequested():raise RuntimeError('Reliability calculation cancelled')
            audit.finish(run_id,result=result);result['metadata']['audit_run_id']=run_id;self.completed.emit(result)
        except Exception as error:
            message=str(error)
            if run_id:
                try:audit.finish(run_id,error=message,cancelled=self.isInterruptionRequested())
                except Exception as audit_error:message+='; audit finalization failed: '+str(audit_error)
            self.failed.emit(message)
        finally:self.audit_changed.emit()


class ReliabilityPage(QWidget):
    audit_changed=Signal()
    def __init__(self,horizons,audit_path,parent=None,*,comparison=False,labels=None):
        super().__init__(parent);self.horizons=horizons;self.audit_path=Path(audit_path);self.dataset=None;self.signals=None;self.worker=None
        self.comparison_mode=comparison;self.labels=labels or LABELS
        self.result=None;self.revision=0;self.figure=None;self.column=None
        outer=QVBoxLayout(self);self.context=QLabel('Load a dataset to estimate uncertainty on the complete chronological research grid.');self.context.setWordWrap(True);outer.addWidget(self.context)
        self.workspace=QTabWidget();setup=QWidget();setup.setObjectName('SetupSurface');layout=QVBoxLayout(setup);scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(setup);self.workspace.addTab(scroll,'Settings');outer.addWidget(self.workspace,1)
        label=QLabel(('Exploratory matched comparison. Conditional contrasts use jointly resampled masks; paired t is an independence-between-pairs reference. ' if comparison else 'Exploratory preview. Wilson/ordinary t assume independence. ')+
            'HAC/block bootstrap require adequate serial-dependence support and stationarity. '
            'Adjustment covers only the requested tests in this preview; repeated/preselected previews are not globally controlled. Use the separate final-validation and walk-forward tabs for those workflows.')
        label.setWordWrap(True);layout.addWidget(label)
        self.source=QComboBox();self.source.addItem('Selected buffer availability',False);self.source.addItem('Last computed feature / rules',True)
        self.target=QComboBox();self.target.addItem('Close-to-close','close');self.target.addItem('Future candle body','body')
        self.neutral=QComboBox();self.neutral.addItem('Three-way','three_way');self.neutral.addItem('Binary (exclude neutral)','conditional_binary')
        self.threshold=QDoubleSpinBox();self.threshold.setRange(0,100000);self.threshold.setDecimals(6);self.threshold.setSuffix('%')
        self.confidence=QComboBox()
        for value in [.9,.95,.99]:self.confidence.addItem(f'{value:.0%}',value)
        self.confidence.setCurrentIndex(1);self.alpha=QDoubleSpinBox();self.alpha.setRange(.000001,.999999);self.alpha.setDecimals(6);self.alpha.setValue(.05)
        self.correction=QComboBox()
        for label,key in [('BY (dependent tests)','fdr_by'),('Holm (family-wise)','holm'),('BH (assumptions required)','fdr_bh')]:self.correction.addItem(label,key)
        self.minimum=QSpinBox();self.minimum.setRange(2,100000);self.minimum.setValue(20)
        self.min_blocks=QSpinBox();self.min_blocks.setRange(2,100);self.min_blocks.setValue(5)
        self.hac_lags=QSpinBox();self.hac_lags.setRange(0,100000);self.hac_lags.setValue(12)
        self.blocks=QLineEdit('20');self.blocks.setToolTip('Unique actual-bar lengths, e.g. 10,20,40. Every requested sensitivity remains visible, including unavailable intervals.')
        self.replicates=QSpinBox();self.replicates.setRange(99,10000);self.replicates.setValue(499)
        self.seed=QLineEdit('1729');self.correlation=QComboBox()
        for label,key in [('Pearson','pearson'),('Spearman (bootstrap CI)','spearman'),('Kendall tau-b (bootstrap CI)','kendall')]:self.correlation.addItem(label,key)
        controls=[('Input',self.source),('Target',self.target),('Neutral policy',self.neutral),('Neutral threshold',self.threshold),('Nominal confidence',self.confidence),
            ('Significance alpha',self.alpha),('Preview adjustment',self.correction),('Minimum support',self.minimum),('Minimum complete blocks',self.min_blocks),
            ('HAC lags (at least h-1)',self.hac_lags),('Block lengths',self.blocks),('Bootstrap replicates',self.replicates),('Seed',self.seed),('Correlation',self.correlation)]
        if comparison:controls=[item for item in controls if item[1] not in [self.source,self.target,self.neutral,self.threshold,self.correlation]]
        basic=[self.source,self.target,self.neutral,self.threshold,self.confidence]
        grid=QGridLayout();advanced_grid=QGridLayout();self.advanced=CollapsibleSection('Advanced uncertainty and multiple-testing settings')
        for fields,holder in [([item for item in controls if item[1] in basic],grid),([item for item in controls if item[1] not in basic],advanced_grid)]:
            for i,(label,field) in enumerate(fields):
                row,col=divmod(i,2);holder.addWidget(QLabel(label),row,col*2);holder.addWidget(field,row,col*2+1)
        layout.addLayout(grid);self.advanced.body.addLayout(advanced_grid);layout.addWidget(self.advanced)
        row=QHBoxLayout();self.use_range=QCheckBox('Limit source-clock decisions')
        self.start_time=QDateTimeEdit();self.stop_time=QDateTimeEdit()
        for field in [self.start_time,self.stop_time]:field.setTimeZone(QTimeZone.UTC);field.setCalendarPopup(True);field.setDisplayFormat('yyyy-MM-dd HH:mm:ss')
        if not comparison:
            row.addWidget(self.use_range)
            for field in [self.start_time,self.stop_time]:row.addWidget(field)
            row.addWidget(QLabel('UTC/DST mapping unverified'),1);layout.addLayout(row)
        label=QLabel('Leading warm-up lies outside the research span. Missing/internal warm-up/no-signal rows stay on the grid. Labels ending after the selected stop are purged. '
            'A strict bootstrap interval requires every replicate to be defined and a nondegenerate distribution. Confidence limits are pointwise, not simultaneous after adjustment.')
        label.setWordWrap(True);layout.addWidget(label);layout.addStretch()
        row=QHBoxLayout();self.run=QPushButton('Calculate reliability preview');primary(self.run);self.run.clicked.connect(self.compute);row.addWidget(self.run)
        self.cancel=QPushButton('Cancel');self.cancel.setEnabled(False);self.cancel.clicked.connect(self.cancel_work);row.addWidget(self.cancel)
        self.export_button=QPushButton('Export...');self.export_button.setEnabled(False);self.export_button.clicked.connect(self.export);row.addWidget(self.export_button)
        self.status=QLabel('No estimates yet. There is no universal confidence or pass score.');self.status.setWordWrap(True);row.addWidget(self.status,1);outer.insertLayout(1,row)
        self.progress_bar=QProgressBar();self.progress_bar.setRange(0,100);self.progress_bar.setValue(0);outer.addWidget(self.progress_bar)
        self.result_page=QWidget();r=QVBoxLayout(self.result_page);self.workspace.addTab(self.result_page,'Results')
        row=QHBoxLayout();self.metric_choice=QComboBox();self.metric_choice.addItem('All metrics',None)
        for key,label in self.labels.items():self.metric_choice.addItem(label,key)
        self.group_choice=QComboBox();self.group_choice.addItem('All groups',None);self.horizon_choice=QComboBox();self.horizon_choice.addItem('All horizons',None)
        self.search=QLineEdit();self.search.setPlaceholderText('Filter result rows...')
        for field in [self.metric_choice,self.group_choice,self.horizon_choice,self.search]:row.addWidget(field)
        r.addLayout(row);self.tabs=QTabWidget();self.table=QTableWidget();self.table.setSortingEnabled(True);self.tabs.addTab(self.table,'Estimates / HAC / preview adjustment')
        self.intervals=QTableWidget();self.intervals.setSortingEnabled(True);self.tabs.addTab(self.intervals,'All interval methods / exclusions')
        chart=QWidget();c=QVBoxLayout(chart);row=QHBoxLayout();self.plot_type=QComboBox();self.plot_type.addItems(['Interval comparison','Block-length sensitivity','Bootstrap distribution'])
        self.plot_metric=QComboBox()
        for key,label in self.labels.items():self.plot_metric.addItem(label,key)
        self.plot_metric.setCurrentIndex(self.plot_metric.findData('conditional_mean_gap_pct' if comparison else 'lift_up_pp'));self.plot_group=QComboBox();self.plot_horizon=QComboBox();self.plot_block=QComboBox()
        if comparison:
            for field in [self.group_choice,self.plot_group,self.metric_choice,self.plot_metric]:
                field.setMinimumContentsLength(12);field.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for field in [self.plot_type,self.plot_metric,self.plot_group,self.plot_horizon,self.plot_block]:row.addWidget(field)
        c.addLayout(row);self.plot_holder=QVBoxLayout();c.addLayout(self.plot_holder,1);self.tabs.addTab(chart,'Plots')
        self.details=QPlainTextEdit();self.details.setReadOnly(True);self.tabs.addTab(self.details,'Family / definitions / limitations');r.addWidget(self.tabs,1)
        from .effect_planning_gui import EffectPlanningPage
        self.effect_planning=EffectPlanningPage(self);self.tabs.addTab(self.effect_planning,'Effect planning')
        self.notes=QLabel('Raw/adjusted p-values describe compatibility under assumptions, not the probability a hypothesis is true. Adjustments cannot repair invalid tests. Economic usefulness and locked validation are separate.');self.notes.setWordWrap(True);r.addWidget(self.notes)
        for field in [self.source,self.target,self.neutral,self.confidence,self.correction,self.correlation]:field.currentIndexChanged.connect(self.stale)
        for field in [self.threshold,self.alpha,self.minimum,self.min_blocks,self.hac_lags,self.replicates]:field.valueChanged.connect(self.stale)
        for field in [self.blocks,self.seed]:field.textChanged.connect(self.stale)
        for field in [self.start_time,self.stop_time]:field.dateTimeChanged.connect(self.stale)
        self.use_range.toggled.connect(self.update_options);self.use_range.toggled.connect(self.stale)
        if not comparison:horizons.textChanged.connect(self.stale)
        for field in [self.metric_choice,self.group_choice,self.horizon_choice]:field.currentIndexChanged.connect(self.refresh_tables)
        self.search.textChanged.connect(self.refresh_tables)
        for field in [self.plot_type,self.plot_metric,self.plot_group,self.plot_horizon,self.plot_block]:field.currentIndexChanged.connect(self.draw_plot)
        self.run.setEnabled(False);self.update_options()

    def busy(self):return self.worker is not None and self.worker.isRunning()
    def update_options(self,*_):self.start_time.setEnabled(self.use_range.isChecked());self.stop_time.setEnabled(self.use_range.isChecked())
    def stale(self,*_):
        self.revision+=1
        if self.result:self.status.setText('Settings changed. Display/export keeps the last computed preview and its original family; calculate again to update.')
    def cancel_work(self):
        if self.busy():self.worker.requestInterruption();self.status.setText('Cancellation requested at the next safe checkpoint.')

    def set_dataset(self,dataset,column):
        self.effect_planning.clear()
        if self.dataset is None or self.dataset.dataset_id!=dataset.dataset_id:self.signals=None;self.source.setCurrentIndex(0)
        self.dataset=dataset;self.column=column;self.result=None;self.revision+=1;self.table.setRowCount(0);self.intervals.setRowCount(0);self.export_button.setEnabled(False)
        self.context.setText(analysis_context(dataset,column)+' | exploratory reliability')
        self.context.setToolTip('Configuration: '+dataset.configuration_id)
        for field,value in [(self.start_time,int(dataset.bars.decision_timestamp.iloc[0])),(self.stop_time,int(dataset.bars.decision_timestamp.iloc[-1]))]:field.setDateTime(QDateTime.fromSecsSinceEpoch(value,QTimeZone.UTC))
        self.run.setEnabled(not self.busy());self.status.setText('Choose confidence, dependence settings and source-clock scope, then calculate.')
        if self.figure:self.figure.clear();self.canvas.draw_idle()

    def set_signals(self,result):
        if self.dataset and result[1]['dataset_id']==self.dataset.dataset_id:self.signals=result;self.source.setCurrentIndex(1);self.stale()

    def compute(self):
        if self.dataset is None or self.busy():return
        try:
            spec=ReliabilitySpec(confidence=self.confidence.currentData(),alpha=self.alpha.value(),correction=self.correction.currentData(),
                minimum_support=self.minimum.value(),minimum_blocks=self.min_blocks.value(),hac_lags=self.hac_lags.value(),
                block_lengths=tuple(int(v.strip()) for v in self.blocks.text().split(',')),replicates=self.replicates.value(),seed=int(self.seed.text()),correlation=self.correlation.currentData())
            if self.source.currentData() and self.signals is None:raise ValueError('Compute a feature/rule preview in Features & Signals first')
            options={'buffer_column':self.column,'signals':self.signals if self.source.currentData() else None,'target':self.target.currentData(),
                'target_policy':TargetPolicy(self.threshold.value(),self.neutral.currentData()),
                'start_timestamp':int(self.start_time.dateTime().toSecsSinceEpoch()) if self.use_range.isChecked() else None,
                'stop_timestamp':int(self.stop_time.dateTime().toSecsSinceEpoch()) if self.use_range.isChecked() else None}
            horizons=[int(v.strip()) for v in self.horizons.text().split(',')];revision=self.revision
            self.worker=ReliabilityWorker(self.dataset,horizons,spec,options,self.audit_path,self)
            self.worker.completed.connect(lambda result:self.show_result(result) if revision==self.revision else self.status.setText('Settings changed during calculation. Attempt retained in history; calculate again for current settings.'))
            self.worker.failed.connect(lambda text:self.status.setText('Reliability failed: '+text+'. Previous successful result, if present, is retained.') if revision==self.revision else None)
            self.worker.progress.connect(lambda done,total:self.progress_bar.setValue(int(100*done/max(1,total))))
            self.worker.audit_changed.connect(self.audit_changed);self.worker.finished.connect(lambda:(self.run.setEnabled(True),self.cancel.setEnabled(False)))
            self.run.setEnabled(False);self.cancel.setEnabled(True);self.progress_bar.setValue(0);self.status.setText('Registering preview family, computing full-grid HAC and joint block replicates...');self.worker.start()
        except Exception as error:self.status.setText(str(error))

    def show_result(self,result):
        self.effect_planning.set_result(result)
        self.result=result;metadata=result['metadata'];source=metadata['source'];self.details.setPlainText(json.dumps(metadata,indent=2))
        self.context.setText(self.result_context(metadata))
        groups=list(dict.fromkeys(row['group'] for row in metadata['samples']));horizons=source['horizons']
        for field in [self.group_choice,self.plot_group,self.horizon_choice,self.plot_horizon,self.plot_block]:field.blockSignals(True);field.clear()
        self.group_choice.addItem('All groups',None);self.horizon_choice.addItem('All horizons',None)
        for group in groups:self.group_choice.addItem(group,group);self.plot_group.addItem(group,group)
        self.plot_group.setCurrentIndex(max(0,self.plot_group.findData('Long')))
        if not self.comparison_mode and source['signals'] is None:self.plot_metric.setCurrentIndex(self.plot_metric.findData('p_up'))
        for h in horizons:self.horizon_choice.addItem(f'h={h}',h);self.plot_horizon.addItem(f'h={h}',h)
        for length in metadata['specification']['block_lengths']:self.plot_block.addItem(f'Block {length}',length)
        for field in [self.group_choice,self.plot_group,self.horizon_choice,self.plot_horizon,self.plot_block]:field.blockSignals(False)
        self.refresh_tables();self.workspace.setCurrentWidget(self.result_page);self.draw_plot();self.export_button.setEnabled(True)
        family=metadata['family'];self.status.setText(f"Preview complete. HAC tests: {family['planned']} planned, {family['valid']} estimable, {family['excluded']} unavailable; {family['method']} within this preview only. No locked validation. "+'; '.join(metadata['warnings']))

    def result_context(self,metadata):
        source=metadata['source'];target='close-to-close' if source['target']=='close' else 'future candle body'
        return f"{source['cohort']['symbol']} {source['cohort']['timeframe']} | {target} | {metadata['specification']['confidence']:.0%} pointwise confidence | {metadata['specification']['correlation']} | exploratory preview"

    def plot_caption(self,metric):return 'Approximate pointwise uncertainty; exploratory preview, not locked validation'

    def refresh_tables(self,*_):
        if self.result is None:return
        for table,name in [(self.table,'summary'),(self.intervals,'intervals')]:
            rows=self.result[name]
            for field,column in [(self.metric_choice,'metric'),(self.group_choice,'group'),(self.horizon_choice,'horizon')]:
                if field.currentData() is not None:rows=rows.loc[rows[column].eq(field.currentData())]
            text=self.search.text().strip()
            if text:rows=rows.loc[rows.astype(str).apply(lambda values:values.str.contains(text,case=False,regex=False)).any(axis=1)]
            order=[key for key in ['metric','group','horizon','method','block_length','estimate','n','selected_n','baseline_n','up','down','flat',
                'low','high','hac_low','hac_high','raw_p','p_value','adjusted_p','reason','hac_reason','trial_status'] if key in rows]
            rows=rows[order+[key for key in rows if key not in order]];ForecastPage.fill(table,rows.reset_index(drop=True))

    def draw_plot(self,*_):
        if self.result is None or self.plot_group.currentData() is None:return
        if self.figure is None:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg,NavigationToolbar2QT
            self.figure=Figure(layout='constrained');self.canvas=FigureCanvasQTAgg(self.figure);self.canvas.setMinimumSize(640,400);self.toolbar=NavigationToolbar2QT(self.canvas,self)
            self.plot_holder.addWidget(self.toolbar);self.plot_holder.addWidget(self.canvas,1)
        self.figure.clear();ax=self.figure.add_subplot(111);mode=self.plot_type.currentText();metric=self.plot_metric.currentData();group=self.plot_group.currentData();h=self.plot_horizon.currentData()
        self.plot_block.setEnabled(mode=='Bootstrap distribution');rows=self.result['intervals'].loc[lambda values:values.metric.eq(metric)&values.group.eq(group)&values.horizon.eq(h)]
        title_group=group
        if self.comparison_mode or len(group)>65:
            from textwrap import shorten,fill
            title_group=shorten(group,width=65,placeholder='...')
        title=f'{title_group} | h={h} | {self.labels[metric]}'
        if self.comparison_mode or len(group)>65:title=fill(title,width=85)
        ax.set_title(title+'\n'+self.plot_caption(metric),fontsize=10)
        if mode=='Interval comparison':
            labels=[]
            for i,row in enumerate(rows.itertuples()):
                labels.append(row.method+(f' L={int(row.block_length)}' if pd.notna(row.block_length) else ''))
                if pd.notna(row.low) and pd.notna(row.high):
                    ax.plot([row.low,row.high],[i,i],linewidth=2,color='grey' if 'reference' in row.method else '#4269a5')
                    if pd.notna(row.estimate):ax.plot(row.estimate,i,'o',color='#4269a5')
                else:
                    from textwrap import fill
                    ax.text(.01,i,fill('N/A: '+str(row.reason),width=35),transform=ax.get_yaxis_transform(),fontsize=8,va='center')
            ax.set_yticks(range(len(labels)),labels);ax.set_xlabel(self.labels[metric]);ax.grid(axis='x',alpha=.2)
            if self.comparison_mode:ax.axvline(0,color='black',linestyle=':',linewidth=1)
        elif mode=='Block-length sensitivity':
            data=rows.loc[rows.method.eq('Moving-block percentile')].sort_values('block_length')
            for row in data.itertuples():
                if pd.notna(row.low):ax.plot([row.block_length,row.block_length],[row.low,row.high],color='#4269a5');ax.plot(row.block_length,row.estimate,'o',color='#4269a5')
                else:ax.text(row.block_length,.03,'N/A',transform=ax.get_xaxis_transform(),ha='center',va='bottom')
            ax.set(xlabel='Block length (actual bars)',ylabel=self.labels[metric]);ax.set_xticks(data.block_length);ax.grid(alpha=.2)
        else:
            descriptor=self.result['summary'].loc[lambda values:values.metric.eq(metric)&values.group.eq(group)&values.horizon.eq(h)].iloc[0]
            values=self.result['draws'].loc[lambda frame:frame.block_length.eq(self.plot_block.currentData()),descriptor.trial_id].dropna().to_numpy()
            if len(values):ax.hist(values,bins=30,color='#4269a5',alpha=.7);ax.axvline(descriptor.estimate,color='black',linestyle='--',label='Point estimate');ax.legend()
            else:ax.text(.5,.5,'N/A: no estimable bootstrap distribution',ha='center',transform=ax.transAxes)
            ax.set(xlabel=self.labels[metric],ylabel='Replicate count');ax.text(.01,.98,f"Finite draws: {len(values)}/{self.result['metadata']['specification']['replicates']}",transform=ax.transAxes,va='top',fontsize=8);ax.grid(alpha=.2)
        self.toolbar.update();self.canvas.draw_idle()

    def export_to(self,path):
        if self.result is None:raise ValueError('Calculate a reliability preview first')
        path=Path(path);path.mkdir(parents=True,exist_ok=False);names=[]
        for name in ['input_bars','samples','influences','draws']:
            self.result[name].to_parquet(path/(name+'.parquet'),index=False);names.append(name+'.parquet')
        for name in ['summary','intervals']:
            self.result[name].to_csv(path/(name+'.csv'),index=False,na_rep='NA',float_format='%.17g');names.append(name+'.csv')
        view={'plot':self.plot_type.currentText(),'metric':self.plot_metric.currentData(),'group':self.plot_group.currentData(),'horizon':self.plot_horizon.currentData(),
            'block_length':self.plot_block.currentData(),'axes_limits':[{'x':list(ax.get_xlim()),'y':list(ax.get_ylim())} for ax in self.figure.axes]}
        (path/'reliability.json').write_bytes(canonical_json({**self.result['metadata'],'exported_view':view}))
        self.figure.savefig(path/'reliability.png',dpi=180);self.figure.savefig(path/'reliability.svg');names+=['reliability.json','reliability.png','reliability.svg']
        if self.effect_planning.frame is not None:
            self.effect_planning.frame.to_csv(path/'effect-planning.csv',index=False,na_rep='NA',float_format='%.17g')
            (path/'effect-planning.json').write_bytes(canonical_json(self.effect_planning.metadata));names+=['effect-planning.csv','effect-planning.json']
        (path/'COMPLETE').write_bytes(canonical_json({'members':{name:digest((path/name).read_bytes()) for name in names},'preview_id':self.result['metadata']['preview_id']}))

    def export(self):
        parent=QFileDialog.getExistingDirectory(self,'Choose a parent folder for a new reliability export')
        if parent:
            try:self.export_to(Path(parent)/('reliability-'+uuid.uuid4().hex[:12]));self.status.setText('Exported full samples, influences, all draws, estimates, interval exclusions, family plan and plot.')
            except Exception as error:self.status.setText('Export failed: '+str(error))
