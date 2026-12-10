import json

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from indicator_lab.buffer_wizard import BufferWizard
from indicator_lab.cli import main
from indicator_lab.configurations import BufferDefinition, ConfiguredExtractionRequest
from indicator_lab.probing import BufferProfile


def test_profile_gui_save_import_and_cli_ordered_extraction(indicator_catalog, tmp_path):
    data, store, row, configuration = indicator_catalog
    app = QApplication.instance() or QApplication([])
    wizard = BufferWizard(store, row);wizard.symbol.setText('EURUSD');wizard.start.setText('1');wizard.stop.setText('20000')
    profile = BufferProfile(configuration.configuration_id, (
        BufferDefinition(configuration.configuration_id, 2, 'Explicit colour index', 'color_index', (-999.,)),
        BufferDefinition(configuration.configuration_id, 0, 'Manual numeric line', 'numeric_line'),
    ))
    wizard.apply_profile(profile);wizard.alias.setText('manual');wizard.save_profile()
    assert wizard.profile() == profile and wizard.saved.count() == 1
    assert BufferProfile.from_dict(wizard.saved.currentData()) == profile
    assert not wizard.table.item(0,0).flags() & Qt.ItemIsEditable
    path = tmp_path/'buffers.json';path.write_text(json.dumps(profile.to_dict()))
    assert main(['enqueue', '--terminal-data', str(data), '--configuration', 'fixture', '--library', str(store.path),
                 '--symbol', 'EURUSD', '--start', '1', '--stop', '20000', '--buffer-profile', str(path)]) == 0
    requests = list((data/'MQL5/Files/IndicatorLab/v1/jobs').glob('*/request.json'))
    published = json.loads(requests[0].read_text())
    assert [b['index'] for b in published['buffers']] == [2,0]
    assert published['buffers'][0]['sentinels'] == [-999.]
    wizard.table.cellWidget(0,5).setValue(2)
    shifted=ConfiguredExtractionRequest('a'*32, 'f'*16, 'EURUSD', 'H1', 1, 20000, configuration, wizard.profile().buffers)
    assert shifted.buffers[0].plot_shift == 2
    wizard.close();app.processEvents()


def test_preview_histogram_uses_declared_role_without_changing_raw_values():
    import pandas as pd
    from indicator_lab.preview_plot import PreviewPlot
    app=QApplication.instance() or QApplication([])
    frame=pd.DataFrame({'bar_open_timestamp':[1,2,3], 'open':[10.]*3,
        'high':[11.]*3,'low':[9.]*3,'close':[10.]*3,'buffer_0':[-2.,float('nan'),3.]})
    original=frame.copy(deep=True);plot=PreviewPlot();plot.resize(800,400)
    plot.set_series(frame,'buffer_0','Declared magnitude',role='numeric_histogram')
    histogram=plot.grab().toImage()
    plot.set_series(frame,'buffer_0','Declared magnitude')
    line=plot.grab().toImage()
    assert histogram!=line and plot.role=='unknown_numeric'
    pd.testing.assert_frame_equal(frame,original)
    assert plot.bounds()==(0,3)
    plot.close();app.processEvents()


def test_preview_rejects_invalid_sentinel_and_discards_obsolete_completion(indicator_catalog):
    data, store, row, configuration = indicator_catalog
    app = QApplication.instance() or QApplication([])
    wizard = BufferWizard(store, row)
    entry = {'index':0,'state':'readable','job_id':'a'*32,'rows':3,'missing_rows':0,'constant':False,'integer_valued':False}
    wizard.observed_data = data;wizard.show_report({'entries':[entry], 'plan':{'indices':[0]}, 'state':'complete'})
    wizard.table.item(0,4).setText('not a number');wizard.derived.setChecked(True)
    wizard.table.setCurrentCell(0,0)
    wizard.preview_selected()
    assert 'Could not preview' in wizard.status.text() and wizard.preview_worker is None
    previous_revision = wizard.preview_revision
    wizard.invalidate_preview()
    wizard.show_preview(previous_revision, ('a'*32, 'obsolete frame', 'buffer_0'), ())
    assert wizard.chart.frame is None
    wizard.close();app.processEvents()


