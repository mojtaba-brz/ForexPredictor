"""Live rejection before calculation for malformed source sidecars."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import uuid

from diagnose_mt5 import desktop_name
from indicator_lab.bridge import submit,terminal_mailbox
from indicator_lab.configurations import BufferDefinition,ConfiguredExtractionRequest,IndicatorConfiguration
from indicator_lab.domain import canonical_json,digest
from indicator_lab.probing import observe_request


parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--terminal-data',type=Path,required=True)
parser.add_argument('--native-report',type=Path,required=True)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
if desktop_name()!='Default':raise RuntimeError('Use the normal desktop')
args.output.mkdir(parents=True,exist_ok=False)
root=terminal_mailbox(args.terminal_data)
case=next(c for c in json.loads(args.native_report.read_text())['cases'] if c['name']=='Source SMA 3')
saved=json.loads((root/'jobs'/case['job_id']/'request.json').read_text())
config=IndicatorConfiguration.from_dict(saved['configuration'])
base=ConfiguredExtractionRequest(**{**saved,'configuration':config,'buffers':tuple(BufferDefinition(**{**b,'sentinels':tuple(b['sentinels'])}) for b in saved['buffers'])})
report={'success':False,'cases':[]}
def persist():(args.output/'state.json').write_bytes(canonical_json(report))
persist()
mutations={
    'source_checksum_mismatch':(lambda b:b+b'\n',False),
    'source_self_cycle':(lambda b:b.replace(b'link,1,2,0,0',b'link,1,2,1,0'),True),
    'nonzero_source_buffer':(lambda b:b.replace(b'link,1,2,0,0',b'link,1,2,0,1'),True),
    'unknown_native_type':(lambda b:b.replace(b'node,0,MA,',b'node,0,UNKNOWN,'),True),
    'cross_program_custom_integer':(lambda b:b.replace(b'node,1,CUSTOM,short_apply_to,',b'node,1,CUSTOM,declared_handle_inputs,'),True),
    'shifted_upstream_ma':(lambda b:b.replace(b'parameter,0,1,7,30',b'parameter,0,1,7,31'),True),
}
try:
    for name,(mutation,rehash) in mutations.items():
        request=replace(base,job_id=uuid.uuid4().hex)
        altered=mutation(config.sources_csv());assert altered!=config.sources_csv()
        class NegativeSidecar:
            protocol_version=3
            job_id=request.job_id
            def to_dict(self):return request.to_dict()
            def wire_values(self):
                result=request.wire_values()
                if rehash:result['sources_sha256']=digest(altered)
                return result
            def sidecars(self):return {**request.sidecars(),'sources.csv':altered}
        entry={'name':name,'job_id':request.job_id,'state':'prepared'};report['cases'].append(entry);persist()
        folder=submit(root,NegativeSidecar())
        while True:
            status=observe_request(root,request.job_id,20);entry['status']=status;persist()
            if status['state']!='observation_timeout':break
        assert status['state']=='failed' and status['attempt']==0,status
        assert not (folder/'COMPLETE').exists() and not (folder/'handle_cleanup.json').exists()
        entry['rejected_before_calculation']=True;persist()
    report['success']=True
finally:persist()
print(json.dumps(report,indent=2))
