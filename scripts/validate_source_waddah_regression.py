"""Repeat the accepted Waddah extraction on the source-capable worker."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import uuid

import numpy as np

from diagnose_mt5 import desktop_name
from indicator_lab.bridge import submit,terminal_mailbox
from indicator_lab.configurations import BufferDefinition,ConfiguredExtractionRequest,IndicatorConfiguration
from indicator_lab.domain import canonical_json
from indicator_lab.library import LibraryStore
from indicator_lab.probing import observe_request,verify_configuration_location
from indicator_lab.storage import load_bundle


parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--terminal-data',type=Path,required=True)
parser.add_argument('--reference-job',default='a3b43340926844729df5cd08dce5b1e3')
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
if desktop_name()!='Default':raise RuntimeError('Use the normal desktop')
args.output.mkdir(parents=True,exist_ok=False)
root=terminal_mailbox(args.terminal_data);previous=root/'jobs'/args.reference_job
baseline=load_bundle(previous);saved=json.loads((previous/'request.json').read_text())
config=IndicatorConfiguration.from_dict(saved['configuration'])
request=ConfiguredExtractionRequest(**{**saved,'job_id':uuid.uuid4().hex,'configuration':config,
    'buffers':tuple(BufferDefinition(**{**b,'sentinels':tuple(b['sentinels'])}) for b in saved['buffers'])})
verify_configuration_location(LibraryStore(Path('data/library.sqlite3')),config,args.terminal_data)
report={'success':False,'job_id':request.job_id,'reference_job':args.reference_job}
def persist():(args.output/'state.json').write_bytes(canonical_json(report))
persist()
try:
    folder=submit(root,request)
    while True:
        status=observe_request(root,request.job_id,25);report['status']=status;persist()
        if status['state']!='observation_timeout':break
    assert status['state']=='complete',status
    data=load_bundle(folder)
    assert data.manifest['provenance']['bridge_version']=='0.15'
    assert data.configuration_id==baseline.configuration_id and len(data.bars)==500
    assert data.buffer_columns==['buffer_0','buffer_1','buffer_2']
    for column in baseline.bars:
        np.testing.assert_array_equal(data.bars[column],baseline.bars[column])
    report.update(success=True,configuration_id=data.configuration_id,dataset_id=data.dataset_id,
                  rows=500,exact_columns=list(baseline.bars),raw_sha256=data.manifest['data_sha256'])
finally:persist()
print(json.dumps(report,indent=2))
