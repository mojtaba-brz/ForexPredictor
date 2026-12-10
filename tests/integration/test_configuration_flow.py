import json

import pytest

from indicator_lab.cli import main
from indicator_lab.configurations import IndicatorConfiguration, TypedParameter
from indicator_lab.library import IndicatorDefinition, LibraryStore


def catalog(tmp_path):
    data = tmp_path/'terminal'
    root = data/'MQL5/Indicators'
    root.mkdir(parents=True)
    (data/'MQL5/Files').mkdir()
    (root/'test.ex5').write_bytes(b'explicit fake binary fixture')
    store = LibraryStore(tmp_path/'library.sqlite3')
    row = store.refresh(root)['records'][0]
    definition = IndicatorDefinition(**{k: row[k] for k in ('schema_version','scope_id','relative_path','binary_sha256')})
    return data, store, row, definition


def test_preset_cli_roundtrip_enforces_enabled_current_binary(tmp_path, capsys):
    data, store, row, definition = catalog(tmp_path)
    value = IndicatorConfiguration(definition, (TypedParameter(7, 10),))
    store.save_configuration(value, 'default')
    output = tmp_path/'preset.json'
    base = ['configuration','--database',str(store.path)]
    assert main([*base,'export','default','--output',str(output)]) == 0
    assert main([*base,'import',str(output),'--alias','clone']) == 0
    assert store.load_configuration('clone') == value
    args = ['enqueue','--terminal-data',str(data),'--symbol','EURUSD','--start','1','--stop','2',
            '--configuration','clone','--library',str(store.path),'--buffers','2','0','--warmup','0']
    capsys.readouterr()
    assert main(args) == 0
    published = json.loads(capsys.readouterr().out)
    request = json.loads((data/'MQL5/Files/IndicatorLab/v1/jobs'/published['job_id']/'request.json').read_text())
    assert request['protocol_version'] == 2 and [b['index'] for b in request['buffers']] == [2,0]
    store.set_preferences(row['location_id'], enabled=False)
    assert main(args) == 2
    store.set_preferences(row['location_id'], enabled=True)
    (data/'MQL5/Indicators/test.ex5').write_bytes(b'changed binary')
    assert main(args) == 2


def test_typed_editor_load_edit_clone_reset_and_error(tmp_path):
    from PySide6.QtWidgets import QApplication
    from indicator_lab.configuration_gui import ConfigurationDialog
    app = QApplication.instance() or QApplication([])
    _, store, row, definition = catalog(tmp_path)
    initial = IndicatorConfiguration(definition, (TypedParameter(7, 10, 'Period'), TypedParameter(1, False, 'Flag')))
    dialog = ConfigurationDialog(store, row)
    dialog.set_configuration(initial)
    dialog.alias.setText('default')
    dialog.save()
    dialog.table.item(0,3).setText('20')
    dialog.table.item(1,3).setText('true')
    dialog.alias.setText('edited')
    dialog.save()
    edited = store.load_configuration('edited')
    assert edited.parameters[0].value == 20 and edited.parameters[1].value is True
    assert store.load_configuration('default') == initial
    dialog.set_configuration(dialog.loaded)
    assert dialog.current_configuration() == initial
    dialog.table.item(0,3).setText('not an integer')
    with pytest.raises(ValueError):
        dialog.current_configuration()
    dialog.close()


def test_create_and_edit_typed_configuration_entirely_in_app(tmp_path):
    from PySide6.QtWidgets import QApplication
    from indicator_lab.configuration_gui import ConfigurationDialog
    app = QApplication.instance() or QApplication([])
    _, store, row, definition = catalog(tmp_path)
    dialog = ConfigurationDialog(store, row)
    try:
        dialog.add_manual_input()
        dialog.table.item(0,1).setText('Period')
        dialog.table.item(0,3).setText('21')
        dialog.add_manual_input()
        assert dialog.current_configuration().parameters[0] == TypedParameter(7,21,'Period')
        kind = dialog.table.cellWidget(1,2)
        kind.setCurrentIndex(kind.findData(1))
        dialog.table.item(1,1).setText('Use filter')
        dialog.table.item(1,3).setText('true')
        dialog.alias.setText('manual in app')
        dialog.save_and_use()
        saved=store.load_configuration('manual in app')
        assert saved == IndicatorConfiguration(definition,(TypedParameter(7,21,'Period'),TypedParameter(1,True,'Use filter')))
        assert dialog.research_configuration_id == saved.configuration_id
        dialog.table.setCurrentCell(1,3)
        dialog.remove_manual_input()
        assert dialog.current_configuration().parameters == (TypedParameter(7,21,'Period'),)
        assert store.load_configuration('manual in app') == saved
    finally:
        dialog.close()


