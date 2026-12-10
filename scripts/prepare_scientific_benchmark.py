"""Extract one actual saved configuration for a retained-data CPU benchmark.

Submits one bounded research request, never retries or duplicates it on timeout.
Does not open outcomes or bypass the caller's research exposure ledger.
"""
import argparse
import json
from pathlib import Path
import uuid

from indicator_lab.bridge import submit,terminal_identity,terminal_mailbox
from indicator_lab.configurations import ConfiguredExtractionRequest
from indicator_lab.library import LibraryStore
from indicator_lab.probing import observe_request,verify_configuration_location
from indicator_lab.profile_templates import known_output_profile
from indicator_lab.terminal_jobs import recent_closed_range


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library',type=Path,required=True);parser.add_argument('--configuration',required=True)
    parser.add_argument('--terminal-data',type=Path,required=True);parser.add_argument('--symbol',required=True)
    parser.add_argument('--timeframe',default='H1');parser.add_argument('--rows',type=int,default=20000)
    parser.add_argument('--warmup',type=int,default=300)
    parser.add_argument('--terminal',default='C:/Program Files/MetaTrader 5/terminal64.exe')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=False)
    store=LibraryStore(args.library);config=store.load_configuration(args.configuration)
    verify_configuration_location(store,config,args.terminal_data)
    known=known_output_profile(config)
    if known is None:raise ValueError('This benchmark requires an exact matching declared output layout')
    start,stop=recent_closed_range(args.terminal,args.terminal_data,args.symbol,args.timeframe,args.rows)
    request=ConfiguredExtractionRequest(uuid.uuid4().hex,terminal_identity(args.terminal_data),args.symbol,args.timeframe,start,stop,config,known[0].buffers,args.warmup,10)
    report={'request':request.to_dict(),'planned_rows':args.rows,'research_only':True,'success':False}
    (args.output/'request.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    job=submit(terminal_mailbox(args.terminal_data),request);report['bundle']=str(job)
    try:
        report['status']=observe_request(terminal_mailbox(args.terminal_data),request.job_id,60)
        report['success']=report['status']['state']=='complete'
    finally:(args.output/'result.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    if not report['success']:raise RuntimeError('Original request retained; observe the same job, do not repeat extraction: '+str(job))
    print(json.dumps({'bundle':str(job),'success':True}))


if __name__=='__main__':main()
