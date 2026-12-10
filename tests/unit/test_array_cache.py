import json
from dataclasses import replace
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from indicator_lab.array_cache import ArrayCache
from indicator_lab.storage import load_bundle,Dataset
from indicator_lab.targets import TargetPolicy,research_targets
from indicator_lab.batch import BatchStore


def test_shared_targets_match_fresh_values_and_guard_policy_grid_and_corruption(bundle,tmp_path,monkeypatch):
 data=load_bundle(bundle);cache=ArrayCache(tmp_path/'arrays');bars=cache.features(data);assert cache.last_event=='computed'
 pd.testing.assert_frame_equal(cache.features(data),data.feature_frame());assert cache.last_event=='hit'
 original=research_targets;calls=[]
 def counted(b,h,p,**kwargs):calls.append(tuple(h));return original(b,h,p,**kwargs)
 monkeypatch.setattr('indicator_lab.array_cache.research_targets',counted)
 prepared=cache.targets(bars,[1,3],TargetPolicy(),data.manifest)
 for h in [1,3]:pd.testing.assert_frame_equal(prepared.select(bars,[h],TargetPolicy()),original(bars,[h],TargetPolicy()))
 assert calls==[(1,3)]
 cache.targets(bars,[3,1],TargetPolicy(),data.manifest);assert cache.last_event=='hit' and len(calls)==1
 with pytest.raises(ValueError,match='match'):prepared.select(bars,[1],TargetPolicy(0,'conditional_binary'))
 changed=bars.copy();changed.loc[3,'close']*=1.1
 with pytest.raises(ValueError,match='match'):prepared.select(changed,[1],TargetPolicy())
 cache.targets(changed,[1,3],TargetPolicy(),data.manifest);assert len(calls)==2
 cache.targets(bars,[1,3],TargetPolicy(),{**data.manifest,'source_id':'another-feed'});assert len(calls)==3
 metadata=[p for p in (tmp_path/'arrays').glob('*/metadata.json') if json.loads(p.read_text())['definition'].get('horizons')==[1,3] and json.loads(p.read_text())['definition'].get('price_sha256')==prepared.price_sha256 and json.loads(p.read_text())['definition']['context']['source_id']==data.manifest['source_id']][0]
 (metadata.parent/'arrays.parquet').write_bytes(b'broken')
 rebuilt=cache.targets(bars,[1,3],TargetPolicy(),data.manifest)
 assert cache.last_event=='invalid_rebuilt' and len(calls)==4
 pd.testing.assert_frame_equal(rebuilt.select(bars,[1],TargetPolicy()),original(bars,[1],TargetPolicy()))
 assert list((tmp_path/'arrays').glob('*.invalid-*'))


def test_batch_vectorizes_full_horizon_family_and_keeps_discovery_cutoff(bundle,tmp_path,monkeypatch):
 calls=[];original=research_targets
 def counted(b,h,p,**kwargs):calls.append((len(b),tuple(h),p.neutral_mode));return original(b,h,p,**kwargs)
 monkeypatch.setattr('indicator_lab.array_cache.research_targets',counted)
 store=BatchStore(tmp_path/'jobs.sqlite3',tmp_path/'locks.sqlite3')
 batch=store.plan([bundle],[1,3],targets=('close','body'),neutral_modes=('three_way','conditional_binary'));store.run(batch)
 assert len(calls)==2 and all(n==21 and h==(1,3) for n,h,_ in calls)
 assert all(j['status']=='completed' for j in store.jobs(batch))
 with store.db() as db:
  assert db.execute("SELECT COUNT(*) FROM events WHERE event='feature_arrays_computed'").fetchone()[0]==1
  assert db.execute("SELECT COUNT(*) FROM events WHERE event='target_arrays_computed'").fetchone()[0]==2
 for job in store.jobs(batch):
  spec=json.loads(job['spec']);arrays=pd.read_parquet(Path(job['path'])/'targets.parquet')
  assert arrays[f'return_pct_h{spec["horizon"]}'].tail(spec['horizon']).isna().all()
  assert len(arrays)==21
