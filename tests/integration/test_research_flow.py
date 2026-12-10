import json,time
import numpy as np
import pandas as pd
import pytest
from PySide6.QtWidgets import QApplication
from indicator_lab.features import FeatureDefinition,compile_expression
from indicator_lab.signals import SignalDefinition,evaluate_signals
from indicator_lab.targets import TargetPolicy
from indicator_lab.research import direction_results
from indicator_lab.storage import load_bundle


def computed_signals(dataset):
    feature=FeatureDefinition.from_expression(dataset.configuration_id,compile_expression('buffer_0'))
    signal=SignalDefinition.from_expressions(dataset.configuration_id,compile_expression('buffer_0 > 0'),compile_expression('buffer_0 < 0'))
    return evaluate_signals(dataset,feature,signal)


def test_known_causal_direction_and_matched_baseline(bundle):
    dataset=load_bundle(bundle);signals=computed_signals(dataset)
    table,targets,metadata=direction_results(dataset,[1,2],signals=signals)
    long=table[(table.horizon==1)&(table.group=='Long')].iloc[0]
    assert long.p_up==1 and long.lift_up_pp>0 and long.n<long.baseline_n
    selected=signals[0].signal_eligible&targets.close_direction_h1.notna()
    assert long.baseline_n==selected.sum()
    assert long.baseline_p_up==targets.loc[selected,'close_direction_h1'].eq(1).mean()
    binary,_,_=direction_results(dataset,[1],TargetPolicy(0,'conditional_binary'),signals=signals)
    assert binary.flat.sum()==0 and binary.neutral_excluded.sum()>0
    assert dataset.bars.columns.tolist()==signals[0].columns[:len(dataset.bars.columns)].tolist()


def test_gui_direction_results_export_and_signal_recompute(bundle,tmp_path):
    from indicator_lab.gui import MainWindow
    app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=tmp_path/'library.sqlite3');window.show()
    def wait(worker):
        deadline=time.monotonic()+10
        while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
        assert worker.wait(1000);app.processEvents()
    window.load_path(bundle);wait(window.worker);page=window.research;window.tabs.setCurrentIndex(3)
    signals=computed_signals(load_bundle(bundle));page.set_signals(signals);page.compute();wait(page.worker)
    assert page.result is not None and page.table.rowCount()==25
    page.export_to(tmp_path/'research')
    meta=json.loads((tmp_path/'research/research.json').read_text());assert meta['signals']['mode']=='state'
    csv=pd.read_csv(tmp_path/'research/probabilities.csv');assert csv.n.sum()>0
    assert (tmp_path/'research/probabilities.png').stat().st_size>1000
    page.target.setCurrentIndex(1);page.compute();wait(page.worker)
    assert page.result[2]['target']=='body'
    window.close();app.processEvents()


def test_seeded_independent_null_has_no_built_in_directional_lift_and_future_targets_cannot_be_features(bundle):
    from indicator_lab.storage import Dataset
    original=load_bundle(bundle);rng=np.random.default_rng(7441);n=20000
    close=100*np.cumprod(1+rng.choice([-.001,.001],size=n))
    opening=np.r_[100,close[:-1]]
    frame=pd.DataFrame({'bar_open_timestamp':1700000000+np.arange(n)*3600,
        'decision_timestamp':1700003600+np.arange(n)*3600,'open':opening,'close':close,
        'high':np.maximum(opening,close)+.01,'low':np.minimum(opening,close)-.01,
        'buffer_0':rng.choice([-1.,1.],size=n),'is_warmup':False})
    dataset=Dataset(frame,original.manifest,{'rows':n},'explicit-independent-null-fixture')
    signals=computed_signals(dataset)
    result,targets,metadata=direction_results(dataset,[1],signals=signals)
    long=result[result.group=='Long'].iloc[0]
    assert abs(long.p_up-.5)<.02 and abs(long.lift_up_pp)<2
    assert 'return_pct_h1' not in dataset.bars
    with pytest.raises(ValueError):compile_expression('return_pct_h1',set(dataset.bars.columns))
    bad_summary={**signals[1],'dataset_id':'different source'}
    with pytest.raises(ValueError,match='different dataset'):direction_results(dataset,[1],signals=(signals[0],bad_summary))
