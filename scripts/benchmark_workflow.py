"""Benchmark discovery orchestration from already completed extraction plans only."""
import argparse,ctypes,json,platform,sys,time
from ctypes import wintypes
from pathlib import Path
from indicator_lab.batch import BatchStore
from indicator_lab.domain import canonical_json,digest
from indicator_lab.extraction_batches import ExtractionStore
from indicator_lab.workflows import WorkflowStore


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['extraction-registry','library','extraction-plan','locks','output']:parser.add_argument('--'+name,required=True)
    args=parser.parse_args();out=Path(args.output);out.mkdir(parents=True,exist_ok=True)
    extractions=ExtractionStore(args.extraction_registry,args.library);jobs=extractions.jobs(args.extraction_plan)
    if not jobs or any(j['status'] not in ('completed','cached') for j in jobs):raise ValueError('Benchmark requires all extractions completed; it never submits native jobs')
    before={j['path']:digest((Path(j['path'])/'data.csv').read_bytes()) for j in jobs}
    original=extractions.run
    def forbidden(*args,**kwargs):raise AssertionError('Benchmark cannot publish or observe a native request')
    extractions.run=lambda key,**kwargs:original(key,publish=forbidden,observe=forbidden,**kwargs)
    batches=BatchStore(out/'batches.sqlite3',args.locks);workflows=WorkflowStore(out/'workflows.sqlite3',extractions,batches)
    state_path=out/'state.json';state=json.loads(state_path.read_text()) if state_path.exists() else {}
    options={'horizons':[1,3,5],'budget':10000,'targets':['close','body'],'neutral_modes':['three_way','conditional_binary'],
        'rules':[{'feature':'change(BUFFER,1)','long':'BUFFER > 0','short':'BUFFER < 0','mode':mode,'conflict_policy':'ambiguous'} for mode in ('state','event')]}
    observations=[]
    for label in ['initial','checked_reuse']:
        resumed=label in state
        if not resumed:
            state[label]=workflows.plan(args.extraction_plan,**options);state_path.write_bytes(canonical_json(state))
        workflow=state[label];started=time.perf_counter();cpu=time.process_time();workflows.run(workflow)
        elapsed=time.perf_counter()-started;cpu=time.process_time()-cpu;row=workflows.get(workflow)
        if row['status']!='completed':raise ValueError('Workflow did not complete: '+str(row))
        registered=batches.jobs(row['discovery_id'])
        if label=='checked_reuse' and not resumed and any(r['status']!='cached' for r in registered):raise AssertionError('Expected checked cache reuse for the second family')
        observations.append({'phase':label,'workflow':workflow,'discovery_id':row['discovery_id'],'jobs':len(registered),
            'previously_registered':resumed,'seconds':elapsed,'process_cpu_seconds':cpu,
            'statuses':{s:sum(r['status']==s for r in registered) for s in sorted({r['status'] for r in registered})}})
    assert before=={path:digest((Path(path)/'data.csv').read_bytes()) for path in before}
    class Counters(ctypes.Structure):
        _fields_=[('cb',wintypes.DWORD),('PageFaultCount',wintypes.DWORD)]+[(n,ctypes.c_size_t) for n in ['PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage']]
    info=Counters();info.cb=ctypes.sizeof(info);kernel=ctypes.WinDLL('kernel32');kernel.GetCurrentProcess.restype=wintypes.HANDLE
    psapi=ctypes.WinDLL('psapi');psapi.GetProcessMemoryInfo.argtypes=[wintypes.HANDLE,ctypes.POINTER(Counters),wintypes.DWORD]
    if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(),ctypes.byref(info),info.cb):raise OSError('Cannot measure process memory')
    report={'observations':observations,'python':sys.version,'platform':platform.platform(),'machine':platform.machine(),
        'peak_working_set_bytes':info.PeakWorkingSetSize,'native_extraction_jobs':len(jobs),'new_native_attempts':0,'raw_bytes_unchanged':True,
        'scope':'Already inspected retained historical data; serial bounded discovery; no inference, final holdout or broker-wide claim'}
    (out/'benchmark.json').write_bytes(canonical_json(report));print(json.dumps(report,indent=2))


if __name__=='__main__':main()
