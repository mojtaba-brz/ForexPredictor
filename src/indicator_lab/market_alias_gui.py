"""Explicit desktop declaration of related markets in the shared exposure ledger."""
import json

from PySide6.QtWidgets import (QCheckBox,QDialog,QFormLayout,QHBoxLayout,QLabel,QLineEdit,
                               QPlainTextEdit,QPushButton,QVBoxLayout)


class RelatedMarketDialog(QDialog):
    def __init__(self,store,parent=None,*,current_market=None):
        super().__init__(parent)
        self.store=store;self.setWindowTitle('Related-market exposure protection');self.resize(720,550)
        layout=QVBoxLayout(self)
        note=QLabel('Use this only for known related source/symbol identities, including renamed feeds. '
                    'Declarations are permanent and transitively linked. Without verified clock equivalence, '
                    'any prior exposure on a related feed blocks new final reservations and final opening, '
                    'even at apparently disjoint dates. An active reservation also blocks related-feed display. '
                    'This does not certify price, clock or feed equivalence.')
        note.setWordWrap(True);layout.addWidget(note)
        form=QFormLayout()
        self.left_source=QLineEdit();self.left_symbol=QLineEdit()
        self.right_source=QLineEdit();self.right_symbol=QLineEdit()
        for label,field in [('First source ID',self.left_source),('First broker symbol',self.left_symbol),
                            ('Second source ID',self.right_source),('Second broker symbol',self.right_symbol)]:
            field.setMaxLength(512);form.addRow(label,field)
        self.synthetic=QCheckBox('Both sources are synthetic fixtures');form.addRow(self.synthetic)
        self.declaration=QLineEdit();self.declaration.setMaxLength(4096)
        form.addRow('Why are the feeds related?',self.declaration)
        layout.addLayout(form)
        if current_market:
            self.left_source.setText(current_market['source_id']);self.left_symbol.setText(current_market['symbol'])
            self.synthetic.setChecked(current_market['synthetic'])
        self.confirm=QCheckBox('All other workspace writers stopped; I accept permanent conservative protection.')
        layout.addWidget(self.confirm)
        self.status=QLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        self.history=QPlainTextEdit();self.history.setReadOnly(True);layout.addWidget(self.history,1)
        row=QHBoxLayout();row.addStretch();close=QPushButton('Close');close.clicked.connect(self.reject);row.addWidget(close)
        self.register=QPushButton('Record related markets');self.register.clicked.connect(self.record);row.addWidget(self.register);layout.addLayout(row)
        for field in (self.left_source,self.left_symbol,self.right_source,self.right_symbol,self.declaration):
            field.textChanged.connect(self.controls)
        self.confirm.toggled.connect(self.controls);self.refresh();self.controls()

    def controls(self,*_):
        self.register.setEnabled(self.confirm.isChecked() and all(field.text().strip() for field in
            (self.left_source,self.left_symbol,self.right_source,self.right_symbol,self.declaration)))

    def refresh(self):
        try:
            records=self.store.related_market_declarations()
            self.history.setPlainText(json.dumps(records,ensure_ascii=False,indent=2))
        except Exception as error:self.status.setText(str(error))

    def record(self):
        if not self.register.isEnabled():return
        left={'source_id':self.left_source.text(),'symbol':self.left_symbol.text(),'synthetic':self.synthetic.isChecked()}
        right={'source_id':self.right_source.text(),'symbol':self.right_symbol.text(),'synthetic':self.synthetic.isChecked()}
        try:
            result=self.store.declare_related_market(left,right,declaration=self.declaration.text())
            self.status.setText('Permanent related-market protection recorded.' if result['added'] else 'This declaration is already retained.')
            self.confirm.setChecked(False);self.refresh()
        except Exception as error:self.status.setText(str(error))
