from dataclasses import replace
import json

import pytest

from indicator_lab.bridge import submit
from indicator_lab.configurations import BufferDefinition,ConfiguredExtractionRequest,IndicatorConfiguration,TypedParameter
from indicator_lab.domain import canonical_json,digest
from indicator_lab.library import IndicatorDefinition,LibraryStore
from indicator_lab.probing import verify_configuration_location
from indicator_lab.source_graph import SourceGraphConfiguration,SourceNode,SourceBinding
from indicator_lab.storage import import_bundle,load_bundle


def configured_store(tmp_path):
    terminal=tmp_path/'terminal';root=terminal/'MQL5/Indicators';root.mkdir(parents=True)
    (terminal/'MQL5/Files').mkdir()
    for name in ('root','source'):(root/(name+'.ex5')).write_bytes(name.encode())
    store=LibraryStore(tmp_path/'library.sqlite3');rows=store.refresh(root)['records']
    definitions={r['relative_path']:IndicatorDefinition(**{k:r[k] for k in ('schema_version','scope_id','relative_path','binary_sha256')}) for r in rows}
    source=SourceNode('CUSTOM',(TypedParameter(13,2.),TypedParameter(13,1.),TypedParameter(7,1)),definitions['source.ex5'],input_contract='short_apply_to')
    root_node=SourceNode('CUSTOM',(TypedParameter(13,3.),TypedParameter(13,2.),TypedParameter(7,0)),definitions['root.ex5'],(SourceBinding(2,0),),'short_apply_to')
    return terminal,store,rows,SourceGraphConfiguration((source,root_node))


def test_submission_and_dependency_enablement_hash_checks(tmp_path):
    terminal,store,rows,graph=configured_store(tmp_path)
    store.save_configuration(graph,'graph');assert store.load_configuration('graph')==graph
    verify_configuration_location(store,graph,terminal)
    request=ConfiguredExtractionRequest('c'*32,'d'*16,'EURUSD','H1',1,2,graph,(BufferDefinition(graph.configuration_id,0),),0)
    mailbox=terminal/'MQL5/Files/IndicatorLab/v1';job=submit(mailbox,request)
    assert (job/'sources.csv').read_bytes()==graph.sources_csv()
    assert (mailbox/'request.csv').read_bytes().splitlines()[0].endswith(b',sources_sha256')
    source_row=next(r for r in rows if r['relative_path']=='source.ex5')
    store.set_preferences(source_row['location_id'],enabled=False)
    with pytest.raises(ValueError,match='disabled'):verify_configuration_location(store,graph,terminal)
    store.set_preferences(source_row['location_id'],enabled=True)
    (terminal/'MQL5/Indicators/source.ex5').write_bytes(b'changed dependency')
    with pytest.raises(ValueError,match='changed'):verify_configuration_location(store,graph,terminal)


def test_qt_graph_builder_preserves_links_when_saving_and_cloning(tmp_path):
    from PySide6.QtWidgets import QApplication
    from indicator_lab.configuration_gui import ConfigurationDialog
    from indicator_lab.source_graph_gui import SourceGraphDialog
    from indicator_lab.input_metadata import InputMetadata,ParameterSpec
    app=QApplication.instance() or QApplication([])
    terminal,store,rows,graph=configured_store(tmp_path)
    root=graph.nodes[-1]
    scalar=IndicatorConfiguration(root.definition,root.parameters[:-1])
    editor=SourceGraphDialog(store,scalar)
    editor.build_source()
    built=editor.parsed_graph()
    assert len(built.nodes)==2 and built.nodes[-1].bindings==(SourceBinding(2,0),)
    assert built.parameters[-1].value==0
    editor.apply_graph();assert editor.result_configuration==built
    row=next(r for r in rows if r['relative_path']=='root.ex5')
    dialog=ConfigurationDialog(store,row);dialog.set_configuration(built)
    assert not dialog.table.isEnabled()
    dialog.alias.setText('graph clone');dialog.save()
    assert dialog.current_configuration()==built==store.load_configuration('graph clone')
    with pytest.raises(ValueError,match='cannot replace'):
        dialog.apply_metadata(InputMetadata(root.definition,tuple(ParameterSpec(p.name or str(i),p.mql_type,p.value) for i,p in enumerate(built.parameters)),'test defaults'))
    with pytest.raises(ValueError,match='discard dependencies'):dialog.open_parameter_plan()
    editor.editor.setPlainText('{"schema_version":2,"nodes":[]}')
    editor.apply_graph();assert 'at most' in editor.message.text()
    dialog.close();editor.close()


