"""Research workspace archive/restore. No live terminal or account is touched.

The caller must stop all writers before exporting. A restored folder is a
new, inactive archive workspace; absolute paths and immutable identities are
retained, not silently rewritten. The saved ledger is never activated as-is.
"""
from pathlib import Path, PurePosixPath, PureWindowsPath
import hashlib
import json
import os
import shutil
import sqlite3
import stat
import tempfile
import time
import zipfile

from .domain import canonical_json, digest
from .library import is_link_or_reparse
from .protection_backup import export_protection, import_protection

MAX_FILES = 50000
MAX_TOTAL = 32 * 1024**3
MAX_MANIFEST = 32 * 1024**2
CHUNK = 1024**2
LEDGER = 'research_locks.sqlite3'
PROTECTION = 'protection.json'
MARKER = 'WORKSPACE_RESTORED.json'
LOCAL_MARKERS = frozenset((MARKER.casefold(),'workspace_prepared.json','active_workspace.json'))
MANIFEST = 'manifest.json'


def _is_sha256(value):
    return isinstance(value,str) and len(value)==64 and all(ch in '0123456789abcdef' for ch in value)


def _safe_name(value):
    if not isinstance(value,str) or not value or value=='.' or len(value)>512:
        raise ValueError('Invalid workspace member name')
    path=PurePosixPath(value)
    if (path.is_absolute() or path.as_posix()!=value or '\\' in value
            or any(part in ('','.','..') or part.endswith((' ','.'))
                   or any(ord(c)<32 or c in '<>:"|?*' for c in part)
                   or PureWindowsPath(part).is_reserved() for part in path.parts)):
        raise ValueError('Unsafe workspace member name: '+value)
    return path


def _check_path(path):
    info=path.lstat()
    if is_link_or_reparse(info):
        raise ValueError('Links and reparse points are not supported in research backups: '+str(path))
    return info


def _signature(info):
    return info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns


def _inventory(root):
    records={};fingerprints={}
    for folder,dirs,files in os.walk(root,followlinks=False):
        folder=Path(folder)
        for name in sorted(dirs):
            if not stat.S_ISDIR(_check_path(folder/name).st_mode):
                raise ValueError('Unexpected directory entry')
            if name.endswith('.tmp'):
                raise ValueError('Unfinished research staging folder; finish or recover the job before backing up')
        for name in sorted(files):
            path=folder/name;info=_check_path(path)
            if not stat.S_ISREG(info.st_mode):
                raise ValueError('Non-regular workspace file')
            relative=path.relative_to(root).as_posix()
            _safe_name(relative)
            if relative.casefold() in LOCAL_MARKERS:
                # Local restore/activation selectors are not transferable research data.
                continue
            if name.endswith(('-shm','-wal','-journal','.runner')):
                # SQLite sidecars are included by the database snapshot; runner
                # locks are not transferable. Reject orphan database sidecars.
                if name.endswith(('-wal','-journal')) and not (folder/name.rsplit('-',1)[0]).is_file():
                    raise ValueError('Orphan SQLite sidecar; recover the workspace first')
                if name.endswith(('-wal','-journal')):fingerprints[relative]=_signature(info)
                continue
            if name.endswith('.tmp'):
                raise ValueError('Unfinished workspace file; finish or recover the job before backing up')
            if relative.casefold()==PROTECTION.casefold():
                # Prior protection archives are retained as audit evidence,
                # never substituted for the current ledger.
                raise ValueError('Reserved protection archive filename in data folder')
            records[relative]=path;fingerprints[relative]=_signature(info)
            if len(records)>MAX_FILES:
                raise ValueError('Workspace exceeds file-count budget')
    names=[n.casefold() for n in records]
    if len(set(names))!=len(names):
        raise ValueError('Workspace contains case-insensitive name collisions')
    return records,fingerprints


