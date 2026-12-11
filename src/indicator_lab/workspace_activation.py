"""Prepare a new workspace from recovered settings and a shared protection ledger."""
import json
from pathlib import Path
import tempfile

from .bridge import atomic_write
from .domain import canonical_json
from .library import LibraryStore
from .protection_backup import export_protection,import_protection
from .settings_backup import export_settings,import_settings
from .validation import workspace_locks
from .workspace_backup import LEDGER,MARKER,_check_path,_is_sha256,_sqlite_snapshot,recovered_source_choices

ACTIVATION='WORKSPACE_PREPARED.json'
ACTIVE_POINTER='ACTIVE_WORKSPACE.json'


def _file_id(path):
    info=_check_path(path)
    if not info.st_ino:raise ValueError('The active ledger filesystem cannot identify the original file safely')
    return [info.st_dev,info.st_ino]


def prepare_workspace(recovered,destination,*,active_ledger,declaration,cancelled=lambda:False):
    """Create new settings and point to the existing ledger; never resume archived plans.

    A failed or interrupted preparation may leave an incomplete destination;
    only the final marker makes it eligible for activation. Exposure imports
    are monotonic and are deliberately not rolled back on failure.
    """
    if not isinstance(declaration,str) or not declaration.strip():raise ValueError('Confirm the active protection ledger and stopped workspace writers')
    recovered=Path(recovered).resolve(strict=True);recovered_source_choices(recovered,include_aliases=True)
    marker=json.loads((recovered/MARKER).read_bytes());archive_id=marker.get('archive_manifest_sha256')
    if not _is_sha256(archive_id):raise ValueError('Recovered archive identity is missing')
    active=Path(active_ledger).resolve(strict=True)
    if not active.is_file() or active.is_relative_to(recovered):raise ValueError('Select the existing active exposure ledger outside the recovered archive')
    ledger_id=_file_id(active)
    destination=Path(destination).resolve()
    if destination.is_relative_to(recovered) or recovered.is_relative_to(destination) or active.is_relative_to(destination) or destination.is_relative_to(active.parent):
        raise ValueError('Choose a new workspace outside the recovered archive and current workspace')
    source=recovered/'data'/'library.sqlite3';_check_path(source)
    archived_ledger=recovered/'data'/LEDGER;_check_path(archived_ledger)
    if not source.is_file() or not archived_ledger.is_file():raise ValueError('Recovered settings or exposure ledger is unavailable')
    if cancelled():raise RuntimeError('Workspace preparation cancelled')
    destination.mkdir(parents=False,exist_ok=False)
    with tempfile.TemporaryDirectory() as work:
        work=Path(work);library_snapshot=work/'library.sqlite3';settings=work/'settings.json';protection=work/'protection.json'
        _sqlite_snapshot(source.resolve(strict=True),library_snapshot,cancelled)
        exported=export_settings(LibraryStore(library_snapshot),settings,cancelled=cancelled)
        imported=import_settings(LibraryStore(destination/'library.sqlite3'),settings,cancelled=cancelled)
        export_protection(archived_ledger,protection,cancelled=cancelled)
        import_protection(active,protection,declaration=declaration,cancelled=cancelled)
    if cancelled():raise RuntimeError('Workspace preparation cancelled')
    if _file_id(active)!=ledger_id:raise ValueError('The active protection ledger was replaced during preparation')
    record={'format':'indicator-lab-prepared-workspace','version':1,'recovered_archive':str(recovered),
            'archive_manifest_sha256':archive_id,'active_ledger':str(active),'settings_sha256':exported['sha256'],
            'ledger_file_id':ledger_id,'archived_plans_resumed':False,'declaration':declaration.strip()}
    atomic_write(destination/ACTIVATION,canonical_json(record))
    return {'path':str(destination),'active_ledger':str(active),'archived_plans_resumed':False,
            'settings_rows':exported['rows'],'settings':imported,'recovered_archive':str(recovered)}


