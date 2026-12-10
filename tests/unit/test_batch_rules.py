import json
from pathlib import Path
import pandas as pd
import pytest
from indicator_lab.batch import BatchStore
from indicator_lab.storage import load_bundle,Dataset
from indicator_lab.signals import evaluate_signals,SignalDefinition
from indicator_lab.features import FeatureDefinition
from indicator_lab.research import direction_results
from indicator_lab.targets import TargetPolicy

RULE={'feature':'change(BUFFER,1)','long':'BUFFER > 0','short':'BUFFER < 0','mode':'state','conflict_policy':'ambiguous'}


def test_rule_variants_share_causal_traces_and_match_standalone_engine(bundle,tmp_path):
 store=BatchStore(tmp_path/'batch.sqlite3',tmp_path/'locks.sqlite3');event={**RULE,'mode':'event'}
 batch=store.plan([bundle],[1,3],rules=[RULE,event],neutral_modes=('three_way','conditional_binary'));store.run(batch)
 jobs=store.jobs(batch);assert len(jobs)==8 and all(j['status']=='completed' for j in jobs)
 with store.db() as db:assert db.execute("SELECT COUNT(*) FROM events WHERE event='signal_arrays_computed'").fetchone()[0]==2
 for job in jobs:
  rows,metadata=store.load(job['path'],job['task_id']);spec=json.loads(job['spec']);raw=load_bundle(bundle)
  prefix=Dataset(raw.bars.iloc[:spec['discovery_rows']].copy(),raw.manifest,raw.diagnostics,metadata['dataset_id'])
  feature=FeatureDefinition.from_dict(spec['rule']['feature']);signal=SignalDefinition.from_dict(spec['rule']['signal'])
  trace,summary=evaluate_signals(prefix,feature,signal)
  expected,_,_=direction_results(prefix,[spec['horizon']],TargetPolicy(0,spec['neutral_mode']),signals=(trace,summary))
  pd.testing.assert_frame_equal(rows,expected)
  actual=pd.read_parquet(Path(job['path'])/'traces.parquet');pd.testing.assert_frame_equal(actual,trace)
  assert metadata['signals']['feature_definition']==feature.to_dict()
  assert rows['group'].tolist()==['All eligible','Long','Short','Neutral','Ambiguous']


def test_invalid_causal_rules_and_cartesian_budget_are_recorded_before_execution(bundle,tmp_path):
 store=BatchStore(tmp_path/'batch.sqlite3',tmp_path/'locks.sqlite3')
 with pytest.raises(ValueError,match='budget'):store.plan([bundle],[1,3],rules=[RULE,RULE],budget=3)
 assert store.recent()[0]['status']=='rejected' and not store.jobs(store.recent()[0]['id'])
 with pytest.raises(ValueError):store.plan([bundle],[1],rules=[{**RULE,'long':'lag(BUFFER,-1)>0'}])
 assert store.recent()[0]['status']=='rejected' and not store.jobs(store.recent()[0]['id'])
 batch=store.plan([bundle],[1],rules=[RULE,RULE]);store.run(batch)
 assert [j['status'] for j in store.jobs(batch)]==['completed','cached']