def test_named_parameter_labels_visible_without_changing_saved_numeric_values(tmp_path):
    from PySide6.QtWidgets import QApplication
    from indicator_lab.configuration_gui import ConfigurationDialog
    from indicator_lab.input_metadata import InputMetadata,ParameterSpec
    app=QApplication.instance() or QApplication([])
    _,store,row,definition=catalog(tmp_path)
    metadata=InputMetadata(definition,(ParameterSpec('InpPeriod',7,14,label='Moving average period'),),'Known named schema')
    store.save_input_metadata(metadata,'known defaults')
    existing=IndicatorConfiguration(definition,(TypedParameter(7,25,'Input 1'),))
    store.save_configuration(existing,'old settings')
    dialog=ConfigurationDialog(store,row)
    try:
        dialog.set_saved_configuration(existing)
        assert not dialog.table.isColumnHidden(1)
        assert dialog.table.item(0,1).text()=='Moving average period'
        assert dialog.table.item(0,3).text()=='25'
        assert dialog.current_configuration().parameters[0]==TypedParameter(7,25,'InpPeriod')
        # Opening the editor alone must not rewrite the saved configuration.
        assert store.load_configuration('old settings')==existing
    finally:dialog.close()


def test_native_named_editor_hides_optional_imports_and_provenance_but_resets_factory_values(tmp_path):
    from PySide6.QtWidgets import QApplication, QPushButton
    from indicator_lab.configuration_gui import ConfigurationDialog
    from indicator_lab.native_input_metadata import metadata_from_preset
    app=QApplication.instance() or QApplication([])
    _,store,row,definition=catalog(tmp_path)
    factory=IndicatorConfiguration(definition,(TypedParameter(7,14,'Input 1'),))
    metadata=metadata_from_preset(factory,b'Period=14')
    store.save_input_metadata(metadata,'native defaults')
    edited=IndicatorConfiguration(definition,(TypedParameter(7,25,'Input 1'),))
    store.save_configuration(edited,'edited')
    dialog=ConfigurationDialog(store,row)
    try:
        dialog.set_saved_configuration(edited);dialog.show();app.processEvents()
        assert dialog.current_configuration().parameters[0]==TypedParameter(7,25,'Period')
        assert 'SHA-256' not in dialog.status.text() and 'SHA-256' in dialog.status.toolTip()
        imports=[b for b in dialog.findChildren(QPushButton) if b.text() in ('Import preset...','Load input profile...','Load inputs from bundle...')]
        assert len(imports)==3 and all(not b.isVisible() for b in imports)
        reset=next(b for b in dialog.findChildren(QPushButton) if b.text()=='Reset to defaults')
        reset.click()
        assert dialog.current_configuration().parameters[0]==TypedParameter(7,14,'Period')
        assert store.load_configuration('edited')==edited
        dialog.advanced.setExpanded(True);app.processEvents()
        assert all(b.isVisible() for b in imports)
        assert metadata.default_provenance in dialog.provenance.text()
    finally:dialog.close()


def test_named_boolean_checkbox_preserves_exact_values_and_reset(tmp_path):
    from PySide6.QtWidgets import QApplication,QCheckBox
    from indicator_lab.configuration_gui import ConfigurationDialog
    from indicator_lab.input_metadata import InputMetadata,ParameterSpec
    app=QApplication.instance() or QApplication([])
    _,store,row,definition=catalog(tmp_path)
    metadata=InputMetadata(definition,(ParameterSpec('Alert',1,False),),'Explicit fixture defaults')
    dialog=ConfigurationDialog(store,row)
    try:
        assert not dialog.load_saved.isEnabled()
        dialog.apply_metadata(metadata)
        check=dialog.table.cellWidget(0,3)
        assert isinstance(check,QCheckBox) and not check.isChecked()
        check.click();assert check.text()=='On'
        assert dialog.current_configuration().parameters[0]==TypedParameter(1,True,'Alert')
        dialog.alias.setText('alerts');dialog.save()
        assert dialog.load_saved.isEnabled() and store.load_configuration('alerts').parameters[0].value is True
        dialog.reset_defaults()
        assert not dialog.table.cellWidget(0,3).isChecked()
        assert store.load_configuration('alerts').parameters[0].value is True
    finally:dialog.close()


def test_small_input_dialog_keeps_continue_visible_and_scrolls_advanced_controls(tmp_path):
    from PySide6.QtWidgets import QApplication
    from indicator_lab.configuration_gui import ConfigurationDialog
    app=QApplication.instance() or QApplication([])
    _,store,row,definition=catalog(tmp_path)
    dialog=ConfigurationDialog(store,row)
    try:
        dialog.set_configuration(IndicatorConfiguration(definition,(TypedParameter(7,14,'Period'),)))
        dialog.resize(720,480);dialog.show();dialog.advanced.setExpanded(True);app.processEvents()
        assert dialog.continue_button.isVisible() and dialog.continue_button.parentWidget() is dialog
        assert dialog.rect().contains(dialog.continue_button.geometry())
        assert dialog.body_scroll.verticalScrollBar().maximum()>0
        assert dialog.current_configuration().parameters[0].value==14
    finally:dialog.close()
