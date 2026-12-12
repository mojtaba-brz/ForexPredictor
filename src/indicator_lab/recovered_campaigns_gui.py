"""Read-only campaign history browser for recovered archives."""
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,
                               QPushButton,QListWidget,QListWidgetItem,QCheckBox,QComboBox,QFileDialog,QMessageBox,QPlainTextEdit)
from PySide6.QtCore import Qt
from .recovered_campaigns import archived_campaigns


class ArchivedCampaignDialog(QDialog):
    def __init__(self,folder,parent=None,*,store=None):
        super().__init__(parent)
        self.folder=folder;self.page=0;self.campaign=None;self.stage=None;self.query='';self.store=store;self.registration=None
        self.setWindowTitle('Archived research campaigns');self.resize(700,470)
        layout=QVBoxLayout(self)
        note=QLabel('Read-only history. Stage states are historical; no archived campaign or final reservation can be run again.')
        note.setWordWrap(True);layout.addWidget(note)
        row=QHBoxLayout();self.search=QLineEdit();self.search.setMaxLength(160)
        self.search.setPlaceholderText('Find campaign by name or ID');row.addWidget(self.search,1)
        find=QPushButton('Find');find.clicked.connect(self.find);row.addWidget(find);self.search.returnPressed.connect(self.find)
        self.back=QPushButton('Back to campaigns');self.back.clicked.connect(self.go_back);row.addWidget(self.back);layout.addLayout(row)
        self.items=QListWidget();self.items.itemDoubleClicked.connect(self.open_campaign);layout.addWidget(self.items,1)
        row=QHBoxLayout();self.previous=QPushButton('Previous');self.previous.clicked.connect(lambda:self.move(-1));row.addWidget(self.previous)
        self.next=QPushButton('Next');self.next.clicked.connect(lambda:self.move(1));row.addWidget(self.next)
        self.status=QLabel();self.status.setWordWrap(True);row.addWidget(self.status,1)
        close=QPushButton('Close');close.clicked.connect(self.reject);row.addWidget(close);layout.addLayout(row)
        self.register=QPushButton('Register as new coarse campaign...');self.register.clicked.connect(self.choose_registration);layout.addWidget(self.register)
        self.register.setVisible(store is not None);self.register.setEnabled(False);self.items.currentItemChanged.connect(self.selection_changed)
        self.family=QPushButton('Register complete coarse family from stage map...');self.family.clicked.connect(self.choose_family);layout.addWidget(self.family)
        self.family.setVisible(store is not None);self.family.setEnabled(False)
        self.refresh()

    def refresh(self):
        self.items.clear();self.previous.setEnabled(False);self.next.setEnabled(False);self.register.setEnabled(False)
        self.back.setEnabled(self.campaign is not None)
        self.back.setText('Back to stages' if self.stage is not None else 'Back to campaigns')
        self.family.setEnabled(False)
        try:
            packet=archived_campaigns(self.folder,search=self.query,page=self.page,campaign=self.campaign,stage=self.stage)
            self.page=packet['page']
            for row in packet['rows']:
                if self.stage is not None:
                    item=QListWidgetItem(f"Case {row['ordinal']} | workflow trial {row['local_ordinal']}")
                    item.setData(Qt.ItemDataRole.UserRole,row['ordinal']);self.items.addItem(item)
                    continue
                label=(f"{row['label']} | {row['created'][:19]} | {row['id'][:10]}" if self.campaign is None
                       else f"Stage {row['ordinal']} | {row['kind']} | {row['state']} | {row['cases']} cases")
                item=QListWidgetItem(label);item.setData(Qt.ItemDataRole.UserRole,row['id']);item.setData(Qt.ItemDataRole.UserRole+1,row.get('kind'));self.items.addItem(item)
            self.status.setText(f"{packet['total']} records | page {self.page+1}/{packet['pages']}")
            self.family.setEnabled(self.store is not None and self.campaign is not None and self.stage is None and packet['total']>0)
            self.previous.setEnabled(self.page>0);self.next.setEnabled(self.page+1<packet['pages'])
        except (ValueError,OSError) as error:self.status.setText(str(error))
        except Exception as error:self.status.setText('Unable to read archived registry: '+str(error))

    def move(self,delta):
        self.page=max(0,self.page+delta);self.refresh()

    def find(self):
        self.query=self.search.text();self.back_to_campaigns()

    def back_to_campaigns(self):
        self.campaign=None;self.stage=None;self.page=0;self.refresh()

    def go_back(self):
        if self.stage is not None:
            self.stage=None;self.page=0;self.refresh()
        else:self.back_to_campaigns()

    def open_campaign(self,item):
        if self.campaign is None:
            self.campaign=item.data(Qt.ItemDataRole.UserRole);self.page=0;self.refresh()
        elif self.stage is None:
            self.stage=item.data(Qt.ItemDataRole.UserRole);self.page=0;self.refresh()
        else:
            self.open_result(item.data(Qt.ItemDataRole.UserRole))

    def open_result(self,ordinal):
        from .recovered_results import archived_case_result
        try:
            status,result=archived_case_result(self.folder,self.campaign,self.stage,ordinal)
            if result is None:
                self.status.setText(status);return
            summary,_=result
            dialog=QDialog(self);dialog.setWindowTitle(f'Archived case {ordinal} — verified discovery summary');dialog.resize(780,480)
            layout=QVBoxLayout(dialog);note=QLabel(status+' — read-only, descriptive discovery only.');layout.addWidget(note)
            view=QPlainTextEdit();view.setReadOnly(True);layout.addWidget(view)
            layout.addWidget(QLabel(f'{len(summary)} rows; table shows the chart page and up to 100 columns.'))
            from .archived_chart import ArchivedSummaryChart, MAX_ROWS
            chart=ArchivedSummaryChart(summary,dialog)
            def show_rows(start,end):
                view.setPlainText(summary.iloc[start:end].to_string(index=False,max_cols=100))
            chart.pageChanged.connect(show_rows)
            show_rows(0,min(MAX_ROWS,len(summary)))
            layout.addWidget(chart,2)
            close=QPushButton('Close');close.clicked.connect(dialog.accept);layout.addWidget(close);dialog.exec()
        except Exception as error:
            self.status.setText('Cannot verify historical result: '+str(error))


    def selection_changed(self,*_):
        item=self.items.currentItem()
        self.register.setEnabled(self.store is not None and self.campaign is not None and self.stage is None and item is not None
                                 and item.data(Qt.ItemDataRole.UserRole+1)=='coarse')

    def choose_registration(self):
        item=self.items.currentItem()
        if not self.register.isEnabled() or item is None:return
        dialog=FreshCampaignDialog(self.store,self)
        if dialog.exec():
            self.registration=(self.campaign,item.data(Qt.ItemDataRole.UserRole),dialog.reservation,
                               dialog.extraction,dialog.label.text(),dialog.declaration.text())
            self.accept()


    def choose_family(self):
        if not self.family.isEnabled():return
        path,_=QFileDialog.getOpenFileName(self,'Select JSON mapping of all archived coarse stage IDs to fresh extraction IDs',filter='JSON (*.json)')
        if not path:return
        try:
            from .recover_campaign import load_stage_map
            mapping=load_stage_map(path)
        except (ValueError,OSError) as error:
            QMessageBox.warning(self,'Invalid stage map',str(error));return
        dialog=FreshCampaignDialog(self.store,self,stage_map=mapping)
        if dialog.exec():
            self.registration=(self.campaign,mapping,dialog.reservation,None,dialog.label.text(),dialog.declaration.text())
            self.accept()


