import json
import time

import pandas as pd
from PySide6.QtWidgets import QApplication,QMessageBox

from indicator_lab.comparison import ComparisonSelection
from indicator_lab.features import compile_expression
from indicator_lab.signals import SignalDefinition
from indicator_lab.storage import load_bundle


def test_gui_frozen_profitability_lifecycle(bundle,tmp_path,monkeypatch):
    from indicator_lab.gui import MainWindow
    from indicator_lab.features import FeatureDefinition
    from indicator_lab.profitability import ContractAssumptions,CostAssumptions,ExecutionSpec
    from indicator_lab.profitability_research import ProfitResearchSpec
    app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=tmp_path/'library.sqlite3');window.show();page=window.locked_validation
    def wait(worker):
        until=time.monotonic()+25
        while worker.isRunning() and time.monotonic()<until:app.processEvents();time.sleep(.01)
        assert worker.wait(1000);app.processEvents()
    monkeypatch.setattr(QMessageBox,'question',lambda *args,**kwargs:QMessageBox.Yes)
    try:
        page.read_source(bundle);wait(page.worker);page.fresh.setChecked(True);page.reserve.click();wait(page.worker);wait(window.worker)
        data=window.signals.dataset
        feature=FeatureDefinition.from_expression(data.configuration_id,compile_expression('buffer_0'))
        signal=SignalDefinition.from_expressions(data.configuration_id,compile_expression('buffer_0>0'),compile_expression('buffer_0<0'))
        window.comparison.add_selection(ComparisonSelection(data,'Profit rule',signal=signal,source_path=str(bundle)))
        contract=ContractAssumptions(data.manifest['symbol'],.0001,1.,'USD','USD',1.,1.,1.,'Synthetic test')
        page.profitability_provider=lambda:(ExecutionSpec(contract,CostAssumptions.gross_only(),1,1.),ProfitResearchSpec())
        page.plan_kind.setCurrentIndex(page.plan_kind.findData('profitability'));page.add.click();page.freeze.click();wait(page.worker)
        assert page.store.detail(page.plan_id)['status']=='frozen',page.status.text()
        page.open_final.click();wait(page.worker)
        assert page.store.detail(page.plan_id)['status']=='completed',page.status.text()
        assert page.profit_results.rowCount()==2
        page.saved.click();wait(page.worker);assert page.profit_results.rowCount()==2
    finally:
        if page.busy():page.cancel_work();wait(page.worker)
        window.close();app.processEvents()


def test_gui_defers_fx_until_frozen_final_is_open(bundle,tmp_path,monkeypatch):
    from indicator_lab.gui import MainWindow
    from indicator_lab.domain import canonical_json,digest
    from indicator_lab.fx_history import FXHistorySource
    from indicator_lab.fx_rates import FXQuotes
    from indicator_lab.profitability import ContractAssumptions,CostAssumptions,ExecutionSpec
    from indicator_lab.profitability_research import ProfitResearchSpec
    manifest=json.loads((bundle/'manifest.json').read_text());manifest['provenance']['utc_mapping_verified']=True
    raw=canonical_json(manifest);(bundle/'manifest.json').write_bytes(raw);(bundle/'COMPLETE').write_text(digest(raw))
    app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=tmp_path/'library.sqlite3');window.show();page=window.locked_validation
    def wait(worker):
        until=time.monotonic()+25
        while worker.isRunning() and time.monotonic()<until:app.processEvents();time.sleep(.01)
        assert worker.wait(1000);app.processEvents()
    monkeypatch.setattr(QMessageBox,'question',lambda *args,**kwargs:QMessageBox.Yes)
    calls=[]
    def deferred(source,data,*,cancelled):
        calls.append(page.store.detail(page.plan_id)['status']);return quotes
    monkeypatch.setattr('indicator_lab.fx_history.load_fx_history',deferred)
    try:
        page.read_source(bundle);wait(page.worker);page.fresh.setChecked(True);page.reserve.click();wait(page.worker);wait(window.worker)
        data=window.signals.dataset
        signal=SignalDefinition.from_expressions(data.configuration_id,compile_expression('buffer_0>0'),compile_expression('buffer_0<0'))
        window.comparison.add_selection(ComparisonSelection(data,'Profit rule',signal=signal,source_path=str(bundle)))
        contract=ContractAssumptions(data.manifest['symbol'],.0001,1.,'EUR','USD',1.,1.,1.,'Synthetic')
        source=FXHistorySource('terminal','data','EURUSD_test','EUR','USD',data.manifest['clock_semantics'],10000000)
        quotes=FXQuotes('EUR','USD',(int(data.bars.bar_open_timestamp.iloc[0])-1,),(1.1,),(1.2,),data.manifest['source_id']+':EURUSD_test',source.clock_semantics,source.max_age_seconds)
        page.profitability_provider=lambda:(ExecutionSpec(contract,CostAssumptions.gross_only(),1,1.,fx_quotes=quotes),ProfitResearchSpec(),source)
        page.plan_kind.setCurrentIndex(page.plan_kind.findData('profitability'));page.add.click();page.freeze.click();wait(page.worker)
        assert page.store.detail(page.plan_id)['status']=='frozen',page.status.text()
        assert not calls and page.store.detail(page.plan_id)['frozen']['candidates'][0]['execution']['fx_quotes'] is None
        page.open_final.click();wait(page.worker)
        assert calls==['opened'] and page.store.detail(page.plan_id)['status']=='completed',page.status.text()
        assert page.profit_results.rowCount()==2
    finally:
        if page.busy():page.cancel_work();wait(page.worker)
        window.close();app.processEvents()


