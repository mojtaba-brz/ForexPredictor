"""Integrated indicator inventory page; scanning runs outside the GUI thread."""
from __future__ import annotations

from pathlib import Path, PureWindowsPath

from PySide6.QtCore import QThread, Signal, Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QFileDialog, QInputDialog, QHBoxLayout, QLabel, QLineEdit,
                              QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .library import LibraryStore, ScanCancelled
from .ui import CollapsibleSection,primary


class ScanWorker(QThread):
    completed = Signal(object)
    failed = Signal(str)
    cancelled = Signal(str)
    progress = Signal(int, str)

    def __init__(self, root, database, parent=None):
        super().__init__(parent)
        self.root, self.database = root, database

    def run(self):
        try:
            store = LibraryStore(self.database)
            report = store.refresh(self.root, cancelled=self.isInterruptionRequested,
                                   progress=lambda count, path: self.progress.emit(count, path))
            self.completed.emit(report)
        except ScanCancelled as error:
            self.cancelled.emit(str(error))
        except Exception as error:
            self.failed.emit(str(error))


class SettingsWorker(QThread):
    completed=Signal(object);failed=Signal(str)
    def __init__(self,database,path,restore,parent=None,target_root=None):
        super().__init__(parent);self.database=database;self.path=path;self.restore=restore;self.target_root=target_root
    def run(self):
        from .settings_backup import export_settings,import_settings
        try:
            store=LibraryStore(self.database)
            if self.restore:value=import_settings(store,self.path,target_root=self.target_root,cancelled=self.isInterruptionRequested)
            else:value=export_settings(store,self.path,cancelled=self.isInterruptionRequested)
            self.completed.emit(value)
        except FileExistsError:self.failed.emit('That backup file already exists. Choose a new name to keep the existing backup.')
        except Exception as error:self.failed.emit(str(error))


