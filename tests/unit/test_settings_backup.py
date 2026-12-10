import json

import pytest

from indicator_lab.configurations import BufferDefinition,IndicatorConfiguration,TypedParameter
from indicator_lab.domain import canonical_json,digest
from indicator_lab.library import LibraryStore
from indicator_lab.probing import BufferProfile
from indicator_lab.settings_backup import export_settings,import_settings


def test_settings_backup_restore_is_mergeable_and_requires_rescan(indicator_catalog,tmp_path):
    data,source,row,config=indicator_catalog
    source.set_preferences(row['location_id'],favourite=True)
    profile=BufferProfile(config.configuration_id,(BufferDefinition(config.configuration_id,0,'Output'),))
    source.save_research_definition('buffers',profile.to_dict(),'Outputs')
    path=tmp_path/'settings.json';export_settings(source,path)
    second=tmp_path/'settings-second.json';export_settings(source,second);assert path.read_bytes()==second.read_bytes()
    target=LibraryStore(tmp_path/'restored.sqlite3');result=import_settings(target,path)
    assert result['added_names']==2 and result['renamed_conflicts']==0
    assert target.load_configuration('fixture')==config
    assert BufferProfile.from_dict(target.research_definitions('buffers',config.configuration_id)[0]['document'])==profile
    restored=target.entries()[0];assert restored['favourite'] and not restored['observed']
    with pytest.raises(ValueError,match='unobserved'):target.active_location(config)
    target.refresh(data/'MQL5'/'Indicators')
    assert target.active_location(config)['favourite']
    assert import_settings(target,path)['added_names']==0
    with pytest.raises(FileExistsError):export_settings(source,path)


def test_conflicting_aliases_are_preserved_and_renamed(indicator_catalog,tmp_path):
    data,source,_,config=indicator_catalog
    backup=tmp_path/'settings.json';export_settings(source,backup)
    target=LibraryStore(tmp_path/'target.sqlite3');target.refresh(data/'MQL5'/'Indicators')
    other=IndicatorConfiguration(config.definition,(TypedParameter(7,3),));target.save_configuration(other,'fixture')
    result=import_settings(target,backup)
    assert result['renamed_conflicts']==1
    assert target.load_configuration('fixture')==other
    assert target.load_configuration('fixture (restored 2)')==config


def test_research_and_metadata_name_conflicts_are_preserved(indicator_catalog,tmp_path):
    from indicator_lab.input_metadata import InputMetadata
    data,source,_,config=indicator_catalog
    first=BufferProfile(config.configuration_id,(BufferDefinition(config.configuration_id,0,'First'),))
    source.save_research_definition('buffers',first.to_dict(),'Outputs')
    source.save_input_metadata(InputMetadata(config.definition,(),'Original defaults'),'Defaults')
    backup=tmp_path/'settings.json';export_settings(source,backup)
    target=LibraryStore(tmp_path/'target.sqlite3');target.refresh(data/'MQL5'/'Indicators')
    target.save_configuration(config,'fixture')
    second=BufferProfile(config.configuration_id,(BufferDefinition(config.configuration_id,1,'Second'),))
    target.save_research_definition('buffers',second.to_dict(),'Outputs')
    target.save_input_metadata(InputMetadata(config.definition,(),'Current defaults'),'Defaults')
    result=import_settings(target,backup,target_root=data/'MQL5'/'Indicators')
    assert result['renamed_conflicts']==2
    assert {row['alias'] for row in target.research_definitions('buffers',config.configuration_id)}=={'Outputs','Outputs (restored 2)'}
    assert {row['alias'] for row in target.input_metadata_aliases(config.definition.definition_id)}=={'Defaults','Defaults (restored 2)'}