def _sqlite_snapshot(source,target,cancelled):
    # SQLite handles committed WAL data; the caller must quiesce all writers
    # to obtain a coherent snapshot across the independent registries.
    started=time.monotonic()
    from contextlib import closing
    with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True,timeout=5)) as db:
        with closing(sqlite3.connect(target)) as copy:
            def progress(status,remaining,total):
                if cancelled():raise RuntimeError('Research backup cancelled')
                if time.monotonic()-started>120:raise TimeoutError('SQLite snapshot timed out')
            db.backup(copy,pages=256,progress=progress,sleep=.05)
            if copy.execute('PRAGMA quick_check').fetchall()!=[('ok',)]:
                raise ValueError('Research database integrity check failed: '+source.name)
            copy.execute('PRAGMA journal_mode=DELETE')


def _file_hash(path,cancelled):
    checksum=hashlib.sha256()
    with path.open('rb') as stream:
        while True:
            if cancelled():raise RuntimeError('Research backup cancelled')
            block=stream.read(CHUNK)
            if not block:break
            checksum.update(block)
    return checksum.hexdigest()


def _copy_member(archive,name,source,cancelled,remaining):
    checksum=hashlib.sha256();size=0
    with source.open('rb') as stream, archive.open(name,'w',force_zip64=True) as output:
        while True:
            if cancelled():raise RuntimeError('Research backup cancelled')
            block=stream.read(CHUNK)
            if not block:break
            size+=len(block)
            if size>remaining:raise ValueError('Workspace exceeds archive byte budget')
            checksum.update(block);output.write(block)
    return {'size':size,'sha256':checksum.hexdigest()}


def _referenced_bundles(root,protection,cancelled,additional_bundles=()):
    """Discover explicit native/derived bundle references, not arbitrary files."""
    from contextlib import closing
    from .storage import load_bundle
    from .alignment import ALIGNMENT_MEMBERS
    candidates=set()
    def add(path):
        if isinstance(path,str) and path.strip():
            candidates.add(path)
            if len(candidates)>MAX_FILES:raise ValueError('External source-reference budget exceeded')
    def paths(document):
        if not isinstance(document,dict):return
        add(document.get('source_path'))
        add(document.get('raw_path'))
        for path in document.get('paths',[]) if isinstance(document.get('paths'),list) else []:add(path)
        for candidate in document.get('candidates',[]) if isinstance(document.get('candidates'),list) else []:
            if isinstance(candidate,dict):add(candidate.get('source_path'))
    for path in additional_bundles:add(str(path))
    payload=json.loads(protection.read_bytes())['ledger']
    for row in payload['validation_plans']:
        paths(json.loads(row[7]))
        if row[8]:paths(json.loads(row[8]))
    for database,queries in {
            'batches.sqlite3':(('SELECT request FROM batches',True),),
            'extractions.sqlite3':(('SELECT DISTINCT path FROM snapshots',False),
                                  ("SELECT DISTINCT path FROM jobs WHERE status IN ('completed','cached') AND path IS NOT NULL",False)),
        }.items():
        file=root/database
        if not file.is_file():continue
        with closing(sqlite3.connect(file.as_uri()+'?mode=ro',uri=True,timeout=5)) as db:
            for query,encoded in queries:
                for (value,) in db.execute(query):
                    if cancelled():raise RuntimeError('Research backup cancelled')
                    if encoded:
                        if not isinstance(value,str) or len(value)>32*1024**2:raise ValueError('Invalid source registry document')
                        paths(json.loads(value))
                    else:add(value)
    references={};identities={};external={};unresolved={};external_signatures={}
    for original in sorted(candidates):
        if cancelled():raise RuntimeError('Research backup cancelled')
        try:
            path=Path(original).resolve(strict=True)
            if not path.is_dir() or path==root:raise ValueError('Source is not a retained bundle directory')
            # Do not dereference links/reparse points in external bundle members.
            _check_path(Path(original))
            members=(*ALIGNMENT_MEMBERS,'COMPLETE') if (path/'alignment.json').is_file() else ('COMPLETE','manifest.json','data.csv')
            for name in members:
                member=path
                for part in PurePosixPath(name).parts:
                    member=member/part;_check_path(member)
            signatures={path.joinpath(*PurePosixPath(name).parts):_signature(_check_path(path.joinpath(*PurePosixPath(name).parts))) for name in members}
            dataset=load_bundle(path)
            if any(_signature(_check_path(file))!=signature for file,signature in signatures.items()):
                raise ValueError('Referenced bundle changed during validation')
            key=dataset.dataset_id
            if not _is_sha256(key):raise ValueError('Invalid retained dataset identity')
            identities[original]=key
            if path.is_relative_to(root):
                references[original]=path.relative_to(root).as_posix()
                continue
            relative='recovered_sources/'+key
            references[original]=relative
            external_signatures.update(signatures)
            if relative not in external:
                external[relative]={name:path.joinpath(*PurePosixPath(name).parts) for name in members}
        except (OSError,ValueError,TypeError,KeyError) as error:
            unresolved[original]=str(error)
    return references,identities,external,unresolved,external_signatures


