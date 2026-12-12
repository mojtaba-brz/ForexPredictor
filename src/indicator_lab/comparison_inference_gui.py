"""Comparison uncertainty embedded beside the descriptive matched comparisons."""
from PySide6.QtCore import QThread,Signal
from PySide6.QtWidgets import QCheckBox

from .comparison_inference import LABELS,prepare_contrasts,contrast_plan,contrast_family_plan,finish_contrasts
from .reliability_gui import ReliabilityPage
from .research_audit import ResearchAudit
from .statistics import ReliabilitySpec
from .hac_sensitivity import sensitivity_policy,with_hac_sensitivity


class ComparisonInferenceWorker(QThread):
    completed=Signal(object);failed=Signal(str);progress=Signal(int,int);audit_changed=Signal()
    def __init__(self,comparison,spec,audit_path,parent=None,*,sensitivity=False):
        super().__init__(parent);self.values=(comparison,spec,audit_path,sensitivity)

    def run(self):
        comparison,spec,path,sensitivity=self.values;audit=ResearchAudit(path);run_id=None
        try:
            run_id=audit.begin_pending({'engine':'comparison-inference.v1','comparison':comparison['metadata'],
                'specification':spec.to_dict(),'hac_sensitivity':sensitivity_policy() if sensitivity else None,
                'role':'exploratory; not a locked final evaluation'})
            self.audit_changed.emit()
            samples=prepare_contrasts(comparison,cancelled=self.isInterruptionRequested);plan=contrast_plan(samples)
            audit.bind_plan(run_id,plan,{'family_plan':contrast_family_plan(plan,spec),'planning_state':'Plan bound before uncertainty estimates'})
            self.audit_changed.emit()
            result=finish_contrasts(comparison,samples,spec,cancelled=self.isInterruptionRequested,
                progress=lambda done,total:self.progress.emit(done,total))
            if sensitivity:result=with_hac_sensitivity(result,cancelled=self.isInterruptionRequested)
            if self.isInterruptionRequested():raise RuntimeError('Comparison uncertainty cancelled')
            audit.finish(run_id,result=result);result['metadata']['audit_run_id']=run_id;self.completed.emit(result)
        except Exception as error:
            message=str(error)
            if run_id:
                try:audit.finish(run_id,error=message,cancelled=self.isInterruptionRequested())
                except Exception as audit_error:message+='; audit finalization failed: '+str(audit_error)
            self.failed.emit(message)
        finally:self.audit_changed.emit()


class ComparisonInferencePage(ReliabilityPage):
    def __init__(self,horizons,audit_path,parent=None,*,can_start=lambda:True):
        super().__init__(horizons,audit_path,parent,comparison=True,labels=LABELS)
        self.comparison=None;self.can_start=can_start
        self.run.setText('Calculate comparison uncertainty')
        self.hac_sensitivity=QCheckBox('Include fixed synthetic-cutoff HAC sensitivity (not a confidence interval)')
        self.hac_sensitivity.setToolTip('Use the independently evaluated synthetic cutoff 3.177627 × the original HAC standard error. No calibrated market coverage or p-value; original methods remain unchanged.')
        settings=self.workspace.widget(0).widget().layout()
        settings.insertWidget(settings.count()-1,self.hac_sensitivity)
        self.hac_sensitivity.toggled.connect(self.stale)
        self.context.setText('Compare selections first. Uncertainty uses the last completed comparison and its exact scope/conditions.')
        self.notes.setText('Conditional means may use different event dates; their masks are resampled jointly. Paired t applies only to simultaneous forecasts. '
            'Signed event returns are predictive effects; they do not include fills or trading costs. No independent-groups test is substituted. '
            'Synthetic checks found that some 95% intervals excluded the true value more often than 5%; actual coverage is not guaranteed.')

    def set_comparison(self,comparison):
        self.comparison=comparison;self.revision+=1;self.run.setEnabled(not self.busy())
        self.status.setText('Comparison ready. Choose dependence settings, then calculate uncertainty. '+
            ('Displayed results still describe the previous comparison.' if self.result else ''))
        if self.result is None:
            metadata=comparison['metadata'];self.context.setText(f"Comparison {metadata['preview_id'][:12]} | {len(metadata['selections'])} selections | horizons {metadata['horizons']} | source-clock scope: {metadata['specification']['scope']}")

    def result_context(self,metadata):
        source=metadata['source']['comparison'];markets=', '.join(dict.fromkeys(f"{v['symbol']} {v['timeframe']}" for v in source['cohorts'].values()))
        target='close-to-close' if source['specification']['target']=='close' else 'future candle body'
        return f"Computed comparison {source['preview_id'][:12]} | {markets} | {target} | {metadata['specification']['confidence']:.0%} pointwise confidence | exploratory"

    def plot_caption(self,metric):
        if self.result is not None and 'hac_sensitivity' in self.result['metadata'] and self.plot_type.currentText()=='Interval comparison':
            return 'Original approximate pointwise intervals; synthetic-cutoff sensitivity is not a CI'
        return super().plot_caption(metric)

    def compute(self):
        if self.comparison is None or self.busy():return
        if not self.can_start():self.status.setText('Wait for the current comparison/import to finish.');return
        try:
            spec=ReliabilitySpec(confidence=self.confidence.currentData(),alpha=self.alpha.value(),correction=self.correction.currentData(),
                minimum_support=self.minimum.value(),minimum_blocks=self.min_blocks.value(),hac_lags=self.hac_lags.value(),
                block_lengths=tuple(int(value.strip()) for value in self.blocks.text().split(',')),replicates=self.replicates.value(),seed=int(self.seed.text()))
            revision=self.revision;self.worker=ComparisonInferenceWorker(self.comparison,spec,self.audit_path,self,sensitivity=self.hac_sensitivity.isChecked())
            self.worker.completed.connect(lambda result:self.show_result(result) if revision==self.revision else
                self.status.setText('Settings changed during calculation. Attempt retained in history; calculate again to update.'))
            self.worker.failed.connect(lambda text:self.status.setText('Comparison uncertainty failed: '+text+'. Previous successful result is retained.') if revision==self.revision else None)
            self.worker.progress.connect(lambda done,total:self.progress_bar.setValue(int(100*done/max(1,total))))
            self.worker.audit_changed.connect(self.audit_changed)
            self.worker.finished.connect(lambda:(self.run.setEnabled(True),self.cancel.setEnabled(False)))
            self.run.setEnabled(False);self.cancel.setEnabled(True);self.progress_bar.setValue(0)
            self.status.setText('Recording the pooled contrast family; computing full-grid HAC and joint block replicates...');self.worker.start()
        except Exception as error:self.status.setText(str(error))
