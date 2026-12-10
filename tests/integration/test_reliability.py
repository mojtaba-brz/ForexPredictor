import json
import sqlite3
import time

import numpy as np
import pandas as pd
from PySide6.QtWidgets import QApplication

from indicator_lab.domain import digest
from indicator_lab.features import FeatureDefinition,compile_expression
from indicator_lab.signals import SignalDefinition,evaluate_signals
from indicator_lab.storage import load_bundle,Dataset
from indicator_lab.reliability import prepare_reliability,finish_reliability
from indicator_lab.statistics import ReliabilitySpec
from indicator_lab.research_audit import ResearchAudit


def signals(data):
    feature=FeatureDefinition.from_expression(data.configuration_id,compile_expression('1 / buffer_0'))
    rule=SignalDefinition.from_expressions(data.configuration_id,compile_expression('True'),compile_expression('False'))
    return evaluate_signals(data,feature,rule)


def test_reliability_scope_keeps_internal_rows_purges_stop_and_has_no_future_label_influence(bundle):
    data=load_bundle(bundle);stop=int(data.bars.decision_timestamp.iloc[24]);trace=signals(data)
    samples,recipe=prepare_reliability(data,[3],signals=trace,stop_timestamp=stop)
    assert recipe['leading_rows_before_analysis']==2 and recipe['analysis_timeline_rows']==23
    long=next(s for s in samples if s.definition['group']=='Long')
    assert not long.eligible[-3:].any() and len(long.timestamps)==23
    assert long.eligible.sum()>np.sum(long.eligible&np.isfinite(long.feature))
    spec=ReliabilitySpec(minimum_support=5,minimum_blocks=2,hac_lags=2,block_lengths=(3,),replicates=99)
    before=finish_reliability(data,samples,recipe,spec)
    bars=data.bars.copy();bars.loc[25:,'close']*=2
    changed=Dataset(bars,data.manifest,data.diagnostics,'explicit-future-stop-mutation')
    after_samples,after_recipe=prepare_reliability(changed,[3],signals=signals(changed),stop_timestamp=stop)
    after=finish_reliability(changed,after_samples,after_recipe,spec)
    columns=['metric','group','horizon','estimate','n','baseline_n','hac_low','hac_high','raw_p','adjusted_p']
    pd.testing.assert_frame_equal(before['summary'][columns],after['summary'][columns])
    np.testing.assert_array_equal(before['draws'].iloc[:,2:].to_numpy(),after['draws'].iloc[:,2:].to_numpy())
    assert before['summary'].up.add(before['summary'].down).add(before['summary'].flat).eq(before['summary'].n).all()


def test_audit_schema_one_upgrade_retains_records_and_inference_exclusions(tmp_path):
    path=tmp_path/'old-audit.sqlite3';audit=ResearchAudit(path)
    # Construct the exact previous table shape, then verify the additive migration.
    db=sqlite3.connect(path)
    try:
        db.executescript('''CREATE TABLE preview_runs(run_id TEXT PRIMARY KEY,created_at TEXT NOT NULL,finished_at TEXT,status TEXT NOT NULL,
          settings_sha256 TEXT NOT NULL,settings_json TEXT NOT NULL,error TEXT,preview_id TEXT,planned INTEGER NOT NULL,valid INTEGER NOT NULL DEFAULT 0,empty INTEGER NOT NULL DEFAULT 0);
          CREATE TABLE preview_trials(run_id TEXT NOT NULL REFERENCES preview_runs(run_id),trial_id TEXT NOT NULL,plan_json TEXT NOT NULL,status TEXT NOT NULL,result_json TEXT,PRIMARY KEY(run_id,trial_id));
          INSERT INTO preview_runs VALUES('old','2026',NULL,'completed','oldhash','{}',NULL,'oldpreview',0,0,0);PRAGMA user_version=1;''')
    finally:db.close()
    assert audit.recent()[0]['run_id']=='old' and audit.recent()[0]['excluded']==0
    plan=[{'trial_id':'one'},{'trial_id':'two'}];run=audit.begin({'engine':'explicit-test'},plan)
    audit.finish(run,result={'summary':pd.DataFrame([{'trial_id':'one','n':10,'trial_status':'excluded'},{'trial_id':'two','n':0,'trial_status':'empty'}]),'metadata':{'preview_id':'fixture'}})
    row,trials=audit.detail(run);assert row['excluded']==1 and row['empty']==1 and row['valid']==0
    assert [r['recorded_status'] for r in trials]==['excluded','empty']


def test_gui_reliability_progress_methods_confidence_alpha_family_export_and_cancel(bundle,tmp_path):
    from indicator_lab.gui import MainWindow
    app=QApplication.instance() or QApplication([]);window=MainWindow(library_database=tmp_path/'library.sqlite3');window.show();page=window.reliability
    def wait(worker):
        until=time.monotonic()+20
        while worker.isRunning() and time.monotonic()<until:app.processEvents();time.sleep(.01)
        assert worker.wait(1000);app.processEvents()
    try:
        window.load_path(bundle);wait(window.worker);window.horizons.setText('1,3');window.tabs.setCurrentIndex(6)
        page.minimum.setValue(5);page.min_blocks.setValue(2);page.hac_lags.setValue(2);page.blocks.setText('3,6');page.replicates.setValue(99)
        page.confidence.setCurrentIndex(page.confidence.findData(.99));page.alpha.setValue(.1)
        page.run.click();wait(page.worker)
        assert page.result is not None,page.status.text()
        assert page.table.rowCount()==18 and page.progress_bar.value()==100
        metadata=page.result['metadata'];assert metadata['specification']['confidence']==.99 and metadata['specification']['alpha']==.1
        assert metadata['family']['planned']==10 and metadata['family']['valid']+metadata['family']['excluded']==10
        for mode in ['Interval comparison','Block-length sensitivity','Bootstrap distribution']:
            page.plot_type.setCurrentText(mode);page.tabs.setCurrentIndex(2);app.processEvents();page.canvas.draw()
        page.export_to(tmp_path/'reliability-export')
        marker=json.loads((tmp_path/'reliability-export/COMPLETE').read_text())
        assert all(digest((tmp_path/'reliability-export'/name).read_bytes())==value for name,value in marker['members'].items())
        assert len(pd.read_parquet(tmp_path/'reliability-export/draws.parquet'))==198
        run,trials=window.preview_history.audit.detail(metadata['audit_run_id'])
        settings=json.loads(run['settings_json']);assert settings['family_plan']['family_id']==metadata['family']['family_id']
        assert run['planned']==run['valid']+run['empty']+run['excluded']==len(trials)==18
        page.metric_choice.setCurrentIndex(page.metric_choice.findData('p_up'));assert page.table.rowCount()==2
        page.search.setText('not a real value');assert page.table.rowCount()==0;page.search.clear()
        saved=page.result;page.blocks.setText('3,3');page.run.click();assert page.result is saved and 'unique' in page.status.text()
        page.blocks.setText('3,6');page.run.click();page.cancel_work();wait(page.worker)
        assert page.result is saved and window.preview_history.audit.recent()[0]['status']=='cancelled'
    finally:
        if page.busy():page.cancel_work();wait(page.worker)
        window.close();app.processEvents()
