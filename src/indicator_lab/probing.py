"""Bounded per-index probes with retained jobs and resumable observation."""
from __future__ import annotations

from dataclasses import asdict,dataclass
import json
import math
from pathlib import Path
import re
import time
import uuid

import numpy as np

from .bridge import atomic_write,cancel,submit,terminal_identity,terminal_mailbox
from .configurations import BufferDefinition,ConfiguredExtractionRequest,IndicatorConfiguration
from .domain import canonical_json,digest
from .library import confined_hash
from .storage import load_bundle


@dataclass(frozen=True)
class BufferProfile:
    configuration_id:str
    buffers:tuple[BufferDefinition,...]
    schema_version:int=1

    def __post_init__(self):
        if self.schema_version!=1 or type(self.schema_version) is not int or type(self.buffers) is not tuple or not 1<=len(self.buffers)<=32:
            raise ValueError('Select 1–32 explicit buffer definitions')
        if any(not isinstance(b,BufferDefinition) or b.configuration_id!=self.configuration_id for b in self.buffers):
            raise ValueError('A buffer profile belongs to one configuration only')
        if len({b.index for b in self.buffers})!=len(self.buffers):raise ValueError('Duplicate buffer profile indices')

    def to_dict(self):return asdict(self)

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,dict) or set(value)!={'configuration_id','buffers','schema_version'}:
            raise ValueError('Unexpected buffer profile fields')
        return cls(value['configuration_id'],tuple(BufferDefinition(**{**b,'sentinels':tuple(b['sentinels'])}) for b in value['buffers']),value['schema_version'])

    @property
    def profile_id(self):return digest(canonical_json(self.to_dict()))


def verify_configuration_location(store,configuration,data_path):
    dependencies=getattr(configuration,'custom_configurations',())
    for dependency in dependencies:
        verify_configuration_location(store,dependency,data_path)
    if dependencies:return
    row=store.active_location(configuration)
    root=(Path(data_path)/'MQL5/Indicators').resolve(strict=True)
    if Path(row['root']).resolve()!=root:raise ValueError('Configuration belongs to a different Indicators directory')
    if confined_hash(root/row['relative_path'],root,lambda:False,256*1024*1024)[0]!=configuration.definition.binary_sha256:
        raise ValueError('EX5 changed; refresh and explicitly select its current definition')


def observe_request(root,job_id,timeout,*,cancelled=lambda:False,progress=lambda state:None):
    if not isinstance(job_id,str) or not re.fullmatch('[a-f0-9]{32}',job_id):raise ValueError('Invalid observed job identity')
    if type(timeout) not in (int,float) or not math.isfinite(timeout) or timeout<=0:raise ValueError('Invalid observation timeout')
    root=Path(root)
    deadline=time.monotonic()+timeout
    job=root/'jobs'/job_id
    cancellation_sent=False
    while True:
        if cancelled() and not cancellation_sent:
            cancel(root,job_id);cancellation_sent=True
        path=job/'status.json'
        if path.exists():
            state=json.loads(path.read_text(encoding='utf-8'))
            progress(state)
            if state['state'] in {'complete','failed','cancelled'}:
                if state['state']=='complete':load_bundle(job)
                # Status is committed just before mailbox cleanup. Do not submit
                # a subsequent probe while that same request is still published.
                cleanup=time.monotonic()+3
                while (root/'request.csv').exists() and time.monotonic()<cleanup:
                    time.sleep(.05)
                return state
        if time.monotonic()>=deadline:
            return {'state':'observation_timeout','job_id':job_id,'detail':'Original job retained; resume observation, do not submit a duplicate',
                    'cancellation_requested':cancellation_sent}
        time.sleep(.1)


