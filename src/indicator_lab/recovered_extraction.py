"""Re-register completed extraction families without resuming old MT5 jobs."""
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import tempfile

from .batch import BatchStore
from .configurations import BufferDefinition
from .domain import canonical_json,digest
from .extraction_batches import ExtractionStore
from .input_metadata import ParameterPlan
from .protection_backup import export_protection,import_protection
from .storage import load_bundle
from .workspace_backup import LEDGER,_check_path,recovered_source_choices


def recovered_extractions(folder,*,limit=100,offset=0):
    if type(limit) is not int or not 1<=limit<=100 or type(offset) is not int or offset<0:raise ValueError('Invalid recovery history page')
    recovered_source_choices(folder,include_aliases=True)
    registry=Path(folder)/'data'/'extractions.sqlite3';_check_path(registry)
    with closing(sqlite3.connect(registry.resolve(strict=True).as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        if db.execute('PRAGMA user_version').fetchone()[0]!=1:raise ValueError('Unsupported recovered extraction registry')
        total=db.execute("SELECT COUNT(*) FROM plans WHERE status='completed'").fetchone()[0]
        rows=[dict(row) for row in db.execute("SELECT id,created,status FROM plans WHERE status='completed' ORDER BY created DESC,rowid DESC LIMIT ? OFFSET ?",(limit,offset))]
    return {'rows':rows,'total':total}


def register_recovered_extraction(folder,plan_id,store,reference_path,*,active_ledger,declaration,cancelled=lambda:False):
    """Register a new, identical family; never run it or reuse old attempts."""
    if not isinstance(plan_id,str) or not re.fullmatch('[a-f0-9]{32}',plan_id):raise ValueError('Choose an exact archived extraction plan')
    if not isinstance(store,ExtractionStore) or not isinstance(declaration,str) or not declaration.strip():raise ValueError('Declare the new extraction explicitly')
    folder=Path(folder).resolve(strict=True);choices=recovered_source_choices(folder,include_aliases=True)
    if store.path.resolve().is_relative_to(folder) or store.library.resolve().is_relative_to(folder):raise ValueError('Use the active workspace, not the recovered registry')
    active=Path(active_ledger).resolve(strict=True)
    if not active.is_file() or active.is_relative_to(folder) or active in (store.path.resolve(),store.library.resolve()):raise ValueError('Use the active exposure ledger, not a recovered or workflow registry')
    reference_path=Path(reference_path).resolve(strict=True)
    matches=[row for row in choices if Path(row['path']).resolve()==reference_path]
    if not matches:raise ValueError('Select a verified recovered reference dataset')
    reference=load_bundle(reference_path)
    if any(row['dataset_id']!=reference.dataset_id for row in matches):raise ValueError('Recovered reference identity changed')
    registry=folder/'data'/'extractions.sqlite3';_check_path(registry)
    with closing(sqlite3.connect(registry.resolve(strict=True).as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        if db.execute('PRAGMA user_version').fetchone()[0]!=1:raise ValueError('Unsupported recovered extraction registry')
        row=db.execute('SELECT * FROM plans WHERE id=?',(plan_id,)).fetchone()
        if row is None or row['status']!='completed':raise ValueError('Only completed archived extraction plans can be re-registered')
        jobs=[dict(item) for item in db.execute('SELECT * FROM jobs WHERE plan=? ORDER BY ordinal LIMIT 10001',(plan_id,))]
    if not jobs or len(jobs)>10000:raise ValueError('Archived extraction family is empty or exceeds its budget')
    if not isinstance(row['request'],str) or len(row['request'].encode())>32*1024**2:raise ValueError('Archived extraction settings exceed the registry budget')
    settings=json.loads(row['request']);expected={'parameter_plan','data_path','reference_source_id','reference_terminal_id','synthetic_reference','buffers','symbols','timeframes','start','stop','warmup_rows','budget','reuse_snapshots','buffer_declaration','snapshot_policy'}
    if not isinstance(settings,dict) or set(settings)!=expected:raise ValueError('Unsupported archived extraction settings')
    manifest=reference.manifest
    if (manifest['source_id']!=settings['reference_source_id'] or manifest['synthetic']!=settings['synthetic_reference']
            or manifest['provenance']['terminal_id']!=settings['reference_terminal_id']):raise ValueError('Recovered reference feed or terminal identity differs')
    old=[];total_bytes=0
    for ordinal,job in enumerate(jobs):
        if cancelled():raise RuntimeError('Extraction recovery cancelled')
        if job['ordinal']!=ordinal or job['status'] not in ('completed','cached','failed','cancelled'):
            raise ValueError('Archived extraction has unfinished or incomplete attempts')
        if not isinstance(job['spec'],str):raise ValueError('Invalid archived extraction trial')
        total_bytes+=len(job['spec'].encode())
        if total_bytes>32*1024**2:raise ValueError('Archived extraction family exceeds the registry budget')
        spec=json.loads(job['spec'])
        if not isinstance(spec,dict) or digest(canonical_json(spec))!=job['task_id'] or spec.get('engine')!='parameter-extraction.v1':raise ValueError('Archived extraction trial identity mismatch')
        old.append(canonical_json(spec))
    from .graph_family import GraphFamily
    document=settings['parameter_plan']
    plan=GraphFamily.from_dict(document) if document.get('kind')=='source_graph_family' else ParameterPlan.from_dict(document)
    buffers=tuple(BufferDefinition(**{**item,'sentinels':tuple(item['sentinels'])}) for item in settings['buffers'])
    if cancelled():raise RuntimeError('Extraction recovery cancelled')
    archived_ledger=folder/'data'/LEDGER;_check_path(archived_ledger)
    with tempfile.TemporaryDirectory() as work:
        protection=Path(work)/'protection.json'
        export_protection(archived_ledger,protection,cancelled=cancelled)
        import_protection(active,protection,declaration=declaration,cancelled=cancelled)
    if cancelled():raise RuntimeError('Extraction recovery cancelled')
    with BatchStore(store.path,store.path).runner_lock():
        identity=store.plan(plan,settings['data_path'],manifest,buffers,settings['symbols'],settings['timeframes'],settings['start'],settings['stop'],
            warmup_rows=settings['warmup_rows'],budget=settings['budget'],reuse_snapshots=settings['reuse_snapshots'],buffer_declaration=settings['buffer_declaration'],_pending_verification=True)
        try:
            new=[]
            for job in store.jobs(identity):
                if cancelled():raise RuntimeError('Extraction recovery cancelled')
                spec=json.loads(job['spec'])
                if digest(canonical_json(spec))!=job['task_id']:raise ValueError('New extraction trial identity mismatch')
                new.append(canonical_json(spec))
            if new!=old:raise ValueError('Recovered extraction scope or trial semantics changed')
            with store.db() as db:
                db.execute("UPDATE plans SET status='ready' WHERE id=? AND status='recovering'",(identity,))
                store.event(db,identity,None,'recovered_extraction_registered',canonical_json({'archived_plan_id':plan_id,'declaration':declaration,'old_attempts_reused':False}).decode())
        except BaseException as error:
            with store.db() as db:
                db.execute("UPDATE plans SET status='rejected',error=? WHERE id=?",(str(error),identity))
                store.event(db,identity,None,'recovered_extraction_rejected',str(error))
            raise
    return identity
