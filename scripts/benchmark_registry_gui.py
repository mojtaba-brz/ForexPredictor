"""Measure bounded Windows GUI pages on a registered synthetic family; no execution."""
import argparse,ctypes,json,platform,sys,time
from ctypes import wintypes
from dataclasses import replace
from pathlib import Path
from PySide6.QtWidgets import QApplication
from indicator_lab.batch import BatchStore
from indicator_lab.domain import canonical_json
from indicator_lab.fixtures import create_synthetic_bundle
from indicator_lab.gui import MainWindow


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True);parser.add_argument('--jobs',type=int,default=10000)
    args=parser.parse_args()
    if not 200<=args.jobs<=10000:raise ValueError('Choose 200-10000 registered jobs')
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=True);source=out/'synthetic'
    if not source.exists():create_synthetic_bundle(source)
    store=BatchStore(out/'batches.sqlite3',out/'research_locks.sqlite3');state_path=out/'state.json'
    started=time.perf_counter();previously_registered=state_path.exists()
    if state_path.exists():
        state=json.loads(state_path.read_text())
        if state['jobs']!=args.jobs:raise ValueError('Use another output folder for a different family size')
    else:
        state={'jobs':args.jobs,'batch':store.plan([source],list(range(1,args.jobs+1)),budget=args.jobs)}
        state_path.write_bytes(canonical_json(state))
    registration=time.perf_counter()-started
    app=QApplication.instance() or QApplication([]);started=time.perf_counter();window=MainWindow(library_database=out/'library.sqlite3')
    construction=time.perf_counter()-started;window.resize(1280,820);window.show();window.tabs.setCurrentIndex(9);window.history_workspace.setCurrentWidget(window.batch);app.processEvents()
    timings={};page=window.batch;pager=page.job_pager
    def forbidden(*args,**kwargs):raise AssertionError('A GUI refresh must not load all registered jobs/specifications')
    page.store.jobs=forbidden;window.extractions.store.jobs=forbidden;window.workflows.store.trials=forbidden
    def measured(label,operation):
        started=time.perf_counter();operation();app.processEvents();timings[label]=time.perf_counter()-started
        assert page.jobs_table.rowCount()<=100 and len(page.rows)<=100
    try:
        page.batch_id=state['batch'];measured('first_page_seconds',page.refresh)
        assert pager.packet['total']==args.jobs and page.rows[0]['ordinal']==0
        measured('next_page_seconds',pager.next.click);assert page.rows[0]['ordinal']==100
        measured('global_sort_seconds',lambda:pager.sort_column(0));assert page.rows[0]['ordinal']==args.jobs-1
        measured('empty_failure_filter_seconds',lambda:pager.status.setCurrentText('failed'))
        assert pager.packet['total']==args.jobs and pager.packet['matched']==0
        pager.status.setCurrentText('all')
        def last_page():pager.query=replace(pager.query,offset=args.jobs-100,descending=False);pager.reload()
        measured('last_page_seconds',last_page);assert page.rows[-1]['ordinal']==args.jobs-1
        assert window.width()==1280 and window.height()==820
        window.grab().save(str(out/'last-page.png'))
        with store.db() as db:
            assert db.execute('SELECT COUNT(*) FROM jobs WHERE batch=? AND status!=?',(state['batch'],'planned')).fetchone()[0]==0
            planning=json.loads(db.execute("SELECT detail FROM events WHERE batch=? AND event='planned'",(state['batch'],)).fetchone()[0])
        class Counters(ctypes.Structure):
            _fields_=[('cb',wintypes.DWORD),('PageFaultCount',wintypes.DWORD)]+[(n,ctypes.c_size_t) for n in ['PeakWorkingSetSize','WorkingSetSize','QuotaPeakPagedPoolUsage','QuotaPagedPoolUsage','QuotaPeakNonPagedPoolUsage','QuotaNonPagedPoolUsage','PagefileUsage','PeakPagefileUsage']]
        info=Counters();info.cb=ctypes.sizeof(info);kernel=ctypes.WinDLL('kernel32');kernel.GetCurrentProcess.restype=wintypes.HANDLE
        psapi=ctypes.WinDLL('psapi');psapi.GetProcessMemoryInfo.argtypes=[wintypes.HANDLE,ctypes.POINTER(Counters),wintypes.DWORD]
        if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(),ctypes.byref(info),info.cb):raise OSError('Cannot measure process memory')
        report={'registered_jobs':args.jobs,'planning':planning,'previously_registered':previously_registered,'registration_or_resume_seconds':registration,'window_construction_seconds':construction,
            'page_timings':timings,'visible_rows':len(page.rows),'peak_working_set_bytes':info.PeakWorkingSetSize,
            'python':sys.version,'platform':platform.platform(),'qt_platform':app.platformName(),'new_native_jobs':0,
            'scope':'Synthetic metadata paging only. Jobs are not executed; horizons beyond available labels remain planned. Not a scientific compute or hard RAM-limit benchmark.'}
        history=out/'benchmark-history.jsonl'
        if not history.exists() and (out/'benchmark.json').exists():history.write_text(json.dumps(json.loads((out/'benchmark.json').read_text()))+'\n',encoding='utf-8')
        with history.open('a',encoding='utf-8') as stream:stream.write(json.dumps(report)+'\n')
        (out/'benchmark.json').write_bytes(canonical_json(report));print(json.dumps(report,indent=2))
    finally:window.close();app.processEvents()


if __name__=='__main__':main()
