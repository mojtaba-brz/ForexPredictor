"""Compare serial and OS-bounded discovery on retained data; never submits MT5 jobs."""
import argparse,json,platform,time
from pathlib import Path
import pandas as pd
from indicator_lab.batch import BatchStore
from indicator_lab.domain import canonical_json,digest
from indicator_lab.resource_limits import ExecutionLimits


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for field in ['bundle','locks','output']:parser.add_argument('--'+field,type=Path,required=True)
    parser.add_argument('--workers',type=int,default=2);parser.add_argument('--worker-memory-mib',type=int,default=512)
    args=parser.parse_args();out=args.output;out.mkdir(parents=True,exist_ok=True)
    before=digest((args.bundle/'data.csv').read_bytes());state_path=out/'state.json';state=json.loads(state_path.read_text()) if state_path.exists() else {}
    report={'python':platform.python_version(),'platform':platform.platform(),'native_requests':0,'observations':[]}
    cases=[('serial',ExecutionLimits()),('process',ExecutionLimits('process',args.workers,args.worker_memory_mib,args.workers*args.worker_memory_mib))]
    initial_jobs=[]
    for label,limits in cases:
        store=BatchStore(out/label/'batches.sqlite3',args.locks)
        for stage in ['initial','checked_reuse']:
            key=label+'_'+stage;resumed=key in state
            if not resumed:
                state[key]=store.plan([args.bundle],[1,2,3,5,10],budget=1000,execution=limits.to_dict(),targets=('close','body'),neutral_modes=('three_way','conditional_binary'),rules=[{'feature':'change(BUFFER,1)','long':'BUFFER>0','short':'BUFFER<0','mode':mode,'conflict_policy':'ambiguous'} for mode in ['state','event']])
                state_path.write_bytes(canonical_json(state))
            started=time.perf_counter();parent_cpu=time.process_time();store.run(state[key]);elapsed=time.perf_counter()-started;parent_cpu=time.process_time()-parent_cpu
            rows=store.jobs(state[key]);assert all(r['status'] in ('completed','cached') for r in rows)
            if stage=='checked_reuse' and not resumed:assert all(r['status']=='cached' for r in rows)
            with store.db() as db:resources=[json.loads(r[0]) for r in db.execute("SELECT detail FROM events WHERE batch=? AND event='cpu_resource_usage' ORDER BY id DESC LIMIT 1",(state[key],))]
            report['observations'].append({'mode':label,'stage':stage,'previously_registered':resumed,'batch':state[key],'jobs':len(rows),'execution_seconds_including_startup':elapsed,
                'parent_process_cpu_seconds_only':parent_cpu,'statuses':{s:sum(r['status']==s for r in rows) for s in sorted({r['status'] for r in rows})},'worker_resources':resources})
            if stage=='initial':initial_jobs.append(rows)
    assert [r['task_id'] for r in initial_jobs[0]]==[r['task_id'] for r in initial_jobs[1]]
    for left,right in zip(*initial_jobs):
        for name in ['summary.parquet','targets.parquet','traces.parquet']:
            pd.testing.assert_frame_equal(pd.read_parquet(Path(left['path'])/name),pd.read_parquet(Path(right['path'])/name),check_exact=True)
    assert before==digest((args.bundle/'data.csv').read_bytes())
    report.update(raw_bytes_unchanged=True,serial_process_frames_exactly_equal=True,
        limitations='One retained historical workload. Worker memory is committed memory, not RSS; sum of worker peaks is not a simultaneous peak. Desktop/MT5/venv redirector memory is excluded. No statistical or profitability acceptance claim.')
    (out/'benchmark.json').write_bytes(canonical_json(report));print(json.dumps(report,indent=2))


if __name__=='__main__':main()
