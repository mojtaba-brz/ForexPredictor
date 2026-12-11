"""Mock-worker lifecycle tests; native MT5 evidence is recorded separately."""
import json
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from indicator_lab import probing
from indicator_lab.bridge import cancel, terminal_mailbox


def options(indicator_catalog, tmp_path):
    data, store, _, configuration = indicator_catalog
    return dict(store=store, configuration=configuration, data_path=data,
                symbol='EURUSD', timeframe='H1', start=1, stop=20000,
                indices=(0, 1, 2, 3), report_path=tmp_path/'probe.json', candidate_budget=4)


def mock_results(monkeypatch, configuration):
    def observe(root, job_id, timeout, **kwargs):
        request = json.loads((root/'jobs'/job_id/'request.json').read_text())
        index = request['buffers'][0]['index']
        (root/'request.csv').unlink()
        return {'state': 'failed' if index == 3 else 'complete', 'job_id': job_id,
                'detail': 'mock CopyBuffer failure' if index == 3 else 'mock complete'}

    def load(job):
        request = json.loads((job/'request.json').read_text())
        index = request['buffers'][0]['index']
        values = {0: [0., 0., np.nan], 1: [np.nan]*3, 2: [1., 2., 1.]}[index]
        return SimpleNamespace(configuration_id=configuration.configuration_id, dataset_id=str(index)*64,
                               manifest={'source_id':'explicit-mock-probe-feed','symbol':'EURUSD','synthetic':True,'clock_semantics':'explicit synthetic source clock'},
                               bars=pd.DataFrame({'bar_open_timestamp':[1, 3601, 7201],'decision_timestamp':[3601,7201,10801], 'buffer_'+str(index): values}))
    monkeypatch.setattr(probing, 'observe_request', observe)
    monkeypatch.setattr(probing, 'load_bundle', load)


def test_bounded_probe_preserves_zero_missing_constant_and_failed_observations(indicator_catalog, tmp_path, monkeypatch):
    opts = options(indicator_catalog, tmp_path)
    mock_results(monkeypatch, opts['configuration'])
    result = probing.probe_buffers(**opts)
    assert result['state'] == 'complete' and result['buffer_count'] is None
    zero, empty, discrete, failed = result['entries']
    assert zero['constant'] and zero['missing_rows'] == 1 and zero['preview'][0]['buffer_0'] == 0
    assert empty['all_missing'] and empty['missing_rows'] == 3 and not empty['integer_valued']
    assert discrete['integer_valued'] and discrete['unique_values_preview'] == [1, 2]
    assert failed['state'] == 'failed' and 'mock CopyBuffer' in failed['worker_status']['detail']
    root = terminal_mailbox(opts['data_path'])
    assert len(list((root/'jobs').iterdir())) == 4
    # A completed report resumes without another terminal submission.
    probing.probe_buffers(**opts)
    assert len(list((root/'jobs').iterdir())) == 4


def test_probe_records_exposure_in_explicit_shared_ledger(indicator_catalog,tmp_path,monkeypatch):
    from indicator_lab.validation import ValidationStore
    opts=options(indicator_catalog,tmp_path);mock_results(monkeypatch,opts['configuration'])
    ledger=tmp_path/'shared'/'research_locks.sqlite3'
    result=probing.probe_buffers(**opts,locks_path=ledger)
    assert result['state']=='complete'
    with ValidationStore(ledger).transaction() as db:
        assert db.execute('SELECT COUNT(*) FROM exposure').fetchone()[0]>0
    assert not (opts['store'].path.parent/'research_locks.sqlite3').exists()


def test_cli_probe_uses_configured_research_ledger(indicator_catalog,tmp_path,monkeypatch):
    from indicator_lab.cli import main
    from indicator_lab.validation import ValidationStore
    opts=options(indicator_catalog,tmp_path);mock_results(monkeypatch,opts['configuration'])
    ledger=tmp_path/'shared'/'research_locks.sqlite3'
    monkeypatch.setenv('INDICATOR_LAB_RESEARCH_LOCKS',str(ledger))
    assert main(['probe-buffers','--terminal-data',str(opts['data_path']),'--configuration',opts['configuration'].configuration_id,
        '--library',str(opts['store'].path),'--symbol','EURUSD','--start','1','--stop','20000',
        '--indices','0','--report',str(opts['report_path'])])==0
    with ValidationStore(ledger).transaction() as db:
        assert db.execute('SELECT COUNT(*) FROM exposure').fetchone()[0]>0
    assert not (opts['store'].path.parent/'research_locks.sqlite3').exists()


def test_probe_refuses_to_bypass_an_existing_workspace_ledger(indicator_catalog,tmp_path):
    from indicator_lab.validation import ValidationStore
    opts=options(indicator_catalog,tmp_path);local=opts['store'].path.parent/'research_locks.sqlite3'
    with ValidationStore(local).transaction():pass
    with pytest.raises(ValueError,match='different protection ledger'):
        probing.probe_buffers(**opts,locks_path=tmp_path/'elsewhere.sqlite3')
    assert not (terminal_mailbox(opts['data_path'])/'request.csv').exists()


