from dataclasses import replace
import json

import pytest

from indicator_lab.configurations import BufferDefinition, ConfiguredExtractionRequest, IndicatorConfiguration, TypedParameter
from indicator_lab.domain import canonical_json
from indicator_lab.library import IndicatorDefinition
from indicator_lab.source_graph import SourceBinding, SourceGraphConfiguration, SourceNode


def graph():
    source = SourceNode('MA', tuple(TypedParameter(7,v) for v in (3,0,0,1)))
    root = SourceNode('CUSTOM', (TypedParameter(13,2.),TypedParameter(13,1.),TypedParameter(7,0)),
                      IndicatorDefinition(1,'a'*64,'fixture.ex5','b'*64), (SourceBinding(2,0),), 'short_apply_to')
    return SourceGraphConfiguration((source,root))


def records(config, handle=21):
    result = [{'node':0,'indicator_type':'MA','handle':handle,'typed_parameters':[
        {'position':i,'mql_type':7,'value':p.value} for i,p in enumerate(config.nodes[0].parameters)]},
        {'node':1,'indicator_type':'CUSTOM','handle':handle+1,'typed_parameters':[
            {'position':0,'mql_type':14,'value':'\\Indicators\\fixture'},
            {'position':1,'mql_type':13,'value':2.}, {'position':2,'mql_type':13,'value':1.},
            {'position':3,'mql_type':7,'value':handle}]}]
    import copy
    for node in result:node['effective_parameters']=copy.deepcopy(node['typed_parameters'])
    return result


def test_stable_graph_identity_and_runtime_descriptor_resolution():
    config=graph()
    restored=IndicatorConfiguration.from_dict(json.loads(canonical_json(config.to_dict())))
    assert config==restored and restored.configuration_id==config.configuration_id
    config.validate_native_records(records(config))
    config.validate_native_records(records(config,50))
    assert config.parameters[-1].value==0
    assert b'link,1,2,0,0' in config.sources_csv()
    request=ConfiguredExtractionRequest('c'*32,'d'*16,'EURUSD','H1',1,2,config,(BufferDefinition(config.configuration_id,0),),0)
    assert request.protocol_version==3
    assert 'sources.csv' in request.sidecars() and request.wire_values()['kind']=='custom_sources'
    with pytest.raises(ValueError):replace(request,protocol_version=2)


@pytest.mark.parametrize('bad', ['value','binding','count','handle','kind','position'])
def test_native_provenance_corruption(bad):
    config=graph();actual=records(config)
    if bad=='value':actual[1]['typed_parameters'][1]['value']=3.
    elif bad=='binding':actual[1]['typed_parameters'][-1]['value']=99
    elif bad=='count':actual.pop()
    elif bad=='handle':actual[0]['handle']=1
    elif bad=='kind':actual[0]['indicator_type']='RSI'
    else:actual[0]['typed_parameters'][0]['position']=2
    with pytest.raises(ValueError):config.validate_native_records(actual)


def test_graph_rejects_cycles_unused_nodes_nonzero_buffers_and_saved_handles():
    config=graph()
    with pytest.raises(ValueError,match='precede'):
        replace(config,nodes=(config.nodes[0],replace(config.nodes[1],bindings=(SourceBinding(2,1),))))
    with pytest.raises(ValueError,match='unused'):
        replace(config,nodes=(config.nodes[0],replace(config.nodes[1],bindings=(),parameters=(*config.parameters[:-1],TypedParameter(7,1)))))
    with pytest.raises(ValueError,match='buffer 0'):SourceBinding(2,0,1)
    with pytest.raises(ValueError,match='zero placeholders'):
        replace(config.nodes[-1],parameters=(*config.parameters[:-1],TypedParameter(7,20)))
    with pytest.raises(ValueError,match='adapter'):
        replace(config.nodes[0],timing_contract='H4 source on H1')
    with pytest.raises(ValueError,match='adapter'):
        replace(config.nodes[0],parameters=tuple(TypedParameter(7,v) for v in (3,1,0,1)))
    with pytest.raises(ValueError,match='EA-local'):
        replace(config.nodes[-1],input_contract='declared_handle_inputs')


def test_depth_budget_and_native_input_budget():
    definition=graph().definition
    first=SourceNode('CUSTOM',(TypedParameter(7,1),),definition,(), 'short_apply_to')
    nodes=[first]
    for i in range(1,8):
        nodes.append(SourceNode('CUSTOM',(TypedParameter(7,0),),definition,(SourceBinding(0,i-1),),'short_apply_to'))
    assert len(SourceGraphConfiguration(tuple(nodes)).nodes)==8
    nodes.append(replace(nodes[-1],bindings=(SourceBinding(0,7),)))
    with pytest.raises(ValueError,match='depth'):SourceGraphConfiguration(tuple(nodes))
    with pytest.raises(ValueError):SourceNode('MA',(TypedParameter(7,1),)*65)


def test_native_selector_alias_is_confined_to_declared_source_slots():
    config=graph();actual=records(config)
    actual[-1]['typed_parameters'][-1]['value']=8
    config.validate_native_records(actual)
    actual[-1]['typed_parameters'][1]['value']=8
    with pytest.raises(ValueError):config.validate_native_records(actual)
    actual=records(config);actual[-1]['effective_parameters'][-1]['value']=8
    with pytest.raises(ValueError):config.validate_native_records(actual)


def test_color_none_keeps_signed_creation_and_unsigned_returned_alias():
    node=SourceNode('CUSTOM',(TypedParameter(6,-1,'Color'),),graph().definition)
    config=SourceGraphConfiguration((node,))
    record={'node':0,'indicator_type':'CUSTOM','handle':20,
        'effective_parameters':[{'position':0,'mql_type':14,'value':'\\Indicators\\fixture'},
                                {'position':1,'mql_type':6,'value':-1}],
        'typed_parameters':[{'position':0,'mql_type':14,'value':'\\Indicators\\fixture'},
                            {'position':1,'mql_type':8,'value':4294967295}]}
    config.validate_native_records([record])
    record['effective_parameters'][1]['value']=4294967295
    with pytest.raises(ValueError):config.validate_native_records([record])