def test_restored_settings_rebind_only_to_unique_exact_binary(indicator_catalog,tmp_path):
    import shutil
    from indicator_lab.input_metadata import InputMetadata
    data,source,row,config=indicator_catalog;source.set_preferences(row['location_id'],favourite=True)
    profile=BufferProfile(config.configuration_id,(BufferDefinition(config.configuration_id,0,'Output'),))
    source.save_research_definition('buffers',profile.to_dict(),'Outputs')
    source.save_input_metadata(InputMetadata(config.definition,(),'Synthetic source metadata'),'Defaults')
    backup=tmp_path/'settings.json';export_settings(source,backup)
    new_root=tmp_path/'new-terminal'/'MQL5'/'Indicators';new_root.mkdir(parents=True)
    shutil.copyfile(data/'MQL5'/'Indicators'/'fixture.ex5',new_root/'fixture.ex5')
    target=LibraryStore(tmp_path/'target.sqlite3');target.refresh(new_root)
    result=import_settings(target,backup,target_root=new_root)
    restored=target.load_configuration('fixture')
    assert result['rebound_configurations']==1 and restored.definition!=config.definition
    assert restored.definition.binary_sha256==config.definition.binary_sha256
    assert target.active_location(restored)['favourite']
    rebound=BufferProfile.from_dict(target.research_definitions('buffers',restored.configuration_id)[0]['document'])
    assert rebound.configuration_id==restored.configuration_id and rebound.buffers[0].configuration_id==restored.configuration_id
    assert target.input_metadata_aliases(restored.definition.definition_id)[0]['document']['definition']['scope_id']==restored.definition.scope_id


def test_changed_binary_does_not_rebind_settings(indicator_catalog,tmp_path):
    import shutil
    data,source,_,config=indicator_catalog;backup=tmp_path/'settings.json';export_settings(source,backup)
    new_root=tmp_path/'new-terminal'/'MQL5'/'Indicators';new_root.mkdir(parents=True)
    shutil.copyfile(data/'MQL5'/'Indicators'/'fixture.ex5',new_root/'fixture.ex5')
    target=LibraryStore(tmp_path/'target.sqlite3');target.refresh(new_root)
    (new_root/'fixture.ex5').write_bytes(b'different binary after scan')
    result=import_settings(target,backup,target_root=new_root)
    assert result['rebound_configurations']==0 and target.load_configuration('fixture')==config
    with pytest.raises(ValueError,match='unobserved'):target.active_location(config)


def test_rebinding_preserves_source_graph_and_parameter_plan(indicator_catalog,tmp_path):
    import shutil
    from indicator_lab.input_metadata import InputMetadata,ParameterDimension,ParameterPlan,ParameterSpec
    from indicator_lab.source_graph import SourceBinding,SourceGraphConfiguration,SourceNode
    data,source,_,config=indicator_catalog
    upstream=SourceNode('CUSTOM',(),config.definition)
    downstream=SourceNode('CUSTOM',(TypedParameter(7,0),),config.definition,(SourceBinding(0,0),),'short_apply_to')
    graph=SourceGraphConfiguration((upstream,downstream));source.save_configuration(graph,'Graph')
    metadata=InputMetadata(config.definition,(ParameterSpec('Period',7,1),),'Synthetic defaults')
    base=metadata.factory_configuration();source.save_configuration(base,'Grid base')
    plan=ParameterPlan(base,metadata,(ParameterDimension.values(0,[1,2]),),10)
    source.save_research_definition('parameter_plan',plan.to_dict(),'Grid')
    backup=tmp_path/'settings.json';export_settings(source,backup)
    new_root=tmp_path/'other'/'MQL5'/'Indicators';new_root.mkdir(parents=True)
    shutil.copyfile(data/'MQL5'/'Indicators'/'fixture.ex5',new_root/'fixture.ex5')
    target=LibraryStore(tmp_path/'target.sqlite3');target.refresh(new_root);import_settings(target,backup,target_root=new_root)
    restored_graph=target.load_configuration('Graph');restored_base=target.load_configuration('Grid base')
    assert len(restored_graph.nodes)==2 and all(node.definition==restored_base.definition for node in restored_graph.nodes)
    restored_plan=ParameterPlan.from_dict(target.research_definitions('parameter_plan',restored_base.configuration_id)[0]['document'])
    assert restored_plan.configuration==restored_base and restored_plan.axis_values()==plan.axis_values()


