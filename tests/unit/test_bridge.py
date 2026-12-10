import csv
import io
from pathlib import Path
from types import SimpleNamespace

import pytest

from indicator_lab.bridge import (cancel, discover_terminal, request_csv, submit,
                                  terminal_identity, wait_for_job)
from indicator_lab.domain import ExtractionRequest, REQUEST_FIELDS


def request(**changes):
    return ExtractionRequest(**{"job_id": "a" * 32, "terminal_id": "b" * 16,
                                "symbol": "EURUSD.a", "timeframe": "H1",
                                "start": 1704067200, "stop": 1704240000, **changes})


@pytest.mark.parametrize("changes", [
    {"job_id": "../secret"}, {"terminal_id": "unknown"}, {"symbol": "EURUSD\nx"},
    {"kind": "arbitrary"}, {"timeframe": "MN2"}, {"start": 0}, {"stop": 1},
    {"ma_period": True}, {"buffer_index": -1}, {"buffer_index": 1}, {"max_attempts": 0},
    {"protocol_version": True},
    {"kind": "custom_default", "indicator_path": r"..\secret", "indicator_sha256": "a" * 64},
    {"kind": "custom_default", "indicator_path": r"C:\secret", "indicator_sha256": "a" * 64},
    {"kind": "custom_default", "indicator_path": "valid", "indicator_sha256": ""},
    {"kind": "custom_default", "indicator_path": "folder\tname", "indicator_sha256": "a" * 64},
])
def test_invalid_requests(changes):
    with pytest.raises(ValueError):
        request(**changes)


def test_wire_schema_and_unicode_path():
    selected = request(kind="custom_default", indicator_path=r"研究\ReferenceClose", indicator_sha256="a" * 64)
    reader = csv.DictReader(io.StringIO(request_csv(selected).decode("utf-8")))
    row = next(reader)
    assert tuple(row) == REQUEST_FIELDS
    assert row["indicator_path"] == selected.indicator_path
    assert row["timeframe_code"] == "16385"
    with pytest.raises(StopIteration):
        next(reader)


def test_busy_mailbox_never_overwrites_or_duplicates(tmp_path):
    first = submit(tmp_path, request())
    original = (tmp_path / "request.csv").read_bytes()
    assert first.is_dir()
    assert not (tmp_path / "enqueue.lock").exists()
    with pytest.raises(RuntimeError, match="busy"):
        submit(tmp_path, request(job_id="c" * 32))
    assert (tmp_path / "request.csv").read_bytes() == original
    assert not (tmp_path / "jobs" / ("c" * 32)).exists()
    assert not (tmp_path / "enqueue.lock").exists()


def test_lock_is_not_stolen(tmp_path):
    (tmp_path / "enqueue.lock").write_text("another client")
    with pytest.raises(FileExistsError):
        submit(tmp_path, request())
    assert (tmp_path / "enqueue.lock").read_text() == "another client"


def test_timeout_and_cancel_keep_job_audit(tmp_path):
    submit(tmp_path, request())
    with pytest.raises(TimeoutError):
        wait_for_job(tmp_path, "a" * 32, timeout=0.01)
    cancel(tmp_path, "a" * 32)
    assert (tmp_path / "jobs" / ("a" * 32) / "cancel").exists()
    assert (tmp_path / "request.csv").exists()
    with pytest.raises(ValueError):
        wait_for_job(tmp_path, "../../secret", 1)


def test_readonly_terminal_discovery_contract(tmp_path):
    (tmp_path / "MQL5" / "Files").mkdir(parents=True)
    called = []
    api = SimpleNamespace(
        initialize=lambda path, timeout: called.append("initialize") or True,
        terminal_info=lambda: SimpleNamespace(data_path=str(tmp_path), connected=False, build=6230, path="terminal"),
        symbols_get=lambda: [SimpleNamespace(name="EURUSD.broker", description="Euro")],
        shutdown=lambda: called.append("shutdown"),
    )
    result = discover_terminal(Path("terminal64.exe"), api=api)
    assert result["symbols"][0]["name"] == "EURUSD.broker"
    assert result["terminal_id"] == terminal_identity(tmp_path)
    assert result["connected"] is False
    assert called == ["initialize", "shutdown"]


def test_shutdown_even_when_terminal_discovery_fails():
    called = []
    api = SimpleNamespace(initialize=lambda *a, **k: True, terminal_info=lambda: None,
                          symbols_get=lambda: None, last_error=lambda: (-1, "unavailable"),
                          shutdown=lambda: called.append("shutdown"))
    with pytest.raises(RuntimeError, match="discovery"):
        discover_terminal(Path("terminal64.exe"), api=api)
    assert called == ["shutdown"]


def test_initialize_failure_preserves_error_and_releases_client():
    called = []
    api = SimpleNamespace(
        initialize=lambda path, timeout: called.append(("initialize", timeout)) or False,
        last_error=lambda: (-10005, "IPC timeout"),
        shutdown=lambda: called.append(("shutdown",)),
    )
    with pytest.raises(RuntimeError, match="-10005"):
        discover_terminal(Path("terminal64.exe"), api=api, timeout_ms=45000)
    assert called == [("initialize", 45000), ("shutdown",)]


def test_invalid_timeout_is_rejected_before_connection():
    with pytest.raises(ValueError, match="timeout"):
        discover_terminal(Path("terminal64.exe"), api=object(), timeout_ms=True)

def test_partial_publication_recovery_never_replaces_observed_work(tmp_path):
    from indicator_lab.bridge import resume_submission
    root=tmp_path/'mailbox';native=request();job=root/'jobs'/native.job_id;job.mkdir(parents=True)
    (job/'request.json').write_bytes(__import__('indicator_lab.domain',fromlist=['canonical_json']).canonical_json(native.to_dict()))
    assert resume_submission(root,native)==job
    assert (root/'request.csv').read_bytes()==request_csv(native)
    before=(root/'request.csv').stat().st_mtime_ns
    resume_submission(root,native);assert (root/'request.csv').stat().st_mtime_ns==before
    (job/'status.json').write_text('{"state":"running"}');(root/'request.csv').unlink()
    resume_submission(root,native);assert not (root/'request.csv').exists()
    other=request(job_id='c'*32);folder=root/'jobs'/other.job_id;folder.mkdir();(folder/'request.json').write_text('different')
    with pytest.raises(ValueError,match='differs'):resume_submission(root,other)
    assert (folder/'request.json').read_text()=='different'
