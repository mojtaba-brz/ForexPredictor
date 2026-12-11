"""Portable exposure protection archives, never a rollback of the live ledger.

An archive retains the exact historical ledger for audit. Import deliberately
does not recreate executable reservations: every archived protected interval
is conservatively treated as consumed. A stale archive cannot downgrade any
existing plan or erase exposures. The operator must supply the latest archive
and declare awareness of outside inspection.
"""
from pathlib import Path
import json
import os
import sqlite3

from .domain import canonical_json, digest
from .validation import ValidationStore, now
from .market_aliases import PREFIX,MAX_ALIASES,validate_alias,add_alias

COLUMNS = {
    'exposure': ('exposure_id','market_id','clock','start','stop','dataset_id','reason','created_at'),
    'validation_plans': ('plan_id','market_id','clock','protected_start','protected_stop','status',
        'created_at','plan_json','frozen_json','frozen_sha256','opened_at','completed_at','result_path','error'),
    'validation_events': ('event_id','plan_id','created_at','event','details_json'),
    'validation_meta': ('name','value'),
}
MAX_ROWS = 200000
MAX_BYTES = 128 * 1024 * 1024


def _check_interval(market, clock, start, stop, dataset):
    if (not isinstance(market,str) or len(market)!=64 or any(c not in '0123456789abcdef' for c in market)
            or not isinstance(clock,str) or not clock.strip()
            or type(start) is not int or type(stop) is not int or not 0 < start < stop < 2**63
            or not isinstance(dataset,str) or not dataset):
        raise ValueError('Invalid exposure interval in protection archive')


def _validate(payload):
    if (not isinstance(payload,dict) or set(payload)!=set(COLUMNS)
            or any(not isinstance(payload[t],list) for t in COLUMNS)
            or sum(map(len,payload.values()))>MAX_ROWS):
        raise ValueError('Invalid or oversized protection archive')
    for table, columns in COLUMNS.items():
        seen=set()
        for row in payload[table]:
            if (not isinstance(row,list) or len(row)!=len(columns)
                    or not isinstance(row[0],(int,str)) or row[0] in seen):
                raise ValueError('Invalid or duplicate ledger row in '+table)
            seen.add(row[0])
    for _,market,clock,start,stop,dataset,reason,created in payload['exposure']:
        _check_interval(market,clock,start,stop,dataset)
        if not isinstance(reason,str) or not isinstance(created,str):
            raise ValueError('Invalid exposure provenance')
    for row in payload['validation_plans']:
        key,market,clock,start,stop,status,created,raw,frozen,checksum,*tail=row
        try:
            plan=json.loads(raw)
            split=plan['split']
            if (plan['plan_id']!=key or digest(canonical_json(plan['market']))!=market
                    or plan['clock_semantics']!=clock or split['protected_start']!=start
                    or split['protected_stop']!=stop):
                raise ValueError('Plan identity or protection mismatch')
            _check_interval(market,clock,start,stop,plan['source_dataset_id'])
            if status not in ('reserved','frozen','opened','completed','failed','released'):
                raise ValueError('Invalid plan status')
            if frozen is not None:
                if digest(frozen.encode())!=checksum or json.loads(frozen)['plan_sha256']!=digest(canonical_json(plan)):
                    raise ValueError('Frozen plan checksum mismatch')
            elif status in ('frozen','opened','completed','failed') or checksum is not None:
                raise ValueError('Missing frozen family')
        except (KeyError,TypeError,AttributeError,ValueError) as error:
            raise ValueError('Invalid archived validation plan') from error
    for _,_,created,event,details in payload['validation_events']:
        if not isinstance(created,str) or not isinstance(event,str) or not isinstance(json.loads(details),dict):
            raise ValueError('Invalid archived validation event')
    aliases=0
    for name,value in payload['validation_meta']:
        if not isinstance(name,str) or not isinstance(value,str):
            raise ValueError('Invalid archived metadata')
        if name.startswith(PREFIX):
            validate_alias(name,value);aliases+=1
            if aliases>MAX_ALIASES:raise ValueError('Related-market protection exceeds archive budget')


