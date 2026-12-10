"""Append-only preview attempts and predeclared slices; no scheduler or holdout lock."""
from datetime import datetime,timezone
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import uuid

from .domain import canonical_json,digest


class ResearchAudit:
    def __init__(self,path):self.path=Path(path)

    @contextmanager
    def connect(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        database=sqlite3.connect(self.path,timeout=10);database.row_factory=sqlite3.Row
        try:
            version=database.execute('PRAGMA user_version').fetchone()[0]
            if version not in (0,1,2):raise ValueError('Unsupported research audit schema version')
            database.execute('PRAGMA foreign_keys=ON')
            database.executescript('''
                CREATE TABLE IF NOT EXISTS preview_runs (
                    run_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, finished_at TEXT,
                    status TEXT NOT NULL, settings_sha256 TEXT NOT NULL, settings_json TEXT NOT NULL,
                    error TEXT, preview_id TEXT, planned INTEGER NOT NULL, valid INTEGER NOT NULL DEFAULT 0,
                    empty INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS preview_trials (
                    run_id TEXT NOT NULL REFERENCES preview_runs(run_id), trial_id TEXT NOT NULL,
                    plan_json TEXT NOT NULL, status TEXT NOT NULL, result_json TEXT,
                    PRIMARY KEY (run_id,trial_id));
            ''')
            if version<2:
                # Schema 2 retains inference exclusions separately from empty samples.
                if 'excluded' not in {row[1] for row in database.execute('PRAGMA table_info(preview_runs)')}:
                    database.execute('ALTER TABLE preview_runs ADD COLUMN excluded INTEGER NOT NULL DEFAULT 0')
                database.execute('PRAGMA user_version=2')
            with database:yield database
        finally:database.close()

    def begin(self,settings,plan):
        if not plan or len(plan)>20000 or len({v['trial_id'] for v in plan})!=len(plan):
            raise ValueError('Audit requires a bounded unique trial plan')
        run_id=uuid.uuid4().hex;document=canonical_json(settings)
        with self.connect() as database:
            database.execute('INSERT INTO preview_runs(run_id,created_at,status,settings_sha256,settings_json,planned) VALUES(?,?,?,?,?,?)',
                (run_id,datetime.now(timezone.utc).isoformat(),'recorded_running',digest(document),document.decode(),len(plan)))
            database.executemany('INSERT INTO preview_trials VALUES(?,?,?,?,NULL)',
                [(run_id,row['trial_id'],canonical_json(row).decode(),'not_completed') for row in plan])
        return run_id

    def begin_pending(self,settings):
        """Record intent before cancellable preparation can materialize sample hashes."""
        run_id=uuid.uuid4().hex;document=canonical_json(settings)
        with self.connect() as database:
            database.execute('INSERT INTO preview_runs(run_id,created_at,status,settings_sha256,settings_json,planned) VALUES(?,?,?,?,?,0)',
                (run_id,datetime.now(timezone.utc).isoformat(),'recorded_preparing',digest(document),document.decode()))
        return run_id

    def bind_plan(self,run_id,plan,prepared_settings):
        if not plan or len(plan)>20000 or len({v['trial_id'] for v in plan})!=len(plan):raise ValueError('Audit requires a bounded unique trial plan')
        with self.connect() as database:
            run=database.execute('SELECT * FROM preview_runs WHERE run_id=?',(run_id,)).fetchone()
            if run is None or run['status']!='recorded_preparing':raise ValueError('Only a preparing attempt can bind its immutable plan')
            initial=json.loads(run['settings_json'])
            document=canonical_json({**initial,**prepared_settings,'initial_intent':initial,'initial_settings_sha256':run['settings_sha256']})
            database.execute('UPDATE preview_runs SET status=?,settings_sha256=?,settings_json=?,planned=? WHERE run_id=?',
                ('recorded_running',digest(document),document.decode(),len(plan),run_id))
            database.executemany('INSERT INTO preview_trials VALUES(?,?,?,?,NULL)',
                [(run_id,row['trial_id'],canonical_json(row).decode(),'not_completed') for row in plan])

    def finish(self,run_id,*,result=None,error=None,cancelled=False):
        with self.connect() as database:
            run=database.execute('SELECT status,planned FROM preview_runs WHERE run_id=?',(run_id,)).fetchone()
            if run is None or run['status'] not in ('recorded_running','recorded_preparing'):raise ValueError('Audit attempt is missing or already terminal')
            if result is not None and run['status']=='recorded_preparing':raise ValueError('Bind the predeclared plan before storing results')
            valid=empty=excluded=0;preview_id=None
            if result is not None:
                frame=result['summary'];records=frame.astype(object).where(frame.notna(),None).to_dict('records')
                actual={v['trial_id'] for v in records};expected={v[0] for v in database.execute('SELECT trial_id FROM preview_trials WHERE run_id=?',(run_id,))}
                if len(records)!=run['planned'] or actual!=expected:raise ValueError('Result does not cover the predeclared slice plan')
                for row in records:
                    status=row.get('trial_status') or ('valid' if row['n'] else 'empty')
                    if status not in ('valid','empty','excluded'):raise ValueError('Unknown preview trial status')
                    valid+=status=='valid';empty+=status=='empty';excluded+=status=='excluded'
                    database.execute('UPDATE preview_trials SET status=?,result_json=? WHERE run_id=? AND trial_id=?',
                        (status,canonical_json(row).decode(),run_id,row['trial_id']))
                status='completed';preview_id=result['metadata']['preview_id']
            else:status='cancelled' if cancelled else 'failed'
            database.execute('UPDATE preview_runs SET finished_at=?,status=?,error=?,preview_id=?,valid=?,empty=?,excluded=? WHERE run_id=?',
                (datetime.now(timezone.utc).isoformat(),status,error,preview_id,valid,empty,excluded,run_id))

    def recent(self):
        with self.connect() as database:
            return [dict(row) for row in database.execute('SELECT run_id,created_at,status,planned,valid,empty,excluded,error FROM preview_runs ORDER BY created_at DESC LIMIT 100')]

    def detail(self,run_id):
        with self.connect() as database:
            run=database.execute('SELECT * FROM preview_runs WHERE run_id=?',(run_id,)).fetchone()
            if run is None:raise ValueError('Unknown preview attempt')
            trials=[{**json.loads(row['plan_json']),'recorded_status':row['status'],
                **(json.loads(row['result_json']) if row['result_json'] else {})} for row in
                database.execute('SELECT * FROM preview_trials WHERE run_id=? ORDER BY rowid',(run_id,))]
            return dict(run),trials
