from dataclasses import replace
import json

import pytest

from indicator_lab.input_metadata import InputMetadata,ParameterSpec,EnumChoice,ParameterDimension,ParameterPlan
from indicator_lab.library import IndicatorDefinition
from indicator_lab.domain import canonical_json


def metadata(*specs):
    return InputMetadata(IndicatorDefinition(1,'a'*64,'fixture.ex5','b'*64),tuple(specs),'Explicit unit fixture defaults, not MT5 discovery')


def test_typed_enum_labels_defaults_and_metadata_roundtrip():
    value=metadata(ParameterSpec('Price',7,1,choices=(EnumChoice('Close',1),EnumChoice('Median',5))))
    assert InputMetadata.from_dict(json.loads(canonical_json(value.to_dict())))==value
    assert value.factory_configuration().parameters[0].value==1
    with pytest.raises(ValueError,match='choices'):value.parameters[0].validate(2)
    changed=replace(value,parameters=(replace(value.parameters[0],label='Friendly price'),))
    assert changed.metadata_id!=value.metadata_id
    assert changed.factory_configuration()==value.factory_configuration()


@pytest.mark.parametrize('bad',[
    {'default':0,'minimum':1},{'default':10,'maximum':9},{'default':1,'minimum':3,'maximum':2},
    {'default':1,'choices':(EnumChoice('One',1),EnumChoice('Duplicate',1))},
    {'default':1,'choices':(EnumChoice('One',1),EnumChoice('One',2))},
    {'default':True},{'default':1,'name':'bad\nname'},
])
def test_invalid_semantic_metadata_rejected(bad):
    with pytest.raises(ValueError):ParameterSpec(**{'name':'Period','mql_type':7,**bad})


def test_float32_choices_and_axes_cannot_silently_duplicate_after_rounding():
    spec=ParameterSpec('Float',12,1.)
    with pytest.raises(ValueError,match='Duplicate'):ParameterDimension.values(0,[1.,1.+1e-10]).expanded_values(spec)
    with pytest.raises(ValueError,match='Duplicate'):replace(spec,choices=(EnumChoice('A',1.),EnumChoice('B',1.+1e-10)))


@pytest.mark.parametrize('kind,start,stop,step,expected',[(7,1,6,2,(1,3,5)),(8,10,4,-2,(10,8,6,4)),
    (9,10,0,-5,(10,5,0)),(13,.1,.3,.1,(.1,.2,.3)),(7,3,3,1,(3,))])
def test_exact_inclusive_bounded_ranges(kind,start,stop,step,expected):
    spec=ParameterSpec('Value',kind,start)
    assert ParameterDimension.range(0,start,stop,step).expanded_values(spec)==expected


@pytest.mark.parametrize('start,stop,step',[(1,5,0),(1,5,-1),(5,1,1),(0,10000,1),(1.,2.,.5)])
def test_invalid_or_too_large_integer_ranges_rejected(start,stop,step):
    with pytest.raises(ValueError):ParameterDimension.range(0,start,stop,step).expanded_values(ParameterSpec('Integer',7,1))


def test_extreme_double_range_is_bounded_before_materializing():
    with pytest.raises(ValueError,match='1000'):ParameterDimension.range(0,0.,1e308,1e-308).expanded_values(ParameterSpec('Double',13,1.))


def test_boolean_string_lists_preserve_types_and_contents():
    assert ParameterDimension.values(0,[False,True]).expanded_values(ParameterSpec('Flag',1,False))==(False,True)
    values=('', 'quote",\nΩ', '  spaced  ')
    assert ParameterDimension.values(0,values).expanded_values(ParameterSpec('Text',14,''))==values
    with pytest.raises(ValueError):ParameterDimension.range(0,0,1,1).expanded_values(ParameterSpec('Flag',1,False))


def test_plan_cartesian_order_snapshot_and_budget():
    meta=metadata(ParameterSpec('Period',7,5),ParameterSpec('Width',13,2.))
    plan=ParameterPlan(meta.factory_configuration(),meta,(ParameterDimension.values(0,[5,10]),ParameterDimension.range(1,2.,3.,.5)),6)
    assert plan.estimate()['planned_configurations']==6
    assert [(c.parameters[0].value,c.parameters[1].value) for c in plan.configurations()]==[(5,2.),(5,2.5),(5,3.),(10,2.),(10,2.5),(10,3.)]
    assert ParameterPlan.from_dict(json.loads(canonical_json(plan.to_dict())))==plan
    too_small=replace(plan,configuration_budget=5)
    assert not too_small.estimate()['within_budget']
    with pytest.raises(ValueError,match='budget'):next(too_small.configurations())


def test_huge_cartesian_estimate_does_not_expand_or_silently_prune():
    meta=metadata(*(ParameterSpec(f'P{i}',7,0) for i in range(10)))
    plan=ParameterPlan(meta.factory_configuration(),meta,tuple(ParameterDimension.range(i,0,999,1) for i in range(10)),1)
    assert plan.estimate()['planned_configurations']==10**30
    with pytest.raises(ValueError,match='budget'):next(plan.configurations())


def test_wrong_definition_types_and_duplicate_axis_positions_fail():
    meta=metadata(ParameterSpec('Period',7,5))
    axis=ParameterDimension.values(0,[5,10])
    with pytest.raises(ValueError):ParameterPlan(meta.factory_configuration(),meta,(axis,axis))
    with pytest.raises(ValueError):ParameterPlan(meta.factory_configuration(),replace(meta,definition=IndicatorDefinition(1,'f'*64,'fixture.ex5','b'*64)),(axis,))
    with pytest.raises(ValueError):ParameterPlan(meta.factory_configuration(),meta,(axis,),True)


@pytest.mark.parametrize('family',['moving_average','zero_centred_oscillator','two_line_crossover','colour_index','multi_buffer_bands'])
def test_five_explicit_templates_bind_one_configured_instance(family):
    from pathlib import Path
    from indicator_lab.profile_templates import bind_template
    document=json.loads((Path('examples/profiles/families')/(family+'.json')).read_text())
    definition=IndicatorDefinition(1,'a'*64,document['binary_relative_path'],document['binary_sha256'])
    bound=bind_template(definition,document)
    assert bound.family==family and bound.metadata.factory_configuration().parameters[0].value==0
    assert bound.configuration.parameters[0].value==['moving_average','zero_centred_oscillator','two_line_crossover','colour_index','multi_buffer_bands'].index(family)
    assert bound.signal.configuration_id==bound.feature.configuration_id==bound.buffers.configuration_id==bound.configuration.configuration_id
    with pytest.raises(ValueError,match='path/hash'):bind_template(replace(definition,binary_sha256='0'*64),document)
