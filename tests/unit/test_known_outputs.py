from dataclasses import replace
import json
from pathlib import Path

import pytest

from indicator_lab.configurations import configuration_from_profile,TypedParameter
from indicator_lab.library import IndicatorDefinition
from indicator_lab.profile_templates import bind_template,known_output_profile


def waddah():
    doc=json.loads(Path('examples/profiles/waddah_attar_explosion.default.json').read_text())
    definition=IndicatorDefinition(1,'a'*64,doc['binary_relative_path']+'.ex5',doc['binary_sha256'])
    return configuration_from_profile(definition,doc)


def test_waddah_known_outputs_follow_explicit_parameter_invariant_contract():
    original=waddah()
    edited=replace(original,parameters=(replace(original.parameters[0],value=10),*original.parameters[1:]))
    profile,origin=known_output_profile(edited)
    assert [b.index for b in profile.buffers]==[0,1,2]
    assert [b.name for b in profile.buffers]==['Signal Line','MACD histogram magnitude','MACD histogram color']
    assert [b.sentinels for b in profile.buffers]==[(0.,),(0.,),()]
    assert all(b.configuration_id==edited.configuration_id and b.plot_shift==b.availability_lag_bars==0 for b in profile.buffers)
    assert 'source SHA-256' in origin and original.configuration_id!=edited.configuration_id
    assert original.parameters[0].value==20


@pytest.mark.parametrize('family',['moving_average','zero_centred_oscillator','two_line_crossover','colour_index','multi_buffer_bands'])
def test_family_discriminator_keeps_buffer_layouts_separate_while_period_changes(family):
    doc=json.loads((Path('examples/profiles/families')/(family+'.json')).read_text())
    bound=bind_template(IndicatorDefinition(1,'a'*64,doc['binary_relative_path'],doc['binary_sha256']),doc)
    edited=replace(bound.configuration,parameters=tuple(replace(p,value=7) if i==1 else p for i,p in enumerate(bound.configuration.parameters)))
    profile,_=known_output_profile(edited)
    assert [(b.index,b.name,b.role,b.sentinels) for b in profile.buffers]==[(b.index,b.name,b.role,b.sentinels) for b in bound.buffers.buffers]
    assert all(b.configuration_id==edited.configuration_id for b in profile.buffers)
    if family=='colour_index':assert all(not b.sentinels for b in profile.buffers)


def test_changed_binary_path_types_and_unknown_family_are_not_given_known_roles():
    config=waddah()
    assert known_output_profile(replace(config,definition=replace(config.definition,binary_sha256='0'*64))) is None
    assert known_output_profile(replace(config,definition=replace(config.definition,relative_path='other/waddah_attar_explosion.ex5'))) is None
    assert known_output_profile(replace(config,parameters=(TypedParameter(13,20.),*config.parameters[1:]))) is None


def test_output_contract_files_are_confined_and_ambiguous_mappings_are_not_chosen(tmp_path):
    config=waddah();source=Path('examples/profiles/waddah_attar_explosion.default.json')
    root=tmp_path/'profiles';root.mkdir()
    outside=tmp_path/'outside.json';outside.write_bytes(source.read_bytes())
    manifest={'schema':'indicator_lab.output_contracts','schema_version':1,
              'contracts':[{'profile':'../outside.json','fixed_input_positions':[]}]}
    path=root/'output_contracts.json';path.write_text(json.dumps(manifest))
    assert known_output_profile(config,root) is None
    first=json.loads(source.read_text());second=json.loads(source.read_text());second['buffers'][0]['name']='Conflicting name'
    (root/'first.json').write_text(json.dumps(first));(root/'second.json').write_text(json.dumps(second))
    manifest['contracts']=[{'profile':name,'fixed_input_positions':[]} for name in ('first.json','second.json')]
    path.write_text(json.dumps(manifest))
    assert known_output_profile(config,root) is None
