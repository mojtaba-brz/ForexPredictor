"""Read-only campaign history browser for recovered archives."""
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,
                               QPushButton,QListWidget,QListWidgetItem)
from PySide6.QtCore import Qt
from .recovered_campaigns import archived_campaigns


class ArchivedCampaignDialog(QDialog):
    def __init__(self,folder,parent=None):
        super().__init__(parent)
        self.folder=folder;self.page=0;self.campaign=None;self.query=''
        self.setWindowTitle('Archived research campaigns');self.resize(700,470)
        layout=QVBoxLayout(self)
        note=QLabel('Read-only history. Stage states are historical; no archived campaign or final reservation can be run again.')
        note.setWordWrap(True);layout.addWidget(note)
        row=QHBoxLayout();self.search=QLineEdit();self.search.setMaxLength(160)
        self.search.setPlaceholderText('Find campaign by name or ID');row.addWidget(self.search,1)
        find=QPushButton('Find');find.clicked.connect(self.find);row.addWidget(find);self.search.returnPressed.connect(self.find)
        self.back=QPushButton('Back to campaigns');self.back.clicked.connect(self.back_to_campaigns);row.addWidget(self.back);layout.addLayout(row)
        self.items=QListWidget();self.items.itemDoubleClicked.connect(self.open_campaign);layout.addWidget(self.items,1)
        row=QHBoxLayout();self.previous=QPushButton('Previous');self.previous.clicked.connect(lambda:self.move(-1));row.addWidget(self.previous)
        self.next=QPushButton('Next');self.next.clicked.connect(lambda:self.move(1));row.addWidget(self.next)
        self.status=QLabel();self.status.setWordWrap(True);row.addWidget(self.status,1)
        close=QPushButton('Close');close.clicked.connect(self.reject);row.addWidget(close);layout.addLayout(row)
        self.refresh()

    def refresh(self):
        self.items.clear();self.previous.setEnabled(False);self.next.setEnabled(False)
        self.back.setEnabled(self.campaign is not None)
        try:
            packet=archived_campaigns(self.folder,search=self.query,page=self.page,campaign=self.campaign)
            self.page=packet['page']
            for row in packet['rows']:
                label=(f"{row['label']} | {row['created'][:19]} | {row['id'][:10]}" if self.campaign is None
                       else f"Stage {row['ordinal']} | {row['kind']} | {row['state']} | {row['cases']} cases")
                item=QListWidgetItem(label);item.setData(Qt.ItemDataRole.UserRole,row['id']);self.items.addItem(item)
            self.status.setText(f"{packet['total']} records | page {self.page+1}/{packet['pages']}")
            self.previous.setEnabled(self.page>0);self.next.setEnabled(self.page+1<packet['pages'])
        except (ValueError,OSError) as error:self.status.setText(str(error))
        except Exception as error:self.status.setText('Unable to read archived registry: '+str(error))

    def move(self,delta):
        self.page=max(0,self.page+delta);self.refresh()

    def find(self):
        self.query=self.search.text();self.back_to_campaigns()

    def back_to_campaigns(self):
        self.campaign=None;self.page=0;self.refresh()

    def open_campaign(self,item):
        if self.campaign is None:
            self.campaign=item.data(Qt.ItemDataRole.UserRole);self.page=0;self.refresh()
