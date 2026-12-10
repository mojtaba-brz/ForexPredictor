"""Recheck retained source acceptance evidence without submitting native jobs."""
import argparse
import json
from pathlib import Path
import shutil

import numpy as np
import pandas as pd

from indicator_lab.domain import canonical_json,digest
from indicator_lab.configurations import IndicatorConfiguration
from indicator_lab.storage import load_bundle


parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--terminal-data',type=Path,required=True)
parser.add_argument('--native',type=Path,default=Path('artifacts/sources-native-006'))
parser.add_argument('--negative',type=Path,default=Path('artifacts/source-negatives-002'))
parser.add_argument('--gui',type=Path,default=Path('artifacts/sources-gui-003'))
parser.add_argument('--typed',type=Path,default=Path('artifacts/source-typed-001'))
parser.add_argument('--waddah',type=Path,default=Path('artifacts/source-waddah-regression-002'))
parser.add_argument('--output',type=Path,default=Path('docs/evidence/phase2-sources.json'))
args=parser.parse_args()
jobs=args.terminal_data/'MQL5/Files/IndicatorLab/v1/jobs';before={p.name for p in jobs.iterdir()}
native=json.loads((args.native/'state.json').read_text());negative=json.loads((args.negative/'state.json').read_text())
gui=json.loads((args.gui/'verification.json').read_text())
typed=json.loads((args.typed/'state.json').read_text());waddah=json.loads((args.waddah/'state.json').read_text())
assert native['success'] and negative['success'] and len(native['cases'])==9 and len(negative['cases'])==6
reference=pd.read_parquet(args.native/'reference.parquet')
expected={'Source median price':reference.high+reference.low+1,
          'Source SMA 3':reference.close.rolling(3).mean()*2+1,
          'Source SMA 3 repeat':reference.close.rolling(3).mean()*2+1,
          'Source custom affine':reference.close*6+5,
          'Source nested SMA':reference.close.rolling(3).mean().rolling(5).mean()*2+1,
          'Protocol 2 after source cleanup':reference.high+reference.low+1}
for case in native['cases']:
    folder=jobs/case['job_id'];status=json.loads((folder/'status.json').read_text())
    assert status==case['status']
    if status['state']=='complete':
        dataset=load_bundle(folder);assert dataset.dataset_id==case['dataset_id']
        assert dataset.manifest['provenance']['bridge_version']=='0.15' and len(dataset.bars)==80
        np.testing.assert_array_equal(dataset.bars.bar_open_timestamp,reference.time.iloc[-80:])
        np.testing.assert_allclose(dataset.bars.buffer_0,expected[case['name']].iloc[-80:],rtol=0,atol=1e-10)
        if dataset.manifest['protocol_version']==3:
            config=IndicatorConfiguration.from_dict(dataset.manifest['indicator']['configuration'])
            config.validate_native_records(case['source_nodes'])
            assert dataset.configuration_id==case['configuration_id']
    else:
        assert status['state'] in ('failed','cancelled') and not (folder/'COMPLETE').exists()
    if 'handle_cleanup' in case:
        actual=json.loads((folder/'handle_cleanup.json').read_text())
        assert actual==case['handle_cleanup'] and all(e['success'] and e['error']==0 for e in actual)
for case in negative['cases']:
    folder=jobs/case['job_id'];status=json.loads((folder/'status.json').read_text())
    assert status==case['status'] and status['state']=='failed' and status['attempt']==0
    assert not (folder/'COMPLETE').exists() and not (folder/'handle_cleanup.json').exists()
for name,value in gui['members'].items():assert digest((args.gui/name).read_bytes())==value
assert gui['no_native_jobs_submitted'] and gui['root_only_columns_verified']
traces=args.gui/'traces';complete=json.loads((traces/'COMPLETE').read_text())
for name,value in complete['members'].items():assert digest((traces/name).read_bytes())==value
frame=pd.read_parquet(traces/'traces.parquet');assert len(frame)==80 and (frame.signal_action==1).all()
assert json.loads((traces/'summary.json').read_text())['configuration_id']==gui['configuration_id']
assert gui['configuration_id']==next(c['configuration_id'] for c in native['cases'] if c['name']=='Source SMA 3')
assert gui['dataset_id']==next(c['dataset_id'] for c in native['cases'] if c['name']=='Source SMA 3')
for case in (typed,waddah):
    assert case['success']
    folder=jobs/case['job_id'];dataset=load_bundle(folder)
    assert dataset.dataset_id==case['dataset_id'] and dataset.configuration_id==case['configuration_id']
    assert json.loads((folder/'status.json').read_text())==case['status']
    assert dataset.manifest['data_sha256']==case['raw_sha256']
    if case is typed:
        graph=IndicatorConfiguration.from_dict(dataset.manifest['indicator']['configuration'])
        graph.validate_native_records(case['source_nodes'])
        values=[p.value for p in graph.parameters]
        np.testing.assert_array_equal(dataset.bars.bar_open_timestamp,reference.time.iloc[-80:])
        np.testing.assert_allclose(dataset.bars.buffer_0,reference.close.iloc[-80:]*values[12]+values[6]+int(values[0]),rtol=0,atol=1e-14)
        assert (dataset.bars.buffer_1==len(values[13].encode('utf-16-le'))//2).all()
        assert json.loads((folder/'handle_cleanup.json').read_text())==case['handle_cleanup']
    else:
        baseline=load_bundle(jobs/case['reference_job'])
        assert len(dataset.bars)==500 and list(dataset.bars)==case['exact_columns']
        for column in baseline.bars:np.testing.assert_array_equal(dataset.bars[column],baseline.bars[column])
for source in ('IndicatorLabWorker','ReferenceSource'):
    log=(Path('artifacts')/('compile-'+source+'.log')).read_text(encoding='utf-16')
    assert 'Result: 0 errors, 0 warnings,' in log
worker_binary=Path('build/mt5/IndicatorLabWorker.ex5')
installed=args.terminal_data/'MQL5/Experts/Shared Projects/ForexPredictor/mt5/IndicatorLabWorker.ex5'
assert worker_binary.read_bytes()==installed.read_bytes()
assert digest((Path('build/mt5/ReferenceSource.ex5')).read_bytes())==native['fixture_sha256']
assert digest(Path('MT5_Indicator_Research_Lab_Codex_Spec.md').read_bytes())=='2c252bc3d9d5588589490ceaa0b89245659e2d0d3a69e7c64db0103ee6c7af21'
assert before=={p.name for p in jobs.iterdir()}
result={'schema_version':1,'success':True,'native':native,'pre_calculation_negatives':negative,'gui':gui,'typed_graph':typed,'waddah_regression':waddah,
        'worker_sha256':digest(worker_binary.read_bytes()),'fixture_sha256':native['fixture_sha256'],
        'verification_published_native_jobs':False,'statistical_validation_claimed':False,
        'limitations':['Build 6380, EURUSD_o H1, source-available fixture only',
            'Returned selector 8 does not independently identify the parent; effective creation arguments are retained',
            'Manual short-OnCalculate and upstream timing declarations; no hidden dependency discovery',
            'No nonzero upstream buffer, shifted/delayed/cross-grid source adapter or custom ordinary integer handles',
            'Other built-in signatures have a dispatch path but are not individually validated',
            'Graph parameter axes and interactive/package acceptance remain pending']}
args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_bytes(canonical_json(result))
for name in ('source-editor.png','source-signals.png'):shutil.copyfile(args.gui/name,args.output.parent/name)
print(json.dumps({'success':True,'native_cases':9,'pre_calculation_negatives':6,'output':str(args.output)}))