class FreshCampaignDialog(QDialog):
    def __init__(self,store,parent=None,*,stage_map=None):
        super().__init__(parent);self.setWindowTitle('New campaign from archived coarse definition');self.resize(600,280)
        self.reservation=None;self.extraction=None;self.stage_map=stage_map
        layout=QVBoxLayout(self)
        note=QLabel('Choose a newly reserved final period and a fresh extraction plan for the same feed, symbol and timeframe. '
                    'Only a matching coarse definition is reused; prior attempts, refinements and finalists remain archived. '
                    'No extraction or final evaluation starts automatically.')
        note.setWordWrap(True);layout.addWidget(note)
        self.label=QLineEdit();self.label.setMaxLength(160);self.label.setPlaceholderText('New campaign label');layout.addWidget(self.label)
        self.reservations=QComboBox()
        for row in store.validation.recent():
            if row['status']=='reserved':self.reservations.addItem(row['plan_id'],row['plan_id'])
        layout.addWidget(QLabel('New unopened reservation'));layout.addWidget(self.reservations)
        self.extractions=QLineEdit();self.extractions.setMaxLength(32);self.extractions.setPlaceholderText('Full 32-character ID of fresh extraction plan')
        extraction_label=QLabel('Fresh extraction plan ID');layout.addWidget(extraction_label);layout.addWidget(self.extractions)
        if stage_map is not None:
            extraction_label.setText(f'{len(stage_map)} mapped coarse stages; all mappings will be verified before registration.')
            self.extractions.hide()
        self.declaration=QLineEdit();self.declaration.setMaxLength(4096);self.declaration.setPlaceholderText('Declare new research question, prior exposure and fresh period');layout.addWidget(self.declaration)
        self.confirm=QCheckBox('All other workspace writers stopped; no archived final is being reused.');layout.addWidget(self.confirm)
        row=QHBoxLayout();row.addStretch();cancel=QPushButton('Cancel');cancel.clicked.connect(self.reject);row.addWidget(cancel)
        self.register=QPushButton('Register only');self.register.clicked.connect(self.choose);row.addWidget(self.register);layout.addLayout(row)
        for field in (self.label,self.extractions,self.declaration):field.textChanged.connect(self.controls)
        self.reservations.currentIndexChanged.connect(self.controls);self.confirm.toggled.connect(self.controls);self.controls()

    def controls(self,*_):
        import re
        self.register.setEnabled(bool(self.reservations.currentData() and self.label.text().strip()
            and (self.stage_map is not None or re.fullmatch('[a-f0-9]{32}',self.extractions.text().strip())) and self.declaration.text().strip()
            and self.confirm.isChecked()))

    def choose(self):
        if not self.register.isEnabled():return
        self.reservation=self.reservations.currentData();self.extraction=self.extractions.text().strip();self.accept()
