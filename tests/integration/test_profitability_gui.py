from dataclasses import asdict
import json
import time

import pandas as pd
import pytest
from PySide6.QtWidgets import QApplication

from indicator_lab.cli import main
from indicator_lab.domain import digest
from indicator_lab.features import FeatureDefinition,compile_expression
from indicator_lab.profitability import ContractAssumptions,CostAssumptions,ExecutionSpec
from indicator_lab.profitability_gui import ProfitabilityPage
from indicator_lab.research_audit import ResearchAudit
from indicator_lab.signals import SignalDefinition,evaluate_signals
from indicator_lab.storage import load_bundle


def test_historical_fx_gui_rejects_unverified_clock(bundle,tmp_path):
    app=QApplication.instance() or QApplication([]);dataset=load_bundle(bundle)
    page=ProfitabilityPage(tmp_path/'audit.sqlite3',terminal_provider=lambda:{'executable':'terminal','data_path':'data'})
    page.set_dataset(dataset)
    page.fields['profit_currency'].setText('EUR');page.fields['account_currency'].setText('USD')
    page.load_fx();app.processEvents()
    assert page.fx_quotes is None and 'verified UTC clock alignment' in page.status.text()
    page.close();app.processEvents()


def test_historical_fx_gui_loads_verified_synthetic_quotes(bundle,tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([]);dataset=load_bundle(bundle)
    dataset.manifest.setdefault('provenance',{})['utc_mapping_verified']=True
    times=dataset.bars.bar_open_timestamp
    def fake(*args,**kwargs):
        if 'from_currency' in kwargs:return {'symbols':['EURUSD_test']}
        return {'symbol':'EURUSD_test','base_currency':'EUR','quote_currency':'USD',
                'ticks':[{'time':int(t)-2,'bid':1.1,'ask':1.2} for t in times if kwargs['start']<=int(t)-2<=kwargs['end']]}
    monkeypatch.setattr('indicator_lab.profitability_contracts.read_fx_subprocess',fake)
    page=ProfitabilityPage(tmp_path/'audit.sqlite3',terminal_provider=lambda:{'executable':'terminal','data_path':'data'})
    page.set_dataset(dataset);page.fields['profit_currency'].setText('EUR');page.fields['account_currency'].setText('USD')
    page.load_fx();deadline=time.monotonic()+10
    while page.busy() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert page.fx_worker.wait(1000);app.processEvents()
    assert page.fx_quotes is not None,page.status.text()
    quotes=page.fx_quotes
    assert page.fx_source.symbol=='EURUSD_test' and page.fx_source.base_currency=='EUR'
    contract=ContractAssumptions(dataset.manifest['symbol'],.00001,100000.,'EUR','USD',.01,100.,.01,'Synthetic')
    page.apply_contract({'contract':asdict(contract),'note':'Synthetic'});page.fx_quotes=quotes;page.gross.setChecked(True)
    assert page.specification().fx_quotes==quotes
    feature=FeatureDefinition.from_expression(dataset.configuration_id,compile_expression('buffer_0'))
    signal=SignalDefinition.from_expressions(dataset.configuration_id,compile_expression('buffer_0>0'),compile_expression('buffer_0<0'))
    page.set_signals(evaluate_signals(dataset,feature,signal));page.compute();deadline=time.monotonic()+15
    while page.busy() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert page.worker.wait(1000);app.processEvents()
    assert page.result is not None,page.status.text()
    assert page.result['metadata']['fx_quote_id']==quotes.quote_id
    page.fields['account_currency'].setText('GBP');assert page.fx_quotes is None
    page.set_dataset(dataset);assert page.fx_quotes is None
    page.close();app.processEvents()


def test_historical_fx_gui_reports_long_history_limit(bundle,tmp_path,monkeypatch):
    app=QApplication.instance() or QApplication([]);dataset=load_bundle(bundle)
    dataset.manifest.setdefault('provenance',{})['utc_mapping_verified']=True
    from indicator_lab.fx_history import MAX_FX_HISTORY_SECONDS
    dataset.bars.loc[dataset.bars.index[-1],'decision_timestamp']=int(dataset.bars.bar_open_timestamp.iloc[0])+MAX_FX_HISTORY_SECONDS
    calls=[]
    def fake(*args,**kwargs):
        calls.append(kwargs)
        if 'from_currency' not in kwargs:raise AssertionError('Oversized history must be rejected before retrieving ticks')
        return {'symbols':['EURUSD_test']}
    monkeypatch.setattr('indicator_lab.profitability_contracts.read_fx_subprocess',fake)
    page=ProfitabilityPage(tmp_path/'audit.sqlite3',terminal_provider=lambda:{'executable':'terminal','data_path':'data'})
    page.set_dataset(dataset);page.fields['profit_currency'].setText('EUR');page.fields['account_currency'].setText('USD');page.load_fx()
    deadline=time.monotonic()+10
    while page.busy() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert page.fx_worker.wait(1000);app.processEvents()
    assert page.fx_quotes is None and 'five-year' in page.status.text()
    assert len(calls)==1
    page.close();app.processEvents()


def test_fx_worker_rejects_missing_first_valuation_quote(bundle,monkeypatch):
    from indicator_lab.profitability_gui import FXWorker
    app=QApplication.instance() or QApplication([]);dataset=load_bundle(bundle)
    dataset.manifest.setdefault('provenance',{})['utc_mapping_verified']=True
    start=int(dataset.bars.bar_open_timestamp.iloc[0]);calls=[]
    def fake(*args,**kwargs):
        if 'from_currency' in kwargs:return {'symbols':['EURUSD_test']}
        calls.append(kwargs)
        ticks=[] if len(calls)==1 else [{'time':max(start,kwargs['start']),'bid':1.1,'ask':1.2}]
        return {'symbol':'EURUSD_test','base_currency':'EUR','quote_currency':'USD','ticks':ticks}
    monkeypatch.setattr('indicator_lab.profitability_contracts.read_fx_subprocess',fake)
    worker=FXWorker({'executable':'terminal','data_path':'data'},dataset,'EUR','USD');values=[];errors=[]
    worker.completed.connect(values.append);worker.failed.connect(errors.append);worker.start()
    deadline=time.monotonic()+10
    while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert worker.wait(1000);app.processEvents()
    assert len(calls)>=2 and not values and errors and 'do not cover' in errors[0]


def test_fx_worker_requires_matching_choice_when_ambiguous(bundle,monkeypatch):
    from indicator_lab.profitability_gui import FXWorker
    app=QApplication.instance() or QApplication([]);dataset=load_bundle(bundle)
    dataset.manifest.setdefault('provenance',{})['utc_mapping_verified']=True
    monkeypatch.setattr('indicator_lab.profitability_contracts.read_fx_subprocess',lambda *args,**kwargs:{'symbols':['EURUSD_a','EURUSD_b']})
    worker=FXWorker({'executable':'terminal','data_path':'data'},dataset,'EUR','USD',symbol='wrong');errors=[]
    worker.failed.connect(errors.append);worker.start();deadline=time.monotonic()+10
    while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert worker.wait(1000);app.processEvents()
    assert errors and 'does not match' in errors[0]


def test_fx_worker_retries_dense_chunks_and_keeps_broker_pair_direction(bundle,monkeypatch):
    from indicator_lab.profitability_gui import FXWorker
    app=QApplication.instance() or QApplication([]);dataset=load_bundle(bundle)
    dataset.manifest.setdefault('provenance',{})['utc_mapping_verified']=True
    attempts=[]
    def fake(*args,**kwargs):
        if 'from_currency' in kwargs:return {'symbols':['USD_EUR']}
        attempts.append(kwargs)
        if kwargs['end']-kwargs['start']>43200:raise ValueError('FX tick result exceeds 100000 ticks; reduce the interval')
        return {'symbol':'USD_EUR','base_currency':'USD','quote_currency':'EUR',
                'ticks':[{'time':kwargs['start'],'bid':.9,'ask':.91}]}
    monkeypatch.setattr('indicator_lab.profitability_contracts.read_fx_subprocess',fake)
    worker=FXWorker({'executable':'terminal','data_path':'data'},dataset,'EUR','USD');values=[];errors=[]
    worker.completed.connect(values.append);worker.failed.connect(errors.append);worker.start();deadline=time.monotonic()+10
    while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert worker.wait(1000);app.processEvents()
    assert values and not errors and any(item['end']-item['start']>43200 for item in attempts)
    assert values[0].base_currency=='USD' and values[0].quote_currency=='EUR'
    assert values[0].rate(int(dataset.bars.bar_open_timestamp.iloc[0]),'EUR','USD',1)==pytest.approx(1/.91)


def test_fx_worker_cancels_between_chunks(bundle,monkeypatch):
    from indicator_lab.profitability_gui import FXWorker
    app=QApplication.instance() or QApplication([]);dataset=load_bundle(bundle)
    dataset.manifest.setdefault('provenance',{})['utc_mapping_verified']=True
    calls=[];worker=FXWorker({'executable':'terminal','data_path':'data'},dataset,'EUR','USD')
    def fake(*args,**kwargs):
        if 'from_currency' in kwargs:return {'symbols':['EURUSD_test']}
        calls.append(kwargs);worker.requestInterruption()
        return {'symbol':'EURUSD_test','base_currency':'EUR','quote_currency':'USD','ticks':[]}
    monkeypatch.setattr('indicator_lab.profitability_contracts.read_fx_subprocess',fake)
    errors=[];worker.failed.connect(errors.append);worker.start();deadline=time.monotonic()+10
    while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert worker.wait(1000);app.processEvents()
    assert len(calls)==1 and errors and 'cancelled' in errors[0]


def test_fx_worker_rejects_changed_pair_metadata(bundle,monkeypatch):
    from indicator_lab.profitability_gui import FXWorker
    app=QApplication.instance() or QApplication([]);dataset=load_bundle(bundle)
    dataset.manifest.setdefault('provenance',{})['utc_mapping_verified']=True
    calls=[]
    def fake(*args,**kwargs):
        if 'from_currency' in kwargs:return {'symbols':['EURUSD_test']}
        calls.append(kwargs)
        return {'symbol':'EURUSD_test','base_currency':'EUR' if len(calls)==1 else 'GBP','quote_currency':'USD','ticks':[]}
    monkeypatch.setattr('indicator_lab.profitability_contracts.read_fx_subprocess',fake)
    worker=FXWorker({'executable':'terminal','data_path':'data'},dataset,'EUR','USD');errors=[]
    worker.failed.connect(errors.append);worker.start();deadline=time.monotonic()+10
    while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert worker.wait(1000);app.processEvents()
    assert errors and 'does not match' in errors[0] or errors and 'no longer matches' in errors[0]


def test_visible_simulation_audit_export_and_cli_reproduction(bundle,tmp_path):
    app=QApplication.instance() or QApplication([]);dataset=load_bundle(bundle)
    feature=FeatureDefinition.from_expression(dataset.configuration_id,compile_expression('buffer_0'))
    signal=SignalDefinition.from_expressions(dataset.configuration_id,compile_expression('buffer_0>0'),compile_expression('buffer_0<0'))
    signals=evaluate_signals(dataset,feature,signal)
    audit=tmp_path/'research.sqlite3';page=ProfitabilityPage(audit)
    page.set_dataset(dataset);page.set_signals(signals)
    page.compute();assert page.worker is None and 'Review assumptions' in page.status.text()
    contract=ContractAssumptions('EURUSD',.00001,100000.,'USD','USD',.01,100.,.01,'Explicit synthetic contract scenario')
    page.apply_contract({'contract':asdict(contract),'note':'Synthetic scenario; no broker claim'})
    page.gross.setChecked(True);page.compute()
    deadline=time.monotonic()+15
    while page.busy() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert page.worker.wait(1000);app.processEvents()
    assert page.result is not None,page.status.text()
    result=page.result
    assert not page.settings.isExpanded()
    assert result['summary']['closed_trades']>0
    assert page.figure is not None and len(page.figure.axes)==2
    runs=ResearchAudit(audit).recent();assert len(runs)==1 and runs[0]['status']=='completed'
    destination=tmp_path/'export';page.export_to(destination)
    marker=json.loads((destination/'COMPLETE').read_text())
    assert all(digest((destination/name).read_bytes())==sha for name,sha in marker['members'].items())
    assert 'input_bars.parquet' in marker['members'] and 'input_signals.parquet' in marker['members']
    with pytest.raises(FileExistsError):page.export_to(destination)
    schema=tmp_path/'rules.json';schema.write_text(json.dumps({'schema_version':1,'feature':feature.to_dict(),'signal':signal.to_dict()}))
    spec=tmp_path/'execution.json';spec.write_text(json.dumps(asdict(ExecutionSpec(contract,CostAssumptions.gross_only()))))
    assert main(['simulate',str(bundle),'--schema',str(schema),'--execution',str(spec),'--output',str(tmp_path/'cli'),'--audit-database',str(audit)])==0
    pd.testing.assert_frame_equal(pd.read_parquet(tmp_path/'cli/equity.parquet'),result['equity'])
    assert len(ResearchAudit(audit).recent())==2
    previous=result['metadata']['simulation_id'];page.horizon.setValue(2)
    assert page.result['metadata']['simulation_id']==previous and 'original assumptions' in page.status.text()
    page.close();app.processEvents()


def test_policy_controls_and_point_swap_scenario_preserve_declared_units(bundle,tmp_path):
    app=QApplication.instance() or QApplication([]);dataset=load_bundle(bundle)
    page=ProfitabilityPage(tmp_path/'audit.sqlite3');page.set_dataset(dataset)
    contract=ContractAssumptions('EURUSD',.00001,100000.,'USD','USD',.01,100.,.01,'Explicit synthetic contract')
    page.apply_contract({'contract':asdict(contract),'note':'Synthetic','swap':{'mode':1,'long':-2.5,'short':1.,'triple_day_sunday_zero':3}})
    page.apply_swap_scenario()
    assert float(page.fields['financing_long_account_per_lot_per_day'].text())==-2.5
    assert float(page.fields['financing_short_account_per_lot_per_day'].text())==1.
    assert page.financing_policy.currentData()=='calendar_rollover'
    for key in ('spread_points','slippage_points_per_side','commission_account_per_lot_per_side'):page.fields[key].setText('1')
    page.stop.setText('50');page.take.setText('70');page.position_policy.setCurrentIndex(page.position_policy.findData('reverse'))
    page.sizing.setCurrentIndex(page.sizing.findData('stop_risk'));page.exit_policy.setCurrentIndex(page.exit_policy.findData('horizon_bar_close'))
    page.rollover_hour.setValue(23);spec=page.specification()
    assert spec.stop_loss_points==50. and spec.take_profit_points==70. and spec.overlap_policy=='reverse'
    assert spec.sizing_policy=='stop_risk' and spec.exit_policy=='horizon_bar_close'
    assert spec.costs.rollover_hour==23 and spec.costs.financing_policy=='calendar_rollover'
    assert ExecutionSpec.from_dict(json.loads(json.dumps(asdict(spec))))==spec
    before=page.fields['financing_long_account_per_lot_per_day'].text()
    page.contract_snapshot['swap']['mode']=4;page.apply_swap_scenario()
    assert page.fields['financing_long_account_per_lot_per_day'].text()==before
    assert 'not automatically supported' in page.status.text()
    page.close();app.processEvents()


def test_cost_benchmark_uncertainty_gui_export_and_cli_keep_original_base(bundle,tmp_path):
    from indicator_lab.profitability_research import ProfitResearchSpec
    from indicator_lab.statistics import ReliabilitySpec
    app=QApplication.instance() or QApplication([]);dataset=load_bundle(bundle)
    feature=FeatureDefinition.from_expression(dataset.configuration_id,compile_expression('buffer_0'))
    signal=SignalDefinition.from_expressions(dataset.configuration_id,compile_expression('buffer_0>0'),compile_expression('buffer_0<0'))
    page=ProfitabilityPage(tmp_path/'audit.sqlite3');page.set_dataset(dataset);page.set_signals(evaluate_signals(dataset,feature,signal))
    contract=ContractAssumptions('EURUSD',.00001,100000.,'USD','USD',.01,100.,.01,'Explicit synthetic contract')
    page.apply_contract({'contract':asdict(contract),'note':'Synthetic scenario'});page.gross.setChecked(True);page.compute()
    def wait():
        deadline=time.monotonic()+15
        while page.busy() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
        app.processEvents();assert not page.busy()
    wait();assert page.result is not None,page.status.text();base=page.result
    page.replicates.setValue(99);page.blocks.setText('2');page.hac.setValue(1);page.support.setValue(2);page.minimum_blocks.setValue(2)
    page.cost_factors.setText('0,5,10');page.research();wait()
    assert page.research_result is not None,page.status.text()
    research=page.research_result;assert research['metadata']['family']['planned']==2
    assert page.result is base and page.export.text()=='Export research'
    assert page.results.currentWidget() is page.cost_chart
    assert page.uncertainty_table.isColumnHidden(list(research['intervals'].columns).index('trial_id'))
    page.export_to(tmp_path/'research-export')
    marker=json.loads((tmp_path/'research-export/COMPLETE').read_text())
    assert all(digest((tmp_path/'research-export'/name).read_bytes())==sha for name,sha in marker['members'].items())
    assert 'base/input_bars.parquet' in marker['members'] and 'benchmark/input_signals.parquet' in marker['members']
    rules=tmp_path/'rules.json';rules.write_text(json.dumps({'schema_version':1,'feature':feature.to_dict(),'signal':signal.to_dict()}))
    execution=tmp_path/'execution.json';execution.write_text(json.dumps(base['metadata']['specification']))
    settings=tmp_path/'research.json';settings.write_text(json.dumps(asdict(page.research_plan())))
    assert main(['simulate',str(bundle),'--schema',str(rules),'--execution',str(execution),'--research-plan',str(settings),'--output',str(tmp_path/'cli-research')])==0
    pd.testing.assert_frame_equal(pd.read_parquet(tmp_path/'cli-research/samples.parquet'),research['samples'])
    pd.testing.assert_frame_equal(pd.read_parquet(tmp_path/'cli-research/draws.parquet'),research['draws'])
    # A new base must not leave the previous comparison presented as current.
    page.horizon.setValue(2);page.compute();wait()
    assert page.research_result is None and not page.results.isTabEnabled(page.results.indexOf(page.cost_chart))
    page.close();app.processEvents()


def test_fx_worker_accepts_more_than_one_year_with_causal_synthetic_quotes(bundle,monkeypatch):
    from indicator_lab.profitability_gui import FXWorker
    app=QApplication.instance() or QApplication([])
    dataset=load_bundle(bundle)
    dataset.manifest.setdefault('provenance',{})['utc_mapping_verified']=True
    # Retain the actual opening/decision relationship but place the latter
    # half of the synthetic observations beyond the former one-year ceiling.
    columns=['bar_open_timestamp','decision_timestamp']
    dataset.bars.loc[dataset.bars.index[len(dataset.bars)//2:],columns]+=400*86400
    times=sorted(set(dataset.bars.bar_open_timestamp).union(dataset.bars.decision_timestamp))
    calls=[]
    def fake(*args,**kwargs):
        if 'from_currency' in kwargs:return {'symbols':['EURUSD_test']}
        calls.append((kwargs['start'],kwargs['end']))
        return {'symbol':'EURUSD_test','base_currency':'EUR','quote_currency':'USD',
                'ticks':[{'time':int(t)-1,'bid':1.1,'ask':1.2}
                         for t in times if kwargs['start']<=t-1<=kwargs['end']]}
    monkeypatch.setattr('indicator_lab.profitability_contracts.read_fx_subprocess',fake)
    worker=FXWorker({'executable':'terminal','data_path':'data'},dataset,'EUR','USD')
    values=[];errors=[]
    worker.completed.connect(values.append);worker.failed.connect(errors.append);worker.start()
    deadline=time.monotonic()+15
    while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert worker.wait(1000);app.processEvents()
    assert values and not errors,errors
    assert len(calls)>366
    assert all(values[0].rate(int(t),'EUR','USD',1)==pytest.approx(1.1) for t in times)


def test_import_mapped_fx_is_exploratory_and_preserves_receipt(bundle,tmp_path,monkeypatch):
    from indicator_lab.historical_clock import ClockInterval,HistoricalClockMap
    app=QApplication.instance() or QApplication([]);dataset=load_bundle(bundle)
    dataset.manifest.setdefault('provenance',{})['utc_mapping_verified']=False
    times=sorted(set(map(int,dataset.bars.bar_open_timestamp)).union(map(int,dataset.bars.decision_timestamp)))
    offset=3600;first,last=times[0],times[-1]
    traded=HistoricalClockMap(dataset.manifest['source_id'],dataset.manifest['clock_semantics'],[
        ClockInterval(first,last+1,offset,((first,first-offset),(last,last-offset)),'Synthetic anchors')])
    start=first-offset-1;stop=last-offset
    quote=HistoricalClockMap('supplied-feed','UTC fixture',[
        ClockInterval(start,stop,0,((start,start),(stop-1,stop-1)),'Synthetic UTC anchors')])
    evidence={'version':1,'traded_clock':traded.as_dict(),'quote_clock':quote.as_dict(),
        'quote_source_id':'supplied-feed','quote_clock_semantics':'UTC fixture','base_currency':'EUR','quote_currency':'USD',
        'max_age_seconds':0,'declaration':'Synthetic mapped FX scenario',
        'ticks':[{'time':t-offset-1,'bid':1.1,'ask':1.2} for t in times]}
    file=tmp_path/'mapped.json';file.write_text(json.dumps(evidence))
    monkeypatch.setattr('indicator_lab.profitability_gui.QFileDialog.getOpenFileName',lambda *a,**k:(str(file),''))
    def forbidden(*args,**kwargs):raise AssertionError('No native tick retrieval for supplied scenarios')
    monkeypatch.setattr('indicator_lab.profitability_contracts.read_fx_subprocess',forbidden)
    page=ProfitabilityPage(tmp_path/'audit.sqlite3');page.set_dataset(dataset)
    try:
        page.fields['profit_currency'].setText('EUR');page.fields['account_currency'].setText('USD')
        page.mapped_fx_button.click()
        deadline=time.monotonic()+15
        while page.busy() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
        assert page.fx_worker.wait(1000);app.processEvents()
        assert page.fx_quotes is not None,page.status.text()
        assert page.fx_source is None and dataset.manifest['provenance']['utc_mapping_verified'] is False
        assert 'Exploratory only' in page.status.text()
        files=list((tmp_path/'mapped_fx_evidence').glob('*.json'))
        assert len(files)==1 and json.loads(files[0].read_text())['receipt']['quote_id']==page.fx_quotes.quote_id
        page.clear_fx();assert page.fx_quotes is None
    finally:page.close();app.processEvents()