def test_gui_reserve_before_display_freeze_once_saved_result_export_and_release(bundle,tmp_path,monkeypatch):
    from indicator_lab.gui import MainWindow
    app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=tmp_path/'library.sqlite3');window.resize(1450,950);window.show()
    page=window.locked_validation
    def wait(worker):
        until=time.monotonic()+25
        while worker.isRunning() and time.monotonic()<until:app.processEvents();time.sleep(.01)
        assert worker.wait(1000);app.processEvents()
    monkeypatch.setattr(QMessageBox,'question',lambda *args,**kwargs:QMessageBox.Yes)
    try:
        window.tabs.setCurrentIndex(6);window.reliability_workspace.setCurrentWidget(page)
        page.read_source(bundle);wait(page.worker)
        assert window.data_table.rowCount()==0 and 'no prices' in page.source_note.text()
        page.reserve.click();assert page.plan_id is None and 'Confirm' in page.status.text()
        page.fresh.setChecked(True);page.reserve.click();wait(page.worker);wait(window.worker)
        assert page.plan_id and page.store.detail(page.plan_id)['status']=='reserved'
        assert window.data_table.rowCount()==28 # default 80% of 36 source rows
        assert 'Protected final holdout hidden' in window.context.text()
        assert window.signals.dataset.manifest['research_access']['raw_dataset_id']==load_bundle(bundle).dataset_id
        data=window.signals.dataset
        signal=SignalDefinition.from_expressions(data.configuration_id,compile_expression('buffer_0>0'),compile_expression('buffer_0<0'))
        for group in ['Long','Short']:window.comparison.add_selection(ComparisonSelection(data,'Frozen '+group,signal=signal,group=group,source_path=str(bundle)))
        page.add.click();assert len(page.candidates)==2
        page.frozen_horizons.setText('1,3');page.minimum.setValue(2);page.min_blocks.setValue(2);page.lags.setValue(1)
        page.blocks.setText('2,3');page.replicates.setValue(99);page.confidence.setCurrentIndex(page.confidence.findData(.99));page.alpha.setValue(.1)
        page.freeze.click();wait(page.worker)
        entry=page.store.detail(page.plan_id);assert entry['status']=='frozen' and len(entry['frozen']['tests'])==8
        assert not page.blocks.isEnabled() and page.open_final.isEnabled()
        page.open_final.click();wait(page.worker)
        assert page.store.detail(page.plan_id)['status']=='completed',page.status.text()
        assert not page.open_final.isEnabled() and page.saved.isEnabled()
        result=page.results.result;assert result is not None and 'ONE-TIME FROZEN FINAL RESULT' in page.results.context.text()
        assert result['metadata']['specification']['confidence']==.99 and result['metadata']['specification']['alpha']==.1
        assert result['metadata']['family']['planned']==8 and 'Consumed final period' in page.results.status.text()
        for mode in ['Interval comparison','Block-length sensitivity','Bootstrap distribution']:
            page.results.plot_type.setCurrentText(mode);page.results.tabs.setCurrentIndex(2);app.processEvents();page.results.canvas.draw()
        page.results.export_to(tmp_path/'frozen-export')
        metadata=json.loads((tmp_path/'frozen-export/reliability.json').read_text())
        assert metadata['family']['family_id']==entry['frozen_sha256']
        page.saved.click();wait(page.worker)
        pd.testing.assert_frame_equal(page.results.result['summary'],result['summary'])
        # Re-selecting a persisted plan restores the actual frozen controls.
        page.confidence.setCurrentIndex(0);page.alpha.setValue(.5);page.refresh()
        assert page.confidence.currentData()==.99 and page.alpha.value()==.1
        # A normal reopen stays restricted until explicit consumed release.
        window.load_path(bundle);wait(window.worker);assert window.data_table.rowCount()==28
        page.release.click();assert page.store.detail(page.plan_id)['status']=='released'
        window.load_path(bundle);wait(window.worker);assert window.data_table.rowCount()==36
        # Neither another filename nor a new dataset/config ID can make those times fresh.
        page.plan_choice.setCurrentIndex(0);page.read_source(bundle);wait(page.worker);page.fresh.setChecked(True);page.reserve.click();wait(page.worker)
        assert 'already exposed' in page.status.text()
    finally:
        if page.busy():page.cancel_work();wait(page.worker)
        if window.worker and window.worker.isRunning():wait(window.worker)
        window.close();app.processEvents()