def probe_buffers(store,configuration:IndicatorConfiguration,data_path,symbol,timeframe,start,stop,indices,report_path,
                  *,warmup_rows=0,max_attempts=3,timeout_per_job=20,preview_rows=12,candidate_budget=16,
                  cancelled=lambda:False,progress=lambda report:None,locks_path=None):
    indices=tuple(indices)
    if (type(candidate_budget) is not int or not 1<=candidate_budget<=512 or not indices or len(indices)>candidate_budget
            or len(set(indices))!=len(indices) or any(type(i) is not int or not 0<=i<=511 for i in indices)):
        raise ValueError('Choose unique indices 0–511 within an explicit candidate budget (1–512)')
    if (type(preview_rows) is not int or not 1<=preview_rows<=500 or type(timeout_per_job) not in (int,float)
            or not math.isfinite(timeout_per_job) or not 1<=timeout_per_job<=3600):
        raise ValueError('Invalid preview/observation budget')
    plan={'configuration_id':configuration.configuration_id,'terminal_id':terminal_identity(Path(data_path)),
          'symbol':symbol,'timeframe':timeframe,'start':start,'stop':stop,'indices':list(indices),
          'warmup_rows':warmup_rows,'max_attempts':max_attempts,'preview_rows':preview_rows}
    # Validate range/identity before touching the terminal mailbox.
    ConfiguredExtractionRequest('0'*32,plan['terminal_id'],symbol,timeframe,start,stop,configuration,
                                (BufferDefinition(configuration.configuration_id,indices[0]),),warmup_rows,max_attempts)
    verify_configuration_location(store,configuration,data_path)
    root=terminal_mailbox(Path(data_path));report_path=Path(report_path)
    plan_id=digest(canonical_json(plan))
    if report_path.exists():
        report=json.loads(report_path.read_text(encoding='utf-8'))
        if (not isinstance(report,dict) or report.get('schema_version')!=1 or type(report.get('schema_version')) is not int
                or report.get('plan_id')!=plan_id or report.get('plan')!=plan or report.get('buffer_count') is not None):
            raise ValueError('Report belongs to another probe plan or schema; choose a new report path')
        entries=report.get('entries')
        if (not isinstance(entries,list) or len(entries)>len(indices) or any(not isinstance(e,dict) for e in entries)
                or any(type(e.get('index')) is not int or e['index'] not in indices or not isinstance(e.get('job_id'),str)
                       or not re.fullmatch('[a-f0-9]{32}',e['job_id']) or e.get('state') not in
                       ('prepared','submitted','observation_timeout','readable','failed','cancelled','integrity_failed') for e in entries)
                or len({e['index'] for e in entries})!=len(entries) or len({e['job_id'] for e in entries})!=len(entries)):
            raise ValueError('Invalid retained probe jobs')
        for entry in entries:
            expected=ConfiguredExtractionRequest(entry['job_id'],plan['terminal_id'],symbol,timeframe,start,stop,configuration,
                (BufferDefinition(configuration.configuration_id,entry['index']),),warmup_rows,max_attempts)
            request_path=root/'jobs'/entry['job_id']/'request.json'
            if not request_path.exists():
                raise RuntimeError('Previously prepared job was not published; inspect/retain this report and choose a new run explicitly')
            if json.loads(request_path.read_text(encoding='utf-8'))!=json.loads(canonical_json(expected.to_dict())):
                raise ValueError('Retained job request does not match this probe plan')
    else:
        report={'schema_version':1,'plan_id':plan_id,'plan':plan,'state':'planned','entries':[],
                'buffer_count':None,'semantics':'Per-index observations only; failure is not proof of no buffer'}
    from .validation import ValidationStore,open_research_bundle,workspace_locks
    locks=workspace_locks(store.path.parent,locks_path)
    for cached in report['entries']:
        if cached['state']=='readable':ValidationStore(locks).observe(load_bundle(root/'jobs'/cached['job_id']),'resume cached probe report')
    def persist():
        report_path.parent.mkdir(parents=True,exist_ok=True)
        atomic_write(report_path,canonical_json(report));progress(report)
    persist()
    for index in indices:
        entry=next((e for e in report['entries'] if e['index']==index),None)
        if entry and entry.get('state') in ('readable','failed','cancelled','integrity_failed'):continue
        if cancelled() and entry is None:report['state']='cancelled';persist();return report
        if entry is None:
            request=ConfiguredExtractionRequest(uuid.uuid4().hex,plan['terminal_id'],symbol,timeframe,start,stop,configuration,
                (BufferDefinition(configuration.configuration_id,index),),warmup_rows,max_attempts)
            # Retain the planned UUID before publishing. A resume observes that
            # same job directory; it never silently creates another request.
            entry={'index':index,'job_id':request.job_id,'state':'prepared'}
            report['entries'].append(entry);persist()
            submit(root,request)
            entry['state']='submitted';persist()
        else:
            if not (root/'jobs'/entry['job_id']/'request.json').exists():
                raise RuntimeError('Previously prepared job was not published; inspect/retain this report and choose a new run explicitly')
        try:state=observe_request(root,entry['job_id'],timeout_per_job,cancelled=cancelled)
        except (ValueError,OSError) as error:
            entry.update(state='integrity_failed',error=str(error));report['state']='running';persist();continue
        entry['worker_status']=state
        if state['state']=='observation_timeout':
            entry['state']='observation_timeout';report['state']='waiting';persist();return report
        if state['state']=='complete':
            try:
                dataset=open_research_bundle(root/'jobs'/entry['job_id'],locks,reason='buffer probe observations',loader=load_bundle)
                if dataset.configuration_id!=configuration.configuration_id:raise ValueError('Probe configuration drift')
                column='buffer_'+str(index);values=dataset.bars[column]
                unique=values.dropna().unique()
                sample=dataset.bars[['bar_open_timestamp',column]].head(preview_rows).replace({np.nan:None}).to_dict(orient='records')
                entry.update(state='readable',dataset_id=dataset.dataset_id,rows=len(values),missing_rows=int(values.isna().sum()),
                    constant=bool(values.nunique(dropna=True)<=1),all_missing=bool(values.isna().all()),
                    integer_valued=bool(len(unique)>0 and np.equal(np.mod(unique,1),0).all()),
                    unique_values_preview=[float(v) for v in unique[:20]],preview=sample,
                    interpretation='Role and color semantics require explicit metadata/user interpretation')
            except Exception as error:entry.update(state='integrity_failed',error=str(error))
        else:entry['state']=state['state']
        report['state']='running';persist()
        if cancelled():report['state']='cancelled';persist();return report
    report['state']='complete';persist()
    return report
