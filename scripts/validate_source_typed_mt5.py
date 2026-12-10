"""Verify graph descriptors for all primitive types including signed clrNONE."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import uuid

import numpy as np
import pandas as pd

from diagnose_mt5 import desktop_name
from indicator_lab.bridge import submit,terminal_identity,terminal_mailbox
from indicator_lab.configurations import BufferDefinition,ConfiguredExtractionRequest
from indicator_lab.domain import canonical_json
from indicator_lab.library import LibraryStore
from indicator_lab.probing import observe_request,verify_configuration_location
from indicator_lab.source_graph import SourceGraphConfiguration,SourceNode
from indicator_lab.storage import load_bundle


parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--terminal-data',type=Path,required=True)
parser.add_argument('--native-report',type=Path,required=True)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
if desktop_name()!='Default':raise RuntimeError('Use the normal desktop')
args.output.mkdir(parents=True,exist_ok=False)
store=LibraryStore(Path('data/library.sqlite3'));typed=store.load_configuration('Typed reference extremes')
parameters=tuple(replace(p,value=-1) if p.mql_type==6 else p for p in typed.parameters)
graph=SourceGraphConfiguration((SourceNode('CUSTOM',parameters,typed.definition),))
verify_configuration_location(store,graph,args.terminal_data)
reference=pd.read_parquet(args.native_report.parent/'reference.parquet')
request=ConfiguredExtractionRequest(uuid.uuid4().hex,terminal_identity(args.terminal_data),'EURUSD_o','H1',
    int(reference.time.iloc[-80]),int(reference.time.iloc[-1]),graph,
    (BufferDefinition(graph.configuration_id,1),BufferDefinition(graph.configuration_id,0)),0,5)
report={'success':False,'job_id':request.job_id}
def persist():(args.output/'state.json').write_bytes(canonical_json(report))
persist()
try:
    root=terminal_mailbox(args.terminal_data);folder=submit(root,request)
    while True:
        status=observe_request(root,request.job_id,25);report['status']=status;persist()
        if status['state']!='observation_timeout':break
    assert status['state']=='complete',status
    data=load_bundle(folder);values=[p.value for p in parameters]
    np.testing.assert_array_equal(data.bars.bar_open_timestamp,reference.time.iloc[-80:])
    np.testing.assert_allclose(data.bars.buffer_0,reference.close.iloc[-80:]*values[12]+values[6]+int(values[0]),rtol=0,atol=1e-14)
    assert (data.bars.buffer_1==len(values[13].encode('utf-16-le'))//2).all()
    record=data.manifest['indicator']['source_nodes'][0]
    assert record['effective_parameters'][6]=={'position':6,'mql_type':6,'value':-1}
    assert record['typed_parameters'][6]=={'position':6,'mql_type':8,'value':4294967295}
    cleanup=json.loads((folder/'handle_cleanup.json').read_text());assert len(cleanup)==1 and cleanup[0]['success'] and cleanup[0]['error']==0
    store.save_configuration(graph,'Source graph primitive types')
    report.update(success=True,configuration_id=graph.configuration_id,dataset_id=data.dataset_id,
        source_nodes=data.manifest['indicator']['source_nodes'],handle_cleanup=cleanup,rows=80,
        all_primitive_types_verified=True,signed_color_creation_and_unsigned_return_verified=True,
        raw_sha256=data.manifest['data_sha256'])
finally:persist()
print(json.dumps({'success':True,'job_id':request.job_id,'report':str(args.output/'state.json')}))