def export_protection(ledger, destination, *, cancelled=lambda:False):
    """Export a transaction-consistent snapshot without initializing a missing ledger."""
    ledger=Path(ledger).resolve(strict=True)
    destination=Path(destination)
    if not ledger.is_file():
        raise ValueError('Select an existing research exposure ledger')
    db=sqlite3.connect(ledger.as_uri()+'?mode=ro',uri=True,timeout=10)
    try:
        db.execute('BEGIN')
        version=db.execute('PRAGMA user_version').fetchone()[0]
        if version not in (1,2):
            raise ValueError('Unsupported or uninitialized research ledger')
        if db.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:
            raise ValueError('Research ledger integrity check failed')
        payload={};count=0
        for table,columns in COLUMNS.items():
            rows=[]
            for row in db.execute('SELECT '+','.join(columns)+' FROM '+table+' ORDER BY '+columns[0]):
                if cancelled():raise RuntimeError('Protection archive cancelled')
                count+=1
                if count>MAX_ROWS:raise ValueError('Research ledger exceeds archive row budget')
                rows.append(list(row))
            payload[table]=rows
        _validate(payload)
    finally:
        db.close()
    checksum=digest(canonical_json(payload))
    archive_version=2 if any(name.startswith(PREFIX) for name,_ in payload['validation_meta']) else 1
    raw=canonical_json({'format':'indicator-lab-protection','version':archive_version,'sha256':checksum,'ledger':payload})
    if len(raw)>MAX_BYTES:raise ValueError('Research ledger exceeds archive byte budget')
    if cancelled():raise RuntimeError('Protection archive cancelled')
    owned=False
    try:
        with destination.open('xb') as stream:
            owned=True;stream.write(raw);stream.flush();os.fsync(stream.fileno())
    except BaseException:
        if owned:destination.unlink(missing_ok=True)
        raise
    return {'path':str(destination),'sha256':checksum,'rows':count}


def import_protection(ledger, source, *, declaration, cancelled=lambda:False):
    """Monotonic union of exposure intervals, including every archived reservation.

    Never restores runnable plans or rewrites existing status, events or meta.
    Original plan/event records remain in the archive for audit. Import into an
    existing workspace may invalidate an overlapping unopened plan; the
    normal open_final exposure guard will refuse it. No archive can establish
    that later activity or outside inspection did not happen.
    """
    if not isinstance(declaration,str) or not declaration.strip():
        raise ValueError('Explicit acknowledgement of latest archive and consumed reservations required')
    with Path(source).open('rb') as stream:raw=stream.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError('Protection archive exceeds byte budget')
    document=json.loads(raw)
    if (not isinstance(document,dict) or set(document)!= {'format','version','sha256','ledger'}
            or document['format']!='indicator-lab-protection' or type(document['version']) is not int
            or document['version'] not in (1,2) or digest(canonical_json(document['ledger']))!=document['sha256']):
        raise ValueError('Protection archive checksum or format mismatch')
    payload=document['ledger'];_validate(payload)
    aliases=[(name,raw) for name,raw in payload['validation_meta'] if name.startswith(PREFIX)]
    if aliases and document['version']!=2:raise ValueError('Related-market records require protection archive version 2')
    entries=[tuple(row[1:]) for row in payload['exposure']]
    for row in payload['validation_plans']:
        key,market,clock,start,stop,status,created,raw_plan,*_=row
        plan=json.loads(raw_plan)
        entries.append((market,clock,start,stop,plan['source_dataset_id'],
                        'Archived final reservation conservatively consumed: '+key,created))
    if cancelled():raise RuntimeError('Protection import cancelled')
    inserted=0;added_aliases=0
    store=ValidationStore(ledger)
    with store.transaction() as db:
        # Related-market protection is a monotonic union, never replaced by stale archives.
        for name,raw in aliases:
            if cancelled():raise RuntimeError('Protection import cancelled')
            added_aliases+=int(add_alias(db,name,raw))
        # Exact duplicates are idempotent. Local exposure IDs are never reused.
        for entry in entries:
            if cancelled():raise RuntimeError('Protection import cancelled')
            cursor=db.execute('''INSERT INTO exposure(market_id,clock,start,stop,dataset_id,reason,created_at)
                SELECT ?,?,?,?,?,?,? WHERE NOT EXISTS (
                    SELECT 1 FROM exposure WHERE market_id=? AND clock=? AND start=? AND stop=?
                    AND dataset_id=? AND reason=? AND created_at=?)''',entry+entry)
            inserted+=cursor.rowcount
        store._event(db,None,'protection_archive_import',{'archive_sha256':document['sha256'],
            'added_exposures':inserted,'added_related_markets':added_aliases,'archived_plans_consumed':len(payload['validation_plans']),
            'declaration':declaration.strip(),'runnable_plans_restored':False})
    return {'added_exposures':inserted,'added_related_markets':added_aliases,'archived_plans_consumed':len(payload['validation_plans']),
            'runnable_plans_restored':False,'sha256':document['sha256']}
