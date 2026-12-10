"""Recheck retained native MTF inputs, aligned artifacts and actual Qt exports."""
import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd

from indicator_lab.domain import canonical_json,digest
from indicator_lab.storage import load_bundle


def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))


parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--terminal-data',type=Path,required=True)
parser.add_argument('--run',type=Path,default=Path('artifacts/mtf-native-001'))
parser.add_argument('--gui',type=Path,default=Path('artifacts/mtf-gui-001'))
parser.add_argument('--waddah',type=Path,default=Path('artifacts/mtf-waddah-event-001'))
parser.add_argument('--junit',type=Path,default=Path('artifacts/pytest-mtf.xml'))
parser.add_argument('--output',type=Path,default=Path('docs/evidence/phase2-mtf.json'))
args=parser.parse_args();state=read(args.run/'state.json')
assert state['success'] and len(state['jobs'])==3 and len(state['alignments'])==4
jobs=args.terminal_data/'MQL5/Files/IndicatorLab/v1/jobs'
inputs=[]
for job in state['jobs']:
    dataset=load_bundle(jobs/job['job_id'])
    assert dataset.dataset_id==job['dataset_id'] and dataset.manifest['data_sha256']==job['raw_sha256']
    assert read(jobs/job['job_id']/'status.json')['state']=='complete'
    inputs.append(dataset)
for name,expected in state['reference_hashes'].items():assert digest((args.run/name).read_bytes())==expected
for dataset,reference in [(inputs[0],'reference-h1.parquet'),(inputs[1],'reference-h4.parquet')]:
    rates=pd.read_parquet(args.run/reference)
    np.testing.assert_array_equal(dataset.bars.bar_open_timestamp,rates.time)
    np.testing.assert_array_equal(dataset.bars.close,rates.close)
alignments=[]
for entry in state['alignments']:
    assert entry['name'] in ('timing-hold','timing-exact','timing-age3600','waddah-hold')
    path=args.run/entry['name'];dataset=load_bundle(path)
    assert dataset.dataset_id==entry['dataset_id'] and dataset.diagnostics==entry['diagnostics']
    for column in dataset.buffer_columns:
        eligible=dataset.bars[column].notna()
        assert dataset.bars.loc[eligible,column+'_availability_timestamp'].le(dataset.bars.loc[eligible,'decision_timestamp']).all()
    marker=read(path/'COMPLETE')
    alignments.append({**{k:v for k,v in entry.items() if k!='path'},'member_hashes':marker['members']})
gui=read(args.gui/'verification.json')
assert load_bundle(args.gui/'alignment').dataset_id==state['alignments'][0]['dataset_id']==gui['dataset_id']
waddah=load_bundle(args.run/'waddah-hold');frame=pd.read_parquet(args.waddah/'traces.parquet')
summary=read(args.waddah/'summary.json');marker=read(args.waddah/'COMPLETE')
for name,expected in marker['members'].items():assert digest((args.waddah/name).read_bytes())==expected
np.testing.assert_array_equal(frame.feature_value,np.abs(waddah.bars.buffer_1)/np.abs(waddah.bars.buffer_0))
long=(waddah.bars.buffer_2==1)&(waddah.bars.buffer_1<waddah.bars.buffer_0)
short=(waddah.bars.buffer_2==2)&(waddah.bars.buffer_1<waddah.bars.buffer_0)
long_event=long&~long.shift(fill_value=False);short_event=short&~short.shift(fill_value=False)
actions=np.where(long_event,1.,np.where(short_event,-1.,0.));actions[0]=np.nan
np.testing.assert_array_equal(frame.signal_action,actions)
assert summary['n_long']==8 and summary['n_short']==4 and summary['n_eligible']==239
assert summary['dataset_id']==waddah.dataset_id
suite=ET.parse(args.junit).getroot().find('testsuite')
assert all(int(suite.attrib[key])==0 for key in ('failures','errors','skipped'))
args.output.parent.mkdir(parents=True,exist_ok=True)
screenshots={}
for name,source in [('mtf-signal-preview.png',args.waddah/'gui.png'),('mtf-alignment-dialog.png',args.gui/'alignment-dialog.png')]:
    (args.output.parent/name).write_bytes(source.read_bytes());screenshots[name]=digest(source.read_bytes())
evidence={'schema_version':1,'date':'2026-12-09','milestone':'Phase 2 fully closed source-to-target alignment',
    'terminal_build':state['terminal_build'],'bridge_version':state['bridge_version'],'symbol':state['symbol'],
    'native_jobs':state['jobs'],'reference_hashes':state['reference_hashes'],'alignments':alignments,
    'gui':gui,'waddah_event_summary':{k:v for k,v in summary.items() if k!='node_traces'},
    'waddah_export_hashes':marker['members'],'screenshots':screenshots,
    'regression':dict(suite.attrib),'junit_sha256':digest(args.junit.read_bytes()),
    'source_hashes':{str(path):digest(path.read_bytes()) for path in map(Path,['src/indicator_lab/alignment.py','src/indicator_lab/alignment_gui.py','src/indicator_lab/timing.py','src/indicator_lab/storage.py'])},
    'limitations':['source/applied-price handle dependencies still required','UTC/DST and historical coverage mapping unverified',
        'no indicator-convergence, statistical, profitability or packaged-release claim','remaining Phase 2 metadata/profiles/job UI and Phases 3-7 still required']}
args.output.write_bytes(canonical_json(evidence))
print(json.dumps({'evidence':str(args.output),'native_jobs':3,'aligned_cases':4,'python_tests':suite.attrib['tests'],
                  'waddah_event_counts':{'long':summary['n_long'],'short':summary['n_short'],'eligible':summary['n_eligible']},'all_passed':True},indent=2))