def test_existing_preview_and_external_comparison_cannot_reveal_reserved_rows(bundle,tmp_path):
    from indicator_lab.gui import MainWindow
    from indicator_lab.validation import ValidationStore
    app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=tmp_path/'library.sqlite3');window.show()
    data=load_bundle(bundle);store=ValidationStore(window.locks_path)
    store.reserve(data,bundle,int(data.bars.decision_timestamp.iloc[15]),int(data.bars.decision_timestamp.iloc[24]),
        int(data.bars.decision_timestamp.iloc[-1]),declaration='Synthetic unseen segment')
    try:
        # Directly pinning an unrestricted pre-existing dataset is refused too.
        import pytest
        with pytest.raises(ValueError,match='Protected final'):window.comparison.add_selection(ComparisonSelection(data,'Unsafe direct input',source_path=str(bundle)))
        window.load_path(bundle)
        until=time.monotonic()+15
        while window.worker.isRunning() and time.monotonic()<until:app.processEvents();time.sleep(.01)
        assert window.worker.wait(1000);app.processEvents()
        assert window.data_table.rowCount()==25 and len(window.relationships.dataset.bars)==25
        assert window.return_table.rowCount()==25 and window.reliability.dataset.bars.decision_timestamp.max()==data.bars.decision_timestamp.iloc[24]
    finally:window.close();app.processEvents()


def test_cli_analysis_and_buffer_preview_use_the_same_exposure_guard(bundle,native_time_bundle,tmp_path,monkeypatch):
    import os
    import numpy as np
    from indicator_lab.validation import ValidationStore
    from indicator_lab.cli import main
    from indicator_lab.buffer_wizard import PreviewWorker
    from indicator_lab.configurations import BufferDefinition
    data=load_bundle(bundle);store=ValidationStore(os.environ['INDICATOR_LAB_RESEARCH_LOCKS'])
    store.reserve(data,bundle,int(data.bars.decision_timestamp.iloc[15]),int(data.bars.decision_timestamp.iloc[24]),
        int(data.bars.decision_timestamp.iloc[-1]),declaration='Synthetic CLI guard test')
    assert main(['analyze',str(bundle),'--horizons','1','3','--output',str(tmp_path/'cli')])==0
    frame=pd.read_parquet(tmp_path/'cli/targets.parquet')
    assert len(frame)==25 and frame.return_pct_h3.tail(3).isna().all()
    path=native_time_bundle('configured',100000+np.arange(30)*3600,np.arange(30,dtype=float),snapshot=1000000,source_id='independent-explicit-synthetic-preview')
    data=load_bundle(path);store.reserve(data,path,int(data.bars.decision_timestamp.iloc[14]),int(data.bars.decision_timestamp.iloc[23]),
        int(data.bars.decision_timestamp.iloc[-1]),declaration='Synthetic buffer preview guard test')
    app=QApplication.instance() or QApplication([]);worker=PreviewWorker(path,BufferDefinition(data.configuration_id,0),False)
    completed=[];errors=[];worker.completed.connect(completed.append);worker.failed.connect(errors.append);worker.run()
    assert not errors and len(completed[0][1])==24


def test_gui_uses_explicit_shared_ledger_for_protected_inputs(bundle,tmp_path):
    import pytest
    from indicator_lab.gui import MainWindow
    from indicator_lab.comparison_gui import ComparisonLoadWorker
    from indicator_lab.validation import ValidationStore
    app=QApplication.instance() or QApplication([])
    workspace=tmp_path/'workspace';workspace.mkdir();ledger=tmp_path/'shared'/'research_locks.sqlite3'
    data=load_bundle(bundle);store=ValidationStore(ledger)
    store.reserve(data,bundle,int(data.bars.decision_timestamp.iloc[15]),int(data.bars.decision_timestamp.iloc[24]),
        int(data.bars.decision_timestamp.iloc[-1]),declaration='Synthetic shared-ledger guard')
    window=MainWindow(library_database=workspace/'library.sqlite3',locks_path=ledger)
    try:
        assert window.comparison.locks_path==ledger and window.walk_forward.locks_path==ledger
        assert window.batch.store.locks==ledger and window.locked_validation.store.path==ledger
        with pytest.raises(ValueError,match='Protected final'):
            window.comparison.add_selection(ComparisonSelection(data,'Unsafe input',source_path=str(bundle)))
        worker=ComparisonLoadWorker(bundle,locks_path=window.comparison.locks_path)
        loaded=[];errors=[];worker.completed.connect(loaded.append);worker.failed.connect(errors.append);worker.run()
        assert not errors and len(loaded[0].bars)==25
        assert not (workspace/'research_locks.sqlite3').exists()
    finally:window.close();app.processEvents()


def test_gui_refuses_to_bypass_an_existing_workspace_ledger(tmp_path):
    import pytest
    from indicator_lab.gui import MainWindow
    from indicator_lab.validation import ValidationStore
    app=QApplication.instance() or QApplication([])
    workspace=tmp_path/'workspace';workspace.mkdir()
    with ValidationStore(workspace/'research_locks.sqlite3').transaction():pass
    with pytest.raises(ValueError,match='different protection ledger'):
        MainWindow(library_database=workspace/'library.sqlite3',locks_path=tmp_path/'shared.sqlite3')
    app.processEvents()