def export_workspace(root,destination,*,declaration,additional_bundles=(),active_ledger=None,cancelled=lambda:False,progress=lambda done,total:None):
    if not isinstance(declaration,str) or not declaration.strip():
        raise ValueError('Confirm all workspace writers have stopped before backing up')
    root=Path(root)
    _check_path(root);root=root.resolve(strict=True)
    if not root.is_dir():raise ValueError('Choose a research data directory')
    destination=Path(destination).resolve()
    if destination.is_relative_to(root):raise ValueError('Choose a backup outside the research data directory')
    files,before=_inventory(root)
    if active_ledger is None:
        if LEDGER not in files:raise ValueError('Research exposure ledger missing; do not create an empty replacement')
        ledger=files[LEDGER]
    else:
        from .validation import workspace_locks
        ledger=workspace_locks(root,active_ledger).resolve(strict=True)
        if not ledger.is_file():raise ValueError('Select the existing active exposure ledger')
    prepared=root/'WORKSPACE_PREPARED.json'
    if prepared.exists() or prepared.is_symlink():
        from .workspace_activation import inspect_prepared_workspace
        inspect_prepared_workspace(root,active_ledger=ledger)
    def ledger_fingerprint():
        result={}
        for suffix in ('','-wal','-journal'):
            path=Path(str(ledger)+suffix)
            if path.exists():result[suffix]=_signature(_check_path(path))
        return result
    ledger_before=ledger_fingerprint()
    if sum(info[2] for info in before.values())>MAX_TOTAL:raise ValueError('Workspace exceeds archive byte budget')
    owned=False
    try:
        with tempfile.TemporaryDirectory() as work:
            scratch=Path(work)
            snapshot=scratch/'snapshot.sqlite3'
            protection=scratch/PROTECTION
            # Snapshot and export the original ledger for audit. Never place
            # its runnable validation plans in the restorable data directory.
            _sqlite_snapshot(ledger,snapshot,cancelled)
            export_protection(snapshot,protection,cancelled=cancelled)
            snapshot.unlink()
            references,identities,external,unresolved,external_signatures=_referenced_bundles(root,protection,cancelled,additional_bundles)
            extra={}
            for relative,items in external.items():
                for name,path in items.items():
                    key=relative+'/'+name
                    if key in files:
                        # Recovered data already retained locally must match the
                        # referenced source before being treated as equivalent.
                        if _file_hash(files[key],cancelled)!=_file_hash(path,cancelled):
                            raise ValueError('Conflicting recovered source: '+key)
                    else:extra[key]=path
            if len(files)+len(extra)>MAX_FILES:raise ValueError('Workspace and referenced bundles exceed file budget')
            names=[name.casefold() for name in (*files,*extra)]
            if len(set(names))!=len(names):raise ValueError('Referenced sources collide with existing workspace paths')
            members={};total=0
            with destination.open('xb') as stream:
                owned=True
                with zipfile.ZipFile(stream,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as archive:
                    sources=[(PROTECTION,protection),*[(f'data/{name}',path) for name,path in sorted({**files,**extra}.items()) if name!=LEDGER]]
                    for index,(name,path) in enumerate(sources):
                        if cancelled():raise RuntimeError('Research backup cancelled')
                        if path.suffix=='.sqlite3':
                            _sqlite_snapshot(path,snapshot,cancelled)
                            try:members[name]=_copy_member(archive,name,snapshot,cancelled,MAX_TOTAL-total)
                            finally:snapshot.unlink(missing_ok=True)
                        else:
                            original=_signature(_check_path(path))
                            members[name]=_copy_member(archive,name,path,cancelled,MAX_TOTAL-total)
                            if _signature(_check_path(path))!=original:raise ValueError('Workspace file changed during backup')
                        total+=members[name]['size'];progress(index+1,len(sources))
                    _,after=_inventory(root)
                    if before!=after or ledger_before!=ledger_fingerprint() or any(_signature(_check_path(file))!=signature for file,signature in external_signatures.items()):
                        raise ValueError('Workspace or referenced bundle changed during backup; stop all writers and retry')
                    manifest={'format':'indicator-lab-workspace','version':1,'original_data_root':str(root),
                              'declaration':declaration.strip(),'members':members,
                              'source_references':references,'source_identities':identities,'unresolved_sources':unresolved}
                    raw=canonical_json(manifest)
                    if len(raw)>MAX_MANIFEST:raise ValueError('Workspace manifest exceeds byte budget')
                    archive.writestr(MANIFEST,raw)
                stream.flush();os.fsync(stream.fileno())
    except BaseException:
        if owned:destination.unlink(missing_ok=True)
        raise
    return {'path':str(destination),'files':len(members),'bytes':total,'manifest_sha256':digest(raw),
            'referenced_sources':len(references),'unresolved_sources':len(unresolved)}


def _manifest(archive):
    items=archive.infolist()
    if len(items)>MAX_FILES+2:raise ValueError('Workspace archive exceeds file-count budget')
    names=set();folded=set();total=0
    for item in items:
        _safe_name(item.filename)
        if item.filename.casefold() in folded or item.is_dir() or stat.S_ISLNK(item.external_attr>>16):
            raise ValueError('Duplicate or non-regular workspace archive member')
        names.add(item.filename);folded.add(item.filename.casefold());total+=item.file_size
        if total>MAX_TOTAL+MAX_MANIFEST:raise ValueError('Workspace archive exceeds byte budget')
    if MANIFEST not in names or archive.getinfo(MANIFEST).file_size>MAX_MANIFEST:
        raise ValueError('Missing or oversized workspace manifest')
    raw=archive.read(MANIFEST);value=json.loads(raw)
    if (not isinstance(value,dict) or set(value) not in ({'format','version','original_data_root','declaration','members','source_references','unresolved_sources'},
                {'format','version','original_data_root','declaration','members','source_references','source_identities','unresolved_sources'})
            or value['format']!='indicator-lab-workspace' or type(value['version']) is not int or value['version']!=1
            or not isinstance(value['original_data_root'],str) or not isinstance(value['declaration'],str)
            or not isinstance(value['members'],dict) or not isinstance(value['source_references'],dict)
            or not isinstance(value['unresolved_sources'],dict)
            or set(value['members'])!=names-{MANIFEST} or PROTECTION not in names):
        raise ValueError('Invalid workspace manifest')
    identities=value.get('source_identities',{})
    if not isinstance(identities,dict) or (identities and set(identities)!=set(value['source_references'])) or any(not _is_sha256(key) for key in identities.values()):
        raise ValueError('Invalid source identity map')
    for original,relative in value['source_references'].items():
        if not isinstance(original,str):raise ValueError('Invalid source reference')
        _safe_name(relative)
    if any(not isinstance(key,str) or not isinstance(reason,str) for key,reason in value['unresolved_sources'].items()):
        raise ValueError('Invalid unresolved source report')
    for name,info in value['members'].items():
        if name!=PROTECTION:
            if not name.startswith('data/'):raise ValueError('Unexpected workspace member')
            relative=name[5:];_safe_name(relative)
            if relative.casefold() in LOCAL_MARKERS or relative.casefold() in (LEDGER.casefold(),PROTECTION.casefold()):
                raise ValueError('Archive cannot activate an old exposure ledger or marker')
        if (not isinstance(info,dict) or set(info)!= {'size','sha256'}
                or type(info['size']) is not int or info['size']!=archive.getinfo(name).file_size
                or not isinstance(info['sha256'],str) or len(info['sha256'])!=64):
            raise ValueError('Invalid workspace member metadata')
    if sum(info['size'] for info in value['members'].values())>MAX_TOTAL:
        raise ValueError('Workspace archive exceeds byte budget')
    return value,digest(raw)


def _retained_result(data,key,frozen_hash,cancelled):
    """Only reconnect files copied under the known validation result directory."""
    if not isinstance(key,str) or len(key)!=32 or any(ch not in '0123456789abcdef' for ch in key):
        return None
    folder=data/'validation_results'/key
    try:
        marker_path=folder/'COMPLETE'
        if marker_path.stat().st_size>MAX_MANIFEST:return None
        marker=json.loads(marker_path.read_bytes())
        if marker.get('family_id')!=frozen_hash or not isinstance(marker.get('members'),dict):
            return None
        members=marker['members']
        if not members or 'result.json' not in members or len(members)>MAX_FILES:return None
        files={file.relative_to(folder).as_posix() for file in folder.rglob('*') if file.is_file() and file!=marker_path}
        if files!=set(members):return None
        for name,expected in members.items():
            _safe_name(name);file=folder.joinpath(*PurePosixPath(name).parts)
            if not stat.S_ISREG(_check_path(file).st_mode):return None
            hashed=hashlib.sha256()
            with file.open('rb') as stream:
                while True:
                    if cancelled():raise RuntimeError('Research restore cancelled')
                    block=stream.read(CHUNK)
                    if not block:break
                    hashed.update(block)
            if hashed.hexdigest()!=expected:return None
        return str(folder.resolve())
    except (OSError,ValueError,TypeError):
        return None


def _restore_plan_history(data,archives,cancelled):
    """Keep immutable plan definitions for history; never restore runnable status."""
    from .validation import ValidationStore
    plans={}
    for archive in archives:
        with archive.open('rb') as stream:payload=json.load(stream)['ledger']
        for row in payload['validation_plans']:
            key=row[0]
            old=plans.get(key)
            if old and (old[7]!=row[7] or (old[8] is not None and row[8] is not None and old[8]!=row[8])):
                raise ValueError('Conflicting immutable holdout history across archives')
            plans[key]=row
    completed=0
    store=ValidationStore(data/LEDGER)
    with store.transaction() as db:
        for key,row in plans.items():
            if cancelled():raise RuntimeError('Research restore cancelled')
            row=list(row)
            original_status=row[5]
            result=_retained_result(data,key,row[9],cancelled) if original_status=='completed' else None
            if result is not None:
                row[12]=result;completed+=1
            else:
                row[12]=None
                # Opening is never repeated, including when a result is missing.
                row[5]='failed' if original_status in ('opened','completed','failed') else 'released'
                row[13]='Archived '+original_status+' plan; no runnable final evaluation restored.'
            db.execute('INSERT INTO validation_plans VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',row)
            store._event(db,key,'archived_plan_restored',{'original_status':original_status,
                'restored_status':row[5],'completed_result_reconnected':result is not None})
    return len(plans),completed


def restore_workspace(source,destination,*,active_ledger,declaration,cancelled=lambda:False,progress=lambda done,total:None):
    """Restore to a new inactive directory, merge protection into both ledgers.

    An existing active workspace must be idle and its ledger supplied. None is
    permitted only for an explicitly declared new-workspace recovery.
    Restored paths are historical; no executable plan, source path or immutable
    hash is silently rebound. A marker is written only after verified restore.
    If anything fails after the live protection merge, that monotonic merge
    deliberately remains in force.
    """
    if not isinstance(declaration,str) or not declaration.strip():
        raise ValueError('Confirm the latest exposure history and that archived reservations are consumed')
    active=Path(active_ledger).resolve(strict=True) if active_ledger is not None else None
    if active is not None and not active.is_file():raise ValueError('Select the existing active exposure ledger')
    destination=Path(destination).resolve()
    if active is not None and (destination.is_relative_to(active.parent) or active.is_relative_to(destination)):
        raise ValueError('Restore outside the active workspace, into a new directory')
    owned=False
    try:
        with zipfile.ZipFile(source,'r') as archive:
            manifest,checksum=_manifest(archive)
            destination.mkdir();owned=True
            data=destination/'data';data.mkdir()
            for index,(name,info) in enumerate(manifest['members'].items()):
                if cancelled():raise RuntimeError('Research restore cancelled')
                path=destination.joinpath(*PurePosixPath(name).parts)
                path.parent.mkdir(parents=True,exist_ok=True)
                hashed=hashlib.sha256();size=0
                with archive.open(name) as stream,path.open('xb') as output:
                    while True:
                        if cancelled():raise RuntimeError('Research restore cancelled')
                        block=stream.read(CHUNK)
                        if not block:break
                        size+=len(block)
                        if size>info['size']:raise ValueError('Workspace member exceeds declared size')
                        hashed.update(block);output.write(block)
                    output.flush();os.fsync(output.fileno())
                if size!=info['size'] or hashed.hexdigest()!=info['sha256']:
                    raise ValueError('Workspace member checksum mismatch: '+name)
                progress(index+1,len(manifest['members']))
            # Merge archived protection into the current ledger first. Snapshot
            # the resulting current ledger so later recorded exposures are also
            # carried into the recovered workspace; never copy live plans.
            archives=[destination/PROTECTION]
            if active is not None:
                current=destination/'current-protection.json'
                export_protection(active,current,cancelled=cancelled)
                archives.append(current)
            for ledger_archive in archives:
                import_protection(data/LEDGER,ledger_archive,declaration=declaration,cancelled=cancelled)
            history_count,completed_count=_restore_plan_history(data,archives,cancelled)
            if active is not None:
                import_protection(active,destination/PROTECTION,declaration=declaration,cancelled=cancelled)
            marker={'format':'indicator-lab-restored-workspace','version':1,
                    'archive_manifest_sha256':checksum,'original_data_root':manifest['original_data_root'],
                    'restored_data_root':str(data),'runnable_plans_restored':False,
                    'absolute_paths_rebound':False,'active_workspace_replaced':False,
                    'historical_plans':history_count,'completed_results_reconnected':completed_count,
                    'source_references':manifest['source_references'],'source_identities':manifest.get('source_identities',{}),'unresolved_sources':manifest['unresolved_sources'],
                    'scope':'Archived research data only. Review historical path references before reuse. Do not use parallel ledgers to establish freshness.'}
            (destination/MARKER).write_bytes(canonical_json(marker))
    except BaseException:
        if owned:shutil.rmtree(destination)
        raise
    return {'path':str(destination),'files':len(manifest['members']),'runnable_plans_restored':False,
            'absolute_paths_rebound':False,'active_workspace_replaced':False,
            'historical_plans':history_count,'completed_results_reconnected':completed_count,
            'unresolved_sources':len(manifest['unresolved_sources']),
            'recovered_sources':recovered_source_choices(destination)}


def recovered_source_choices(destination,*,include_aliases=False):
    """List pinned recovered sources without displaying any research values.

    Older archives without a recorded dataset identity are not offered by this
    shortcut. The actual loader must check the ID before exposure or display.
    """
    folder=Path(destination)
    _check_path(folder);folder=folder.resolve(strict=True)
    marker=folder/MARKER
    if not stat.S_ISREG(_check_path(marker).st_mode) or marker.stat().st_size>MAX_MANIFEST:
        raise ValueError('Invalid recovery marker')
    value=json.loads(marker.read_bytes())
    if (not isinstance(value,dict) or value.get('format')!='indicator-lab-restored-workspace'
            or value.get('version')!=1 or value.get('runnable_plans_restored') is not False):
        raise ValueError('Invalid recovery marker')
    refs=value.get('source_references');identities=value.get('source_identities',{})
    if not isinstance(refs,dict) or not isinstance(identities,dict) or len(refs)>MAX_FILES:
        raise ValueError('Invalid recovery source map')
    data=folder/'data'
    if not stat.S_ISDIR(_check_path(data).st_mode):raise ValueError('Recovered data directory is unavailable')
    seen=set();choices=[]
    for original,relative in sorted(refs.items()):
        if not isinstance(original,str):raise ValueError('Invalid recovered source name')
        parts=_safe_name(relative).parts
        identity=identities.get(original)
        if not _is_sha256(identity):continue
        path=data
        try:
            for part in parts:
                path=path/part;_check_path(path)
            if not path.is_dir() or not path.resolve(strict=True).is_relative_to(data.resolve(strict=True)):
                continue
        except OSError:continue
        if not include_aliases and (path,identity) in seen:continue
        seen.add((path,identity))
        choices.append({'original_path':original,'path':str(path),'dataset_id':identity})
    return choices
