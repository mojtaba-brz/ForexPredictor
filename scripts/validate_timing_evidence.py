"""Recheck retained timing bundles, native regressions and Qt export hashes."""
import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd

from indicator_lab.domain import canonical_json,digest
from indicator_lab.storage import load_bundle


def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--terminal-data',type=Path,required=True)
    parser.add_argument('--timing',type=Path,default=Path('artifacts/timing-mt5-001.json'))
    parser.add_argument('--regression',type=Path,default=Path('artifacts/configured-mt5-bridge014.json'))
    parser.add_argument('--gui',type=Path,default=Path('artifacts/timing-signals-001'))
    parser.add_argument('--junit',type=Path,default=Path('artifacts/pytest-timing.xml'))
    parser.add_argument('--output',type=Path,default=Path('docs/evidence/phase2-timing.json'))
    args=parser.parse_args()
    jobs=args.terminal_data/'MQL5/Files/IndicatorLab/v1/jobs'
    timing=read(args.timing);regression=read(args.regression)
    assert timing['success'] and regression['success'] and timing['bridge_version']==regression['bridge']=='0.14'
    assert len(timing['cases'])==4 and len(regression['jobs'])==8
    native_checks=[]
    for case in timing['cases']:
        dataset=load_bundle(jobs/case['job_id'])
        assert dataset.dataset_id==case['dataset_id'] and dataset.manifest['data_sha256']==case['data_sha256']
        assert dataset.manifest['provenance']['buffer_alignment']==timing['timing_contract']
        if case is not timing['cases'][-1]:
            np.testing.assert_array_equal(dataset.bars.buffer_0,dataset.bars.close)
            np.testing.assert_array_equal(dataset.bars.buffer_1.iloc[:-2],dataset.bars.close.iloc[2:])
            derived=dataset.feature_frame()
            assert derived.buffer_1.iloc[:2].isna().all()
            np.testing.assert_array_equal(derived.buffer_1.iloc[2:],dataset.bars.close.iloc[2:])
            assert (derived.buffer_1_source_timestamp.iloc[2:]<derived.buffer_1_availability_timestamp.iloc[2:]).all()
        native_checks.append({'job_id':case['job_id'],'raw_bundle_validated':True,
            'first_source_timestamp':int(dataset.bars.bar_open_timestamp.iloc[0]),
            'last_source_timestamp':int(dataset.bars.bar_open_timestamp.iloc[-1]),
            'gap_count':dataset.diagnostics['gap_count'],
            'max_actual_bar_spacing_seconds':int(dataset.bars.bar_open_timestamp.diff().max())})
    for case in regression['jobs']:
        status=read(jobs/case['job_id']/'status.json')
        if isinstance(case['status'],dict):
            assert status==case['status'] and status['state'] in ('failed','cancelled')
            assert not (jobs/case['job_id']/'COMPLETE').exists()
        else:
            assert case['status']==status['state']=='complete'
            load_bundle(jobs/case['job_id'])
    marker=read(args.gui/'COMPLETE')
    assert marker['dataset_id']==timing['cases'][2]['dataset_id']
    for member,checksum in marker['members'].items():assert digest((args.gui/member).read_bytes())==checksum
    traces=pd.read_parquet(args.gui/'traces.parquet');summary=read(args.gui/'summary.json')
    assert summary['n_missing']==2 and summary['n_eligible']==summary['n_neutral']==78
    assert traces.feature_value.iloc[:2].isna().all() and traces.feature_value.iloc[2:].eq(0).all()
    for key in ('n_long','n_short','n_ambiguous'):assert summary[key]==0
    suite=ET.parse(args.junit).getroot().find('testsuite')
    assert all(int(suite.attrib[key])==0 for key in ('failures','errors','skipped'))
    compilation={}
    for name in ('IndicatorLabWorker','ReferenceTiming'):
        path=Path(f'artifacts/compile-{name}.log');raw=path.read_bytes()
        text=raw.decode('utf-16' if raw[:2]==b'\xff\xfe' else 'utf-8')
        result=next(line for line in text.splitlines() if line.startswith('Result:'))
        assert result.startswith('Result: 0 errors, 0 warnings,')
        compilation[name]={'result':result,'log_sha256':digest(raw),'ex5_sha256':digest(Path(f'build/mt5/{name}.ex5').read_bytes())}
    assert compilation['IndicatorLabWorker']['ex5_sha256']==timing['worker_ex5_sha256']
    assert compilation['ReferenceTiming']['ex5_sha256']==timing['fixture_sha256']
    reloads=[read(path) for path in Path('artifacts/worker-ui').glob('*.json') if not path.stem.endswith('-navigator')]
    reload=next(r for r in reversed(reloads) if r.get('running_bridge')=='0.14' and r.get('success'))
    assert reload['settings_changed'] is False and reload['binary_sha256']==timing['worker_ex5_sha256']
    assert load_bundle(jobs/reload['readiness_probe_job_id']).manifest['provenance']['bridge_version']=='0.14'
    screenshot=args.output.parent/'timing-signal-preview.png'
    screenshot.parent.mkdir(parents=True,exist_ok=True);screenshot.write_bytes((args.gui/'gui.png').read_bytes())
    evidence={'schema_version':1,'date':'2026-12-09','milestone':'Phase 2 declared shift and availability timing',
              'native_timing':timing,'native_regression':regression,'rechecked_bundles':native_checks,
              'compilation':compilation,'reload':{key:reload[key] for key in ('readiness_probe_job_id','running_bridge','settings_changed','permission_states_left_unchanged')},
              'python_regression':dict(suite.attrib),'junit_sha256':digest(args.junit.read_bytes()),
              'gui':{'summary':{key:value for key,value in summary.items() if key!='node_traces'},
                     'members':marker['members'],'screenshot':screenshot.name,'screenshot_sha256':digest(screenshot.read_bytes()),
                     'interactive_acceptance':False},
              'source_hashes':{str(path):digest(path.read_bytes()) for path in map(Path,['mt5/IndicatorLabWorker.mq5','mt5/ConfiguredProtocol.mqh','mt5/ReferenceTiming.mq5','src/indicator_lab/timing.py'])},
              'limitations':['declared shifts/lags are not automatically discoverable','MTF/source-handle adapters still required',
                             'historical source-clock UTC mapping unverified','no statistical inference/profitability/release acceptance']}
    args.output.write_bytes(canonical_json(evidence))
    print(json.dumps({'evidence':str(args.output),'native_timing_cases':4,'native_regression_cases':8,
                      'python_tests':suite.attrib['tests'],'all_passed':True},indent=2))


if __name__=='__main__':main()