def inspect_prepared_workspace(destination,*,active_ledger=None):
    """Fail closed if a prepared workspace, archive or canonical ledger moved."""
    root=Path(destination).resolve(strict=True);_check_path(root)
    marker=root/ACTIVATION;_check_path(marker)
    if marker.stat().st_size>65536:raise ValueError('Invalid prepared workspace marker')
    record=json.loads(marker.read_bytes())
    fields={'format','version','recovered_archive','archive_manifest_sha256','active_ledger','settings_sha256','ledger_file_id','archived_plans_resumed','declaration'}
    if (not isinstance(record,dict) or set(record)!=fields or record['format']!='indicator-lab-prepared-workspace'
            or type(record['version']) is not int or record['version']!=1 or record['archived_plans_resumed'] is not False
            or not _is_sha256(record['archive_manifest_sha256']) or not _is_sha256(record['settings_sha256'])
            or not isinstance(record['declaration'],str) or not record['declaration'].strip()
            or not isinstance(record['ledger_file_id'],list) or len(record['ledger_file_id'])!=2
            or any(type(value) is not int for value in record['ledger_file_id'])):
        raise ValueError('Invalid prepared workspace marker')
    recovered=Path(record['recovered_archive']).resolve(strict=True);recovered_source_choices(recovered,include_aliases=True)
    previous=json.loads((recovered/MARKER).read_bytes())
    if previous.get('archive_manifest_sha256')!=record['archive_manifest_sha256']:raise ValueError('Recovered archive identity changed')
    ledger=Path(record['active_ledger']).resolve(strict=True)
    if active_ledger is not None and Path(active_ledger).resolve(strict=True)!=ledger:raise ValueError('The active protection ledger differs from this workspace')
    if not ledger.is_file() or _file_id(ledger)!=record['ledger_file_id']:raise ValueError('The active protection ledger was replaced')
    workspace_locks(root,ledger)
    library=root/'library.sqlite3';_check_path(library)
    if not library.is_file():raise ValueError('Prepared indicator settings are unavailable')
    return {'path':str(root),'library':str(library),'active_ledger':str(ledger),'recovered_archive':str(recovered),
            'archive_manifest_sha256':record['archive_manifest_sha256'],'declaration':record['declaration']}


def _selection_path(pointer,home):
    # The pointer is a dedicated file beside the original workspace library.
    # Never let a caller target the ledger, library, archive or unrelated file.
    pointer=Path(pointer)
    if pointer.name!=ACTIVE_POINTER or pointer.parent.resolve(strict=True)!=home.parent:
        raise ValueError('Use the dedicated active workspace selection beside the original library')
    if pointer.is_symlink():raise ValueError('Active workspace selection must not be a link')
    if pointer.exists():
        _check_path(pointer)
        if not pointer.is_file():raise ValueError('Invalid active workspace selection')
    return home.parent/ACTIVE_POINTER


def activate_workspace(destination,pointer,*,active_ledger,home_library,cancelled=lambda:False):
    """Use a prepared workspace while retaining exactly one canonical ledger."""
    info=inspect_prepared_workspace(destination,active_ledger=active_ledger)
    home=Path(home_library).resolve(strict=True);_check_path(home)
    if not home.is_file():raise ValueError('Original workspace settings are unavailable')
    workspace_locks(home.parent,info['active_ledger'])
    ledger=Path(info['active_ledger']);ledger_id=_file_id(ledger)
    pointer=_selection_path(pointer,home)
    if pointer.exists():
        if pointer.samefile(ledger) or pointer.samefile(home):raise ValueError('Active workspace selection aliases a protected file')
        load_active_workspace(pointer,home_library=home,active_ledger=ledger)
    archived=Path(info['recovered_archive'])/'data'/LEDGER;_check_path(archived)
    with tempfile.TemporaryDirectory() as work:
        protection=Path(work)/'protection.json'
        export_protection(archived,protection,cancelled=cancelled)
        import_protection(ledger,protection,declaration=info['declaration'],cancelled=cancelled)
    if cancelled():raise RuntimeError('Workspace activation cancelled')
    if _file_id(ledger)!=ledger_id:raise ValueError('The active protection ledger was replaced during activation')
    # Recheck the selection path before publication; an interrupted import
    # retains exposure but cannot create a usable new selection.
    pointer=_selection_path(pointer,home)
    if pointer.exists():
        if pointer.samefile(ledger) or pointer.samefile(home):raise ValueError('Active workspace selection aliases a protected file')
        load_active_workspace(pointer,home_library=home,active_ledger=ledger)
    record={'format':'indicator-lab-active-workspace','version':1,'workspace':info['path'],
            'active_ledger':info['active_ledger'],'ledger_file_id':ledger_id,'home_library':str(home),
            'archive_manifest_sha256':info['archive_manifest_sha256']}
    atomic_write(pointer,canonical_json(record))
    return {**info,'home_library':str(home)}


