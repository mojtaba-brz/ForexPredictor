"""User-selected hypothetical effect planning; never changes the source estimates."""
import json
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,QDoubleSpinBox,QTableWidget,QPlainTextEdit
from .effect_planning import effect_plan,MEAN_METRICS
from .classification_gui import ForecastPage


class EffectPlanningPage(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent);self.result=None;self.frame=None;self.metadata=None
        layout=QVBoxLayout(self);note=QLabel('Approximate planning for a future study under a stable loss/return process. Uses the stored HAC standard error, not independent signal counts. Enter a hypothetical practical effect in the selected metric units. This does not change statistical results or frozen plans.');note.setWordWrap(True);layout.addWidget(note)
        row=QHBoxLayout();self.metric_choice=QComboBox();row.addWidget(self.metric_choice,1)
        self.effect=QDoubleSpinBox();self.effect.setDecimals(8);self.effect.setRange(0,100000000);self.effect.setSpecialValueText('No practical threshold');row.addWidget(self.effect)
        self.power=QDoubleSpinBox();self.power.setRange(.51,.999);self.power.setDecimals(3);self.power.setValue(.8);row.addWidget(QLabel('Target power'));row.addWidget(self.power)
        self.alpha=QDoubleSpinBox();self.alpha.setRange(.000001,.49);self.alpha.setDecimals(6);self.alpha.setValue(.05);row.addWidget(QLabel('Planning alpha'));row.addWidget(self.alpha);layout.addLayout(row)
        row=QHBoxLayout();self.policy=QComboBox();self.policy.addItem('Bonferroni proxy over original planned family','bonferroni');self.policy.addItem('Unadjusted per-test planning','unadjusted');row.addWidget(self.policy);self.status=QLabel('Calculate reliability first.');self.status.setWordWrap(True);row.addWidget(self.status,1);layout.addLayout(row)
        self.table=QTableWidget();layout.addWidget(self.table,1);self.details=QPlainTextEdit();self.details.setReadOnly(True);self.details.setMaximumHeight(130);layout.addWidget(self.details)
        for field in [self.effect,self.power,self.alpha]:field.valueChanged.connect(self.refresh)
        for field in [self.metric_choice,self.policy]:field.currentIndexChanged.connect(self.refresh)
    def clear(self):
        self.result=None;self.frame=None;self.metadata=None;self.table.setRowCount(0);self.metric_choice.clear();self.details.clear();self.status.setText('Calculate reliability first.')
    def set_result(self,result):
        self.result=result;self.metric_choice.blockSignals(True);self.metric_choice.clear()
        for metric in dict.fromkeys(result['summary'].metric):
            if metric in MEAN_METRICS:
                unit=result['summary'].loc[result['summary'].metric.eq(metric),'units'].iloc[0];self.metric_choice.addItem(metric+' ['+unit+']',metric)
        self.metric_choice.blockSignals(False);self.effect.setValue(0);self.alpha.setValue(result['metadata']['specification']['alpha']);self.refresh()
    def refresh(self,*_):
        if self.result is None:return
        try:
            self.frame,self.metadata=effect_plan(self.result,effect=self.effect.value() or None,power=self.power.value(),alpha=self.alpha.value(),multiplicity=self.policy.currentData(),metric=self.metric_choice.currentData())
            ForecastPage.fill(self.table,self.frame);self.details.setPlainText(json.dumps(self.metadata,indent=2));self.status.setText('Hypothetical follow-up design only; timeline size and nominal power are not validated guarantees.')
        except Exception as error:self.frame=None;self.metadata=None;self.table.setRowCount(0);self.status.setText(str(error))
