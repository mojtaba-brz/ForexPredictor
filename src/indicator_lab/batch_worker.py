"""Private gated CPU-worker protocol. Imports numerical libraries after OS assignment."""
import json,sys,os
from pathlib import Path
from .file_locks import owned_lock


def emit(value):print(json.dumps(value),flush=True)


def main():
    emit({'bootstrap':True,'pid':os.getpid()})
    raw=sys.stdin.readline()
    if not raw:return
    config=json.loads(raw)
    with owned_lock(config['lease']):
        from .batch import BatchStore
        from .array_cache import ArrayCache
        from importlib.metadata import version
        import pyarrow as arrow
        arrow.set_cpu_count(1);arrow.set_io_thread_count(1)
        store=BatchStore(config['registry'],config['locks']);cache=ArrayCache(store.path.parent/'array_cache')
        dependencies={name:version(name) for name in ('numpy','pandas')};cancelled=lambda:Path(config['pause']).exists()
        emit({'ready':True,'pid':os.getpid(),'threads':{'arrow_cpu':arrow.cpu_count(),'arrow_io':arrow.io_thread_count()}})
        for line in sys.stdin:
            message=json.loads(line)
            if message.get('quit'):break
            ordinal=message['ordinal']
            with store.db() as db:job=dict(db.execute('SELECT * FROM jobs WHERE batch=? AND ordinal=?',(config['batch'],ordinal)).fetchone())
            outcome=store.execute_job(config['batch'],job,config['horizons'],cache,dependencies,cancelled=cancelled)
            emit({'ordinal':ordinal,'outcome':outcome,'pid':os.getpid()})


if __name__=='__main__':main()
