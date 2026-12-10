"""Optional execution controls; scientific family and execution budget are distinct."""
import os
from PySide6.QtWidgets import QHBoxLayout,QLabel,QComboBox,QSpinBox
from .ui import CollapsibleSection
from .resource_limits import ExecutionLimits


class ExecutionControls(CollapsibleSection):
    def __init__(self,parent=None):
        super().__init__('CPU execution and worker memory',parent)
        row=QHBoxLayout();self.mode=QComboBox();self.mode.addItem('In-app serial (default)','inline');self.mode.addItem('Bounded Windows processes','process');row.addWidget(self.mode)
        self.workers=QSpinBox();self.workers.setRange(1,min(8,os.cpu_count() or 1));row.addWidget(QLabel('CPU workers'));row.addWidget(self.workers);self.body.addLayout(row)
        row=QHBoxLayout();self.per_worker=QSpinBox();self.per_worker.setRange(256,8192);self.per_worker.setSingleStep(128);self.per_worker.setValue(512);self.total=QSpinBox();self.total.setRange(256,8192);self.total.setSingleStep(256);self.total.setValue(1024)
        for label,field in [('Per worker MiB',self.per_worker),('Total worker MiB',self.total)]:row.addWidget(QLabel(label));row.addWidget(field)
        self.body.addLayout(row);note=QLabel('Inline uses existing row/cell limits. Process mode caps committed worker memory; desktop and MT5 memory are separate. Small batches can be faster in serial mode.');note.setWordWrap(True);self.body.addWidget(note)
        self.mode.currentIndexChanged.connect(self.changed_mode);self.changed_mode()

    def changed_mode(self,*_):
        isolated=self.mode.currentData()=='process'
        for field in [self.workers,self.per_worker,self.total]:field.setEnabled(isolated)

    def document(self):
        return ExecutionLimits(self.mode.currentData(),self.workers.value() if self.mode.currentData()=='process' else 1,self.per_worker.value(),self.total.value()).to_dict()
