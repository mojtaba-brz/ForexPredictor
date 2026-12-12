"""Bounded, serial discovery batches with durable plans and verified derived reuse."""
from contextlib import contextmanager
from datetime import datetime,timezone
from pathlib import Path
from importlib.metadata import version
import hashlib,io,itertools,json,math,os,sqlite3,uuid,time,re
import pandas as pd
from .domain import canonical_json,digest
from .storage import Dataset
from .validation import open_research_bundle
from .targets import TargetPolicy
from .research import direction_results
from .resource_limits import ExecutionLimits

MAX_PLAN_BYTES=32*1024**2
MAX_ARCHIVED_TARGET_BYTES=256*1024**2


def now():return datetime.now(timezone.utc).isoformat()


def validate_discovery_scope(fraction,stop):
    if stop is None:
        if type(fraction) not in (int,float) or not math.isfinite(fraction) or not 0<fraction<1:raise ValueError('Declare a proper discovery fraction')
    elif type(stop) is not int or stop<=0 or fraction is not None:raise ValueError('Choose either a discovery fraction or an explicit source-clock discovery end')


def engine_identity():
    return digest(b''.join((Path(__file__).parent/name).read_bytes() for name in ['batch.py','research.py','targets.py','storage.py','timing.py','domain.py','alignment.py','array_cache.py','features.py','signals.py']))


def compile_rule(rule,configuration,columns,buffer):
    from .features import compile_expression,FeatureDefinition
    from .signals import SignalDefinition
    if not isinstance(rule,dict) or set(rule)!={'feature','long','short','mode','conflict_policy'}:raise ValueError('Declare feature, long, short, mode and conflict policy for each rule variant')
    nodes=[]
    for key in ['feature','long','short']:
        text=rule[key]
        if not isinstance(text,str) or len(text)>4096:raise ValueError('Rule expressions must be bounded text')
        nodes.append(compile_expression(re.sub(r'\bBUFFER\b',buffer,text),set(columns)))
    feature=FeatureDefinition.from_expression(configuration,nodes[0]);signal=SignalDefinition.from_expressions(configuration,*nodes[1:],rule['mode'],rule['conflict_policy'])
    return {'feature':feature.to_dict(),'signal':signal.to_dict()}


