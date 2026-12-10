import json
import time

import numpy as np
import pandas as pd
import pytest
from PySide6.QtWidgets import QApplication
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg

from indicator_lab.horizons import horizon_regime_results,horizon_trial_plan
from indicator_lab.regimes import RegimeSpec
from indicator_lab.horizon_plots import HORIZON_PLOTS,draw_horizons
from indicator_lab.storage import load_bundle,Dataset
from indicator_lab.research_audit import ResearchAudit
from indicator_lab.targets import TargetPolicy
from indicator_lab.features import FeatureDefinition,compile_expression
from indicator_lab.signals import SignalDefinition,evaluate_signals


def signal_trace(dataset):
    feature=FeatureDefinition.from_expression(dataset.configuration_id,compile_expression('buffer_0'))
    definition=SignalDefinition.from_expressions(dataset.configuration_id,compile_expression('buffer_0 > 0'),compile_expression('buffer_0 < 0'))
    return evaluate_signals(dataset,feature,definition)


def test_matched_regime_samples_counts_and_actual_endpoint_rolling(bundle):
    dataset=load_bundle(bundle);signals=signal_trace(dataset);spec=RegimeSpec(3,.6,3)
    result=horizon_regime_results(dataset,[1,5],spec,discovery_rows=20,scope='all',signals=signals,rolling_window=6,rolling_minimum=1)
    assert len(result['summary'])==350 and len(result['paired'])==72 and result['metadata']['empty_slices']>0
    for row in result['summary'].itertuples():
        assert row.up+row.down+row.flat==row.n
        if row.n:assert row.p_up+row.p_down+row.p_flat==pytest.approx(1)
    table=result['summary'];long=table.query('horizon==1 and axis=="overall" and group=="Long"').iloc[0]
    assert long.p_up==1 and long.lift_up_pp>0 and long.baseline_n>long.n
    for h in [1,5]:
        paired=result['paired'].query('horizon==@h').reset_index(drop=True)
        rolling=result['rolling'].query('horizon==@h and group=="Long"').reset_index(drop=True)
        for i in range(len(dataset.bars)):
            events=paired.loc[paired.eligible&paired['group_Long']&paired.endpoint_decision_timestamp.le(dataset.bars.decision_timestamp.iloc[i])]
            start=max(0,i-5)
            events=events.loc[events.endpoint_decision_timestamp.ge(dataset.bars.decision_timestamp.iloc[start])]
            assert rolling.n.iloc[i]==len(events)
            if len(events):assert rolling.p_up.iloc[i]==pytest.approx(events.direction.eq(1).mean())
        assert not rolling.n.iloc[:h].any()
    discovery=horizon_regime_results(dataset,[5],spec,discovery_rows=20,scope='discovery',signals=signals)
    assert discovery['paired'].loc[lambda r:r.eligible,'endpoint_decision_timestamp'].le(dataset.bars.decision_timestamp.iloc[19]).all()
    with pytest.raises(RuntimeError,match='cancelled'):horizon_regime_results(dataset,[1],spec,discovery_rows=20,cancelled=lambda:True)


def test_future_mutation_does_not_change_fits_past_regimes_or_asof_rolling(bundle):
    dataset=load_bundle(bundle);spec=RegimeSpec(3,.6,3)
    original=horizon_regime_results(dataset,[1,5],spec,discovery_rows=20,scope='all',signals=signal_trace(dataset),rolling_minimum=1)
    bars=dataset.bars.copy();bars.loc[25:,'close']*=2
    changed=Dataset(bars,dataset.manifest,dataset.diagnostics,'future-price-mutation')
    after=horizon_regime_results(changed,[1,5],spec,discovery_rows=20,scope='all',signals=signal_trace(changed),rolling_minimum=1)
    assert original['metadata']['regime_fit']==after['metadata']['regime_fit']
    pd.testing.assert_frame_equal(original['regimes'].iloc[:25],after['regimes'].iloc[:25])
    cutoff=bars.decision_timestamp.iloc[24]
    pd.testing.assert_frame_equal(original['rolling'].query('asof_decision_timestamp<=@cutoff').reset_index(drop=True),after['rolling'].query('asof_decision_timestamp<=@cutoff').reset_index(drop=True))
    binary=horizon_regime_results(dataset,[1],spec,discovery_rows=20,target_policy=TargetPolicy(0,'conditional_binary'))
    assert binary['summary'].flat.eq(0).all() and binary['paired'].neutral_excluded.any()
    global_base=horizon_regime_results(dataset,[1],spec,discovery_rows=20,baseline_mode='all_eligible')
    assert global_base['summary'].query('axis=="trend"').baseline_n.nunique()==1


