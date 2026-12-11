"""Registered serial typed-parameter extraction plans and retained exact snapshots."""
from contextlib import contextmanager
from dataclasses import replace,asdict
from pathlib import Path
import itertools,json,sqlite3,uuid,math,time
from .batch import BatchStore,now
from .bridge import terminal_identity,terminal_mailbox,submit,resume_submission
from .probing import observe_request,verify_configuration_location
from .library import LibraryStore
from .configurations import ConfiguredExtractionRequest,IndicatorConfiguration,BufferDefinition
from .input_metadata import ParameterPlan
from .graph_family import GraphFamily
from .domain import canonical_json,digest
from .storage import load_bundle


class ExtractionStore:
    def __init__(self,path,library):self.path=Path(path);self.library=Path(library)
    @contextmanager
    def db(self):
        self.path.parent.mkdir(parents=True,exist_ok=True);db=sqlite3.connect(self.path,timeout=10);db.row_factory=sqlite3.Row
        try:
            schema=db.execute('PRAGMA user_version').fetchone()[0]
            if schema not in (0,1):raise ValueError('Unsupported extraction-plan schema')
            if schema==0:db.executescript('''CREATE TABLE plans(id TEXT PRIMARY KEY,created TEXT,status TEXT,request TEXT,error TEXT);
            CREATE TABLE jobs(plan TEXT,ordinal INTEGER,task_id TEXT,spec TEXT,status TEXT,job_id TEXT,path TEXT,error TEXT,PRIMARY KEY(plan,ordinal));
            CREATE TABLE snapshots(task_id TEXT PRIMARY KEY,path TEXT,dataset_id TEXT);
            CREATE TABLE events(id INTEGER PRIMARY KEY,plan TEXT,ordinal INTEGER,event TEXT,detail TEXT,created TEXT);PRAGMA user_version=1;''')
            with db:yield db
        finally:db.close()
    @staticmethod
    def event(db,plan,ordinal,event,detail=''):db.execute('INSERT INTO events(plan,ordinal,event,detail,created) VALUES(?,?,?,?,?)',(plan,ordinal,event,detail,now()))
    def jobs(self,plan):
        with self.db() as db:return [dict(r) for r in db.execute('SELECT * FROM jobs WHERE plan=? ORDER BY ordinal',(plan,))]
    def recent(self):
        with self.db() as db:return [dict(r) for r in db.execute('SELECT * FROM plans ORDER BY created DESC LIMIT 100')]
    def plan(self,parameter_plan,data_path,reference,buffers,symbols,timeframes,start,stop,*,warmup_rows=100,budget=100,reuse_snapshots=False,buffer_declaration='',_pending_verification=False):
        plan_id=uuid.uuid4().hex;data_path=Path(data_path).resolve()
        settings={'parameter_plan':parameter_plan.to_dict(),'data_path':str(data_path),'reference_source_id':reference['source_id'],
            'reference_terminal_id':reference['provenance']['terminal_id'],'synthetic_reference':reference['synthetic'],'buffers':[asdict(b) for b in buffers],
            'symbols':list(symbols),'timeframes':list(timeframes),'start':start,'stop':stop,'warmup_rows':warmup_rows,'budget':budget,
            'reuse_snapshots':reuse_snapshots,'buffer_declaration':buffer_declaration,
            'snapshot_policy':'Explicit retained exact-request snapshot reuse, not current broker freshness; feed identity is bound to the reference source'}
        with self.db() as db:db.execute('INSERT INTO plans VALUES(?,?,?,?,NULL)',(plan_id,now(),'planning',canonical_json(settings).decode()))
        try:
            if not isinstance(parameter_plan,(ParameterPlan,GraphFamily)) or type(budget) is not int or not 1<=budget<=10000:raise ValueError('Declare a valid parameter plan and 1-10000 extraction budget')
            if type(reuse_snapshots) is not bool or not isinstance(buffer_declaration,str) or not buffer_declaration.strip():raise ValueError('Explicitly declare invariant buffer roles/shift/availability across the chosen parameters')
            if terminal_identity(data_path)!=settings['reference_terminal_id']:raise ValueError('Reference belongs to another terminal')
            if not symbols or not timeframes or any(not isinstance(b,BufferDefinition) or b.configuration_id!=parameter_plan.configuration.configuration_id for b in buffers):raise ValueError('Choose symbols/timeframes and the base configuration buffer profile')
            if isinstance(parameter_plan,GraphFamily):parameter_plan.verify_reference(reference)
            estimate=parameter_plan.estimate()['planned_configurations']*len(symbols)*len(timeframes)
            if estimate>budget:raise ValueError(f'Cartesian extraction count {estimate} exceeds budget {budget}')
            rows=[];registered_bytes=0;store=LibraryStore(self.library)
            for config in parameter_plan.configurations():
                verify_configuration_location(store,config,data_path)
                for symbol,tf in itertools.product(symbols,timeframes):
                    selected=tuple(replace(b,configuration_id=config.configuration_id) for b in buffers)
                    request=ConfiguredExtractionRequest('0'*32,terminal_identity(data_path),symbol,tf,start,stop,config,selected,warmup_rows)
                    spec={'engine':'parameter-extraction.v1','terminal_data':str(data_path),'feed_source_id':reference['source_id'],'synthetic_reference':reference['synthetic'],'request':request.to_dict()}
                    encoded=canonical_json(spec);registered_bytes+=len(encoded)
                    if registered_bytes>32*1024**2:raise ValueError('Extraction request registry exceeds the explicit 32 MiB plan budget')
                    key=digest(encoded);rows.append((plan_id,len(rows),key,encoded.decode(),'planned',None,None,None))
            with self.db() as db:db.executemany('INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?)',rows);db.execute('UPDATE plans SET status=? WHERE id=?',('recovering' if _pending_verification else 'ready',plan_id));self.event(db,plan_id,None,'planned',str(len(rows)))
            return plan_id
        except Exception as error:
            with self.db() as db:db.execute("UPDATE plans SET status='rejected',error=? WHERE id=?",(str(error),plan_id));self.event(db,plan_id,None,'planning_rejected',str(error))
            raise
    @staticmethod
    def request(spec,job_id):
        row=dict(spec['request']);row['job_id']=job_id;row['configuration']=IndicatorConfiguration.from_dict(row['configuration']);row['buffers']=tuple(BufferDefinition(**{**b,'sentinels':tuple(b['sentinels'])}) for b in row['buffers'])
        return ConfiguredExtractionRequest(**row)
    @staticmethod
    def validate_snapshot(path,spec):
        data=load_bundle(Path(path));m=data.manifest;r=spec['request'];indicator=m['indicator'];provenance=m['provenance']
        if m['source_id']!=spec['feed_source_id'] or m['synthetic']!=spec['synthetic_reference'] or provenance['terminal_id']!=r['terminal_id']:raise ValueError('Extraction returned a different feed/terminal identity')
        if m['symbol']!=r['symbol'] or m['timeframe']!=r['timeframe'] or indicator.get('configuration_id')!=IndicatorConfiguration.from_dict(r['configuration']).configuration_id:raise ValueError('Extraction settings identity mismatch')
        if provenance['requested_start']!=r['start'] or provenance['requested_stop']!=r['stop'] or m['warmup_rows']!=r['warmup_rows']:raise ValueError('Extraction range/warmup mismatch')
        if canonical_json(indicator['buffers'])!=canonical_json(r['buffers']):raise ValueError('Extraction buffer declarations mismatch')
        if data.bars.bar_open_timestamp.min()<r['start'] or data.bars.bar_open_timestamp.max()>r['stop']:raise ValueError('Extraction lies outside requested source-clock range')
        return data
    def run(self,plan_id,*,cancelled=lambda:False,progress=lambda done,total:None,observe=observe_request,publish=resume_submission,observation_seconds=5,continuous=True,maximum_observation_seconds=75):
        if type(continuous) is not bool or type(observation_seconds) not in (int,float) or not math.isfinite(observation_seconds) or not 0<observation_seconds<=30 or type(maximum_observation_seconds) not in (int,float) or not math.isfinite(maximum_observation_seconds) or maximum_observation_seconds<observation_seconds:raise ValueError('Declare positive bounded observation intervals and an overall observation budget')
        with BatchStore(self.path,self.path).runner_lock():
            with self.db() as db:
                plan=db.execute('SELECT * FROM plans WHERE id=?',(plan_id,)).fetchone()
                if plan is None or plan['status'] not in ('ready','running','paused','waiting','completed'):raise ValueError('Choose an accepted extraction plan')
                settings=json.loads(plan['request']);db.execute("UPDATE plans SET status='running' WHERE id=?",(plan_id,));self.event(db,plan_id,None,'run_or_resume')
            jobs=self.jobs(plan_id)
            for i,job in enumerate(jobs):
                if cancelled():
                    with self.db() as db:db.execute("UPDATE plans SET status='paused' WHERE id=?",(plan_id,))
                    return
                if job['status'] in ('completed','cached','failed','cancelled'):progress(i+1,len(jobs));continue
                spec=json.loads(job['spec']);ordinal=job['ordinal'];root=terminal_mailbox(Path(spec['terminal_data']))
                try:
                    verify_configuration_location(LibraryStore(self.library),self.request(spec,'0'*32).configuration,Path(spec['terminal_data']))
                    with self.db() as db:snapshot=db.execute('SELECT * FROM snapshots WHERE task_id=?',(job['task_id'],)).fetchone()
                    if snapshot and settings['reuse_snapshots'] and not job['job_id']:
                        try:
                            data=self.validate_snapshot(snapshot['path'],spec)
                            if data.dataset_id!=snapshot['dataset_id']:raise ValueError('Snapshot bytes changed')
                        except Exception as error:
                            with self.db() as db:db.execute('DELETE FROM snapshots WHERE task_id=?',(job['task_id'],));self.event(db,plan_id,ordinal,'invalid_snapshot',str(error))
                        else:
                            with self.db() as db:db.execute("UPDATE jobs SET status='cached',path=? WHERE plan=? AND ordinal=?",(snapshot['path'],plan_id,ordinal));self.event(db,plan_id,ordinal,'retained_snapshot_reused')
                            progress(i+1,len(jobs));continue
                    job_id=job['job_id'] or uuid.uuid4().hex;folder=root/'jobs'/job_id;request=self.request(spec,job_id)
                    if not job['job_id']:
                        with self.db() as db:db.execute("UPDATE jobs SET status='allocated',job_id=?,path=? WHERE plan=? AND ordinal=?",(job_id,str(folder),plan_id,ordinal));self.event(db,plan_id,ordinal,'attempt_allocated',job_id)
                    publish(root,request)
                    # Stop observing at a bounded timeout; do not cancel/restart MT5
                    # merely because the desktop requests a pause or loses observation.
                    deadline=time.monotonic()+maximum_observation_seconds
                    while True:
                        state=observe(root,job_id,min(observation_seconds,max(.01,deadline-time.monotonic())),cancelled=lambda:False)
                        if state['state'] in ('complete','failed','cancelled') or not continuous or cancelled() or time.monotonic()>=deadline:break
                        with self.db() as db:db.execute("UPDATE jobs SET status='observing' WHERE plan=? AND ordinal=?",(plan_id,ordinal));self.event(db,plan_id,ordinal,'still_observing',job_id)
                        progress(i,len(jobs))
                    status=state['state']
                    if status=='complete':
                        data=self.validate_snapshot(folder,spec)
                        if data.manifest['job_id']!=job_id:raise ValueError('Completed native output belongs to a different attempt')
                        with self.db() as db:db.execute('INSERT OR REPLACE INTO snapshots VALUES(?,?,?)',(job['task_id'],str(folder),data.dataset_id));db.execute("UPDATE jobs SET status='completed',error=NULL WHERE plan=? AND ordinal=?",(plan_id,ordinal));self.event(db,plan_id,ordinal,'completed',data.dataset_id)
                    elif status in ('failed','cancelled'):
                        with self.db() as db:db.execute('UPDATE jobs SET status=?,error=? WHERE plan=? AND ordinal=?',(status,state.get('detail',''),plan_id,ordinal));self.event(db,plan_id,ordinal,status,state.get('detail',''))
                    else:
                        with self.db() as db:db.execute("UPDATE jobs SET status='observing' WHERE plan=? AND ordinal=?",(plan_id,ordinal));db.execute("UPDATE plans SET status='waiting' WHERE id=?",(plan_id,));self.event(db,plan_id,ordinal,'observation_timeout',job_id)
                        return
                except Exception as error:
                    # A published or partially prepared job remains the same attempt.
                    with self.db() as db:db.execute("UPDATE jobs SET status='waiting',error=? WHERE plan=? AND ordinal=?",(str(error),plan_id,ordinal));db.execute("UPDATE plans SET status='waiting',error=? WHERE id=?",(str(error),plan_id));self.event(db,plan_id,ordinal,'waiting_error',str(error))
                    return
                progress(i+1,len(jobs))
            with self.db() as db:db.execute("UPDATE plans SET status='completed',error=NULL WHERE id=?",(plan_id,));self.event(db,plan_id,None,'completed')
