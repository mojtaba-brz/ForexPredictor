from dataclasses import asdict
import json
import time

import numpy as np
import pandas as pd
import pytest

from indicator_lab.configurations import TypedParameter, IndicatorConfiguration, BufferDefinition, ConfiguredExtractionRequest
from indicator_lab.domain import canonical_json, digest
from indicator_lab.library import IndicatorDefinition
from indicator_lab.storage import load_bundle, import_bundle


def rewrite_manifest(folder, manifest):
    raw = canonical_json(manifest)
    (folder/'manifest.json').write_bytes(raw)
    (folder/'COMPLETE').write_text(digest(raw)+'\n')


@pytest.fixture
def multi_bundle(bundle):
    original = load_bundle(bundle)
    configuration = IndicatorConfiguration(IndicatorDefinition(1, 'a'*64, 'test.ex5', 'b'*64), (TypedParameter(7, 10),))
    bindings = (BufferDefinition(configuration.configuration_id, 2, role='color_index'),
                BufferDefinition(configuration.configuration_id, 0, sentinels=(0.,)))
    request = ConfiguredExtractionRequest('c'*32, 'd'*16, 'EURUSD', 'H1',
        int(original.bars.bar_open_timestamp.iloc[0]), int(original.bars.bar_open_timestamp.iloc[-1]), configuration, bindings)
    bars = original.bars.drop(columns='is_warmup')
    bars['buffer_2'] = np.arange(len(bars)) % 2
    columns = list(bars.columns[:-1])
    columns.remove('buffer_0')
    bars = bars[[*columns, 'buffer_2', 'buffer_0']]
    raw = bars.to_csv(index=False, na_rep='NA', float_format='%.17g').encode()
    (bundle/'data.csv').write_bytes(raw)
    manifest = original.manifest
    manifest.update(protocol_version=2, job_id=request.job_id, data_sha256=digest(raw))
    manifest['indicator'] = {'kind':'custom_configured','relative_path':'test','sha256':'b'*64,
        'configuration':configuration.to_dict(),'configuration_id':configuration.configuration_id,
        'parameters_sha256':digest(configuration.parameters_csv()),'buffers_sha256':digest(request.buffers_csv()),
        'buffers':[asdict(b) for b in bindings], 'plot_shift':0,'availability_lag_bars':0,
        'typed_parameters':[{'position':0,'mql_type':14,'value':'\\Indicators\\test'}, {'position':1,'mql_type':7,'value':10}]}
    manifest['provenance'].update(terminal_id=request.terminal_id, requested_start=request.start, requested_stop=request.stop,
                                  missing_buffer_cells=int(bars[['buffer_2','buffer_0']].isna().sum().sum()))
    rewrite_manifest(bundle, manifest)
    return bundle


def test_multiple_raw_buffers_and_derived_sentinel_policy(multi_bundle, tmp_path):
    data = load_bundle(multi_bundle)
    assert data.buffer_columns == ['buffer_2','buffer_0']
    assert (data.bars.buffer_0 == 0).any()
    assert not (data.analysis_bars('buffer_0').buffer_0 == 0).any()
    assert (data.analysis_bars('buffer_2').buffer_2 == 0).any()
    _, location = import_bundle(multi_bundle, tmp_path/'store')
    assert (location/'raw/data.csv').read_bytes() == (multi_bundle/'data.csv').read_bytes()


@pytest.mark.parametrize('corruption', ['configuration','input','missing_column','name_slot'])
def test_semantic_multibuffer_corruption_is_rejected_after_checksums(multi_bundle, corruption):
    manifest = json.loads((multi_bundle/'manifest.json').read_text())
    if corruption == 'configuration':
        manifest['indicator']['configuration_id'] = 'e'*64
    elif corruption == 'input':
        manifest['indicator']['typed_parameters'][1]['value'] = 999
    elif corruption == 'name_slot':
        manifest['indicator']['typed_parameters'][0]['value'] = '\\Indicators\\Other'
    else:
        data = pd.read_csv(multi_bundle/'data.csv').drop(columns='buffer_2')
        raw = data.to_csv(index=False,na_rep='NA').encode()
        (multi_bundle/'data.csv').write_bytes(raw)
        manifest['data_sha256'] = digest(raw)
    rewrite_manifest(multi_bundle, manifest)
    with pytest.raises(ValueError):
        load_bundle(multi_bundle)


