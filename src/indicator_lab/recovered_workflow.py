"""Re-register standalone archived workflows without resuming old attempts."""
from contextlib import closing
from importlib.metadata import version
import json
from pathlib import Path
import re
import sqlite3
import tempfile

from .batch import BatchStore,MAX_PLAN_BYTES,engine_identity
from .domain import canonical_json,digest
from .protection_backup import export_protection,import_protection
from .workspace_backup import LEDGER,_check_path,recovered_source_choices
from .workflows import WorkflowStore

STATUSES=('ready','running','paused','waiting','needs_attention','completed')


def _read(folder,name):
    file=Path(folder)/'data'/name;_check_path(file)
    return closing(sqlite3.connect(file.resolve(strict=True).as_uri()+'?mode=ro',uri=True))


def recovered_workflows(folder,*,limit=100,offset=0):
    if type(limit) is not int or not 1<=limit<=100 or type(offset) is not int or offset<0:raise ValueError('Invalid recovery history page')
    recovered_source_choices(folder,include_aliases=True)
    with _read(folder,'workflows.sqlite3') as db:
        db.row_factory=sqlite3.Row
        if db.execute('PRAGMA user_version').fetchone()[0]!=1:raise ValueError('Unsupported recovered workflow registry')
        where="status IN ('ready','running','paused','waiting','needs_attention','completed')"
        total=db.execute('SELECT COUNT(*) FROM workflows WHERE '+where).fetchone()[0]
        rows=[dict(row) for row in db.execute('SELECT id,created,status FROM workflows WHERE '+where+' ORDER BY created DESC,rowid DESC LIMIT ? OFFSET ?',(limit,offset))]
    return {'rows':rows,'total':total}


def _trials(rows,cancelled):
    result=[];size=0
    for row in rows:
        if cancelled():raise RuntimeError('Workflow recovery cancelled')
        if len(result)>=10000 or row['ordinal']!=len(result) or not isinstance(row['spec'],str):raise ValueError('Invalid archived workflow family')
        size+=len(row['spec'].encode())
        if size>MAX_PLAN_BYTES:raise ValueError('Archived workflow family exceeds budget')
        result.append((row['extraction_ordinal'],canonical_json(json.loads(row['spec']))))
    if not result:raise ValueError('Archived workflow family is empty')
    return result


