import json

import pandas as pd
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from indicator_lab.cli import main
from indicator_lab.domain import digest
from indicator_lab.features import ExpressionEngine, FeatureDefinition, compile_expression
from indicator_lab.library import LibraryStore
from indicator_lab.signals import SignalDefinition, definitions_from_schema
from indicator_lab.signals_gui import RuleBuilder, SignalsPage
from indicator_lab.storage import load_bundle


def wait_worker(page, app):
    assert page.worker.wait(5000), 'Bounded offline preview did not finish'
    app.processEvents()


def assert_export(path, dataset_id):
    marker = json.loads((path/'COMPLETE').read_text())
    assert marker['dataset_id'] == dataset_id
    for member, checksum in marker['members'].items():
        assert digest((path/member).read_bytes()) == checksum


def test_cli_schemas_traces_and_immutable_alias_versions_roundtrip(bundle, tmp_path, capsys):
    dataset = load_bundle(bundle)
    output = tmp_path/'first';database = tmp_path/'library.sqlite3'
    assert main(['signals', str(bundle), '--feature', 'change(buffer_0,1)',
                 '--long', 'buffer_0>0', '--short', 'buffer_0<0', '--mode', 'event',
                 '--output', str(output), '--save-alias', 'causal', '--library', str(database)]) == 0
    capsys.readouterr();assert_export(output, dataset.dataset_id)
    document = json.loads((output/'schemas.json').read_text())
    feature, signal = definitions_from_schema(document)
    assert signal.mode == 'event'
    second = tmp_path/'second'
    assert main(['signals', str(bundle), '--schema', str(output/'schemas.json'), '--output', str(second)]) == 0
    pd.testing.assert_frame_equal(pd.read_parquet(output/'traces.parquet'), pd.read_parquet(second/'traces.parquet'))
    assert_export(second, dataset.dataset_id)
    store = LibraryStore(database)
    assert store.research_definitions('feature', dataset.configuration_id)[0]['id'] == feature.feature_id
    edited = FeatureDefinition.from_expression(dataset.configuration_id, compile_expression('buffer_0'))
    store.save_research_definition('feature', edited.to_dict(), 'causal')
    assert store.research_definitions('feature', dataset.configuration_id)[0]['id'] == edited.feature_id
    with store.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM research_definitions WHERE kind='feature'").fetchone()[0] == 2
    # An already committed export cannot be overwritten.
    assert main(['signals', str(bundle), '--schema', str(output/'schemas.json'), '--output', str(second)]) == 2
    assert_export(second, dataset.dataset_id)


@pytest.mark.parametrize('bad', ['bool_version', 'extra_field', 'bad_feature_schema', 'other_config'])
def test_export_schema_rejects_unsupported_versions_and_configuration_mixing(bundle, bad):
    dataset = load_bundle(bundle)
    feature = FeatureDefinition.from_expression(dataset.configuration_id, compile_expression('buffer_0'))
    signal = SignalDefinition.from_expressions(dataset.configuration_id, compile_expression('True'), compile_expression('False'))
    document = {'schema_version':1, 'feature':feature.to_dict(), 'signal':signal.to_dict()}
    if bad == 'bool_version':document['schema_version'] = True
    elif bad == 'extra_field':document['script'] = 'never accepted'
    elif bad == 'bad_feature_schema':document['feature']['schema_version'] = 999
    else:document['signal']['configuration_id'] = 'a'*64
    with pytest.raises(ValueError):definitions_from_schema(document)


def test_visual_nested_groups_have_no_hidden_false_and_preserve_missingness():
    app = QApplication.instance() or QApplication([])
    builder = RuleBuilder();builder.columns = {'buffer_0'}
    builder.left.setText('buffer_0');builder.right.setText('0');builder.add_condition()
    assert builder.node() == compile_expression('buffer_0>0')
    root = builder.tree.topLevelItem(0);builder.tree.setCurrentItem(root);builder.add_group('not')
    builder.operator.setCurrentText('>');builder.right.setText('10');builder.add_condition()
    actual = ExpressionEngine(pd.DataFrame({'buffer_0':[-1., 1., 11., float('nan')]})).evaluate(builder.node())
    assert actual.iloc[:3].tolist() == [0, 1, 0] and pd.isna(actual.iloc[3])
    builder.tree.setCurrentItem(root);builder.add_group('or')
    with pytest.raises(ValueError):builder.node()
    builder.close();app.processEvents()


