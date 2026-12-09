"""Filesystem IPC and read-only official terminal discovery. No trading APIs."""
from __future__ import annotations

import csv
import io
import json
import os
from pathlib import Path
import time
import uuid

from .domain import ExtractionRequest, REQUEST_FIELDS, canonical_json, digest


def atomic_write(path: Path, content: bytes) -> None:
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def terminal_identity(data_path: Path) -> str:
    return digest(str(data_path.resolve()).casefold().encode("utf-8"))[:16]


def terminal_mailbox(data_path: Path) -> Path:
    data_path = data_path.resolve(strict=True)
    files = data_path / "MQL5" / "Files"
    if not files.is_dir():
        raise ValueError("selected terminal data path has no MQL5/Files directory")
    if not files.resolve().is_relative_to(data_path):
        raise ValueError("terminal Files directory resolves outside selected terminal")
    return files / "IndicatorLab" / "v1"


def request_csv(request: ExtractionRequest) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=REQUEST_FIELDS, lineterminator="\r\n")
    writer.writeheader()
    writer.writerow(request.wire_values())
    return stream.getvalue().encode("utf-8")


def submit(root: Path, request: ExtractionRequest) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    lock = root / "enqueue.lock"
    # Exclusive creation protects concurrent Python submitters. A stale lock is an
    # explicit error, never silently stolen while a submitter might still exist.
    owned = False
    try:
        with lock.open("x", encoding="utf-8") as guard:
            owned = True
            guard.write(request.job_id)
            guard.flush()
            active = root / "request.csv"
            if active.exists():
                raise RuntimeError("terminal mailbox busy; inspect existing job before retry")
            job = root / "jobs" / request.job_id
            job.mkdir(parents=True, exist_ok=False)
            atomic_write(job / "request.json", canonical_json(request.to_dict()))
            atomic_write(job / "request.csv", request_csv(request))
            # Last operation publishes a fully prepared request to the worker.
            atomic_write(active, request_csv(request))
            return job
    finally:
        # Windows disallows deleting an open file. Only remove our own lock.
        if owned:
            lock.unlink()


def cancel(root: Path, job_id: str) -> None:
    if len(job_id) != 32 or any(c not in "0123456789abcdef" for c in job_id):
        raise ValueError("invalid job id")
    job = root / "jobs" / job_id
    if not job.is_dir():
        raise ValueError("unknown job")
    atomic_write(job / "cancel", b"cancel\n")


def wait_for_job(root: Path, job_id: str, timeout: float = 65.0) -> Path:
    if len(job_id) != 32 or any(c not in "0123456789abcdef" for c in job_id):
        raise ValueError("invalid job id")
    if timeout <= 0:
        raise ValueError("timeout must be positive")
    job = root / "jobs" / job_id
    deadline = time.monotonic() + timeout
    while True:
        if (job / "COMPLETE").is_file():
            return job
        status_path = job / "status.json"
        if status_path.exists():
            state = json.loads(status_path.read_text(encoding="utf-8"))
            if state["state"] in ("failed", "cancelled"):
                raise RuntimeError(f"MT5 job {state['state']}: {state.get('detail')}")
        if time.monotonic() >= deadline:
            raise TimeoutError("MT5 worker response timed out; job retained, no automatic duplicate")
        time.sleep(0.1)


def discover_terminal(executable: Path, api=None, *, timeout_ms: int = 60000) -> dict:
    """Explicit connection only. Never login, inspect accounts or modify security."""
    if type(timeout_ms) is not int or not 1000 <= timeout_ms <= 120000:
        raise ValueError("MT5 timeout must be an integer between 1000 and 120000 ms")
    if api is None:
        import MetaTrader5 as api
    try:
        if not api.initialize(str(executable), timeout=timeout_ms):
            raise RuntimeError(f"MT5 initialization failed (timeout {timeout_ms} ms): {api.last_error()}")
        info = api.terminal_info()
        symbols = api.symbols_get()
        if info is None or symbols is None:
            raise RuntimeError(f"MT5 discovery failed: {api.last_error()}")
        data_path = Path(info.data_path)
        return {
            "connected": bool(info.connected), "terminal_build": info.build,
            "terminal_path": info.path, "data_path": str(data_path),
            "terminal_id": terminal_identity(data_path),
            "mailbox": str(terminal_mailbox(data_path)),
            "symbols": [{"name": s.name, "description": s.description} for s in symbols],
        }
    finally:
        api.shutdown()