def test_source_graph_is_not_partially_rebound(indicator_catalog,tmp_path):
    import shutil
    from indicator_lab.library import IndicatorDefinition
    from indicator_lab.source_graph import SourceBinding,SourceGraphConfiguration,SourceNode
    data,source,_,config=indicator_catalog;root=data/'MQL5'/'Indicators'
    (root/'second.ex5').write_bytes(b'another synthetic binary');source.refresh(root)
    second=next(row for row in source.entries() if row['relative_path']=='second.ex5')
    definition=IndicatorDefinition(**{key:second[key] for key in ('schema_version','scope_id','relative_path','binary_sha256')})
    graph=SourceGraphConfiguration((SourceNode('CUSTOM',(),definition),
        SourceNode('CUSTOM',(TypedParameter(7,0),),config.definition,(SourceBinding(0,0),),'short_apply_to')))
    source.save_configuration(graph,'Graph');backup=tmp_path/'settings.json';export_settings(source,backup)
    new_root=tmp_path/'other'/'MQL5'/'Indicators';new_root.mkdir(parents=True)
    shutil.copyfile(root/'fixture.ex5',new_root/'fixture.ex5')
    target=LibraryStore(tmp_path/'target.sqlite3');target.refresh(new_root);import_settings(target,backup,target_root=new_root)
    assert target.load_configuration('Graph')==graph


def test_modified_or_cross_linked_backup_is_rejected_atomically(indicator_catalog,tmp_path):
    _,source,_,config=indicator_catalog
    profile=BufferProfile(config.configuration_id,(BufferDefinition(config.configuration_id,0,'Output'),))
    source.save_research_definition('buffers',profile.to_dict(),'Outputs')
    path=tmp_path/'settings.json';export_settings(source,path);document=json.loads(path.read_text())
    document['settings']['research_aliases'][0][2]='different-configuration'
    document['sha256']=digest(canonical_json(document['settings']));path.write_bytes(canonical_json(document))
    target=LibraryStore(tmp_path/'target.sqlite3')
    with pytest.raises(ValueError,match='matching saved settings'):import_settings(target,path)
    assert target.configuration_aliases()==[] and target.entries()==[]
    document['sha256']='0'*64;path.write_bytes(canonical_json(document))
    with pytest.raises(ValueError,match='checksum'):import_settings(target,path)


def test_cancelled_restore_rolls_back_partial_inserts(indicator_catalog,tmp_path,monkeypatch):
    import indicator_lab.settings_backup as module
    _,source,_,_=indicator_catalog;path=tmp_path/'settings.json';export_settings(source,path)
    target=LibraryStore(tmp_path/'target.sqlite3');original=module._validate;state={'validated':False,'checks':0}
    def validate(payload,cancelled):
        original(payload,cancelled);state['validated']=True
    def cancelled():
        if state['validated']:state['checks']+=1
        return state['checks']>=3
    monkeypatch.setattr(module,'_validate',validate)
    with pytest.raises(RuntimeError,match='cancelled'):import_settings(target,path,cancelled=cancelled)
    assert target.configuration_aliases()==[] and target.entries()==[]
    with target.connect() as db:assert db.execute('SELECT COUNT(*) FROM definitions').fetchone()[0]==0


def test_settings_backup_cli_roundtrip(indicator_catalog,tmp_path):
    from indicator_lab.cli import main
    _,source,_,config=indicator_catalog;backup=tmp_path/'settings.json';target=tmp_path/'target.sqlite3'
    assert main(['settings-backup','--database',str(source.path),'export',str(backup)])==0
    assert main(['settings-backup','--database',str(target),'import',str(backup)])==0
    assert LibraryStore(target).load_configuration('fixture')==config
