"""Terminal history selection and retained one-worker jobs, independent of Qt."""
from __future__ import annotations

import json
from pathlib import Path
import re

import numpy as np

from .bridge import terminal_identity, terminal_mailbox
from .configurations import BufferDefinition, ConfiguredExtractionRequest, IndicatorConfiguration
from .domain import ExtractionRequest, TIMEFRAMES, canonical_json
from .library import is_link_or_reparse


def recent_closed_range(executable, data_path, symbol, timeframe, count, api=None):
    if timeframe not in TIMEFRAMES or type(count) is not int or not 2 <= count <= 100000:
        raise ValueError('Choose a supported timeframe and 2–100000 closed bars')
    # Validate symbol/path-independent request fields before contacting MT5.
    ExtractionRequest('0'*32, '0'*16, symbol, timeframe, 1, 2)
    if api is None:
        import MetaTrader5 as api
    try:
        if not api.initialize(str(executable), timeout=20000):
            raise RuntimeError(f'MT5 connection failed: {api.last_error()}')
        info=api.terminal_info()
        if info is None or Path(info.data_path).resolve()!=Path(data_path).resolve():
            raise ValueError('MT5 connected to a different terminal; reconnect to the intended instance')
        if not api.symbol_select(symbol, True):
            raise ValueError(f'The selected terminal cannot load symbol {symbol}: {api.last_error()}')
        rates=api.copy_rates_from_pos(symbol,TIMEFRAMES[timeframe][0],1,count)
        if rates is None or len(rates)!=count:
            available=0 if rates is None else len(rates)
            raise ValueError(f'Requested {count} closed bars; MT5 returned {available}. Load more history in MT5 or select fewer bars.')
        times=np.asarray(rates['time'])
        forming=api.copy_rates_from_pos(symbol,TIMEFRAMES[timeframe][0],0,1)
        if (len(times)<2 or np.any(np.diff(times)<=0) or forming is None or len(forming)!=1
                or int(times[0])<=0 or int(times[-1])>=int(forming['time'][0])):
            raise ValueError('MT5 did not return a verified ascending closed-bar range')
        return int(times[0]),int(times[-1])
    finally:
        api.shutdown()


def request_from_document(value):
    if not isinstance(value,dict):raise ValueError('Invalid retained request')
    if value.get('protocol_version')==1:
        result=ExtractionRequest(**value)
    else:
        result=ConfiguredExtractionRequest(**{**value,
            'configuration':IndicatorConfiguration.from_dict(value['configuration']),
            'buffers':tuple(BufferDefinition(**{**b,'sentinels':tuple(b['sentinels'])}) for b in value['buffers'])})
    if canonical_json(result.to_dict())!=canonical_json(value):raise ValueError('Retained request differs from its validated schema')
    return result


def read_job(data_path,job_id):
    if not isinstance(job_id,str) or not re.fullmatch('[a-f0-9]{32}',job_id):raise ValueError('Invalid retained job ID')
    root=terminal_mailbox(Path(data_path))/'jobs';folder=root/job_id
    if is_link_or_reparse(folder.lstat()) or not folder.resolve().is_relative_to(root.resolve()):
        raise ValueError('Unsafe retained job directory')
    source=folder/'request.json'
    if is_link_or_reparse(source.lstat()) or source.stat().st_size>2*1024*1024:raise ValueError('Unsafe or oversized retained request')
    request=request_from_document(json.loads(source.read_text(encoding='utf-8')))
    if request.job_id!=job_id or request.terminal_id!=terminal_identity(Path(data_path)):
        raise ValueError('Retained request belongs to a different job or terminal')
    return request,folder


def list_jobs(data_path,offset=0,limit=30):
    if type(offset) is not int or offset<0 or type(limit) is not int or not 1<=limit<=100:
        raise ValueError('Invalid job history page')
    root=terminal_mailbox(Path(data_path))/'jobs'
    if not root.is_dir():return {'rows':[],'total':0,'offset':offset}
    directories=[]
    for folder in root.iterdir():
        if re.fullmatch('[a-f0-9]{32}',folder.name) and not is_link_or_reparse(folder.lstat()) and folder.is_dir():
            source=folder/'request.json'
            if source.is_file():directories.append((source.stat().st_mtime_ns,folder))
    directories.sort(key=lambda item:(item[0],item[1].name),reverse=True)
    rows=[]
    for _,folder in directories[offset:offset+limit]:
        row={'job_id':folder.name,'state':'unreadable','description':'','detail':''}
        try:
            request,_=read_job(data_path,folder.name)
            status_path=folder/'status.json'
            if status_path.is_file():
                if is_link_or_reparse(status_path.lstat()) or status_path.stat().st_size>65536:raise ValueError('Unsafe job status')
                status=json.loads(status_path.read_text(encoding='utf-8'))
                row.update(state=status['state'],detail=status.get('detail',''))
            else:row['state']='unacknowledged'
            row['description']=f'{request.symbol} {request.timeframe}'
            if hasattr(request,'configuration'):row['description']+=' — '+Path(request.configuration.definition.relative_path).stem
            row['protocol_version']=request.protocol_version
        except Exception as error:row['detail']=str(error)
        rows.append(row)
    return {'rows':rows,'total':len(directories),'offset':offset}
