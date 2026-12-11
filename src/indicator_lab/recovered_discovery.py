"""Re-register historical discovery only, never restart an archived final plan.

The archive and its registry remain unchanged. A new batch is registered
against pinned recovered bundles and the current exposure ledger, with exact
semantic comparison of the original and new trial families before execution.
"""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import tempfile

from .batch import BatchStore, MAX_PLAN_BYTES
from .domain import canonical_json, digest
from .protection_backup import export_protection, import_protection
from .storage import load_bundle
from .workspace_backup import LEDGER, _check_path, recovered_source_choices

OPTIONS = {'paths','horizons','budget','discovery_fraction','targets','neutral_modes',
           'rules','execution','discovery_end'}


def _registry(folder):
    folder=Path(folder)
    # Validate the recovery marker and source confinement before opening a registry.
    choices=recovered_source_choices(folder,include_aliases=True)
    file=folder/'data'/'batches.sqlite3'
    _check_path(file)
    if not file.is_file():raise ValueError('Recovered discovery registry unavailable')
    return file.resolve(strict=True),{row['original_path']:row for row in choices}


def recovered_batches(folder,*,limit=100,offset=0):
    """Bounded read-only metadata; never run or open results from old paths."""
    if type(limit) is not int or not 1<=limit<=100 or type(offset) is not int or offset<0:
        raise ValueError('Invalid recovery history page')
    file,_=_registry(folder)
    with closing(sqlite3.connect(file.as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        if db.execute('PRAGMA user_version').fetchone()[0]!=1:
            raise ValueError('Unsupported recovered discovery registry')
        total=db.execute("SELECT COUNT(*) FROM batches WHERE status IN ('ready','running','paused','completed')").fetchone()[0]
        rows=[dict(row) for row in db.execute(
            """SELECT id,created,status FROM batches WHERE status IN ('ready','running','paused','completed')
               ORDER BY created DESC,rowid DESC LIMIT ? OFFSET ?""",(limit,offset))]
    return {'rows':rows,'total':total}


def _family(jobs,*,cancelled):
    """Exact scientific identity apart from path, engine and dependency versions."""
    counts=Counter();raw_ids={};size=0;number=0
    for job in jobs:
        if cancelled():raise RuntimeError('Discovery recovery cancelled')
        size+=len(job['spec'].encode())
        number+=1
        if size>MAX_PLAN_BYTES or number>10000:
            raise ValueError('Recovered discovery family exceeds registration budget')
        spec=json.loads(job['spec'])
        if (not isinstance(spec,dict) or spec.get('engine')!='batch-direction.v1'
                or digest(canonical_json({k:v for k,v in spec.items() if k!='path'}))!=job['task_id']):
            raise ValueError('Recovered trial identity mismatch')
        path=spec['path'];identity=spec['dataset_id']
        if path in raw_ids and raw_ids[path]!=identity:
            raise ValueError('Inconsistent recovered source identity')
        raw_ids[path]=identity
        semantic={k:v for k,v in spec.items() if k not in ('path','engine_sha256','libraries')}
        counts[canonical_json(semantic)]+=1
    return counts,raw_ids


def register_recovered_discovery(folder,batch_id,store,*,declaration,cancelled=lambda:False):
    """Create an independent discovery batch; do not activate any archived ledger.

    Protected-prefix views deliberately cannot be recreated as raw datasets.
    New protections that change the trial family cause the new registration to
    be rejected. All imported exposures remain conservative and monotonic.
    """
    if not isinstance(batch_id,str) or not re.fullmatch('[a-f0-9]{32}',batch_id):
        raise ValueError('Choose an exact archived discovery batch')
    if not isinstance(store,BatchStore) or not isinstance(declaration,str) or not declaration.strip():
        raise ValueError('Confirm current workspace and archived discovery-only reuse')
    file,choices=_registry(folder)
    folder=Path(folder).resolve(strict=True)
    active=store.locks.resolve(strict=True)
    if active.is_relative_to(folder) or store.path.resolve().is_relative_to(folder):
        raise ValueError('Use the active workspace, not the recovered registry or ledger')
    with closing(sqlite3.connect(file.as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        if db.execute('PRAGMA user_version').fetchone()[0]!=1:
            raise ValueError('Unsupported recovered discovery registry')
        row=db.execute('SELECT * FROM batches WHERE id=?',(batch_id,)).fetchone()
        if row is None or row['status'] not in ('ready','running','paused','completed'):
            raise ValueError('Choose an accepted archived discovery batch')
        if len(row['request'].encode())>MAX_PLAN_BYTES:raise ValueError('Recovered request exceeds budget')
        request=json.loads(row['request'])
        if not isinstance(request,dict) or set(request)!=OPTIONS:
            raise ValueError('Unsupported archived discovery settings; review and register a new plan manually')
        old_family,identities=_family(db.execute('SELECT task_id,spec FROM jobs WHERE batch=? ORDER BY ordinal',(batch_id,)),cancelled=cancelled)
    paths=request['paths']
    if (not old_family or not isinstance(paths,list) or not paths
            or any(not isinstance(path,str) for path in paths) or set(paths)!=set(identities)):
        raise ValueError('Archived discovery sources or trial family are incomplete')
    recovered=[]
    for original in paths:
        if cancelled():raise RuntimeError('Discovery recovery cancelled')
        choice=choices.get(original)
        if choice is None:raise ValueError('Missing recovered source: '+original)
        if choice['dataset_id']!=identities[original]:
            raise ValueError('Historical protected-prefix or changed source cannot be recreated safely')
        path=Path(choice['path'])
        if load_bundle(path).dataset_id!=choice['dataset_id']:
            raise ValueError('Recovered dataset identity changed')
        recovered.append(path)
    ledger=folder/'data'/LEDGER
    _check_path(ledger)
    if cancelled():raise RuntimeError('Discovery recovery cancelled')
    # Re-import exposure history even if this archive was originally recovered
    # on another installation. Never point the new batch at a copied ledger.
    with tempfile.TemporaryDirectory() as work:
        snapshot=Path(work)/'protection.json'
        export_protection(ledger,snapshot,cancelled=cancelled)
        import_protection(active,snapshot,declaration=declaration,cancelled=cancelled)
    if cancelled():raise RuntimeError('Discovery recovery cancelled')
    options={k:v for k,v in request.items() if k!='paths'}
    # Hold the same runner lock over registration and family verification.
    # No worker may execute a new batch whose scope is not identical.
    with store.runner_lock():
        identity=store._plan(recovered,batch_id=None,_pending_verification=True,**options)
        try:
            new_family,_=_family(store.jobs(identity),cancelled=cancelled)
            if new_family!=old_family:
                raise ValueError('Recovered discovery scope or trial semantics changed; register a new plan explicitly')
            with store.db() as db:
                db.execute("UPDATE batches SET status='ready' WHERE id=? AND status='recovering'",(identity,))
                store.event(db,identity,None,'recovered_discovery_registered',
                    canonical_json({'archived_batch_id':batch_id,'archive_root':str(folder),
                        'original_family_sha256':digest(canonical_json(sorted((k.decode(),v) for k,v in old_family.items()))),
                        'trial_count':sum(old_family.values()),'declaration':declaration,
                        'final_plans_restored':False}).decode())
        except BaseException as error:
            with store.db() as db:
                db.execute("UPDATE batches SET status='rejected',error=? WHERE id=?",(str(error),identity))
                store.event(db,identity,None,'recovered_discovery_rejected',str(error))
            raise
    return identity