class LibraryPage(QWidget):
    configurations_changed=Signal()
    defaults_requested=Signal(object)
    research_requested=Signal(str)
    def __init__(self, database=Path("data/library.sqlite3"), parent=None):
        super().__init__(parent)
        self.database, self.root, self.worker = Path(database), None, None
        self.records={}
        self.advanced=CollapsibleSection('Library and advanced indicator tools',expanded=False)
        layout = QVBoxLayout(self)
        self.folder = QLabel("Choose the intended terminal's MQL5/Indicators folder. No indicators are executed by scanning.")
        self.folder.setWordWrap(True)
        layout.addWidget(self.folder)
        actions = QHBoxLayout()
        self.choose = QPushButton("Choose Indicators folder...")
        self.choose.clicked.connect(self.choose_directory)
        actions.addWidget(self.choose)
        self.scan = QPushButton("Refresh library")
        self.scan.setEnabled(False)
        self.scan.clicked.connect(self.start_scan)
        actions.addWidget(self.scan)
        self.cancel = QPushButton("Cancel")
        self.cancel.setEnabled(False)
        self.cancel.clicked.connect(self.cancel_scan)
        actions.addWidget(self.cancel)
        self.configure = QPushButton("Configure selected...")
        self.configure.clicked.connect(self.configure_selected)
        actions.addWidget(self.configure)
        self.buffers=QPushButton('Buffer wizard...');self.buffers.clicked.connect(self.open_buffer_wizard);actions.addWidget(self.buffers)
        self.advanced.body.addLayout(actions)
        backup=QHBoxLayout()
        self.backup_settings=QPushButton('Back up settings...');self.backup_settings.setToolTip('Save indicator settings and preferences. Research results and holdout records are not included.');self.backup_settings.clicked.connect(self.choose_settings_backup);backup.addWidget(self.backup_settings)
        self.restore_settings=QPushButton('Restore settings...');self.restore_settings.setToolTip('Merge a settings backup without replacing existing names. Exact matching binaries can be rebound after a library refresh.');self.restore_settings.clicked.connect(self.choose_settings_restore);backup.addWidget(self.restore_settings)
        self.advanced.body.addLayout(backup)
        guide=QLabel("Select an indicator and click Start research. The app loads available settings automatically. No configuration files or manual input definitions are required for supported indicators.")
        guide.setWordWrap(True);layout.addWidget(guide)
        filters = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search indicator name or relative path")
        self.search.textChanged.connect(self.populate)
        filters.addWidget(self.search)
        self.favourites = QCheckBox("Favourites only")
        self.favourites.toggled.connect(self.populate)
        filters.addWidget(self.favourites)
        self.enabled = QCheckBox("Enabled only")
        self.enabled.toggled.connect(self.populate)
        filters.addWidget(self.enabled)
        layout.addLayout(filters)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Indicator path", "Enabled", "Favourite", "Status", "SHA-256", "Bytes"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setSortingEnabled(True)
        self.tree.itemChanged.connect(self.preference_changed)
        self.tree.currentItemChanged.connect(self.selection_changed)
        self.tree.itemDoubleClicked.connect(lambda item,column:self.start_research() if column==0 and item.data(0,Qt.UserRole) else None)
        layout.addWidget(self.tree, 1)
        self.selection=QLabel("Select an EX5 file to begin.");self.selection.setWordWrap(True);layout.addWidget(self.selection)
        row=QHBoxLayout()
        self.start=QPushButton("Start research");primary(self.start);self.start.clicked.connect(self.start_research);row.addWidget(self.start,1)
        details=QHBoxLayout()
        self.defaults=QPushButton("Read MT5 defaults");self.defaults.clicked.connect(self.request_defaults);details.addWidget(self.defaults)
        self.research=QPushButton("Use saved settings for research");self.research.clicked.connect(self.request_research);details.addWidget(self.research)
        self.technical=QCheckBox("Technical details");self.technical.toggled.connect(lambda checked:[self.tree.setColumnHidden(i,not checked) for i in (4,5)]);details.addWidget(self.technical);layout.addLayout(row);self.advanced.body.addLayout(details);layout.addWidget(self.advanced)
        for i in (4,5):self.tree.setColumnHidden(i,True)
        self.status = QLabel("No scan yet. Existing library choices are preserved between sessions.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.issues = QLabel()
        self.issues.setWordWrap(True)
        layout.addWidget(self.issues)
        self.populate();self.selection_changed()
        if not self.records:self.advanced.setExpanded(True)

    def selected_entry(self):
        item=self.tree.currentItem();key=item.data(0,Qt.UserRole) if item else None
        return self.records.get(key)

    def selection_changed(self,*_):
        row=self.selected_entry();aliases=self.store().configuration_aliases(row['definition_id']) if row else []
        usable=bool(row and row['observed'] and row['enabled']);self.configure.setEnabled(bool(row));self.buffers.setEnabled(usable and bool(aliases));self.defaults.setEnabled(usable);self.research.setEnabled(usable and bool(aliases));self.start.setEnabled(usable)
        if row:
            self.selection.setText(row['relative_path']+f" | {len(aliases)} saved configuration(s) | "+('Enabled; choose settings or read defaults' if usable else 'Enable and refresh this file before native extraction'))
        else:self.selection.setText('Select an EX5 file (not a folder) to begin.')

    def start_research(self):
        row=self.selected_entry()
        if not row or not row['enabled'] or not row['observed']:return
        aliases=self.store().configuration_aliases(row['definition_id'])
        if aliases:self.request_research()
        else:self.request_defaults()

    def request_defaults(self):
        row=self.selected_entry()
        if row:self.defaults_requested.emit(row)

    def request_research(self):
        row=self.selected_entry()
        if not row:return
        aliases=self.store().configuration_aliases(row['definition_id'])
        if not aliases:return
        if len(aliases)==1:key=aliases[0]['configuration_id']
        else:
            alias,ok=QInputDialog.getItem(self,'Choose saved indicator settings','Configuration',[a['alias'] for a in aliases],0,False)
            if not ok:return
            key=next(a['configuration_id'] for a in aliases if a['alias']==alias)
        self.research_requested.emit(key)

    def edit_configuration(self,row,configuration=None):
        from .configuration_gui import ConfigurationDialog
        dialog=ConfigurationDialog(self.store(),row,self)
        if configuration is not None:
            from .default_setup import observed_input_metadata
            metadata=observed_input_metadata(self.store(),configuration)
            dialog.apply_metadata(metadata,metadata.factory_configuration())
            stem=PureWindowsPath(row['relative_path']).stem
            base=(stem+' default settings')[:120];alias=base;number=1
            existing={item['alias']:item['configuration_id'] for item in self.store().configuration_aliases()}
            while alias in existing and self.store().load_configuration(existing[alias]).definition!=configuration.definition:
                number+=1;alias=base+' ('+str(number)+')'
            dialog.alias.setText(alias)
            named=all(p.name!=f'Input {i+1}' for i,p in enumerate(metadata.parameters))
            dialog.metadata_status('Input names loaded automatically. Review settings and continue.' if named else 'Parameter names could not be retrieved. Numbered inputs are not real names. Advanced settings remain available.')
            if not named and row.get('input_name_warning'):
                dialog.status.setText(dialog.status.text()+' Automatic native name discovery: '+row['input_name_warning'])
        dialog.exec()
        self.configurations_changed.emit();self.selection_changed()
        if dialog.research_configuration_id:self.research_requested.emit(dialog.research_configuration_id)

    def configure_selected(self):
        try:
            row = self.selected_entry()
            if row is None:
                raise ValueError("Select an indicator file, not a folder")
            self.edit_configuration(row)
        except Exception as error:
            self.status.setText("Configuration unavailable: " + str(error))

    def open_buffer_wizard(self):
        try:
            from .buffer_wizard import BufferWizard
            item=self.tree.currentItem();key=item.data(0,Qt.UserRole) if item else None
            row=next((r for r in self.store().entries() if r['location_id']==key),None)
            if row is None:raise ValueError('Select an indicator file first')
            dialog=BufferWizard(self.store(),row,getattr(self,'current_dataset',None),self,locks_path=getattr(self.window(),'locks_path',None))
            parent=self.window()
            if hasattr(parent,'load_path'):dialog.bundle_ready.connect(lambda path:parent.load_path(Path(path)))
            dialog.exec()
        except Exception as error:self.status.setText('Buffer wizard unavailable: '+str(error))

    def store(self):
        return LibraryStore(self.database)

    def choose_directory(self):
        path = QFileDialog.getExistingDirectory(self, "Select this terminal's MQL5/Indicators directory")
        if path:
            self.set_directory(Path(path))

    def set_directory(self, path):
        if self.is_scanning():
            raise RuntimeError("Wait for the current scan or cancel it first")
        self.root = Path(path)
        self.folder.setText(str(self.root))
        self.scan.setEnabled(True)

    def is_scanning(self):
        return self.worker is not None and self.worker.isRunning()

    def start_scan(self):
        if self.root is None or self.is_scanning():
            return
        self.choose.setEnabled(False)
        self.scan.setEnabled(False)
        self.backup_settings.setEnabled(False);self.restore_settings.setEnabled(False)
        self.cancel.setEnabled(True)
        self.issues.clear()
        self.status.setText("Scanning selected folder; previous inventory remains available until completion...")
        self.worker = ScanWorker(self.root, self.database, self)
        self.worker.progress.connect(lambda count, path: self.status.setText(f"Hashed {count} indicators: {path}"))
        self.worker.completed.connect(self.scan_complete)
        self.worker.failed.connect(lambda error: self.status.setText("Scan failed: " + error))
        self.worker.cancelled.connect(self.status.setText)
        self.worker.finished.connect(self.scan_finished)
        self.worker.start()

    def cancel_scan(self):
        if self.is_scanning():
            self.worker.requestInterruption()
            self.status.setText("Cancelling the current operation; existing settings will be retained...")

    def scan_finished(self):
        self.choose.setEnabled(True)
        self.scan.setEnabled(self.root is not None)
        self.cancel.setEnabled(False)
        self.backup_settings.setEnabled(True);self.restore_settings.setEnabled(True)

    def choose_settings_backup(self):
        from datetime import datetime
        name='IndicatorLab-settings-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.json'
        path,_=QFileDialog.getSaveFileName(self,'Back up indicator settings',name,'IndicatorLab settings (*.json)')
        if path:self.backup_to(Path(path))

    def choose_settings_restore(self):
        path,_=QFileDialog.getOpenFileName(self,'Restore indicator settings',filter='IndicatorLab settings (*.json)')
        if path:self.restore_from(Path(path))

    def backup_to(self,path):self.settings_operation(path,False)
    def restore_from(self,path):self.settings_operation(path,True)

    def settings_operation(self,path,restore):
        if self.is_scanning():return
        self.choose.setEnabled(False);self.scan.setEnabled(False);self.backup_settings.setEnabled(False);self.restore_settings.setEnabled(False);self.cancel.setEnabled(True)
        self.issues.clear()
        self.status.setText('Restoring indicator settings...' if restore else 'Backing up indicator settings...')
        self.worker=SettingsWorker(self.database,Path(path),restore,self,target_root=self.root)
        def completed(result):
            if restore:
                self.populate();self.selection_changed();self.configurations_changed.emit()
                unmatched=(' '+str(result['unmatched_items'])+' saved items could not be matched; refresh the indicator folder and restore again.' if result['unmatched_items'] else '')
                self.status.setText(f"Restored {result['added_names']} settings names; {result['rebound_configurations']} configurations were rebound to the selected library, and {result['renamed_conflicts']} conflicts were renamed."+unmatched+' Research results and holdout records were not changed.')
            else:self.status.setText('Indicator settings backed up. Research results and holdout records are not included.')
        self.worker.completed.connect(completed);self.worker.failed.connect(lambda error:self.status.setText('Settings operation failed: '+error))
        self.worker.finished.connect(self.scan_finished);self.worker.start()

    def scan_complete(self, report):
        self.status.setText(f"Found {len(report['records'])} indicators. Compatibility is unprobed; select a file to configure its declared inputs.")
        if report["issues"]:
            self.issues.setText(f"{len(report['issues'])} scan issues. Hover here for paths and reasons.")
            self.issues.setToolTip("\n".join(f"{i['path']}: {i['reason']}" for i in report["issues"]))
        self.populate()

    def populate(self, *_):
        if not self.database.exists():
            return
        try:
            store = self.store()
            if self.root is None:
                self.root = store.last_directory()
                if self.root is not None:
                    self.folder.setText(str(self.root))
                    self.scan.setEnabled(not self.is_scanning())
            records = store.entries(search=self.search.text(), favourites_only=self.favourites.isChecked(),
                                           enabled_only=self.enabled.isChecked())
            current=self.tree.currentItem();selected=current.data(0,Qt.UserRole) if current else None
            self.records={r['location_id']:r for r in records}
            self.tree.blockSignals(True)
            self.tree.clear()
            folders = {}
            for record in records:
                root_key = (record["scope_id"], "")
                if root_key not in folders:
                    folders[root_key] = QTreeWidgetItem(self.tree, [Path(record["root"]).name + " [" + record["scope_id"][:8] + "]"])
                    folders[root_key].setToolTip(0, record["root"])
                parent = folders[root_key]
                parts = Path(record["relative_path"]).parts
                for depth, part in enumerate(parts[:-1], 1):
                    key = (record["scope_id"], "/".join(parts[:depth]))
                    if key not in folders:
                        folders[key] = QTreeWidgetItem(parent, [part])
                    parent = folders[key]
                status = "Unprobed" if record["observed"] else "Not observed in latest scan"
                if record["duplicate_filename"]:
                    status += "; duplicate filename"
                item = QTreeWidgetItem(parent, [parts[-1], "", "", status,
                                                record["binary_sha256"][:16] + "...", str(record["size_bytes"])])
                item.setData(0, Qt.UserRole, record["location_id"])
                if record["location_id"]==selected:self.tree.setCurrentItem(item)
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(1, Qt.Checked if record["enabled"] else Qt.Unchecked)
                item.setCheckState(2, Qt.Checked if record["favourite"] else Qt.Unchecked)
                item.setToolTip(0, record["relative_path"])
                item.setToolTip(4, record["binary_sha256"])
                item.setToolTip(3, "Inventory is not proof of compilation, successful loading, buffer count or indicator semantics.")
            if self.search.text():
                self.tree.expandAll()
            else:
                self.tree.expandToDepth(1)
            for column in range(4):
                self.tree.resizeColumnToContents(column)
        except Exception as error:
            self.status.setText("Library unavailable: " + str(error))
        finally:
            self.tree.blockSignals(False)
            self.selection_changed()

    def preference_changed(self, item, column):
        key = item.data(0, Qt.UserRole)
        if not key or column not in (1, 2):
            return
        try:
            preference = "enabled" if column == 1 else "favourite"
            self.store().set_preferences(key, **{preference: item.checkState(column) == Qt.Checked})
            QTimer.singleShot(0, self.populate)
        except Exception as error:
            self.status.setText("Could not save library choice: " + str(error))
