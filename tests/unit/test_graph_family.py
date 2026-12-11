from dataclasses import replace
import json

import pytest

from indicator_lab.configurations import BufferDefinition,TypedParameter
from indicator_lab.domain import canonical_json,digest
from indicator_lab.extraction_batches import ExtractionStore
from indicator_lab.graph_family import GraphFamily,load_graph_family
from indicator_lab.recover_campaign import _normalized_jobs
from indicator_lab.source_graph import SourceGraphConfiguration,SourceNode,SourceBinding
from indicator_lab.bridge import terminal_identity


def make_graph(definition,period=3):
    source=SourceNode('MA',tuple(TypedParameter(7,v) for v in (period,0,0,1)))
    root=SourceNode('CUSTOM',(TypedParameter(7,0),),definition,(SourceBinding(0,0),),'short_apply_to')
    return SourceGraphConfiguration((source,root))


def test_graph_family_preserves_all_nodes_and_validates_topology(indicator_catalog,tmp_path):
    _,_,_,configuration=indicator_catalog
    first=make_graph(configuration.definition,3);second=make_graph(configuration.definition,5)
    family=GraphFamily((first,second))
    path=tmp_path/'family.json';path.write_bytes(canonical_json(family.to_dict()))
    assert load_graph_family(path)==family
    assert list(family.configurations())==[first,second]
    assert family.estimate()['planned_configurations']==2
    with pytest.raises(ValueError,match='duplicate'):GraphFamily((first,first))
    other=make_graph(replace(configuration.definition,binary_sha256='e'*64),5)
    with pytest.raises(ValueError,match='dependency definitions'):GraphFamily((first,other))


def test_graph_family_registry_and_exact_scope_normalization(indicator_catalog,tmp_path):
    terminal,library,_,base=indicator_catalog
    first=make_graph(base.definition,3);second=make_graph(base.definition,5)
    family=GraphFamily((first,second))
    reference={'source_id':'synthetic-graph-feed','synthetic':True,
               'provenance':{'terminal_id':terminal_identity(terminal)},
               'indicator':{'configuration':first.to_dict()}}
    store=ExtractionStore(tmp_path/'graph.sqlite3',library.path)
    buffers=(BufferDefinition(first.configuration_id,0),)
    key=store.plan(family,terminal,reference,buffers,['EURUSD'],['H1'],10000,136000,warmup_rows=0,
                   buffer_declaration='Synthetic invariant root buffer timing')
    jobs=store.jobs(key)
    assert len(jobs)==2 and all(r['status']=='planned' and r['job_id'] is None for r in jobs)
    assert [store.request(json.loads(row['spec']),'0'*32).configuration for row in jobs]==[first,second]
    assert all(store.request(json.loads(row['spec']),'0'*32).protocol_version==3 for row in jobs)
    assert not (terminal/'MQL5/Files/IndicatorLab/v1/request.csv').exists()
    old=_normalized_jobs(jobs,lambda:False)
    def rebind(change_binary=False,change_binding=False):
        result=[]
        for row in jobs:
            value=json.loads(row['spec']);r=value['request']
            r.update(terminal_id='e'*16,start=300000,stop=426000)
            for node in r['configuration']['nodes']:
                if node['definition']:
                    node['definition']['scope_id']='f'*64
                    if change_binary:node['definition']['binary_sha256']='a'*64
            if change_binding:r['configuration']['nodes'][0]['parameters'][0]['value']+=1
            config=SourceGraphConfiguration.from_dict(r['configuration'])
            for buffer in r['buffers']:buffer['configuration_id']=config.configuration_id
            raw=canonical_json(value)
            result.append({**row,'spec':raw.decode(),'task_id':digest(raw)})
        return result
    assert _normalized_jobs(rebind(),lambda:False)==old
    assert _normalized_jobs(rebind(change_binary=True),lambda:False)!=old
    assert _normalized_jobs(rebind(change_binding=True),lambda:False)!=old
    with pytest.raises(ValueError,match='Reference belongs'):
        store.plan(family,terminal,{**reference,'indicator':{'configuration':base.to_dict()}},buffers,
                   ['EURUSD'],['H1'],10000,136000,buffer_declaration='Synthetic mismatch')
    with pytest.raises(ValueError,match='exceeds budget'):
        store.plan(family,terminal,reference,buffers,['EURUSD'],['H1'],10000,136000,budget=1,
                   buffer_declaration='Synthetic budget rejection')
