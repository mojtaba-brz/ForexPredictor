"""Validate retained live probes and Qt exports against direct array references.

No new MT5 request is published. Rule counts provide no inference or performance
claim. This validator is specific to the explicitly selected Waddah demonstration.
"""
import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import pandas as pd

from indicator_lab.domain import canonical_json, digest
from indicator_lab.signals import definitions_from_schema
from indicator_lab.storage import load_bundle


def checked_export(path):
    marker = json.loads((path/'COMPLETE').read_text(encoding='utf-8'))
    for member, checksum in marker['members'].items():
        assert Path(member).name == member
        assert digest((path/member).read_bytes()) == checksum, (path, member)
    return marker


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--probes', type=Path, default=Path('artifacts/waddah-probe-phase2.json'))
    parser.add_argument('--cancel', type=Path, default=Path('artifacts/probe-resume-cancel-verification.json'))
    parser.add_argument('--state', type=Path, default=Path('artifacts/signals-state-001'))
    parser.add_argument('--event', type=Path, default=Path('artifacts/signals-event-003'))
    parser.add_argument('--native-wizard', type=Path, default=Path('artifacts/buffer-wizard-001'))
    parser.add_argument('--rendered-wizard', type=Path, default=Path('artifacts/buffer-wizard-002'))
    parser.add_argument('--junit', type=Path, default=Path('artifacts/pytest-signals-probes.xml'))
    parser.add_argument('--output', type=Path, default=Path('docs/evidence/phase2-signals-probes.json'))
    args = parser.parse_args()
    baseline = load_bundle(args.bundle);bars = baseline.bars
    jobs = args.bundle.parent
    report = json.loads(args.probes.read_text(encoding='utf-8'))
    assert report['state'] == 'complete' and report['buffer_count'] is None
    assert report['plan']['configuration_id'] == baseline.configuration_id
    observations = []
    for entry in report['entries']:
        index = entry['index'];column = 'buffer_'+str(index)
        if entry['state'] == 'readable':
            dataset = load_bundle(jobs/entry['job_id'])
            assert dataset.configuration_id == baseline.configuration_id
            pd.testing.assert_frame_equal(dataset.bars[['bar_open_timestamp',column]], bars[['bar_open_timestamp',column]])
            observations.append({'index':index,'job_id':entry['job_id'],'rows':len(dataset.bars),
                                 'exact_reference_match':True,'raw_sha256':dataset.manifest['data_sha256']})
        else:
            status = json.loads((jobs/entry['job_id']/'status.json').read_text())
            assert index == 3 and status['state'] == 'failed' and status['attempt'] == status['max_attempts'] == 2
            assert not (jobs/entry['job_id']/'COMPLETE').exists()
            observations.append({'index':index,'job_id':entry['job_id'],'status':status,
                                 'meaning':'bounded CopyBuffer failure; no inferred buffer count'})
    assert [o['index'] for o in observations] == [0,1,2,3]
    cancellation = json.loads(args.cancel.read_text(encoding='utf-8'))
    status = json.loads((jobs/cancellation['job_id']/'status.json').read_text())
    assert cancellation['first_state'] == 'waiting' and cancellation['resumed_state'] == status['state'] == 'cancelled'
    assert not cancellation['duplicate_jobs_created'] and not (jobs/cancellation['job_id']/'COMPLETE').exists()
    native_marker = checked_export(args.native_wizard)
    native = json.loads((args.native_wizard/'verification.json').read_text())
    extracted = load_bundle(jobs/native['job_id'])
    pd.testing.assert_frame_equal(extracted.bars, bars)
    assert native['raw_vectors_exact'] and native['terminal_build'] == extracted.manifest['provenance']['terminal_build']
    render_marker = checked_export(args.rendered_wizard)
    exported_profile = json.loads((args.rendered_wizard/'buffers.json').read_text())
    assert extracted.manifest['indicator']['buffers'] == exported_profile['buffers']
    # Direct NumPy rules independent of the DAG evaluator and GUI implementation.
    x = bars.buffer_0.to_numpy();y = bars.buffer_1.to_numpy();color = bars.buffer_2.to_numpy()
    assert np.isfinite(np.stack([x,y,color])).all() and (x!=0).all()
    reference_feature = np.abs(y)/np.abs(x)
    long_state = (color==1)&(y<x);short_state = (color==2)&(y<x)
    outcomes = {}
    for mode, directory in [('state',args.state),('event',args.event)]:
        marker = checked_export(directory)
        frame = pd.read_parquet(directory/'traces.parquet')
        schema = json.loads((directory/'schemas.json').read_text())
        feature, signal = definitions_from_schema(schema)
        summary = json.loads((directory/'summary.json').read_text())
        assert summary['mode'] == signal.mode == mode
        assert marker['dataset_id'] == summary['dataset_id'] == baseline.dataset_id
        assert feature.feature_id == summary['feature_id'] and signal.signal_id == summary['signal_id']
        if mode == 'event':
            long = long_state & ~np.roll(long_state,1);short = short_state & ~np.roll(short_state,1)
        else:long,short = long_state,short_state
        known = np.ones(len(bars), dtype=bool)
        if mode == 'event':known[0] = False
        eligible = known & ~bars.is_warmup.to_numpy()
        expected = np.where(long & ~short,1.,np.where(short & ~long,-1.,0.))
        expected[~eligible] = np.nan
        np.testing.assert_array_equal(frame.feature_value, reference_feature)
        np.testing.assert_array_equal(frame.signal_action, expected)
        assert summary['n_eligible'] == int(eligible.sum())
        for key, value in [('n_long',1),('n_short',-1),('n_neutral',0)]:
            assert summary[key] == int((expected==value).sum())
        outcomes[mode] = {'summary':{k:v for k,v in summary.items() if k!='node_traces'},
                          'exact_reference_match':True,'trace_nodes':len(summary['node_traces']),
                          'member_hashes':marker['members'],'gui_sha256':digest((directory/'gui.png').read_bytes())}
    suite = ET.parse(args.junit).getroot().find('testsuite')
    assert suite is not None
    assert all(int(suite.attrib[key]) == 0 for key in ('failures','errors','skipped'))
    regression = {key:suite.attrib[key] for key in ('tests','failures','errors','skipped','time')}
    regression['junit_sha256'] = digest(args.junit.read_bytes())
    evidence = {'schema_version':1,'date':'2026-12-09','milestone':'Phase 2, probing and causal signal slice',
                'configuration_id':baseline.configuration_id,'reference_dataset_id':baseline.dataset_id,
                'terminal_build':native['terminal_build'],'bridge_version':extracted.manifest['provenance']['bridge_version'],
                'probe_observations':observations,'timeout_resume_cancellation':cancellation,
                'wizard_extraction':{k:v for k,v in native.items() if k!='bundle'},
                'wizard_native_export_hashes':native_marker['members'],'wizard_render_hashes':render_marker['members'],
                'signal_exports':outcomes,'regression':regression,'interactive_acceptance':False,
                'limitations':['source clock UTC mapping unverified','nonzero shifts/lags/MTF adapters still required',
                               'no statistical inference or profitability validation','Phases 3-7 not implemented']}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_bytes(canonical_json(evidence))
    print(json.dumps({'evidence':str(args.output),'probe_indices':len(observations),
                      'wizard_job':native['job_id'],'state_counts':{k:v for k,v in outcomes['state']['summary'].items() if k.startswith('n_')},
                      'event_counts':{k:v for k,v in outcomes['event']['summary'].items() if k.startswith('n_')}}, indent=2))


if __name__ == '__main__':
    main()
