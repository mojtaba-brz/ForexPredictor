"""Bounded private Windows workers; parent death kills children, leases guard recovery."""
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
from pathlib import Path
import json,os,subprocess,sys,uuid,hashlib
from .file_locks import owned_lock,LockBusy
from .resource_limits import WorkerJob,ExecutionLimits


def guard_previous_workers(store):
    with store.db() as db:row=db.execute("SELECT detail FROM events WHERE event='cpu_session' ORDER BY id DESC LIMIT 1").fetchone()
    if row is None:return
    state=json.loads(row['detail']);root=(store.path.parent/'cpu_sessions').resolve();folder=Path(state['directory']).resolve()
    if not folder.is_relative_to(root) or not 1<=state['workers']<=8:raise ValueError('Unsafe previous CPU session; inspect retained ownership records')
    for i in range(state['workers']):
        lease=folder/f'worker-{i}.lease'
        if lease.exists():
            try:
                with owned_lock(lease):pass
            except LockBusy:raise ValueError('A previous CPU worker still owns its lease; wait for its exit before resuming')


class Worker:
    def __init__(self,index,folder,limits,config,reader):
        # Windows venv redirectors can place each interpreter in a distinct
        # parent Job Object. Separate nested jobs support that hierarchy.
        job=WorkerJob(ExecutionLimits('process',1,limits.worker_memory_mib,limits.worker_memory_mib))
        self.index=index;self.log=(folder/f'worker-{index}.stderr.log').open('w',encoding='utf-8');self.process=None;self.handle=None;self.job_object=job;self.pid=None;self.resource_snapshot=None
        environment=dict(os.environ)
        for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):environment[key]='1'
        environment['PYTHONPATH']=str(Path(__file__).resolve().parents[1])+os.pathsep+environment.get('PYTHONPATH','')
        try:
            runtime=Path(sys.executable)
            if runtime.name.lower()=='pythonw.exe':
                runtime=runtime.with_name('python.exe')
                if not runtime.is_file():raise ValueError('A console Python executable is needed for hidden worker pipes')
            self.process=subprocess.Popen([str(runtime),'-m','indicator_lab.batch_worker'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.log,text=True,encoding='utf-8',bufsize=1,env=environment,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            bootstrap=reader.submit(self.read).result(timeout=30)
            if set(bootstrap)!={'bootstrap','pid'} or bootstrap['bootstrap'] is not True or type(bootstrap['pid']) is not int:raise ValueError('Invalid private CPU-worker bootstrap')
            self.pid=bootstrap['pid'];self.handle=job.assign(self.pid)  # venv redirector PID may differ; interpreter is gated
            self.send({**config,'lease':str((folder/f'worker-{index}.lease').resolve())})
            ready=reader.submit(self.read).result(timeout=30)
            if ready.get('ready') is not True or ready.get('pid')!=self.pid or ready.get('threads')!={'arrow_cpu':1,'arrow_io':1}:raise ValueError('CPU worker failed its startup handshake')
            self.threads=ready['threads']
        except BaseException:
            if self.process is not None:
                self.process.kill();self.process.wait(timeout=5)
            self.close();raise

    def send(self,value):self.process.stdin.write(json.dumps(value)+'\n');self.process.stdin.flush()

    def read(self):
        line=self.process.stdout.readline()
        if not line:raise ValueError(f'CPU worker exited or closed output (code {self.process.poll()}); inspect {self.log.name}')
        return json.loads(line)

    def close(self):
        if self.job_object.handle is not None:
            try:self.resource_snapshot=self.job_object.usage()
            finally:self.job_object.close()
        if self.handle is not None:self.job_object.close_worker(self.handle);self.handle=None
        if self.process is not None:
            if self.process.poll() is None:self.process.kill()
            self.process.wait(timeout=5)
            for stream in (self.process.stdin,self.process.stdout):
                if stream is not None:stream.close()
        self.log.close()


def run_process_jobs(store,batch,jobs,horizons,limits,*,cancelled,progress):
    folder=store.path.parent/'cpu_sessions'/uuid.uuid4().hex;folder.mkdir(parents=True)
    pause=folder/'pause';workers=[];readers=ThreadPoolExecutor(max_workers=limits.workers)
    execution_code=hashlib.sha256(b''.join((Path(__file__).parent/name).read_bytes() for name in ['cpu_pool.py','batch_worker.py','resource_limits.py','file_locks.py'])).hexdigest()
    with store.db() as db:store.event(db,batch,None,'cpu_session',json.dumps({'directory':str(folder.resolve()),'workers':limits.workers,'limits':limits.to_dict(),'execution_code_sha256':execution_code}))
    terminal={'completed','cached','failed'};pending=[j for j in jobs if j['status'] not in terminal];done=len(jobs)-len(pending);active={};in_flight=set();pausing=False
    try:
        if cancelled():pausing=True;pause.write_text('pause',encoding='ascii')
        if pending and not pausing:
            config={'registry':str(store.path.resolve()),'locks':str(store.locks.resolve()),'batch':batch,'horizons':horizons,'pause':str(pause.resolve())}
            for i in range(min(limits.workers,len({j['task_id'] for j in pending}))):
                workers.append(Worker(i,folder,limits,config,readers))
                with store.db() as db:store.event(db,batch,None,'cpu_worker_ready',json.dumps({'pid':workers[-1].pid,'index':i,'threads':workers[-1].threads}))
        progress(done,len(jobs))
        while pending or active:
            if cancelled() and not pausing:pausing=True;pause.write_text('pause',encoding='ascii')
            busy={worker.index for worker,_ in active.values()}
            if not pausing:
                for worker in workers:
                    if worker.index in busy or worker.process.poll() is not None:continue
                    selected=next((i for i,item in enumerate(pending) if item['task_id'] not in in_flight),None)
                    if selected is None:continue
                    item=pending.pop(selected)
                    with store.db() as db:db.execute("UPDATE jobs SET status='running',error=NULL WHERE batch=? AND ordinal=?",(batch,item['ordinal']));store.event(db,batch,item['ordinal'],'cpu_dispatched',json.dumps({'pid':worker.pid,'index':worker.index}))
                    worker.send({'ordinal':item['ordinal']});future=readers.submit(worker.read);active[future]=(worker,item);in_flight.add(item['task_id'])
            if not active:
                if pending and not pausing:raise ValueError('No live CPU workers remain; queued jobs are retained for explicit resume')
                break
            finished,_=wait(active,timeout=.1,return_when=FIRST_COMPLETED)
            for future in finished:
                worker,item=active.pop(future);in_flight.remove(item['task_id'])
                try:
                    reply=future.result()
                    if reply.get('pid')!=worker.pid or reply.get('ordinal')!=item['ordinal']:raise ValueError('CPU worker reply identity mismatch')
                except Exception as error:
                    with store.db() as db:
                        current=db.execute('SELECT status FROM jobs WHERE batch=? AND ordinal=?',(batch,item['ordinal'])).fetchone()[0]
                        if current not in terminal:db.execute("UPDATE jobs SET status='failed',error=? WHERE batch=? AND ordinal=?",(str(error),batch,item['ordinal']))
                        store.event(db,batch,item['ordinal'],'cpu_worker_error',str(error))
                    worker.close()
                with store.db() as db:current=dict(db.execute('SELECT * FROM jobs WHERE batch=? AND ordinal=?',(batch,item['ordinal'])).fetchone())
                if current['status'] in terminal:done+=1
                else:
                    pausing=True
                    if not pause.exists():pause.write_text('pause',encoding='ascii')
                if current['status']=='failed':
                    duplicates=[j for j in pending if j['task_id']==item['task_id']]
                    with store.db() as db:
                        for duplicate in duplicates:
                            db.execute("UPDATE jobs SET status='failed',error=?,elapsed=0 WHERE batch=? AND ordinal=?",(current['error'],batch,duplicate['ordinal']));store.event(db,batch,duplicate['ordinal'],'duplicate_terminal_failure_reused',str(item['ordinal']))
                    pending=[j for j in pending if j not in duplicates];done+=len(duplicates)
                progress(done,len(jobs))
        with store.db() as db:
            status='paused' if pausing else 'completed';db.execute('UPDATE batches SET status=? WHERE id=?',(status,batch));store.event(db,batch,None,status)
    except Exception as error:
        with store.db() as db:db.execute("UPDATE batches SET status='paused',error=? WHERE id=?",(str(error),batch));store.event(db,batch,None,'cpu_pool_stopped',str(error))
        raise
    finally:
        try:
            usage=[worker.job_object.usage() if worker.job_object.handle is not None else worker.resource_snapshot for worker in workers]
            usage=[row for row in usage if row is not None]
            with store.db() as db:store.event(db,batch,None,'cpu_resource_usage',json.dumps({'workers':usage,'sum_worker_peak_commit_bytes':sum(r['peak_pool_commit_bytes'] for r in usage),'configured_total_worker_bytes':limits.total_memory_mib*1024**2}))
        finally:
            for worker in workers:worker.close()
            readers.shutdown(wait=True)
