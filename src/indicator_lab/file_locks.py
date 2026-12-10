"""OS-owned advisory locks; a leftover file alone never denotes an owner."""
from contextlib import contextmanager
from pathlib import Path
import os,time


class LockBusy(ValueError):pass


@contextmanager
def owned_lock(path,*,timeout=0,cancelled=lambda:False):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);stream=path.open('a+b')
    if stream.tell()==0:stream.write(b'0');stream.flush()
    deadline=time.monotonic()+timeout
    try:
        while True:
            if cancelled():raise InterruptedError('Cancelled while waiting for the cache writer')
            stream.seek(0)
            try:
                if os.name=='nt':
                    import msvcrt
                    msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
                else:
                    import fcntl
                    fcntl.flock(stream.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic()>=deadline:raise LockBusy('Another worker still owns this operation')
                time.sleep(.05)
        try:yield
        finally:
            stream.seek(0)
            if os.name=='nt':msvcrt.locking(stream.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(stream.fileno(),fcntl.LOCK_UN)
    finally:stream.close()