def register_recovered_workflow(folder,workflow_id,store,extraction_id,*,declaration,cancelled=lambda:False):
    """Register a new standalone workflow and verify its original full family."""
    if not isinstance(workflow_id,str) or not re.fullmatch('[a-f0-9]{32}',workflow_id):raise ValueError('Choose an exact archived workflow')
    if not isinstance(store,WorkflowStore) or not isinstance(declaration,str) or not declaration.strip():raise ValueError('Declare the new workflow explicitly')
    folder=Path(folder).resolve(strict=True);recovered_source_choices(folder,include_aliases=True)
    paths=(store.path,store.extractions.path,store.batches.path,store.batches.locks)
    if any(Path(path).resolve().is_relative_to(folder) for path in paths):raise ValueError('Use the active workspace, not recovered registries')
    active=store.batches.locks.resolve(strict=True)
    if not active.is_file() or active in tuple(Path(path).resolve() for path in paths[:-1]):raise ValueError('Use the active exposure ledger')
    with _read(folder,'workflows.sqlite3') as db:
        db.row_factory=sqlite3.Row
        if db.execute('PRAGMA user_version').fetchone()[0]!=1:raise ValueError('Unsupported recovered workflow registry')
        row=db.execute('SELECT * FROM workflows WHERE id=?',(workflow_id,)).fetchone()
        if row is None or row['status'] not in STATUSES:raise ValueError('Choose an accepted archived workflow')
        if not isinstance(row['request'],str) or len(row['request'].encode())>MAX_PLAN_BYTES:raise ValueError('Archived workflow request exceeds budget')
        request=json.loads(row['request'])
        if not isinstance(request,dict) or request.get('schema_version')!=1 or request.get('owner_context') is not None:raise ValueError('Only standalone discovery workflows can be recovered; archived campaigns remain closed')
        old=_trials(db.execute('SELECT ordinal,extraction_ordinal,spec FROM trials WHERE workflow=? ORDER BY ordinal LIMIT 10001',(workflow_id,)),cancelled)
    options=request.get('options')
    expected={'horizons','budget','discovery_fraction','targets','neutral_modes','rules','execution','discovery_end'}
    if not isinstance(options,dict) or set(options)!=expected or request.get('planned_discovery_jobs')!=len(old):raise ValueError('Unsupported archived workflow settings or family')
    if request.get('engine_sha256')!=engine_identity() or request.get('libraries')!={name:version(name) for name in ('numpy','pandas')}:raise ValueError('Archived workflow engine or dependencies changed; register a new research family explicitly')
    identity,jobs=store.extraction_identity(extraction_id)
    if identity!=request.get('extraction_identity') or len(jobs)!=request.get('planned_extractions'):raise ValueError('Recovered extraction identity differs from archived workflow')
    # Protect against accidentally binding an independently recreated family to an unrelated archive.
    with store.extractions.db() as db:
        events=db.execute("SELECT detail FROM events WHERE plan=? AND event='recovered_extraction_registered'",(extraction_id,)).fetchall()
    if not any(json.loads(event['detail']).get('archived_plan_id')==request.get('extraction_id') for event in events):raise ValueError('Select the extraction re-registered from this archived workflow')
    ledger=folder/'data'/LEDGER;_check_path(ledger)
    with tempfile.TemporaryDirectory() as work:
        protection=Path(work)/'protection.json'
        export_protection(ledger,protection,cancelled=cancelled)
        import_protection(active,protection,declaration=declaration,cancelled=cancelled)
    if cancelled():raise RuntimeError('Workflow recovery cancelled')
    with BatchStore(store.path,store.path).runner_lock():
        new=store._plan(extraction_id,workflow_id=None,owner_context=None,_pending_verification=True,**options)
        try:
            if _trials(store.trials(new),cancelled)!=old:raise ValueError('Recovered workflow scope or trial semantics changed')
            with store.db() as db:
                db.execute("UPDATE workflows SET status='ready' WHERE id=? AND status='recovering'",(new,))
                store.event(db,new,'recovered_workflow_registered',canonical_json({'archived_workflow_id':workflow_id,'declaration':declaration,'old_attempts_reused':False}).decode())
        except BaseException as error:
            with store.db() as db:
                db.execute("UPDATE workflows SET status='rejected',error=? WHERE id=?",(str(error),new));store.event(db,new,'recovered_workflow_rejected',str(error))
            raise
    return new


def recover_workflow(folder,workflow_id,store,reference,*,declaration,cancelled=lambda:False):
    """Re-register the archived extraction and its standalone workflow, without running either."""
    if not isinstance(workflow_id,str) or not re.fullmatch('[a-f0-9]{32}',workflow_id):raise ValueError('Choose an exact archived workflow')
    recovered_source_choices(folder,include_aliases=True)
    with _read(folder,'workflows.sqlite3') as db:
        db.row_factory=sqlite3.Row
        if db.execute('PRAGMA user_version').fetchone()[0]!=1:raise ValueError('Unsupported recovered workflow registry')
        row=db.execute('SELECT status,request FROM workflows WHERE id=?',(workflow_id,)).fetchone()
        if row is None or row['status'] not in STATUSES:raise ValueError('Choose an accepted archived workflow')
        if not isinstance(row['request'],str) or len(row['request'].encode())>MAX_PLAN_BYTES:raise ValueError('Archived workflow request exceeds budget')
        request=json.loads(row['request'])
        if not isinstance(request,dict) or request.get('schema_version')!=1 or request.get('owner_context') is not None:raise ValueError('Only standalone discovery workflows can be recovered; archived campaigns remain closed')
        extraction_id=request.get('extraction_id')
    from .recovered_extraction import register_recovered_extraction
    new_extraction=register_recovered_extraction(folder,extraction_id,store.extractions,reference,active_ledger=store.batches.locks,declaration=declaration,cancelled=cancelled)
    return register_recovered_workflow(folder,workflow_id,store,new_extraction,declaration=declaration,cancelled=cancelled)
