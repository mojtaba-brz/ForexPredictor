from pathlib import Path

from indicator_lab.worker_status import worker_running


def test_missing_or_unlocked_worker_file_is_not_running(tmp_path):
    files=tmp_path/'MQL5'/'Files';files.mkdir(parents=True)
    assert not worker_running(tmp_path)
    lock=files/'IndicatorLab'/'v1'/'worker.lock';lock.parent.mkdir(parents=True);lock.write_text('stale')
    assert not worker_running(tmp_path)


def test_exclusive_worker_lock_is_treated_as_running(tmp_path,monkeypatch):
    files=tmp_path/'MQL5'/'Files';files.mkdir(parents=True)
    original=Path.open
    def blocked(path,*args,**kwargs):
        if path.name=='worker.lock':raise PermissionError('synthetic exclusive lock')
        return original(path,*args,**kwargs)
    monkeypatch.setattr(Path,'open',blocked)
    assert worker_running(tmp_path)
