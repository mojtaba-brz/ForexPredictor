"""Durable extraction-to-discovery orchestration; never opens final validation."""
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path
import itertools,json,math,sqlite3,uuid,re

from .batch import BatchStore,compile_rule,engine_identity,now,MAX_PLAN_BYTES,validate_discovery_scope
from .domain import canonical_json,digest
from .storage import COLUMNS
from .resource_limits import ExecutionLimits


class WorkflowStore:
    def __init__(self,path,extractions,batches):
        self.path=Path(path);self.extractions=extractions;self.batches=batches

    @contextmanager
    def db(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        db=sqlite3.connect(self.path,timeout=10);db.row_factory=sqlite3.Row
        try:
            schema=db.execute('PRAGMA user_version').fetchone()[0]
            if schema not in (0,1):raise ValueError('Unsupported workflow schema')
            if schema==0:db.executescript('''
                CREATE TABLE workflows(id TEXT PRIMARY KEY,created TEXT,status TEXT,request TEXT,discovery_id TEXT,error TEXT);
                CREATE TABLE trials(workflow TEXT,ordinal INTEGER,extraction_ordinal INTEGER,spec TEXT,PRIMARY KEY(workflow,ordinal));
                CREATE TABLE events(id INTEGER PRIMARY KEY,workflow TEXT,event TEXT,detail TEXT,created TEXT);
                PRAGMA user_version=1;''')
            with db:yield db
        finally:db.close()

    @staticmethod
    def event(db,workflow,event,detail=''):
        db.execute('INSERT INTO events(workflow,event,detail,created) VALUES(?,?,?,?)',(workflow,event,detail,now()))

    def get(self,workflow):
        with self.db() as db:
            row=db.execute('SELECT * FROM workflows WHERE id=?',(workflow,)).fetchone()
            if row is None:raise ValueError('Unknown saved workflow')
            return dict(row)

    def recent(self):
        with self.db() as db:return [dict(r) for r in db.execute('SELECT * FROM workflows ORDER BY created DESC LIMIT 100')]

    def trials(self,workflow):
        with self.db() as db:return [dict(r) for r in db.execute('SELECT * FROM trials WHERE workflow=? ORDER BY ordinal',(workflow,))]

    def extraction_identity(self,plan):
        with self.extractions.db() as db:
            row=db.execute('SELECT * FROM plans WHERE id=?',(plan,)).fetchone()
            if row is None or row['status'] not in ('ready','running','paused','waiting','completed'):raise ValueError('Choose an accepted extraction plan')
        jobs=self.extractions.jobs(plan)
        if not jobs:raise ValueError('Extraction plan has no registered requests')
        identity=digest(canonical_json({'request':json.loads(row['request']),'jobs':[
            {'ordinal':r['ordinal'],'task_id':r['task_id'],'spec':json.loads(r['spec'])} for r in jobs]}))
        return identity,jobs

    def plan(self,extraction_id,horizons,*,budget=100,discovery_fraction=.6,targets=('close',),neutral_modes=('three_way',),rules=(),execution=None,discovery_end=None,workflow_id=None,owner_context=None):
        with BatchStore(self.path,self.path).runner_lock():
            return self._plan(extraction_id,horizons,budget=budget,discovery_fraction=discovery_fraction,targets=targets,neutral_modes=neutral_modes,rules=rules,execution=execution,discovery_end=discovery_end,workflow_id=workflow_id,owner_context=owner_context)
    def _plan(self,extraction_id,horizons,*,budget,discovery_fraction,targets,neutral_modes,rules,execution,discovery_end,workflow_id,owner_context,_pending_verification=False):
        workflow=workflow_id or uuid.uuid4().hex
        if not isinstance(workflow,str) or not re.fullmatch('[a-f0-9]{32}',workflow):raise ValueError('Invalid workflow registration ID')
        discovery_id=digest(canonical_json({'workflow':workflow,'stage':'discovery'}))[:32]
        options={'horizons':list(horizons),'budget':budget,'discovery_fraction':discovery_fraction,'targets':list(targets),'neutral_modes':list(neutral_modes),'rules':list(rules)}
        options['execution']=ExecutionLimits().to_dict() if execution is None else execution
        options['discovery_end']=discovery_end
        request={'schema_version':1,'extraction_id':extraction_id,'options':options,
            'extraction_registry':str(self.extractions.path.resolve()),'batch_registry':str(self.batches.path.resolve()),
            'locks':str(self.batches.locks.resolve()),'engine_sha256':engine_identity(),
            'workflow_sha256':digest(Path(__file__).read_bytes()),
            'libraries':{n:version(n) for n in ('numpy','pandas')},
            'scope':'Predeclared discovery only; every extraction must complete before analysis. No ranking, significance selection or final evaluation.','owner_context':owner_context}
        with self.db() as db:
            previous=db.execute('SELECT * FROM workflows WHERE id=?',(workflow,)).fetchone()
            if previous:
                old=json.loads(previous['request'])
                if any(old.get(k)!=v for k,v in request.items()):raise ValueError('Workflow registration ID already binds different settings')
                if previous['status']=='rejected':raise ValueError('Previously rejected workflow registration')
                if previous['status']!='planning':return workflow
                if db.execute('SELECT COUNT(*) FROM trials WHERE workflow=?',(workflow,)).fetchone()[0]:raise ValueError('Interrupted workflow registration has inconsistent trials')
                self.event(db,workflow,'registration_resumed_after_runner_release')
            else:db.execute('INSERT INTO workflows VALUES(?,?,?,?,?,NULL)',(workflow,now(),'planning',canonical_json(request).decode(),discovery_id))
        try:
            ExecutionLimits.from_dict(options['execution'])
            if type(budget) is not int or not 1<=budget<=10000:raise ValueError('Declare a 1-10000 discovery job budget')
            validate_discovery_scope(discovery_fraction,discovery_end)
            if owner_context is not None and (not isinstance(owner_context,dict) or set(owner_context)!={'campaign_id','stage_id'} or any(not isinstance(v,str) or not re.fullmatch('[a-f0-9]{32}',v) for v in owner_context.values())):raise ValueError('Invalid research-stage owner')
            if not horizons or any(type(h) is not int or h<=0 for h in horizons) or len(set(horizons))!=len(horizons):raise ValueError('Declare unique positive actual-bar horizons')
            if not targets or set(targets)-{'close','body'} or not neutral_modes or set(neutral_modes)-{'three_way','conditional_binary'}:raise ValueError('Unsupported discovery target or neutral policy')
            if len(rules)>64:raise ValueError('At most 64 rule variants per workflow')
            identity,jobs=self.extraction_identity(extraction_id);request['extraction_identity']=identity
            rule_axis=list(rules) if rules else [None]
            count=sum(len(json.loads(j['spec'])['request']['buffers']) for j in jobs)*len(horizons)*len(targets)*len(neutral_modes)*len(rule_axis)
            if count>budget:raise ValueError(f'Cartesian discovery count {count} exceeds budget {budget}')
            trials=[];registered_bytes=0
            for job in jobs:
                r=json.loads(job['spec'])['request'];configuration=self.extractions.request(json.loads(job['spec']),'0'*32).configuration.configuration_id
                columns=['buffer_'+str(b['index']) for b in r['buffers']];compiled={}
                for column,h,target,neutral,rule in itertools.product(columns,horizons,targets,neutral_modes,rule_axis):
                    spec={'configuration_id':configuration,'buffer_column':column,'horizon':h,'target':target,'neutral_mode':neutral}
                    if rule is not None:
                        rule_key=(column,canonical_json(rule))
                        if rule_key not in compiled:compiled[rule_key]=compile_rule(rule,configuration,COLUMNS[:-1]+columns,column)
                        spec['rule']=compiled[rule_key]
                    encoded=canonical_json(spec);registered_bytes+=len(encoded)
                    if registered_bytes>MAX_PLAN_BYTES:raise ValueError('Serialized workflow trials exceed the 32 MiB registration budget; narrow the family explicitly')
                    trials.append((workflow,len(trials),job['ordinal'],encoded.decode()))
            request['planned_extractions']=len(jobs);request['planned_discovery_jobs']=count
            request['registered_trial_bytes']=registered_bytes;request['trial_byte_limit']=MAX_PLAN_BYTES
            with self.db() as db:
                db.executemany('INSERT INTO trials VALUES(?,?,?,?)',trials)
                db.execute('UPDATE workflows SET status=?,request=? WHERE id=?',('recovering' if _pending_verification else 'ready',canonical_json(request).decode(),workflow));self.event(db,workflow,'planned',f'{len(jobs)} extractions; {count} discovery jobs')
            return workflow
        except Exception as error:
            with self.db() as db:db.execute("UPDATE workflows SET status='rejected',error=? WHERE id=?",(str(error),workflow));self.event(db,workflow,'planning_rejected',str(error))
            raise

    def checkpoint(self,workflow,status,event,detail=''):
        with self.db() as db:
            db.execute('UPDATE workflows SET status=?,error=? WHERE id=?',(status,detail or None,workflow));self.event(db,workflow,event,detail)

    def run(self,workflow,*,cancelled=lambda:False,progress=lambda done,total:None,owner_context=None,input_validator=None):
        with BatchStore(self.path,self.path).runner_lock():
            row=self.get(workflow)
            if row['status'] not in ('ready','running','paused','waiting','needs_attention','completed'):raise ValueError('Choose an accepted workflow plan')
            request=json.loads(row['request']);options=request['options']
            if request.get('owner_context')!=owner_context:raise ValueError('Run this owned workflow through its Research stages coordinator')
            try:
                for field,path in [('extraction_registry',self.extractions.path),('batch_registry',self.batches.path),('locks',self.batches.locks)]:
                    if request[field]!=str(path.resolve()):raise ValueError('Workflow registry or protection ledger changed; replan explicitly')
                identity,jobs=self.extraction_identity(request['extraction_id'])
                if identity!=request['extraction_identity']:raise ValueError('Registered extraction definitions changed; replan explicitly')
                if request['engine_sha256']!=engine_identity() or request['workflow_sha256']!=digest(Path(__file__).read_bytes()) or request['libraries']!={n:version(n) for n in ('numpy','pandas')}:raise ValueError('Discovery engine or dependencies changed; replan explicitly')
                if row['status']=='running':
                    with self.db() as db:self.event(db,workflow,'recovered_after_runner_release')
                self.checkpoint(workflow,'running','run_or_resume')
                total=request['planned_extractions']+request['planned_discovery_jobs']
                if cancelled():self.checkpoint(workflow,'paused','paused_before_extraction');return
                self.extractions.run(request['extraction_id'],cancelled=cancelled,progress=lambda done,_:progress(done,total))
                jobs=self.extractions.jobs(request['extraction_id'])
                if cancelled():self.checkpoint(workflow,'paused','paused_after_extraction_checkpoint');return
                if any(j['status'] in ('failed','cancelled') for j in jobs):
                    self.checkpoint(workflow,'needs_attention','extraction_failed','No discovery jobs executed: failed/cancelled extraction requests remain in the family. Replan explicitly to change scope.');return
                if any(j['status'] not in ('completed','cached') for j in jobs):
                    self.checkpoint(workflow,'waiting','waiting_for_same_native_attempt');return
                # Check every retained native snapshot before binding it to research.
                # Actual research reads below still enforce the protection ledger.
                for job in jobs:
                    data=self.extractions.validate_snapshot(job['path'],json.loads(job['spec']))
                    if job['job_id'] and data.manifest['job_id']!=job['job_id']:raise ValueError('Retained output belongs to a different native attempt')
                if input_validator is not None:input_validator(jobs)
                paths=[j['path'] for j in jobs]
                discovery=self.batches.plan(paths,batch_id=row['discovery_id'],**options)
                actual=self.batches.jobs(discovery);planned=self.trials(workflow)
                if len(actual)!=len(planned):raise ValueError('Discovery registration differs from the predeclared job count')
                for job,trial in zip(actual,planned):
                    spec=json.loads(job['spec']);expected=json.loads(trial['spec'])
                    if any(spec.get(k)!=v for k,v in expected.items()):raise ValueError('Discovery registration differs from the predeclared family')
                with self.db() as db:self.event(db,workflow,'discovery_bound',discovery)
                self.batches.run(discovery,cancelled=cancelled,progress=lambda done,_:progress(request['planned_extractions']+done,total))
                results=self.batches.jobs(discovery)
                if cancelled():self.checkpoint(workflow,'paused','paused_after_discovery_checkpoint');return
                if any(r['status'] not in ('completed','cached','failed') for r in results):self.checkpoint(workflow,'waiting','waiting_for_discovery');return
                failed=sum(r['status']=='failed' for r in results)
                self.checkpoint(workflow,'completed_with_failures' if failed else 'completed','discovery_finished',f'{failed} failed jobs retained' if failed else '')
            except Exception as error:
                self.checkpoint(workflow,'needs_attention','operation_error',str(error));raise
