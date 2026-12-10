"""SQL-backed metadata pages with stable saved-job identity on every cell."""
from dataclasses import replace
from PySide6.QtCore import Qt,Signal,QTimer
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QTableWidget,QTableWidgetItem,QPushButton,QLabel,QLineEdit,QComboBox
from .registry_views import JobQuery


class JobPager(QWidget):
    selected=Signal(object)
    changed=Signal(object)

    def __init__(self,parent=None,*,columns=None):
        super().__init__(parent);self.loader=None;self.query=JobQuery();self.rows=[];self.packet={'rows':[],'total':0,'matched':0,'counts':{}}
        self.columns=columns or [('ordinal','Job'),('status','Status'),('elapsed','Seconds'),('job_id','Native request'),('task_id','Task ID'),('error','Error'),('path','Saved output')]
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        row=QHBoxLayout();self.toolbar=row;self.status=QComboBox();self.status.addItems(['all','planned','ready','allocated','observing','waiting','running','completed','cached','failed','cancelled','predeclared','abandoned','needs_attention','rejected']);row.addWidget(self.status)
        self.search=QLineEdit();self.search.setMaxLength(256);self.search.setPlaceholderText('Find request, task ID, error or path');row.addWidget(self.search,1)
        self.previous=QPushButton('Previous');self.next=QPushButton('Next');row.addWidget(self.previous);row.addWidget(self.next);layout.addLayout(row)
        self.label=QLabel();self.label.setWordWrap(True);layout.addWidget(self.label)
        self.table=QTableWidget();self.table.setSortingEnabled(False);self.table.cellClicked.connect(self.cell_selected);self.table.horizontalHeader().setSectionsClickable(True);self.table.horizontalHeader().sectionClicked.connect(self.sort_column);layout.addWidget(self.table,1)
        self.previous.clicked.connect(lambda:self.move(-self.query.limit));self.next.clicked.connect(lambda:self.move(self.query.limit));self.status.currentTextChanged.connect(self.filter_changed)
        self.timer=QTimer(self);self.timer.setSingleShot(True);self.timer.setInterval(250);self.timer.timeout.connect(self.filter_changed);self.search.textChanged.connect(lambda _:self.timer.start())
        self.reload()

    def set_source(self,loader,*,reset=True,order_by='ordinal'):
        self.loader=loader
        if reset:
            self.timer.stop();self.status.blockSignals(True);self.status.setCurrentIndex(0);self.status.blockSignals(False);self.search.blockSignals(True);self.search.clear();self.search.blockSignals(False);self.query=JobQuery(order_by=order_by)
        self.reload()

    def filter_changed(self,*_):
        self.query=replace(self.query,offset=0,status=self.status.currentText(),search=self.search.text());self.reload()

    def move(self,delta):
        self.query=replace(self.query,offset=max(0,self.query.offset+delta));self.reload()

    def sort_column(self,column):
        key=self.columns[column][0]
        self.query=replace(self.query,offset=0,order_by=key,descending=not self.query.descending if self.query.order_by==key else False)
        self.reload()

    def reload(self):
        try:
            self.packet=self.loader(self.query) if self.loader else {'rows':[],'total':0,'matched':0,'counts':{}}
            if self.query.offset and self.query.offset>=self.packet['matched']:
                self.query=replace(self.query,offset=max(0,((self.packet['matched']-1)//self.query.limit)*self.query.limit));self.packet=self.loader(self.query)
            self.rows=self.packet['rows'];self.table.setRowCount(len(self.rows));self.table.setColumnCount(len(self.columns));self.table.setHorizontalHeaderLabels([label for _,label in self.columns])
            keys=[key for key,_ in self.columns];header=self.table.horizontalHeader();header.setSortIndicatorShown(self.query.order_by in keys)
            if self.query.order_by in keys:header.setSortIndicator(keys.index(self.query.order_by),Qt.DescendingOrder if self.query.descending else Qt.AscendingOrder)
            for i,record in enumerate(self.rows):
                for j,(key,_) in enumerate(self.columns):
                    value=record.get(key);item=QTableWidgetItem()
                    display=value
                    if key=='indicator' and value:
                        from pathlib import PurePosixPath
                        display=PurePosixPath(value.replace('\\','/')).name
                    item.setData(Qt.DisplayRole,'N/A' if value is None else display);item.setData(Qt.UserRole,(record['stage'],record['ordinal']));item.setToolTip(str(value) if value is not None else 'Not applicable');item.setFlags(item.flags()&~Qt.ItemIsEditable);self.table.setItem(i,j,item)
            self.table.resizeColumnsToContents()
            for j in range(len(self.columns)):self.table.setColumnWidth(j,min(300,max(75,self.table.columnWidth(j))))
            first=self.query.offset+1 if self.rows else 0;last=self.query.offset+len(self.rows)
            counts=', '.join(f'{key}: {value}' for key,value in sorted(self.packet['counts'].items()))
            self.label.setText(f"{first}-{last} of {self.packet['matched']} matching | {self.packet['total']} registered | {counts or 'No jobs'}")
            self.previous.setEnabled(self.query.offset>0);self.next.setEnabled(last<self.packet['matched']);self.changed.emit(self.packet)
        except Exception as error:
            self.rows=[];self.packet={'rows':[],'total':0,'matched':0,'counts':{},'stage_counts':{}};self.table.setRowCount(0);self.previous.setEnabled(False);self.next.setEnabled(False);self.label.setText('Cannot load job page: '+str(error));self.changed.emit(self.packet)

    def record_at(self,row):
        item=self.table.item(row,0)
        if item is None:return None
        identity=item.data(Qt.UserRole)
        return next((record for record in self.rows if (record['stage'],record['ordinal'])==tuple(identity)),None)

    def cell_selected(self,row,*_):
        record=self.record_at(row)
        if record is not None:self.selected.emit(record)
