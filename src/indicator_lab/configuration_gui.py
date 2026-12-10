"""Typed preset editor. Names/values are loaded explicitly, never guessed."""
import json
from pathlib import Path, PureWindowsPath

from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,QPlainTextEdit,QCheckBox,QWidget,QScrollArea)
from PySide6.QtCore import Qt

from .configurations import IndicatorConfiguration, TypedParameter, TYPE_NAMES, configuration_from_profile
from .domain import canonical_json
from .library import IndicatorDefinition
from .storage import load_bundle
from .input_metadata import InputMetadata,ParameterSpec,EnumChoice
from .ui import CollapsibleSection,primary,fit_initial_window


class ConfigurationDialog(QDialog):
    def __init__(self, store, entry, parent=None):
        super().__init__(parent)
        self.store = store
        self.definition = IndicatorDefinition(**{k: entry[k] for k in ("schema_version", "scope_id", "relative_path", "binary_sha256")})
        self.loaded = None;self.metadata=None;self.bound_profile=None;self.research_configuration_id=None
        self.setWindowTitle("Indicator inputs and saved configurations")
        fit_initial_window(self,860,680)
        outer=QVBoxLayout(self);self.body_scroll=QScrollArea();self.body_scroll.setWidgetResizable(True)
        body=QWidget();layout=QVBoxLayout(body);self.body_scroll.setWidget(body);outer.addWidget(self.body_scroll,1)
        label = QLabel(PureWindowsPath(entry["relative_path"]).stem)
        label.setToolTip(entry['relative_path']+'\nSHA-256: '+entry['binary_sha256'])
        label.setWordWrap(True)
        layout.addWidget(label)
        imports = QHBoxLayout()
        for caption, handler in [("Load input profile...", self.choose_profile),
                                 ("Load inputs from bundle...", self.choose_bundle),
                                 ("Import preset...", self.choose_preset)]:
            button = QPushButton(caption)
            button.clicked.connect(handler)
            imports.addWidget(button)
        hint=QLabel("Review the settings or change their values. Keep the defaults if you are unsure. Importing a configuration is optional.")
        hint.setWordWrap(True);layout.addWidget(hint)
        saved = QHBoxLayout()
        self.saved = QComboBox()
        self.saved.setPlaceholderText('No saved settings yet')
        self.reload_aliases()
        saved.addWidget(self.saved, 1)
        button = self.load_saved = QPushButton("Load saved")
        button.setEnabled(bool(self.saved.count()));button.setToolTip('Choose a saved configuration first.' if not self.saved.count() else 'Load the selected saved settings.')
        button.clicked.connect(lambda: self.attempt(lambda: self.set_saved_configuration(self.store.load_configuration(self.saved.currentData()))))
        saved.addWidget(button)
        layout.addLayout(saved)
        row=QHBoxLayout();self.metadata_saved=QComboBox();row.addWidget(self.metadata_saved,1)
        for caption,handler in [('Load metadata',self.load_metadata),('Edit metadata...',self.edit_metadata),('Save metadata',self.save_metadata),('Export metadata...',self.export_metadata)]:
            button=QPushButton(caption);button.clicked.connect(lambda checked=False,fn=handler:self.attempt(fn));row.addWidget(button)
        self.advanced=CollapsibleSection('Advanced input definitions and tools',expanded=False)
        self.advanced.body.addLayout(imports)
        self.advanced.body.addLayout(row);self.reload_metadata()
        self.provenance=QLabel();self.provenance.setWordWrap(True);self.provenance.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.advanced.body.addWidget(self.provenance)
        self.table = QTableWidget(0, 4)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setHorizontalHeaderLabels(["Position", "Parameter name", "MQL type", "Value"])
        layout.addWidget(self.table, 1)
        manual=QHBoxLayout()
        add=QPushButton("Add input manually");add.clicked.connect(lambda:self.attempt(self.add_manual_input));manual.addWidget(add)
        remove=QPushButton("Remove selected input");remove.clicked.connect(lambda:self.attempt(self.remove_manual_input));manual.addWidget(remove);manual.addStretch()
        self.advanced.body.addLayout(manual)
        self.alias = QLineEdit()
        self.alias.setPlaceholderText("Saved alias; use another name to keep separate settings")
        layout.addWidget(self.alias)
        actions = QHBoxLayout()
        for caption, handler in [("Reset loaded values", lambda: self.set_configuration(self.loaded) if self.loaded else None),
                                 ('Calculation sources...',self.edit_sources),
                                 ('Reset declared defaults',self.reset_defaults),('Parameter lists/ranges...',self.open_parameter_plan),
                                 ("Save / clone settings", self.save), ("Export preset...", self.export)]:
            button = QPushButton(caption)
            button.clicked.connect(lambda checked=False, fn=handler: self.attempt(fn))
            actions.addWidget(button)
        self.advanced.body.addLayout(actions)
        layout.addWidget(self.advanced)
        use=self.continue_button=QPushButton("Save and continue");primary(use);use.clicked.connect(lambda:self.attempt(self.save_and_use));outer.addWidget(use)
        self.status = QLabel("Select saved settings or read MT5 defaults from the Indicators page. Manual schema entry is an optional advanced recovery tool.")
        self.status.setWordWrap(True)
        outer.addWidget(self.status)
        self.table.setColumnHidden(0,True);self.table.setColumnHidden(2,True)
        self.advanced.toggle.toggled.connect(lambda expanded:[self.table.setColumnHidden(i,not expanded) for i in (0,2)])
        reset=QPushButton("Reset to defaults");reset.clicked.connect(lambda:self.attempt(self.reset_defaults if self.metadata is not None else lambda:self.set_configuration(self.loaded) if self.loaded is not None else None))
        layout.insertWidget(layout.indexOf(self.advanced),reset)

    def reload_aliases(self):
        self.saved.clear()
        for row in self.store.configuration_aliases(self.definition.definition_id):
            self.saved.addItem(row["alias"], row["configuration_id"])
        if hasattr(self,'load_saved'):self.load_saved.setEnabled(bool(self.saved.count()))

    def attempt(self, action):
        try:
            action()
        except Exception as error:
            self.status.setText("Could not apply inputs: " + str(error))

    def set_saved_configuration(self,config):
        from .source_graph import SourceGraphConfiguration
        from .input_names import saved_named_metadata
        self.metadata=None;self.bound_profile=None
        if not isinstance(config,SourceGraphConfiguration):
            self.metadata=saved_named_metadata(self.store,config)
        self.set_configuration(config)
        if self.metadata:self.metadata_status('Saved settings loaded. Change values or continue with these settings.')

    def metadata_status(self,text):
        self.status.setText(text)
        provenance=self.metadata.default_provenance if self.metadata is not None else ''
        self.status.setToolTip(provenance);self.provenance.setText(provenance)

    def set_configuration(self, config):
        if config is None or config.definition != self.definition:
            raise ValueError("Preset belongs to a different indicator path/hash/scope")
        self.loaded = config
        from .source_graph import SourceGraphConfiguration
        graph=isinstance(config,SourceGraphConfiguration)
        self.table.setEnabled(not graph)
        if graph:self.metadata=None;self.bound_profile=None
        detached=False
        if self.metadata and (len(config.parameters)!=len(self.metadata.parameters) or any(p.mql_type!=s.mql_type for p,s in zip(config.parameters,self.metadata.parameters))):
            self.metadata=None;self.bound_profile=None;detached=True
        index = self.saved.findData(config.configuration_id)
        if index >= 0:
            self.saved.setCurrentIndex(index)
        self.table.setRowCount(0);self.table.setRowCount(len(config.parameters))
        for i, parameter in enumerate(config.parameters):
            spec=self.metadata.parameters[i] if self.metadata else None
            position = QTableWidgetItem(str(i))
            position.setFlags(position.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(i, 0, position)
            name=QTableWidgetItem((spec.label or spec.name) if spec else (parameter.name or f'Input {i+1}'))
            if spec:name.setFlags(name.flags()&~Qt.ItemIsEditable);name.setToolTip((spec.label or spec.name)+'; '+spec.description+'; '+spec.unit+f'; bounds {spec.minimum} .. {spec.maximum}')
            name.setData(Qt.UserRole,parameter.name)
            self.table.setItem(i,1,name)
            types = QComboBox()
            for key, name in TYPE_NAMES.items():
                types.addItem(name, key)
            types.setCurrentIndex(types.findData(parameter.mql_type))
            types.setEnabled(self.metadata is None)
            self.table.setCellWidget(i, 2, types)
            self.table.setItem(i, 3, QTableWidgetItem(("true" if parameter.value else "false") if parameter.mql_type == 1 else parameter.wire_text()))
            choices=spec.choices if spec else ()
            if spec and parameter.mql_type==1 and not choices:
                check=QCheckBox('On' if parameter.value else 'Off');check.setChecked(parameter.value)
                check.setAccessibleName(spec.label or spec.name)
                check.toggled.connect(lambda enabled,control=check:control.setText('On' if enabled else 'Off'))
                self.table.setCellWidget(i,3,check)
            elif choices:
                combo=QComboBox()
                for choice in choices:combo.addItem(choice.label+' ('+TypedParameter(parameter.mql_type,choice.value).wire_text()+')',choice.value)
                index=combo.findData(parameter.value)
                if index<0:combo.addItem('Unlisted: '+parameter.wire_text(),parameter.value);index=combo.count()-1
                combo.setCurrentIndex(index);self.table.setCellWidget(i,3,combo)
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(1,max(280,self.table.columnWidth(1)))
        self.table.setColumnWidth(3, 240)
        self.status.setText(f"Loaded {len(config.parameters)} ordered inputs. Reset restores these loaded values; Save creates an immutable configuration.")
        if graph:self.status.setText(f'Loaded calculation graph with {len(config.nodes)} node(s). Edit inputs and links with Calculation sources. Save/export preserves the entire graph.')
        if detached:self.status.setText(self.status.text()+' Previous metadata layout differs; choose matching metadata before applying its constraints.')

    def manual_parameters(self):
        from .source_graph import SourceGraphConfiguration
        if self.metadata or isinstance(self.loaded,SourceGraphConfiguration):
            raise ValueError("This configuration has an explicit schema or source graph; use its existing editor.")
        return list(self.current_configuration(False).parameters) if self.loaded is not None else []

    def add_manual_input(self):
        parameters=self.manual_parameters()
        parameters.append(TypedParameter(7,0,f"Input {len(parameters)+1}"))
        self.set_configuration(IndicatorConfiguration(self.definition,tuple(parameters)))
        self.table.setCurrentCell(len(parameters)-1,3)
        self.status.setText("Enter the actual input type and value in MT5 declaration order. The new zero is a placeholder, not a discovered default.")

    def remove_manual_input(self):
        parameters=self.manual_parameters();index=self.table.currentRow()
        if not 0<=index<len(parameters):raise ValueError("Select an input row to remove")
        del parameters[index]
        self.set_configuration(IndicatorConfiguration(self.definition,tuple(parameters)))
        self.status.setText("Manual input removed. Verify the complete ordered input layout before saving.")

    def save_and_use(self):
        self.research_configuration_id=self.save()
        self.accept()

    def current_configuration(self,validate_metadata=True):
        if self.loaded is None:
            raise ValueError("Load an explicit input schema/default bundle first")
        from .source_graph import SourceGraphConfiguration
        if isinstance(self.loaded,SourceGraphConfiguration):return self.loaded
        parameters = []
        for i in range(self.table.rowCount()):
            kind = self.table.cellWidget(i, 2).currentData()
            text = self.table.item(i, 3).text()
            combo=self.table.cellWidget(i,3)
            if isinstance(combo,QCheckBox):value=combo.isChecked()
            elif combo is not None:value=combo.currentData()
            elif kind == 14:
                value = text
            elif kind == 1:
                if text.casefold() not in ("true", "false"):
                    raise ValueError(f"Input {i}: boolean must be true or false")
                value = text.casefold() == "true"
            elif kind in (12, 13):
                value = float(text)
            else:
                value = int(text, 16) if text.lower().startswith(("0x", "-0x")) else int(text)
            item=self.table.item(i,1)
            name=self.metadata.parameters[i].name if self.metadata else item.text()
            if not self.metadata and item.data(Qt.UserRole)=='' and name==f'Input {i+1}':name=''
            parameters.append(TypedParameter(kind, value, name))
        config=IndicatorConfiguration(self.definition, tuple(parameters))
        if self.metadata and validate_metadata:self.metadata.validate_configuration(config)
        return config

    def choose_profile(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select matching manual input profile", filter="JSON (*.json)")
        if path:
            self.attempt(lambda: self.load_profile(Path(path)))

    def load_profile(self, path):
        document=json.loads(path.read_text(encoding='utf-8'))
        if document.get('schema')=='indicator_lab.example_profile':
            from .profile_templates import bind_template
            profile=bind_template(self.definition,document);self.bound_profile=profile
            self.apply_metadata(profile.metadata,profile.configuration);self.alias.setText(profile.name)
            self.status.setText('Loaded explicit '+profile.family+' template. Save installs its settings, buffer and rule schemas; rules are illustrative.')
        elif set(document)=={'schema_version','definition','parameters','default_provenance'}:
            self.bound_profile=None;self.apply_metadata(InputMetadata.from_dict(document))
        else:
            self.bound_profile=None
            config=configuration_from_profile(self.definition,document)
            metadata=InputMetadata(self.definition,tuple(ParameterSpec(p.name or f'Input {i}',p.mql_type,p.value) for i,p in enumerate(config.parameters)),
                'Declared manual/source profile defaults from '+path.name+'; source hash '+str(document.get('source_sha256','not supplied')))
            self.apply_metadata(metadata,config)

    def reload_metadata(self):
        self.metadata_saved.clear()
        for row in self.store.input_metadata_aliases(self.definition.definition_id):self.metadata_saved.addItem(row['alias'],row['id'])
        if self.metadata:
            index=self.metadata_saved.findData(self.metadata.metadata_id)
            if index>=0:self.metadata_saved.setCurrentIndex(index)
            if hasattr(self,'alias'):
                preferred=self.metadata_saved.findText(self.alias.text().strip())
                if preferred>=0 and self.metadata_saved.itemData(preferred)==self.metadata.metadata_id:self.metadata_saved.setCurrentIndex(preferred)

    def apply_metadata(self,metadata,configuration=None):
        from .source_graph import SourceGraphConfiguration
        if isinstance(configuration or self.loaded,SourceGraphConfiguration):
            raise ValueError('Scalar metadata cannot replace graph inputs; edit the complete calculation graph explicitly')
        if metadata.definition!=self.definition:raise ValueError('Input metadata belongs to another path/hash/scope')
        config=configuration or (self.current_configuration(False) if self.loaded else metadata.factory_configuration())
        if len(config.parameters)!=len(metadata.parameters) or any(p.mql_type!=s.mql_type for p,s in zip(config.parameters,metadata.parameters)):
            raise ValueError('Metadata types/layout differ; explicitly load its declared defaults to change the layout')
        self.metadata=metadata;self.set_configuration(config)
        self.metadata_status('Parameter names loaded. Your current values are preserved.')

    def reset_defaults(self):
        if self.metadata is None:raise ValueError('Load declared defaults metadata first; factory values are not inferred')
        self.set_configuration(self.metadata.factory_configuration());self.metadata_status('Default values restored. Their source is available in Advanced.')

    def load_metadata(self):
        self.apply_metadata(self.store.load_input_metadata(self.metadata_saved.currentData()))

    def save_metadata(self):
        if self.metadata is None:raise ValueError('Declare input metadata first')
        self.store.save_input_metadata(self.metadata,self.alias.text());self.reload_metadata()
        self.status.setText('Saved immutable input metadata '+self.metadata.metadata_id)

    def export_metadata(self):
        if self.metadata is None:raise ValueError('Declare input metadata first')
        path,_=QFileDialog.getSaveFileName(self,'Export input metadata snapshot',filter='JSON (*.json)')
        if path:Path(path).write_bytes(canonical_json(self.metadata.to_dict()))

    def edit_metadata(self):
        if self.metadata is None:
            config=self.current_configuration(False) if self.loaded else IndicatorConfiguration(self.definition,())
            value=InputMetadata(self.definition,tuple(ParameterSpec(p.name or f'Input {i}',p.mql_type,p.value) for i,p in enumerate(config.parameters)),
                'Manual defaults declared by owner; not automatically discovered')
        else:value=self.metadata
        dialog=QDialog(self);dialog.setWindowTitle('Explicit input metadata: names, choices, defaults and bounds');dialog.resize(900,700)
        layout=QVBoxLayout(dialog);editor=QPlainTextEdit(canonical_json(value.to_dict()).decode());layout.addWidget(editor,1);message=QLabel();message.setWordWrap(True);layout.addWidget(message)
        def apply(defaults):
            try:
                text=editor.toPlainText()
                if len(text.encode('utf-8'))>1048576:raise ValueError('Metadata exceeds 1 MiB')
                metadata=InputMetadata.from_dict(json.loads(text))
                self.apply_metadata(metadata,metadata.factory_configuration() if defaults else None);dialog.accept()
            except Exception as error:message.setText(str(error))
        row=QHBoxLayout()
        for label,defaults in [('Apply to current values',False),('Load declared defaults',True)]:
            button=QPushButton(label);button.clicked.connect(lambda checked=False,reset=defaults:apply(reset));row.addWidget(button)
        layout.addLayout(row);dialog.exec()

    def open_parameter_plan(self):
        from .source_graph import SourceGraphConfiguration
        if isinstance(self.loaded,SourceGraphConfiguration):raise ValueError('Graph parameter axes are not yet supported; scalar planning cannot discard dependencies')
        if self.metadata is None:raise ValueError('Declare input metadata before planning axes')
        from .parameter_plan_gui import ParameterPlanDialog
        dialog=ParameterPlanDialog(self.store,self.current_configuration(),self.metadata,self);dialog.exec()

    def edit_sources(self):
        from .source_graph_gui import SourceGraphDialog
        dialog=SourceGraphDialog(self.store,self.current_configuration(),self)
        if dialog.exec()==QDialog.Accepted:self.set_configuration(dialog.result_configuration)

    def choose_preset(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import configuration preset", filter="JSON (*.json)")
        if path:
            self.attempt(lambda: self.set_configuration(IndicatorConfiguration.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))))

    def choose_bundle(self):
        path = QFileDialog.getExistingDirectory(self, "Select a validated extraction bundle")
        if path:
            self.attempt(lambda: self.load_inputs_bundle(Path(path)))

    def load_inputs_bundle(self, path):
        dataset = load_bundle(path)
        indicator = dataset.manifest["indicator"]
        if (indicator.get("sha256") != self.definition.binary_sha256
                or PureWindowsPath(indicator.get("relative_path", "") + ".ex5") != PureWindowsPath(self.definition.relative_path)):
            raise ValueError("Bundle does not match the selected EX5 path/hash")
        if dataset.buffer_definitions:
            self.set_configuration(IndicatorConfiguration.from_dict(indicator["configuration"]))
            return
        returned = indicator["typed_parameters"]
        if not returned or returned[0]["mql_type"] != 14:
            raise ValueError("Custom indicator-name slot not present")
        self.set_configuration(IndicatorConfiguration(self.definition, tuple(
            TypedParameter(p["mql_type"], bool(p["value"]) if p["mql_type"] == 1 else p["value"], f"MQL input {i}")
            for i, p in enumerate(returned[1:]))))

    def save(self):
        config = self.current_configuration()
        key = self.store.save_configuration(config, self.alias.text())
        if self.metadata:self.store.save_input_metadata(self.metadata,self.alias.text())
        template_saved=self.bound_profile is not None and config==self.bound_profile.configuration
        if template_saved:self.bound_profile.save(self.store,self.alias.text())
        self.reload_aliases()
        self.saved.setCurrentText(self.alias.text().strip())
        self.reload_metadata()
        self.status.setText("Settings saved." + (' Matching outputs and rules are ready.' if template_saved else ' Previous versions are retained.'))
        self.status.setToolTip('Configuration: '+key)

        return key

    def export(self):
        config = self.current_configuration()
        path, _ = QFileDialog.getSaveFileName(self, "Export typed preset", filter="JSON (*.json)")
        if path:
            Path(path).write_bytes(canonical_json(config.to_dict()))
            self.status.setText("Exported typed preset: " + path)
