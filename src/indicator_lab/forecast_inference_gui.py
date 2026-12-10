"""Forecast-loss uncertainty embedded beside the descriptive matched forecasts."""
from PySide6.QtCore import QThread,Signal

from .forecast_inference import LOSS_LABELS as LABELS,prepare_loss_samples,loss_plan,loss_family_plan,finish_loss_inference
from .reliability_gui import ReliabilityPage
from .research_audit import ResearchAudit
from .statistics import ReliabilitySpec


class ForecastLossWorker(QThread):
    completed=Signal(object);failed=Signal(str);progress=Signal(int,int);audit_changed=Signal()
    def __init__(self,forecast,spec,audit_path,parent=None):
        super().__init__(parent);self.values=(forecast,spec,audit_path)

    def run(self):
        forecast,spec,path=self.values;audit=ResearchAudit(path);run_id=None
        try:
            run_id=audit.begin_pending({'engine':'forecast-loss-inference.v1','forecast':forecast['metadata'],
                'specification':spec.to_dict(),'role':'exploratory; not a locked final evaluation'})
            self.audit_changed.emit()
            samples=prepare_loss_samples(forecast,cancelled=self.isInterruptionRequested);plan=loss_plan(samples)
            audit.bind_plan(run_id,plan,{'family_plan':loss_family_plan(plan,spec),'planning_state':'Plan bound before uncertainty estimates'})
            self.audit_changed.emit()
            result=finish_loss_inference(forecast,samples,spec,cancelled=self.isInterruptionRequested,
                progress=lambda done,total:self.progress.emit(done,total))
            if self.isInterruptionRequested():raise RuntimeError('Forecast-loss uncertainty cancelled')
            audit.finish(run_id,result=result);result['metadata']['audit_run_id']=run_id;self.completed.emit(result)
        except Exception as error:
            message=str(error)
            if run_id:
                try:audit.finish(run_id,error=message,cancelled=self.isInterruptionRequested())
                except Exception as audit_error:message+='; audit finalization failed: '+str(audit_error)
            self.failed.emit(message)
        finally:self.audit_changed.emit()


class ForecastLossPage(ReliabilityPage):
    def __init__(self,horizons,audit_path,parent=None,*,can_start=lambda:True):
        super().__init__(horizons,audit_path,parent,comparison=True,labels=LABELS)
        self.forecast=None;self.can_start=can_start
        self.run.setText('Calculate forecast-loss uncertainty')
        from PySide6.QtWidgets import QLabel
        for label in self.findChildren(QLabel):
            if label.text().startswith('Exploratory matched comparison.'):
                label.setText('Exploratory forecast-loss preview. Paired t assumes independent pairs. HAC and block bootstrap require adequate serial-dependence support and a sufficiently stable loss process. Correction covers this requested family only; repeated model searches remain exploratory.')
        self.plot_metric.setCurrentIndex(0)
        self.context.setText('Run walk-forward first, then estimate matched baseline-minus-model scoring uncertainty.')
        self.notes.setText('Positive baseline-minus-model loss is better. Units are scoring quantities, never returns. '
            'HAC/block inference conditions on exported forecasts, without refitting models. Dependence and stationarity assumptions remain necessary; repeated model searches are not globally controlled.')

    def set_forecast(self,forecast):
        self.forecast=forecast;self.revision+=1;self.run.setEnabled(not self.busy())
        self.status.setText('Forecast ready. Choose dependence settings and calculate loss uncertainty. Previous estimates retain their original forecast.')

    def result_context(self,metadata):
        source=metadata['source']['forecast']
        return f"Walk-forward {source['preview_id'][:12]} | baseline minus model loss | {metadata['specification']['confidence']:.0%} pointwise confidence | exploratory"

    def compute(self):
        if self.forecast is None or self.busy():return
        if not self.can_start():self.status.setText('Wait for the current forecast/import to finish.');return
        try:
            spec=ReliabilitySpec(confidence=self.confidence.currentData(),alpha=self.alpha.value(),correction=self.correction.currentData(),
                minimum_support=self.minimum.value(),minimum_blocks=self.min_blocks.value(),hac_lags=self.hac_lags.value(),
                block_lengths=tuple(int(value.strip()) for value in self.blocks.text().split(',')),replicates=self.replicates.value(),seed=int(self.seed.text()))
            revision=self.revision;self.worker=ForecastLossWorker(self.forecast,spec,self.audit_path,self)
            self.worker.completed.connect(lambda result:self.show_result(result) if revision==self.revision else
                self.status.setText('Settings changed during calculation. Attempt retained in history; calculate again to update.'))
            self.worker.failed.connect(lambda text:self.status.setText('Forecast-loss uncertainty failed: '+text+'. Previous successful result is retained.') if revision==self.revision else None)
            self.worker.progress.connect(lambda done,total:self.progress_bar.setValue(int(100*done/max(1,total))))
            self.worker.audit_changed.connect(self.audit_changed)
            self.worker.finished.connect(lambda:(self.run.setEnabled(True),self.cancel.setEnabled(False)))
            self.run.setEnabled(False);self.cancel.setEnabled(True);self.progress_bar.setValue(0)
            self.status.setText('Recording the pooled contrast family; computing full-grid HAC and joint block replicates...');self.worker.start()
        except Exception as error:self.status.setText(str(error))

    def export_to(self,path):
        from pathlib import Path
        from .domain import canonical_json,digest
        import json
        super().export_to(path);path=Path(path)
        marker=json.loads((path/'COMPLETE').read_text())
        for name in ['forecast_predictions','forecast_fold_inputs']:
            self.result[name].to_parquet(path/(name+'.parquet'),index=False)
            marker['members'][name+'.parquet']=digest((path/(name+'.parquet')).read_bytes())
        (path/'COMPLETE').write_bytes(canonical_json(marker))