@pytest.mark.parametrize('changes', [
    {'indices':(0, 0)}, {'indices':(-1,)}, {'indices':(512,)}, {'indices':(True,)},
    {'candidate_budget':3}, {'candidate_budget':False}, {'preview_rows':0},
    {'timeout_per_job':float('nan')}, {'timeout_per_job':True},
])
def test_invalid_probe_budget_never_publishes(indicator_catalog, tmp_path, changes):
    opts = {**options(indicator_catalog, tmp_path), **changes}
    with pytest.raises(ValueError):
        probing.probe_buffers(**opts)
    assert not (terminal_mailbox(opts['data_path'])/'request.csv').exists()
    assert not opts['report_path'].exists()


def test_observation_timeout_resumes_and_cancels_same_job(indicator_catalog, tmp_path, monkeypatch):
    opts = {**options(indicator_catalog, tmp_path), 'indices':(3,)}
    seen = []
    def observe(root, job_id, timeout, *, cancelled, **kwargs):
        seen.append(job_id)
        if cancelled():
            cancel(root, job_id)
            (root/'request.csv').unlink()
            return {'state':'cancelled', 'job_id':job_id}
        return {'state':'observation_timeout', 'job_id':job_id}
    monkeypatch.setattr(probing, 'observe_request', observe)
    first = probing.probe_buffers(**opts)
    assert first['state'] == 'waiting'
    second = probing.probe_buffers(**opts, cancelled=lambda: True)
    assert second['state'] == 'cancelled' and second['entries'][0]['state'] == 'cancelled'
    assert len(seen) == 2 and seen[0] == seen[1]
    jobs = list((terminal_mailbox(opts['data_path'])/'jobs').iterdir())
    assert len(jobs) == 1 and (jobs[0]/'cancel').exists()


def test_cancellation_before_any_job_leaves_no_mailbox_request(indicator_catalog, tmp_path):
    opts = options(indicator_catalog, tmp_path)
    result = probing.probe_buffers(**opts, cancelled=lambda: True)
    assert result['state'] == 'cancelled' and result['entries'] == []
    assert not (terminal_mailbox(opts['data_path'])/'request.csv').exists()


@pytest.mark.parametrize('tamper', ['plan', 'job_id', 'index', 'duplicate', 'request'])
def test_resume_rejects_mismatched_or_unsafe_retained_jobs(indicator_catalog, tmp_path, monkeypatch, tamper):
    opts = options(indicator_catalog, tmp_path)
    monkeypatch.setattr(probing, 'observe_request', lambda root, job_id, timeout, **kwargs: {'state':'observation_timeout', 'job_id':job_id})
    result = probing.probe_buffers(**opts)
    job = terminal_mailbox(opts['data_path'])/'jobs'/result['entries'][0]['job_id']
    if tamper == 'plan':result['plan']['stop'] += 1
    elif tamper == 'job_id':result['entries'][0]['job_id'] = '../../outside'
    elif tamper == 'index':result['entries'][0]['index'] = 511
    elif tamper == 'duplicate':result['entries'].append(dict(result['entries'][0]))
    else:
        request = json.loads((job/'request.json').read_text());request['stop'] += 1
        (job/'request.json').write_text(json.dumps(request))
    opts['report_path'].write_text(json.dumps(result))
    with pytest.raises(ValueError):probing.probe_buffers(**opts)
    assert len(list(job.parent.iterdir())) == 1


def test_disabled_and_changed_indicator_cannot_probe(indicator_catalog, tmp_path):
    data, store, row, _ = indicator_catalog
    opts = options(indicator_catalog, tmp_path)
    store.set_preferences(row['location_id'], enabled=False)
    with pytest.raises(ValueError):probing.probe_buffers(**opts)
    store.set_preferences(row['location_id'], enabled=True)
    (data/'MQL5/Indicators/fixture.ex5').write_bytes(b'changed')
    with pytest.raises(ValueError, match='changed'):probing.probe_buffers(**opts)


def test_complete_with_corrupt_bundle_is_retained_as_integrity_failure(indicator_catalog, tmp_path, monkeypatch):
    opts = {**options(indicator_catalog, tmp_path), 'indices':(0,)}
    def bad_observation(root, job_id, timeout, **kwargs):
        raise ValueError('checksum mismatch')
    monkeypatch.setattr(probing, 'observe_request', bad_observation)
    result = probing.probe_buffers(**opts)
    assert result['entries'][0]['state'] == 'integrity_failed'
    assert result['entries'][0]['error'] == 'checksum mismatch'


def test_observer_sends_one_cancellation_and_waits_for_terminal_status(tmp_path, monkeypatch):
    root = tmp_path/'ipc';job_id = 'a'*32;job = root/'jobs'/job_id
    job.mkdir(parents=True);(root/'request.csv').write_text('mock active')
    clock = [0.]
    calls = []
    def sleep(seconds):
        clock[0] += seconds
        if (job/'cancel').exists():
            (job/'status.json').write_text(json.dumps({'state':'cancelled','job_id':job_id}))
            (root/'request.csv').unlink(missing_ok=True)
    original = probing.cancel
    def counted_cancel(*args):calls.append(args[1]);original(*args)
    monkeypatch.setattr(probing, 'cancel', counted_cancel)
    monkeypatch.setattr(probing, 'time', SimpleNamespace(monotonic=lambda:clock[0], sleep=sleep))
    assert probing.observe_request(root, job_id, 2, cancelled=lambda:True)['state'] == 'cancelled'
    assert calls == [job_id]
    with pytest.raises(ValueError):probing.observe_request(root, '../elsewhere', 2)