def test_qt_selects_actual_buffer_instead_of_position_alias(multi_bundle, tmp_path):
    from PySide6.QtWidgets import QApplication
    from indicator_lab.gui import MainWindow
    app = QApplication.instance() or QApplication([])
    window = MainWindow(library_database=tmp_path/'library.sqlite3')
    window.load_path(multi_bundle)
    def wait():
        deadline = time.monotonic()+10
        while window.worker.isRunning() and time.monotonic()<deadline:
            app.processEvents()
            time.sleep(.01)
        assert window.worker.wait(1000)
        app.processEvents()
    wait()
    assert window.buffer.currentData() == 'buffer_2'
    assert '[buffer 2]' in window.context.text()
    window.buffer.setCurrentIndex(window.buffer.findData('buffer_0'))
    wait()
    assert '[buffer 0]' in window.context.text()
    assert window.return_table.horizontalHeaderItem(1).text() == 'buffer_0'
    window.close()


def delayed_bundle(folder, shift=3, lag=2):
    from indicator_lab.timing import NATIVE_TIMING_CONTRACT
    manifest=json.loads((folder/'manifest.json').read_text())
    configuration=IndicatorConfiguration.from_dict(manifest['indicator']['configuration'])
    buffers=tuple(BufferDefinition(**{**b,'sentinels':tuple(b['sentinels']),'plot_shift':shift,'availability_lag_bars':lag})
                  for b in manifest['indicator']['buffers'])
    request=ConfiguredExtractionRequest(manifest['job_id'],manifest['provenance']['terminal_id'],manifest['symbol'],manifest['timeframe'],
        manifest['provenance']['requested_start'],manifest['provenance']['requested_stop'],configuration,buffers)
    manifest['indicator']['buffers']=[asdict(b) for b in buffers]
    manifest['indicator']['buffers_sha256']=digest(request.buffers_csv())
    manifest['provenance']['buffer_alignment']=dict(NATIVE_TIMING_CONTRACT)
    rewrite_manifest(folder,manifest)
    return manifest


def test_delayed_dataset_gui_and_signal_engine_use_causal_view(multi_bundle, tmp_path):
    from indicator_lab.features import FeatureDefinition,compile_expression
    from indicator_lab.signals import SignalDefinition,evaluate_signals
    from indicator_lab.targets import analysis_summary
    delayed_bundle(multi_bundle)
    dataset=load_bundle(multi_bundle)
    feature=FeatureDefinition.from_expression(dataset.configuration_id,compile_expression('buffer_2'))
    signal=SignalDefinition.from_expressions(dataset.configuration_id,compile_expression('buffer_2==1'),compile_expression('buffer_2==0'))
    frame,summary=evaluate_signals(dataset,feature,signal)
    assert frame.feature_value.iloc[:2].isna().all()
    assert frame.signal_action.iloc[:2].isna().all()
    assert summary['n_missing']==2
    np.testing.assert_array_equal(frame.feature_value.iloc[2:],dataset.bars.buffer_2.iloc[:-2])
    np.testing.assert_array_equal(frame.buffer_2_source_timestamp.iloc[2:],dataset.bars.bar_open_timestamp.iloc[:-2])
    targets,counts=analysis_summary(dataset.analysis_bars('buffer_2'),[1],'buffer_2')
    assert targets.buffer_2.iloc[:2].isna().all() and counts['1']['n_missing_buffer']==2
    _,location=import_bundle(multi_bundle,tmp_path/'store')
    assert (location/'raw/data.csv').read_bytes()==(multi_bundle/'data.csv').read_bytes()


def test_loader_rejects_nonzero_offsets_without_native_contract(multi_bundle):
    manifest=delayed_bundle(multi_bundle)
    del manifest['provenance']['buffer_alignment']
    rewrite_manifest(multi_bundle,manifest)
    with pytest.raises(ValueError,match='timing contract'):load_bundle(multi_bundle)


def test_qt_return_table_marks_delayed_initial_rows_unknown(multi_bundle,tmp_path):
    from PySide6.QtWidgets import QApplication
    from indicator_lab.gui import MainWindow
    app=QApplication.instance() or QApplication([])
    delayed_bundle(multi_bundle)
    window=MainWindow(library_database=tmp_path/'library.sqlite3')
    window.load_path(multi_bundle)
    assert window.worker.wait(5000);app.processEvents()
    assert 'availability lag 2 actual bars' in window.context.text()
    assert window.return_table.item(0,1).text()==window.return_table.item(1,1).text()=='N/A'
    assert window.return_table.item(2,1).text()!='N/A'
    # Data remains the raw extraction; only the analysis has delayed values.
    names=[window.data_table.horizontalHeaderItem(i).text() for i in range(window.data_table.columnCount())]
    assert window.data_table.item(0,names.index('buffer_2')).text()!='N/A'
    window.close()
