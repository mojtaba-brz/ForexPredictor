"""Recheck retained native family cases, declared defaults, plans and GUI images."""
import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd

from indicator_lab.domain import canonical_json,digest
from indicator_lab.input_metadata import ParameterPlan,InputMetadata
from indicator_lab.features import ExpressionEngine,compile_expression
from indicator_lab.library import LibraryStore
from indicator_lab.storage import load_bundle
from indicator_lab.profile_templates import bind_template
from indicator_lab.configurations import IndicatorConfiguration
from indicator_lab.signals import evaluate_signals


def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))


parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--terminal-data',type=Path,required=True)
parser.add_argument('--native',type=Path,default=Path('artifacts/profiles-native-accepted'))
parser.add_argument('--gui',type=Path,default=Path('artifacts/parameters-gui-002'))
parser.add_argument('--junit',type=Path,default=Path('artifacts/pytest-parameters.xml'))
parser.add_argument('--output',type=Path,default=Path('docs/evidence/phase2-parameters.json'))
args=parser.parse_args();state=read(args.native/'state.json');assert state['success'] and len(state['cases'])==16
root=args.terminal_data/'MQL5/Files/IndicatorLab/v1/jobs';completed=0;negative=0
reference=pd.read_parquet(args.native/'reference.parquet')
assert digest((args.native/'reference.parquet').read_bytes())==state['reference_sha256']
for case in state['cases']:
    status=read(root/case['job_id']/'status.json');assert status==case['status']
    if case.get('expected_failure'):
        assert status['state']=='failed' and status['attempt']==status['max_attempts'] and '4806' in status['detail']
        assert not (root/case['job_id']/'COMPLETE').exists();negative+=1;continue
    dataset=load_bundle(root/case['job_id']);assert dataset.dataset_id==case['dataset_id']
    assert dataset.manifest['data_sha256']==case['raw_sha256'];completed+=1
    if case.get('all_missing_rows'):
        assert len(dataset.bars)==1 and dataset.bars.buffer_0.isna().all()
    else:np.testing.assert_array_equal(dataset.bars.bar_open_timestamp,reference.time.iloc[-80:])
    if case['name']=='Reference equal-period oscillator zeros':assert dataset.bars.buffer_0.eq(0).all()
    if case['name']=='Reference zero-width bands':
        values=ExpressionEngine(dataset.feature_frame()).evaluate(compile_expression('relative_band(close,buffer_2,buffer_1)'))
        assert values.isna().all()
assert (completed,negative)==(15,1)
family_traces={}
for path in Path('examples/profiles/families').glob('*.json'):
    template=read(path);case=next(c for c in state['cases'] if c['name']==template['name'])
    dataset=load_bundle(root/case['job_id'])
    configuration=IndicatorConfiguration.from_dict(dataset.manifest['indicator']['configuration'])
    bound=bind_template(configuration.definition,template)
    frame,summary=evaluate_signals(dataset,bound.feature,bound.signal)
    if path.stem=='colour_index':
        assert summary['n_long']==case['observed_color_counts'].get('0',0)
        assert summary['n_short']==case['observed_color_counts'].get('1',0)
    family_traces[path.stem]={'summary':{k:v for k,v in summary.items() if k!='node_traces'},
                             'parquet_sha256':digest(frame.to_parquet(index=False))}
first_failure=read('artifacts/profiles-native-001/state.json')
assert not first_failure['success'] and first_failure['cases'][0]['status']['state']=='failed'
assert '4802' in first_failure['cases'][0]['status']['detail']
assert read(root/first_failure['cases'][0]['job_id']/'status.json')==first_failure['cases'][0]['status']
assert not (root/first_failure['cases'][0]['job_id']/'COMPLETE').exists()
refresh=read('artifacts/profiles-navigator-refresh.json');assert refresh['refresh_command_sent'] and not refresh['settings_changed']
gui=read(args.gui/'verification.json')
for name,checksum in gui['members'].items():assert digest((args.gui/name).read_bytes())==checksum
plan=ParameterPlan.from_dict(read(args.gui/'plan.json'));metadata=InputMetadata.from_dict(read(args.gui/'metadata.json'))
assert plan.plan_id==gui['plan_id'] and metadata.metadata_id==gui['metadata_id']
assert plan.estimate()['planned_configurations']==12 and len(list(plan.configurations()))==12
assert gui['no_mt5_jobs_submitted'] and gui['declared_waddah_defaults_match_accepted_native_config']
store=LibraryStore(Path('data/library.sqlite3'))
assert metadata.factory_configuration()==store.load_configuration('Waddah defaults')
assert plan.configuration==store.load_configuration('Waddah fast 10')
with store.connect() as database:assert database.execute('PRAGMA user_version').fetchone()[0]==4
suite=ET.parse(args.junit).getroot().find('testsuite')
assert all(int(suite.attrib[key])==0 for key in ('failures','errors','skipped'))
binary=Path('build/mt5/ReferenceProfiles.ex5');source=Path('mt5/ReferenceProfiles.mq5')
assert digest(binary.read_bytes())==state['binary_sha256'] and digest(source.read_bytes())==state['source_sha256']
log=Path('artifacts/compile-ReferenceProfiles.log').read_bytes()
text=log.decode('utf-16' if log[:2]==b'\xff\xfe' else 'utf-8');result=next(line for line in text.splitlines() if line.startswith('Result:'))
assert result.startswith('Result: 0 errors, 0 warnings,')
args.output.parent.mkdir(parents=True,exist_ok=True);screenshots={}
for target,name in [('parameter-profile-editor.png','profile-editor.png'),('parameter-plan.png','parameter-plan.png')]:
    (args.output.parent/target).write_bytes((args.gui/name).read_bytes());screenshots[target]=digest((args.gui/name).read_bytes())
evidence={'schema_version':1,'date':'2026-12-09','milestone':'Phase 2 explicit input metadata, parameter plans and profile families',
    'native':state,'first_failed_load':first_failure['cases'][0],'navigator_refresh':{k:v for k,v in refresh.items() if k!='terminal_data'},
    'native_completed':completed,'expected_negative':negative,'family_traces':family_traces,'compile_result':result,'compile_log_sha256':digest(log),
    'gui':gui,'screenshots':screenshots,'library_schema_version':4,'regression':dict(suite.attrib),'junit_sha256':digest(args.junit.read_bytes()),
    'templates':{p.name:digest(p.read_bytes()) for p in Path('examples/profiles/families').glob('*.json')},
    'source_hashes':{str(p):digest(p.read_bytes()) for p in map(Path,['src/indicator_lab/input_metadata.py','src/indicator_lab/profile_templates.py','src/indicator_lab/parameter_plan_gui.py','src/indicator_lab/configuration_gui.py'])},
    'limitations':['source-handle graphs and terminal/job GUI controls remain required','plans do not execute jobs or constitute a full trial registry',
                  'no statistical/profitability/broker-wide/release claim','Phase 2 remaining work and Phases 3-7 still required']}
args.output.write_bytes(canonical_json(evidence))
print(json.dumps({'evidence':str(args.output),'native_completed':completed,'expected_negative':negative,
                  'planned_only':12,'python_tests':suite.attrib['tests'],'all_passed':True},indent=2))