def test_preview_does_not_reinterpret_an_old_probe_with_a_different_shift(monkeypatch,tmp_path):
    from types import SimpleNamespace
    import pandas as pd
    from indicator_lab import buffer_wizard
    app=QApplication.instance() or QApplication([])
    dataset=SimpleNamespace(bars=pd.DataFrame({'bar_open_timestamp':[1,2,3],
        'decision_timestamp':[2,3,4],'buffer_0':[10.,20.,30.]}),
        dataset_id='explicit-synthetic-preview',manifest={'source_id':'explicit-mock-preview-feed','symbol':'EURUSD','synthetic':True,
            'clock_semantics':'explicit synthetic source clock','indicator':{'buffers':[{'index':0,'plot_shift':0}]}})
    monkeypatch.setattr(buffer_wizard,'load_bundle',lambda _:dataset)
    errors=[];completed=[]
    worker=buffer_wizard.PreviewWorker(tmp_path,BufferDefinition('a'*64,0,plot_shift=3),True)
    worker.failed.connect(errors.append);worker.completed.connect(completed.append);worker.run()
    assert not completed and 'different plot shift' in errors[0]
    worker=buffer_wizard.PreviewWorker(tmp_path,BufferDefinition('a'*64,0,availability_lag_bars=1),True)
    worker.completed.connect(completed.append);worker.run()
    assert completed[0][1].buffer_0.iloc[1:].tolist()==[10.,20.]
    assert pd.isna(completed[0][1].buffer_0.iloc[0])


def test_guided_output_dialog_scrolls_details_without_hiding_main_actions(indicator_catalog):
    from indicator_lab.buffer_wizard import BufferWizard
    data,store,entry,config=indicator_catalog
    app=QApplication.instance() or QApplication([])
    wizard=BufferWizard(store,entry)
    try:
        wizard.set_guided_context({'configuration_id':config.configuration_id,'data_path':data,
            'symbol':'EURUSD','timeframe':'H1','start':1,'stop':2,'warmup':0,'range_label':'Explicit layout-only fixture'})
        wizard.resize(1000,500);wizard.show();app.processEvents()
        assert not wizard.manual.isVisible()
        for button in (wizard.probe,wizard.use_profile):
            assert button.isVisible() and button.parentWidget() is wizard
            assert wizard.rect().contains(button.geometry())
        wizard.advanced.setExpanded(True);app.processEvents()
        assert wizard.manual.isVisible() and wizard.body_scroll.verticalScrollBar().maximum()>0
        wizard.body_scroll.ensureWidgetVisible(wizard.indices);app.processEvents()
        assert wizard.indices.text()=='0,1,2,3'
        assert wizard.rect().contains(wizard.use_profile.geometry())
    finally:wizard.close()


def test_known_outputs_preserve_zero_codes_and_require_confirmation_after_edits(indicator_catalog,monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    data,store,entry,config=indicator_catalog
    app=QApplication.instance() or QApplication([])
    wizard=BufferWizard(store,entry)
    wizard.set_guided_context({'configuration_id':config.configuration_id,'data_path':data,
        'symbol':'EURUSD','timeframe':'H1','start':1,'stop':2,'warmup':0,'range_label':'Synthetic GUI fixture'})
    numeric=BufferDefinition(config.configuration_id,0,'Declared histogram','numeric_histogram',(0.,))
    colour=BufferDefinition(config.configuration_id,1,'Declared colour','color_index')
    wizard.known_buffers={0:numeric,1:colour}
    observed=lambda i,values:{'index':i,'state':'readable','rows':3,'missing_rows':0,
        'constant':True,'integer_valued':True,'unique_values_preview':values}
    assert not wizard.preselect_output(0,observed(0,[0.]))
    assert wizard.preselect_output(1,observed(1,[0.]))
    assert not wizard.preselect_output(2,observed(2,[1.]))
    entries=[observed(0,[0.,2.]),observed(1,[0.]),observed(2,[1.])]
    wizard.show_report({'entries':entries,'plan':{'indices':[0,1,2]},'state':'complete'})
    assert wizard.profile().buffers==(numeric,colour)
    calls=[]
    monkeypatch.setattr(QMessageBox,'question',lambda *args:(calls.append(args),QMessageBox.No)[1])
    wizard.table.item(0,2).setText('User changed interpretation')
    wizard.save_and_continue()
    assert len(calls)==1 and wizard.research_profile_id is None
    wizard.table.item(0,2).setText(numeric.name)
    # A previous friendly alias must retain its profile rather than be overwritten.
    old=BufferProfile(config.configuration_id,(colour,))
    store.save_research_definition('buffers',old.to_dict(),wizard.generated_alias)
    wizard.save_and_continue()
    assert len(calls)==1 and wizard.research_profile_id==wizard.profile().profile_id
    definitions={r['alias']:r['id'] for r in store.research_definitions('buffers',config.configuration_id)}
    assert definitions[wizard.generated_alias]==old.profile_id
    assert definitions[wizard.generated_alias+' (2)']==wizard.research_profile_id
    wizard.close();app.processEvents()
