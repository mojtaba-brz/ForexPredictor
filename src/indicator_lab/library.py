"""Confined EX5 inventory and persistent user choices; no indicator execution."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
from typing import Callable
import uuid

from .domain import canonical_json, digest


class ScanCancelled(RuntimeError):
    pass


@dataclass(frozen=True)
class IndicatorDefinition:
    schema_version: int
    scope_id: str
    relative_path: str  # exact selected-root-relative EX5 path, including suffix
    binary_sha256: str

    @property
    def definition_id(self) -> str:
        return digest(canonical_json(asdict(self)))

    @property
    def location_id(self) -> str:
        return digest(canonical_json({"scope_id": self.scope_id, "relative_path": self.relative_path}))


def is_link_or_reparse(metadata) -> bool:
    return stat.S_ISLNK(metadata.st_mode) or bool(getattr(metadata, "st_file_attributes", 0) & 0x400)


def confined_hash(path: Path, root: Path, cancelled: Callable[[], bool], max_binary_bytes: int) -> tuple[str, os.stat_result]:
    """Reject links, nonregular files and file changes; hash in bounded chunks."""
    before = path.lstat()
    if is_link_or_reparse(before) or not stat.S_ISREG(before.st_mode):
        raise ValueError("link/reparse or nonregular binary")
    if not path.resolve(strict=True).is_relative_to(root):
        raise ValueError("binary resolves outside selected directory")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise ValueError("binary replaced before hashing")
        fingerprint = hashlib.sha256()
        total = 0
        while True:
            if cancelled():
                raise ScanCancelled("Indicator scan cancelled; previous inventory retained")
            block = stream.read(1024 * 1024)
            if not block:
                break
            total += len(block)
            if total > max_binary_bytes:
                raise ValueError("binary grew beyond configured size limit")
            fingerprint.update(block)
        after = os.fstat(stream.fileno())
    current = path.lstat()
    signature = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)
    if (signature(opened) != signature(after) or signature(after) != signature(current)
            or is_link_or_reparse(current) or not path.resolve(strict=True).is_relative_to(root)):
        raise ValueError("binary changed during hashing")
    return fingerprint.hexdigest(), current


def scan_indicators(directory: Path, *, cancelled: Callable[[], bool] = lambda: False,
                    progress: Callable[[int, str], None] = lambda n, path: None,
                    max_binary_bytes: int = 256 * 1024 * 1024) -> dict:
    if type(max_binary_bytes) is not int or max_binary_bytes <= 0:
        raise ValueError("Binary size limit must be a positive integer")
    directory = Path(directory).absolute()
    if is_link_or_reparse(directory.lstat()):
        raise ValueError("Selected inventory root cannot be a link or reparse point")
    root = directory.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Selected inventory root must be a directory")
    scope_id = digest(os.path.normcase(str(root)).encode("utf-8"))
    records, issues, pending, visited = [], [], [root], set()
    while pending:
        if cancelled():
            raise ScanCancelled("Indicator scan cancelled; previous inventory retained")
        folder = pending.pop()
        try:
            metadata = folder.lstat()
            identity = (metadata.st_dev, metadata.st_ino)
            if (is_link_or_reparse(metadata) or identity in visited
                    or not folder.resolve(strict=True).is_relative_to(root)):
                issues.append({"path": folder.relative_to(root).as_posix(), "reason": "directory link/reparse/revisit skipped"})
                continue
            visited.add(identity)
            with os.scandir(folder) as entries:
                children = sorted(entries, key=lambda e: e.name.casefold())
        except OSError as error:
            issues.append({"path": folder.relative_to(root).as_posix(), "reason": str(error)})
            continue
        for entry in children:
            if cancelled():
                raise ScanCancelled("Indicator scan cancelled; previous inventory retained")
            path = Path(entry.path)
            relative = path.relative_to(root).as_posix()
            try:
                metadata = entry.stat(follow_symlinks=False)
                if is_link_or_reparse(metadata):
                    issues.append({"path": relative, "reason": "link/reparse skipped"})
                    continue
                if stat.S_ISDIR(metadata.st_mode):
                    pending.append(path)
                    continue
                if path.suffix.casefold() != ".ex5":
                    continue
                if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > max_binary_bytes:
                    issues.append({"path": relative, "reason": "nonregular or oversized binary; not hashed"})
                    continue
                fingerprint, stable = confined_hash(path, root, cancelled, max_binary_bytes)
                definition = IndicatorDefinition(1, scope_id, relative, fingerprint)
                records.append({**asdict(definition), "definition_id": definition.definition_id,
                                "location_id": definition.location_id, "size_bytes": stable.st_size,
                                "mtime_ns": stable.st_mtime_ns, "capability": "unprobed"})
                progress(len(records), relative)
            except (OSError, ValueError) as error:
                issues.append({"path": relative, "reason": str(error)})
    if cancelled():
        raise ScanCancelled("Indicator scan cancelled; previous inventory retained")
    counts = {}
    for record in records:
        name = Path(record["relative_path"]).name.casefold()
        counts[name] = counts.get(name, 0) + 1
    for record in records:
        record["duplicate_filename"] = counts[Path(record["relative_path"]).name.casefold()] > 1
    return {"scope_id": scope_id, "root": str(root), "status": "complete_with_issues" if issues else "complete",
            "records": sorted(records, key=lambda r: r["relative_path"].casefold()), "issues": issues,
            "directories_visited": len(visited), "max_binary_bytes": max_binary_bytes}


class LibraryStore:
    """Dedicated versioned SQLite catalog; binary definitions are immutable."""
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as database:
            database.execute("BEGIN IMMEDIATE")
            version = database.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3, 4):
                raise ValueError("Unknown indicator library schema version")
            if version == 0:
                schema = """
                    CREATE TABLE definitions(id TEXT PRIMARY KEY, document TEXT NOT NULL);
                    CREATE TABLE locations(id TEXT PRIMARY KEY, scope_id TEXT NOT NULL, root TEXT NOT NULL,
                        relative_path TEXT NOT NULL, definition_id TEXT NOT NULL REFERENCES definitions(id),
                        enabled INTEGER NOT NULL DEFAULT 1, favourite INTEGER NOT NULL DEFAULT 0,
                        observed INTEGER NOT NULL, details TEXT NOT NULL);
                    CREATE TABLE scans(id TEXT PRIMARY KEY, started_at TEXT NOT NULL,
                        requested_root TEXT NOT NULL, status TEXT NOT NULL, report TEXT NOT NULL);
                    PRAGMA user_version=1;
                """
                for statement in schema.split(";"):
                    if statement.strip():
                        database.execute(statement)
            if version < 2:
                database.execute("CREATE TABLE configurations(id TEXT PRIMARY KEY, definition_id TEXT NOT NULL REFERENCES definitions(id), document TEXT NOT NULL)")
                database.execute("CREATE TABLE configuration_aliases(alias TEXT PRIMARY KEY, configuration_id TEXT NOT NULL REFERENCES configurations(id))")
                database.execute("PRAGMA user_version=2")
            if version < 3:
                database.execute("CREATE TABLE IF NOT EXISTS research_definitions(kind TEXT NOT NULL,id TEXT NOT NULL,configuration_id TEXT NOT NULL,document TEXT NOT NULL,PRIMARY KEY(kind,id))")
                database.execute("CREATE TABLE IF NOT EXISTS research_aliases(kind TEXT NOT NULL,alias TEXT NOT NULL,configuration_id TEXT NOT NULL,definition_id TEXT NOT NULL,PRIMARY KEY(kind,alias,configuration_id),FOREIGN KEY(kind,definition_id) REFERENCES research_definitions(kind,id))")
                database.execute("PRAGMA user_version=3")
            if version<4:
                database.execute('CREATE TABLE IF NOT EXISTS input_metadata(id TEXT PRIMARY KEY,definition_id TEXT NOT NULL REFERENCES definitions(id),document TEXT NOT NULL)')
                database.execute('CREATE TABLE IF NOT EXISTS input_metadata_aliases(alias TEXT NOT NULL,definition_id TEXT NOT NULL,metadata_id TEXT NOT NULL REFERENCES input_metadata(id),PRIMARY KEY(alias,definition_id))')
                database.execute('PRAGMA user_version=4')

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            with connection:
                yield connection
        finally:
            connection.close()

    def refresh(self, directory: Path, **options) -> dict:
        scan_id, started = uuid.uuid4().hex, datetime.now(timezone.utc).isoformat()
        try:
            report = scan_indicators(directory, **options)
            if options.get("cancelled", lambda: False)():
                raise ScanCancelled("Indicator scan cancelled before publication; previous inventory retained")
        except Exception as error:
            failure = {"error": str(error)}
            with self.connect() as database:
                database.execute("INSERT INTO scans VALUES (?,?,?,?,?)", (scan_id, started, str(directory),
                                 "cancelled" if isinstance(error, ScanCancelled) else "failed", json.dumps(failure)))
            raise
        report["scan_id"] = scan_id
        try:
            with self.connect() as database:
                database.execute("UPDATE locations SET observed=0 WHERE scope_id=?", (report["scope_id"],))
                for record in report["records"]:
                    definition = {key: record[key] for key in ("schema_version", "scope_id", "relative_path", "binary_sha256")}
                    document = canonical_json(definition).decode("utf-8")
                    existing = database.execute("SELECT document FROM definitions WHERE id=?", (record["definition_id"],)).fetchone()
                    if existing and existing[0] != document:
                        raise ValueError("Immutable indicator definition was modified")
                    database.execute("INSERT OR IGNORE INTO definitions VALUES (?,?)", (record["definition_id"], document))
                    database.execute("""INSERT INTO locations
                        (id,scope_id,root,relative_path,definition_id,observed,details) VALUES (?,?,?,?,?,1,?)
                        ON CONFLICT(id) DO UPDATE SET definition_id=excluded.definition_id,
                        observed=1,details=excluded.details""",
                        (record["location_id"], report["scope_id"], report["root"], record["relative_path"],
                         record["definition_id"], json.dumps(record)))
                database.execute("INSERT INTO scans VALUES (?,?,?,?,?)", (scan_id, started, str(directory), report["status"], json.dumps(report)))
        except Exception as error:
            with self.connect() as database:
                database.execute("INSERT INTO scans VALUES (?,?,?,?,?)", (scan_id, started, str(directory),
                                 "failed", json.dumps({"error": str(error), "stage": "publication"})))
            raise
        return report

    def last_directory(self) -> Path | None:
        with self.connect() as database:
            row = database.execute("SELECT report FROM scans WHERE status IN ('complete','complete_with_issues') ORDER BY rowid DESC LIMIT 1").fetchone()
        return Path(json.loads(row[0])["root"]) if row else None

    def entries(self, *, search: str = "", favourites_only: bool = False,
                enabled_only: bool = False, scope_id: str | None = None) -> list[dict]:
        with self.connect() as database:
            rows = database.execute("SELECT id,root,enabled,favourite,observed,details FROM locations ORDER BY relative_path").fetchall()
        results = []
        for key, root, enabled, favourite, observed, document in rows:
            row = json.loads(document)
            row.update(location_id=key, root=root, enabled=bool(enabled), favourite=bool(favourite), observed=bool(observed))
            if (search.casefold() not in row["relative_path"].casefold()
                    or (favourites_only and not favourite) or (enabled_only and not enabled)
                    or (scope_id is not None and row["scope_id"] != scope_id)):
                continue
            results.append(row)
        return results

    def set_preferences(self, location_id: str, *, enabled: bool | None = None, favourite: bool | None = None):
        if enabled is None and favourite is None:
            raise ValueError("Choose enabled and/or favourite")
        if any(value is not None and type(value) is not bool for value in (enabled, favourite)):
            raise ValueError("Preferences must be explicit booleans")
        with self.connect() as database:
            if not database.execute("SELECT 1 FROM locations WHERE id=?", (location_id,)).fetchone():
                raise ValueError("Unknown library location")
            for column, value in (("enabled", enabled), ("favourite", favourite)):
                if value is not None:
                    database.execute(f"UPDATE locations SET {column}=? WHERE id=?", (int(value), location_id))

    def save_configuration(self, configuration, alias: str):
        if not isinstance(alias, str) or not alias.strip() or len(alias) > 128 or any(ord(c) < 32 for c in alias):
            raise ValueError("Configuration alias must be nonempty text, at most 128 characters")
        document = canonical_json(configuration.to_dict()).decode("utf-8")
        with self.connect() as database:
            for dependency in getattr(configuration, 'custom_configurations', ()):
                known_dependency = database.execute('SELECT document FROM definitions WHERE id=?', (dependency.definition.definition_id,)).fetchone()
                if not known_dependency or known_dependency[0] != canonical_json(asdict(dependency.definition)).decode('utf-8'):
                    raise ValueError('Every custom source must match an inventoried immutable definition')
            expected = canonical_json(asdict(configuration.definition)).decode("utf-8")
            known = database.execute("SELECT document FROM definitions WHERE id=?", (configuration.definition.definition_id,)).fetchone()
            if not known or known[0] != expected:
                raise ValueError("Configuration definition must match an inventoried immutable definition")
            key = configuration.configuration_id
            previous = database.execute("SELECT document FROM configurations WHERE id=?", (key,)).fetchone()
            if previous and previous[0] != document:
                raise ValueError("Immutable configuration was modified")
            database.execute("INSERT OR IGNORE INTO configurations VALUES (?,?,?)", (key, configuration.definition.definition_id, document))
            database.execute("INSERT INTO configuration_aliases VALUES (?,?) ON CONFLICT(alias) DO UPDATE SET configuration_id=excluded.configuration_id", (alias.strip(), key))
        return key

    def load_configuration(self, identifier: str):
        from .configurations import IndicatorConfiguration
        with self.connect() as database:
            row = database.execute("SELECT id,document FROM configurations WHERE id=?", (identifier,)).fetchone()
            if row is None:
                row = database.execute("SELECT id,document FROM configurations WHERE id=(SELECT configuration_id FROM configuration_aliases WHERE alias=?)", (identifier,)).fetchone()
        if not row:
            raise ValueError("Unknown saved configuration")
        result = IndicatorConfiguration.from_dict(json.loads(row[1]))
        if result.configuration_id != row[0]:
            raise ValueError("Saved configuration identity mismatch")
        return result

    def configuration_aliases(self, definition_id=None):
        with self.connect() as database:
            rows = database.execute("SELECT a.alias,a.configuration_id FROM configuration_aliases a JOIN configurations c ON c.id=a.configuration_id WHERE (? IS NULL OR c.definition_id=?) ORDER BY a.alias", (definition_id, definition_id)).fetchall()
            return [{"alias": alias, "configuration_id": key} for alias, key in rows]

    def active_location(self, configuration):
        rows = [r for r in self.entries() if r["definition_id"] == configuration.definition.definition_id]
        if len(rows) != 1 or not rows[0]["observed"] or not rows[0]["enabled"]:
            raise ValueError("Configuration's library location is disabled, unobserved or superseded; refresh/select its current definition")
        return rows[0]

    def save_research_definition(self,kind,document,alias):
        from .features import FeatureDefinition
        from .signals import SignalDefinition
        from .probing import BufferProfile
        if kind=='feature':
            value=FeatureDefinition.from_dict(document)
            normalized=value.to_dict()
        elif kind=='signal':normalized=SignalDefinition.from_dict(document).to_dict()
        elif kind=='buffers':normalized=BufferProfile.from_dict(document).to_dict()
        elif kind=='parameter_plan':
            from .input_metadata import ParameterPlan
            normalized=ParameterPlan.from_dict(document).to_dict()
        else:raise ValueError('Unknown research definition kind')
        if not isinstance(alias,str) or not alias.strip() or len(alias)>128 or any(ord(c)<32 for c in alias):
            raise ValueError('Choose a nonempty definition alias (at most 128 characters)')
        raw=canonical_json(normalized).decode()
        key=digest(raw.encode('utf-8'));configuration=normalized['configuration_id']
        with self.connect() as database:
            old=database.execute('SELECT document FROM research_definitions WHERE kind=? AND id=?',(kind,key)).fetchone()
            if old and old[0]!=raw:raise ValueError('Immutable research definition was modified')
            database.execute('INSERT OR IGNORE INTO research_definitions VALUES (?,?,?,?)',(kind,key,configuration,raw))
            database.execute('INSERT INTO research_aliases VALUES (?,?,?,?) ON CONFLICT(kind,alias,configuration_id) DO UPDATE SET definition_id=excluded.definition_id',(kind,alias.strip(),configuration,key))
        return key

    def research_definitions(self,kind,configuration_id):
        with self.connect() as database:
            rows=database.execute('SELECT a.alias,d.id,d.document FROM research_aliases a JOIN research_definitions d ON d.kind=a.kind AND d.id=a.definition_id WHERE a.kind=? AND a.configuration_id=? ORDER BY a.alias',(kind,configuration_id)).fetchall()
        result=[]
        for alias,key,raw in rows:
            if digest(raw.encode())!=key:raise ValueError('Research definition identity mismatch')
            result.append({'alias':alias,'id':key,'document':json.loads(raw)})
        return result

    def save_input_metadata(self,metadata,alias):
        from .input_metadata import InputMetadata
        if not isinstance(metadata,InputMetadata):raise ValueError('Validated input metadata required')
        if not isinstance(alias,str) or not alias.strip() or len(alias)>128 or any(ord(c)<32 for c in alias):raise ValueError('Choose a nonempty metadata alias (at most 128 characters)')
        raw=canonical_json(metadata.to_dict()).decode();key=metadata.metadata_id;definition=metadata.definition.definition_id
        with self.connect() as database:
            known=database.execute('SELECT document FROM definitions WHERE id=?',(definition,)).fetchone()
            if not known or known[0]!=canonical_json(asdict(metadata.definition)).decode():raise ValueError('Metadata definition must be inventoried')
            old=database.execute('SELECT document FROM input_metadata WHERE id=?',(key,)).fetchone()
            if old and old[0]!=raw:raise ValueError('Immutable input metadata was modified')
            database.execute('INSERT OR IGNORE INTO input_metadata VALUES (?,?,?)',(key,definition,raw))
            database.execute('INSERT INTO input_metadata_aliases VALUES (?,?,?) ON CONFLICT(alias,definition_id) DO UPDATE SET metadata_id=excluded.metadata_id',(alias.strip(),definition,key))
        return key

    def input_metadata_aliases(self,definition_id):
        with self.connect() as database:
            rows=database.execute('SELECT a.alias,m.id,m.document FROM input_metadata_aliases a JOIN input_metadata m ON m.id=a.metadata_id WHERE a.definition_id=? ORDER BY a.alias',(definition_id,)).fetchall()
        result=[]
        for alias,key,raw in rows:
            if digest(raw.encode())!=key:raise ValueError('Input metadata identity mismatch')
            result.append({'alias':alias,'id':key,'document':json.loads(raw)})
        return result

    def load_input_metadata(self,key):
        from .input_metadata import InputMetadata
        with self.connect() as database:row=database.execute('SELECT document FROM input_metadata WHERE id=?',(key,)).fetchone()
        if not row or digest(row[0].encode())!=key:raise ValueError('Unknown or modified input metadata')
        return InputMetadata.from_dict(json.loads(row[0]))
