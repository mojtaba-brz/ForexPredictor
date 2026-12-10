"""Conservative observation of the lab worker's exclusive mailbox lock."""
from pathlib import Path


def worker_running(data_path):
    from .bridge import terminal_mailbox
    lock=terminal_mailbox(Path(data_path))/'worker.lock'
    try:
        with lock.open('rb'):return False
    except FileNotFoundError:return False
    except PermissionError:return True