def test_audit_covers_every_slice_and_retains_failed_cancelled_repeated_attempts(bundle,tmp_path):
    dataset=load_bundle(bundle);spec=RegimeSpec(3,.6,3);audit=ResearchAudit(tmp_path/'audit.sqlite3')
    plan=horizon_trial_plan([1],spec,False);settings={'dataset_id':dataset.dataset_id,'scope':'post_discovery'}
    first=audit.begin(settings,plan);second=audit.begin(settings,plan);assert first!=second
    result=horizon_regime_results(dataset,[1],spec,discovery_rows=20)
    audit.finish(first,result=result);audit.finish(second,error='Explicit failure fixture')
    third=audit.begin(settings,plan);audit.finish(third,error='Explicit cancellation fixture',cancelled=True)
    run,trials=audit.detail(first)
    assert run['planned']==run['valid']+run['empty']==len(trials)==35
    assert set(row['recorded_status'] for row in trials)=={'valid','empty'}
    assert audit.detail(second)[0]['status']=='failed' and audit.detail(third)[0]['status']=='cancelled'
    assert all(v['recorded_status']=='not_completed' for v in audit.detail(third)[1])
    with pytest.raises(ValueError,match='terminal'):audit.finish(first,result=result)
    fourth=audit.begin(settings,plan);bad={**result,'summary':result['summary'].iloc[1:]}
    with pytest.raises(ValueError,match='predeclared'):audit.finish(fourth,result=bad)
    assert audit.detail(fourth)[0]['status']=='recorded_running'
    with audit.connect() as database:assert database.execute('PRAGMA user_version').fetchone()[0]==2
    # Refuse unknown future formats without changing their schema version.
    import sqlite3
    database=sqlite3.connect(tmp_path/'future.sqlite3')
    try:database.execute('PRAGMA user_version=99')
    finally:database.close()
    with pytest.raises(ValueError,match='schema version'):ResearchAudit(tmp_path/'future.sqlite3').recent()


def test_gui_horizons_all_plots_export_history_and_failure_retains_result(bundle,tmp_path):
    from indicator_lab.gui import MainWindow
    app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=tmp_path/'library.sqlite3');window.show()
    def wait(worker):
        deadline=time.monotonic()+15
        while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
        assert worker.wait(1000);app.processEvents()
    page=window.horizon_research
    try:
        window.load_path(bundle);wait(window.worker);window.tabs.setCurrentIndex(5)
        window.signals.feature.setText('buffer_0');window.signals.long.set_node(compile_expression('buffer_0 > 0'))
        window.signals.short.set_node(compile_expression('buffer_0 < 0'));window.signals.run_button.click();wait(window.signals.worker)
        page.trend_window.setValue(3);page.vol_window.setValue(3);page.rolling_window.setValue(6);page.rolling_minimum.setValue(1)
        page.run.click();wait(page.worker)
        assert page.result is not None and page.result['metadata']['planned_slices']==875
        assert page.table.rowCount()==15
        for mode in HORIZON_PLOTS:page.plot_type.setCurrentText(mode);app.processEvents();page.canvas.draw()
        page.export_to(tmp_path/'horizon-export')
        meta=json.loads((tmp_path/'horizon-export/horizons.json').read_text())
        assert meta['regime_fit']['state']['discovery_rows']==21 and meta['audit_run_id']
        assert len(pd.read_csv(tmp_path/'horizon-export/slices.csv'))==875
        assert (tmp_path/'horizon-export/horizons.svg').stat().st_size>1000
        window.preview_history.refresh();window.preview_history.select_run(0)
        assert window.preview_history.table.rowCount()==500
        window.preview_history.next.click();assert window.preview_history.table.rowCount()==375
        page.search.setText('does not exist');assert page.table.rowCount()==0;page.search.clear()
        saved=page.result
        page.vol_low.setValue(.9);page.vol_high.setValue(.1);page.run.click()
        assert page.result is saved and 'ordered volatility quantiles' in page.status.text()
        page.vol_low.setValue(.3);page.vol_high.setValue(.7)
        # A stale/missing selected buffer is rejected in the audited worker.
        page.column='buffer_999';page.run.click();wait(page.worker)
        assert page.result is saved and 'Select a buffer' in page.status.text()
        assert window.preview_history.audit.recent()[0]['status']=='failed'
        page.column='buffer_0';page.run.click();page.cancel_work();wait(page.worker)
        assert page.result is saved and window.preview_history.audit.recent()[0]['status']=='cancelled'
    finally:
        if page.busy():page.cancel_work();wait(page.worker)
        window.close();app.processEvents()