def native_graph_bundle(bundle):
    original=load_bundle(bundle)
    definition=IndicatorDefinition(1,'a'*64,'root.ex5','b'*64)
    source=SourceNode('MA',tuple(TypedParameter(7,v) for v in (3,0,0,1)))
    root=SourceNode('CUSTOM',(TypedParameter(13,2.),TypedParameter(13,1.),TypedParameter(7,0)),definition,(SourceBinding(2,0),),'short_apply_to')
    graph=SourceGraphConfiguration((source,root))
    request=ConfiguredExtractionRequest('c'*32,'d'*16,'EURUSD','H1',int(original.bars.bar_open_timestamp.iloc[0]),
        int(original.bars.bar_open_timestamp.iloc[-1]),graph,(BufferDefinition(graph.configuration_id,0),),original.manifest['warmup_rows'])
    values=[{'node':0,'indicator_type':'MA','handle':20,'typed_parameters':[{'position':i,'mql_type':7,'value':p.value} for i,p in enumerate(source.parameters)]},
        {'node':1,'indicator_type':'CUSTOM','handle':21,'typed_parameters':[{'position':0,'mql_type':14,'value':'\\Indicators\\root'},
          {'position':1,'mql_type':13,'value':2.},{'position':2,'mql_type':13,'value':1.},{'position':3,'mql_type':7,'value':20}]}]
    import copy
    for record in values:record['effective_parameters']=copy.deepcopy(record['typed_parameters'])
    values[-1]['typed_parameters'][-1]['value']=8
    manifest=original.manifest;manifest.update(protocol_version=3,job_id=request.job_id)
    manifest['indicator']={'kind':'custom_sources','relative_path':'root','sha256':'b'*64,'plot_shift':0,'availability_lag_bars':0,
        'configuration':graph.to_dict(),'configuration_id':graph.configuration_id,'buffers':[b.__dict__ for b in request.buffers],
        'parameters_sha256':digest(graph.parameters_csv()),'buffers_sha256':digest(request.buffers_csv()),'sources_sha256':digest(graph.sources_csv()),
        'typed_parameters':values[-1]['typed_parameters'],'source_nodes':values}
    manifest['provenance'].update(terminal_id=request.terminal_id,requested_start=request.start,requested_stop=request.stop,
        missing_buffer_cells=int(original.bars.buffer_0.isna().sum()))
    write_manifest(bundle,manifest)
    return graph,manifest


def write_manifest(folder,manifest):
    raw=canonical_json(manifest);(folder/'manifest.json').write_bytes(raw);(folder/'COMPLETE').write_text(digest(raw)+'\n')


def test_graph_bundle_roundtrip_preserves_root_scope_and_import(bundle,tmp_path):
    graph,manifest=native_graph_bundle(bundle)
    data=load_bundle(bundle);assert data.configuration_id==graph.configuration_id
    assert data.buffer_columns==['buffer_0'] and data.buffer_definitions[0].configuration_id==graph.configuration_id
    result,folder=import_bundle(bundle,tmp_path/'store')
    assert result.dataset_id==load_bundle(folder/'raw').dataset_id


@pytest.mark.parametrize('bad',['source_hash','binding','selector','effective','root','node_count','protocol'])
def test_loader_rejects_graph_provenance_corruption_after_rehash(bundle,bad):
    graph,manifest=native_graph_bundle(bundle);indicator=manifest['indicator']
    if bad=='source_hash':indicator['sources_sha256']='f'*64
    elif bad=='binding':indicator['source_nodes'][0]['handle']=42
    elif bad=='selector':indicator['source_nodes'][-1]['typed_parameters'][-1]['value']=9
    elif bad=='effective':indicator['source_nodes'][-1]['effective_parameters'][1]['value']=9
    elif bad=='root':indicator['typed_parameters']=[*indicator['typed_parameters'][:-1]]
    elif bad=='protocol':manifest['protocol_version']=2
    else:indicator['source_nodes'].pop()
    write_manifest(bundle,manifest)
    with pytest.raises(ValueError):load_bundle(bundle)