def load_active_workspace(pointer,*,home_library=None,active_ledger=None):
    """Validate the saved selection; never fall back to a new or different ledger."""
    pointer=Path(pointer)
    if pointer.is_symlink():raise ValueError('Active workspace selection must not be a link')
    if not pointer.exists():return None
    _check_path(pointer)
    if pointer.stat().st_size>65536:raise ValueError('Invalid active workspace selection')
    record=json.loads(pointer.read_bytes())
    fields={'format','version','workspace','active_ledger','ledger_file_id','home_library','archive_manifest_sha256'}
    if (not isinstance(record,dict) or set(record)!=fields or record['format']!='indicator-lab-active-workspace'
            or type(record['version']) is not int or record['version']!=1 or not _is_sha256(record['archive_manifest_sha256'])
            or not isinstance(record['ledger_file_id'],list) or len(record['ledger_file_id'])!=2
            or any(type(value) is not int for value in record['ledger_file_id'])):
        raise ValueError('Invalid active workspace selection')
    if home_library is not None and Path(home_library).resolve(strict=True)!=Path(record['home_library']).resolve(strict=True):
        raise ValueError('Active workspace selection belongs to a different original library')
    if active_ledger is not None and Path(active_ledger).resolve(strict=True)!=Path(record['active_ledger']).resolve(strict=True):
        raise ValueError('Active workspace selection belongs to a different protection ledger')
    info=inspect_prepared_workspace(record['workspace'],active_ledger=record['active_ledger'])
    ledger=Path(info['active_ledger'])
    if _file_id(ledger)!=record['ledger_file_id'] or info['archive_manifest_sha256']!=record['archive_manifest_sha256']:
        raise ValueError('Active workspace ledger or archive identity changed')
    home=Path(record['home_library']).resolve(strict=True);_check_path(home)
    if not home.is_file():raise ValueError('Original workspace settings are unavailable')
    _selection_path(pointer,home)
    workspace_locks(home.parent,ledger)
    return {**info,'home_library':str(home)}


def startup_workspace(home_library=Path('data/library.sqlite3'),*,active_ledger=None):
    """Resolve the desktop selection without creating a fallback ledger.

    A missing selection is normal for an original/new installation. A present
    but invalid selection is an error, never a request to start a new workspace.
    """
    home=Path(home_library).resolve()
    ledger=workspace_locks(home.parent,active_ledger).resolve()
    pointer=home.parent/ACTIVE_POINTER
    selected=load_active_workspace(pointer,home_library=home,active_ledger=ledger)
    if selected is not None:return {**selected,'selected':True}
    return {'path':str(home.parent),'library':str(home),'home_library':str(home),
            'active_ledger':str(ledger),'selected':False}


def return_to_home(home_library,*,active_ledger):
    """Clear a verified selection only when the original ledger stays canonical."""
    home=Path(home_library).resolve(strict=True)
    pointer=_selection_path(home.parent/ACTIVE_POINTER,home)
    # A missing environment override must not later create a parallel ledger.
    canonical=home.parent/LEDGER
    ledger=Path(active_ledger).resolve(strict=True)
    if not canonical.is_file() or canonical.resolve(strict=True)!=ledger:
        raise ValueError('Returning home requires the original workspace protection ledger')
    info=load_active_workspace(pointer,home_library=home,active_ledger=ledger)
    if info is not None:pointer.unlink()
    return startup_workspace(home,active_ledger=ledger)