def test_rule_edits_notify_consumers_after_node_metadata_is_complete():
    app=QApplication.instance() or QApplication([]);builder=RuleBuilder();builder.columns={'buffer_0'}
    observed=[];errors=[]
    def inspect():
        try:observed.append(builder.node())
        except Exception as error:errors.append(error)
    builder.changed.connect(inspect)
    for expression in ['buffer_0 > 0','(buffer_0 > 1) and (buffer_0 < 5)','not (buffer_0 > 2)']:
        expected=compile_expression(expression);before=len(observed);builder.set_node(expected)
        assert not errors and len(observed)==before+1 and observed[-1]==expected
    builder.set_node(compile_expression('buffer_0 > 0'));before=len(observed)
    builder.left.setText('buffer_0');builder.right.setText('10');builder.add_condition()
    assert not errors and len(observed)==before+1
    builder.close();app.processEvents()


def test_failed_recomputation_keeps_export_bound_to_successful_preview(bundle, tmp_path, monkeypatch):
    import indicator_lab.signals_gui as gui
    app = QApplication.instance() or QApplication([])
    page = SignalsPage(tmp_path/'library.sqlite3');page.resize(1150,850);page.show()
    dataset = load_bundle(bundle);page.set_dataset(dataset)
    page.long.tabs.setCurrentIndex(1);page.long.advanced.setPlainText('buffer_0>0')
    page.compute();wait_worker(page, app)
    assert page.result is not None, page.status.text()
    old_feature, old_signal = page.computed_definitions
    old_frame = page.result[0].copy()
    page.feature.setText('change(buffer_0,1)')
    assert 'Settings changed' in page.status.text()
    def fail(*args, **kwargs):raise ValueError('injected computation failure')
    monkeypatch.setattr(gui, 'evaluate_signals', fail)
    page.compute();wait_worker(page, app)
    assert 'Preview failed' in page.status.text()
    assert page.computed_definitions == (old_feature, old_signal)
    page.export_to(tmp_path/'export');assert_export(tmp_path/'export', dataset.dataset_id)
    exported = json.loads((tmp_path/'export/schemas.json').read_text())
    assert FeatureDefinition.from_dict(exported['feature']) == old_feature
    pd.testing.assert_frame_equal(pd.read_parquet(tmp_path/'export/traces.parquet'), old_frame)
    assert (tmp_path/'export/preview.png').stat().st_size > 1000
    page.close()


def test_signal_gui_import_save_and_trace_inspection(bundle, tmp_path):
    app = QApplication.instance() or QApplication([])
    page = SignalsPage(tmp_path/'library.sqlite3');page.set_dataset(load_bundle(bundle))
    feature = FeatureDefinition.from_expression(page.dataset.configuration_id, compile_expression('buffer_0'))
    signal = SignalDefinition.from_expressions(page.dataset.configuration_id, compile_expression('buffer_0>0'), compile_expression('buffer_0<0'), 'event')
    page.apply_schema({'schema_version':1, 'feature':feature.to_dict(), 'signal':signal.to_dict()})
    assert page.definitions() == (feature, signal)
    page.alias.setText('saved');page.save()
    page.mode.setCurrentText('state');page.load_saved()
    assert page.mode.currentText() == 'event'
    page.compute();wait_worker(page, app);page.inspect(3)
    assert json.loads(page.inspector.toPlainText())['bar_open_timestamp'] == page.dataset.bars.bar_open_timestamp.iloc[3]
    assert page.trace.count() > 6 and page.table.rowCount() == min(500, len(page.dataset.bars))
    assert not page.table.item(0,0).flags() & Qt.ItemIsEditable
    page.close()