class BatchStore:
    def __init__(self,path,locks):self.path=Path(path);self.locks=Path(locks)
    @contextmanager
    def db(self):
        self.path.parent.mkdir(parents=True,exist_ok=True);db=sqlite3.connect(self.path,timeout=10);db.row_factory=sqlite3.Row
        try:
            schema=db.execute('PRAGMA user_version').fetchone()[0]
            if schema not in (0,1):raise ValueError('Unsupported batch schema')
            if schema==0:
                db.executescript('''CREATE TABLE IF NOT EXISTS batches(id TEXT PRIMARY KEY,created TEXT,status TEXT,request TEXT,error TEXT);
                CREATE TABLE IF NOT EXISTS jobs(batch TEXT,ordinal INTEGER,task_id TEXT,spec TEXT,status TEXT,error TEXT,path TEXT,elapsed REAL,PRIMARY KEY(batch,ordinal));
                CREATE TABLE IF NOT EXISTS cache(task_id TEXT PRIMARY KEY,path TEXT);
                CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,batch TEXT,ordinal INTEGER,event TEXT,detail TEXT,created TEXT);
                PRAGMA user_version=1;''')
            with db:yield db
        finally:db.close()
    @staticmethod
    def event(db,batch,ordinal,event,detail=''):db.execute('INSERT INTO events(batch,ordinal,event,detail,created) VALUES(?,?,?,?,?)',(batch,ordinal,event,detail,now()))
    def recent(self):
        # Windows clock resolution can give consecutive registrations the same
        # timestamp. Preserve registration order rather than SQLite scan order.
        with self.db() as db:return [dict(r) for r in db.execute('SELECT * FROM batches ORDER BY created DESC,rowid DESC LIMIT 100')]
    def jobs(self,batch):
        with self.db() as db:return [dict(r) for r in db.execute('SELECT * FROM jobs WHERE batch=? ORDER BY ordinal',(batch,))]
    def plan(self,paths,horizons,*,budget=100,discovery_fraction=.6,targets=('close',),neutral_modes=('three_way',),rules=(),batch_id=None,execution=None,discovery_end=None):
        # A caller may persist an ID before registration to make cross-stage
        # recovery idempotent. The OS lock proves an interrupted planner stopped.
        with self.runner_lock():
            return self._plan(paths,horizons,budget=budget,discovery_fraction=discovery_fraction,targets=targets,neutral_modes=neutral_modes,rules=rules,batch_id=batch_id,execution=execution,discovery_end=discovery_end)
    def _plan(self,paths,horizons,*,budget,discovery_fraction,targets,neutral_modes,rules,batch_id,execution,discovery_end,_pending_verification=False):
        batch=batch_id if batch_id is not None else uuid.uuid4().hex
        if not isinstance(batch,str) or not re.fullmatch('[a-f0-9]{32}',batch):raise ValueError('Batch registration ID must be 32 lowercase hex characters')
        request={'paths':[str(Path(p).resolve()) for p in paths],'horizons':list(horizons),'budget':budget,'discovery_fraction':discovery_fraction,'targets':list(targets),'neutral_modes':list(neutral_modes),'rules':list(rules)}
        request['execution']=ExecutionLimits().to_dict() if execution is None else execution
        request['discovery_end']=discovery_end
        encoded=canonical_json(request).decode()
        with self.db() as db:
            previous=db.execute('SELECT * FROM batches WHERE id=?',(batch,)).fetchone()
            if previous:
                if previous['request']!=encoded:raise ValueError('Batch registration ID already binds different settings')
                if previous['status']=='rejected':raise ValueError('Previously rejected batch registration: '+previous['error'])
                if previous['status']!='planning':return batch
                if db.execute('SELECT COUNT(*) FROM jobs WHERE batch=?',(batch,)).fetchone()[0]:raise ValueError('Interrupted batch registration has inconsistent job rows')
                self.event(db,batch,None,'registration_resumed_after_runner_release')
            else:db.execute('INSERT INTO batches VALUES(?,?,?,?,NULL)',(batch,now(),'planning',encoded))
        try:
            ExecutionLimits.from_dict(request['execution'])
            if type(budget) is not int or not 1<=budget<=10000:raise ValueError('Declare a 1-10000 job budget')
            validate_discovery_scope(discovery_fraction,discovery_end)
            if not paths or not horizons or any(type(h) is not int or h<=0 for h in horizons) or len(set(horizons))!=len(horizons):raise ValueError('Select saved datasets and unique positive actual-bar horizons')
            if not targets or set(targets)-{'close','body'} or not neutral_modes or set(neutral_modes)-{'three_way','conditional_binary'}:raise ValueError('Declare supported target and neutral axes')
            if len(rules)>64:raise ValueError('At most 64 rule variants per batch')
            if any(not isinstance(rule,dict) or set(rule)!={'feature','long','short','mode','conflict_policy'} for rule in rules):raise ValueError('Each rule variant needs complete feature/signal settings')
            rule_axis=list(rules) if rules else [None]
            lower=len(paths)*len(horizons)*len(targets)*len(neutral_modes)*len(rule_axis)
            if lower>budget:raise ValueError(f'At least {lower} jobs exceed budget {budget}')
            # Reads honor final-period protection before planning any study inputs.
            sources=[];total=0
            for path in request['paths']:
                data=open_research_bundle(Path(path),self.locks,reason='batch discovery planning')
                total+=len(data.buffer_columns)*len(horizons)*len(targets)*len(neutral_modes)*len(rule_axis)
                if total>budget:raise ValueError(f'Cartesian product {total} exceeds budget {budget}')
                if discovery_end is not None and not int(data.bars.decision_timestamp.iloc[0])<=discovery_end<=int(data.bars.decision_timestamp.iloc[-1]):raise ValueError('Discovery end lies outside the available safe research grid')
                count=int(data.bars.decision_timestamp.le(discovery_end).sum()) if discovery_end is not None else math.floor(len(data.bars)*discovery_fraction)
                sources.append((path,{'dataset_id':data.dataset_id,'configuration_id':data.configuration_id,'manifest_sha256':digest(canonical_json(data.manifest)),'buffers':list(data.buffer_columns),'columns':list(data.bars.columns),'discovery_rows':count}))
                del data
            engine=engine_identity()
            dependencies={n:version(n) for n in ('numpy','pandas')}
            jobs=[];registered_bytes=0
            for path,data in sources:
                compiled={}
                for column,h,target,neutral,rule in itertools.product(data['buffers'],horizons,targets,neutral_modes,rule_axis):
                    spec={'engine':'batch-direction.v1','dataset_id':data['dataset_id'],'configuration_id':data['configuration_id'],
                        'manifest_sha256':data['manifest_sha256'],'engine_sha256':engine,'buffer_column':column,'horizon':h,'target':target,'neutral_mode':neutral,
                        'discovery_rows':data['discovery_rows'],'libraries':dependencies}
                    if spec['discovery_rows']<2:raise ValueError('Discovery prefix needs at least two actual rows')
                    if rule is not None:
                        rule_key=(column,canonical_json(rule))
                        if rule_key not in compiled:compiled[rule_key]=compile_rule(rule,data['configuration_id'],data['columns'],column)
                        spec['rule']=compiled[rule_key]
                    key=digest(canonical_json(spec));encoded_job=canonical_json({**spec,'path':path})
                    registered_bytes+=len(encoded_job)
                    if registered_bytes>MAX_PLAN_BYTES:raise ValueError('Serialized batch jobs exceed the 32 MiB registration budget; narrow the family explicitly')
                    jobs.append((batch,len(jobs),key,encoded_job.decode(),'planned',None,None,None))
            with self.db() as db:
                db.executemany('INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?)',jobs);db.execute('UPDATE batches SET status=? WHERE id=?',('recovering' if _pending_verification else 'ready',batch));self.event(db,batch,None,'planned',json.dumps({'jobs':len(jobs),'registered_job_bytes':registered_bytes,'byte_limit':MAX_PLAN_BYTES}))
            return batch
        except Exception as error:
            with self.db() as db:db.execute('UPDATE batches SET status=?,error=? WHERE id=?',('rejected',str(error),batch));self.event(db,batch,None,'planning_rejected',str(error))
            raise
    @contextmanager
    def runner_lock(self):
        self.path.parent.mkdir(parents=True,exist_ok=True);file=(self.path.parent/(self.path.name+'.runner')).open('a+b')
        if file.tell()==0:file.write(b'0');file.flush()
        file.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(file.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:file.close();raise ValueError('Another batch runner is active; wait for its current operation')
        try:yield
        finally:
            file.seek(0)
            if os.name=='nt':msvcrt.locking(file.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(file.fileno(),fcntl.LOCK_UN)
            file.close()
    def load(self,path,task_id,*,include_targets=False,include_identity=False):
        folder=Path(path);marker_bytes=(folder/'COMPLETE').read_bytes();marker=json.loads(marker_bytes)
        if marker['task_id']!=task_id or set(marker['members']) not in ({'summary.parquet','targets.parquet','result.json'},{'summary.parquet','targets.parquet','result.json','traces.parquet'}):raise ValueError('Batch artifact identity mismatch')
        selected={'summary.parquet','result.json'} | ({'targets.parquet'} if include_targets else set())
        verified={}
        for name,sha in marker['members'].items():
            member=folder/name
            if member.is_symlink():raise ValueError('Batch artifact checksum mismatch')
            if include_targets and name=='targets.parquet' and member.stat().st_size>MAX_ARCHIVED_TARGET_BYTES:
                raise ValueError('Archived target artifact exceeds the viewing budget')
            if name in selected:
                if name=='targets.parquet':
                    with member.open('rb') as stream:content=stream.read(MAX_ARCHIVED_TARGET_BYTES+1)
                    if len(content)>MAX_ARCHIVED_TARGET_BYTES:raise ValueError('Archived target artifact exceeds the viewing budget')
                else:content=member.read_bytes()
                if digest(content)!=sha:raise ValueError('Batch artifact checksum mismatch')
                verified[name]=content
            else:
                checksum=hashlib.sha256()
                with member.open('rb') as stream:
                    for chunk in iter(lambda:stream.read(1024**2),b''):checksum.update(chunk)
                if checksum.hexdigest()!=sha:raise ValueError('Batch artifact checksum mismatch')
        metadata=json.loads(verified['result.json'])
        if digest(canonical_json({k:v for k,v in metadata['task_spec'].items() if k!='path'}))!=task_id:raise ValueError('Batch result specification mismatch')
        if bool(metadata['task_spec'].get('rule'))!=('traces.parquet' in marker['members']):raise ValueError('Batch rule trace member mismatch')
        summary=pd.read_parquet(io.BytesIO(verified['summary.parquet']))
        result=(summary,metadata)
        if include_targets:
            import pyarrow as pa
            import pyarrow.parquet as pq
            parquet=pq.ParquetFile(io.BytesIO(verified['targets.parquet']))
            info=parquet.metadata;schema=parquet.schema_arrow
            if info.num_rows>100000 or info.num_rows*info.num_columns>3000000:
                raise ValueError('Archived target table exceeds the viewing budget')
            if len(set(schema.names))!=len(schema.names) or any(not (pa.types.is_integer(f.type) or
                    pa.types.is_floating(f.type) or pa.types.is_boolean(f.type) or pa.types.is_null(f.type)) for f in schema):
                raise ValueError('Archived target table has unsupported field types')
            result+= (pd.read_parquet(io.BytesIO(verified['targets.parquet'])),)
        if include_identity:result+= (folder.name+':'+digest(marker_bytes),)
        return result
    def run(self,batch,*,cancelled=lambda:False,progress=lambda done,total:None):
        with self.runner_lock():
            from .cpu_pool import guard_previous_workers
            guard_previous_workers(self)
            with self.db() as db:
                row=db.execute('SELECT * FROM batches WHERE id=?',(batch,)).fetchone()
                if row is None or row['status'] not in ('ready','running','paused','completed'):raise ValueError('Choose an accepted batch plan')
                # Acquiring the OS lock proves no previous runner still owns work.
                for interrupted in db.execute("SELECT ordinal FROM jobs WHERE batch=? AND status='running'",(batch,)).fetchall():self.event(db,batch,interrupted['ordinal'],'recovered_after_runner_release')
                db.execute("UPDATE jobs SET status='planned' WHERE batch=? AND status='running'",(batch,));db.execute("UPDATE batches SET status='running',error=NULL WHERE id=?",(batch,));self.event(db,batch,None,'run_or_resume')
            from .array_cache import ArrayCache
            arrays_cache=ArrayCache(self.path.parent/'array_cache')
            current_dependencies={n:version(n) for n in ('numpy','pandas')}
            requested_horizons=json.loads(row['request'])['horizons']
            jobs=self.jobs(batch)
            limits=ExecutionLimits.from_dict(json.loads(row['request']).get('execution'))
            if limits.mode=='process':
                from .cpu_pool import run_process_jobs
                return run_process_jobs(self,batch,jobs,requested_horizons,limits,cancelled=cancelled,progress=progress)
            for i,job in enumerate(jobs):
                if cancelled():
                    with self.db() as db:db.execute("UPDATE batches SET status='paused' WHERE id=?",(batch,));self.event(db,batch,None,'paused')
                    return
                if job['status'] in ('completed','cached','failed'):progress(i+1,len(jobs));continue
                outcome=self.execute_job(batch,job,requested_horizons,arrays_cache,current_dependencies,cancelled=cancelled)
                if outcome=='paused':
                    with self.db() as db:db.execute("UPDATE batches SET status='paused' WHERE id=?",(batch,))
                    return
                progress(i+1,len(jobs))
            with self.db() as db:db.execute("UPDATE batches SET status='completed' WHERE id=?",(batch,));self.event(db,batch,None,'completed')

    def execute_job(self,batch,job,requested_horizons,arrays_cache,current_dependencies,*,cancelled=lambda:False):
        started=time.perf_counter();ordinal=job['ordinal'];task=job['task_id'];spec=json.loads(job['spec'])
        with self.db() as db:db.execute("UPDATE jobs SET status='running',error=NULL WHERE batch=? AND ordinal=?",(batch,ordinal));self.event(db,batch,ordinal,'started')
        try:
            current_engine=engine_identity()
            if spec['engine_sha256']!=current_engine or spec['libraries']!=current_dependencies:raise ValueError('Analysis engine or dependency version changed; replan explicitly')
            data=open_research_bundle(Path(spec['path']),self.locks,reason='batch discovery execution')
            if data.dataset_id!=spec['dataset_id'] or digest(canonical_json(data.manifest))!=spec['manifest_sha256']:raise ValueError('Source identity or protected research scope changed; replan explicitly')
            with self.db() as db:cached=db.execute('SELECT path FROM cache WHERE task_id=?',(task,)).fetchone()
            destination=None
            if cached:
                try:self.load(cached['path'],task);destination=Path(cached['path'])
                except Exception as error:
                    with self.db() as db:db.execute('DELETE FROM cache WHERE task_id=?',(task,));self.event(db,batch,ordinal,'invalid_cache',str(error))
            status='cached' if destination else 'completed'
            if destination is None:
                n=spec['discovery_rows'];identity=digest(canonical_json({'source':data.dataset_id,'discovery_rows':n}))
                prefix=Dataset(data.bars.iloc[:n].copy(),data.manifest,{'rows':n,'synthetic':data.manifest['synthetic']},identity)
                if n>100000 or n*30>3000000:raise ValueError('Discovery job exceeds the explicit row/cell limit')
                bars=arrays_cache.features(prefix,cancelled=cancelled)
                with self.db() as db:self.event(db,batch,ordinal,'feature_arrays_'+arrays_cache.last_event)
                policy=TargetPolicy(0,spec['neutral_mode']);prepared=arrays_cache.targets(bars,requested_horizons,policy,data.manifest,cancelled=cancelled)
                with self.db() as db:self.event(db,batch,ordinal,'target_arrays_'+arrays_cache.last_event)
                signals=None
                if spec.get('rule'):
                    from .features import FeatureDefinition
                    from .signals import SignalDefinition
                    feature=FeatureDefinition.from_dict(spec['rule']['feature']);signal=SignalDefinition.from_dict(spec['rule']['signal'])
                    trace,signal_summary=arrays_cache.signals(prefix,feature,signal,cancelled=cancelled)
                    signals=(trace,{**signal_summary,'feature_definition':feature.to_dict(),'signal_definition':signal.to_dict()})
                    with self.db() as db:self.event(db,batch,ordinal,'signal_arrays_'+arrays_cache.last_event)
                summary,arrays,metadata=direction_results(prefix,[spec['horizon']],policy,target=spec['target'],buffer_column=spec['buffer_column'],signals=signals,cancelled=cancelled,_prepared=(bars,prepared))
                metadata.update(batch_scope='Discovery prefix only; targets end within this prefix',task_spec=spec,source_manifest=data.manifest,inference='Descriptive discovery screening; no tests passed or multiplicity eliminated by this batch')
                destination=self.path.parent/'batch_results'/(task+'-'+uuid.uuid4().hex);staging=destination.with_suffix('.tmp');staging.mkdir(parents=True)
                summary.to_parquet(staging/'summary.parquet',index=False);arrays.to_parquet(staging/'targets.parquet',index=False);(staging/'result.json').write_bytes(canonical_json(metadata))
                names=['summary.parquet','targets.parquet','result.json']
                if signals is not None:signals[0].to_parquet(staging/'traces.parquet',index=False);names.append('traces.parquet')
                (staging/'COMPLETE').write_bytes(canonical_json({'task_id':task,'members':{n:digest((staging/n).read_bytes()) for n in names}}));os.replace(staging,destination)
                with self.db() as db:db.execute('INSERT OR REPLACE INTO cache VALUES(?,?)',(task,str(destination)))
            with self.db() as db:db.execute('UPDATE jobs SET status=?,path=?,elapsed=? WHERE batch=? AND ordinal=?',(status,str(destination),time.perf_counter()-started,batch,ordinal));self.event(db,batch,ordinal,status)
        except Exception as error:
            paused=cancelled()
            detail=type(error).__name__+': '+str(error)
            with self.db() as db:
                db.execute('UPDATE jobs SET status=?,error=?,elapsed=? WHERE batch=? AND ordinal=?',('planned' if paused else 'failed',detail,time.perf_counter()-started,batch,ordinal));self.event(db,batch,ordinal,'cancelled_attempt' if paused else 'failed',detail)
            if paused:return 'paused'
            return 'failed'
        return status
