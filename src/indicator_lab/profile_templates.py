"""Explicit source-backed example templates bound to an exact EX5 definition."""
from dataclasses import dataclass
from pathlib import PureWindowsPath

from .configurations import IndicatorConfiguration,BufferDefinition
from .input_metadata import InputMetadata,ParameterSpec
from .features import BAR_FIELDS,FeatureDefinition,compile_expression
from .probing import BufferProfile
from .signals import SignalDefinition


@dataclass(frozen=True)
class BoundProfile:
    name:str
    family:str
    metadata:InputMetadata
    configuration:IndicatorConfiguration
    buffers:BufferProfile
    feature:FeatureDefinition
    signal:SignalDefinition

    def save(self,store,alias):
        store.save_configuration(self.configuration,alias)
        store.save_input_metadata(self.metadata,alias)
        for kind,value in [('buffers',self.buffers),('feature',self.feature),('signal',self.signal)]:
            store.save_research_definition(kind,value.to_dict(),alias)


def bind_template(definition,document):
    required={'schema','schema_version','name','family','binary_relative_path','binary_sha256','source_sha256',
              'default_provenance','inputs','overrides','buffers','feature_expression','long_expression','short_expression','signal_mode'}
    if (not isinstance(document,dict) or set(document)!=required or document['schema']!='indicator_lab.example_profile'
            or type(document['schema_version']) is not int or document['schema_version']!=1):raise ValueError('Unsupported example profile schema')
    if (document['binary_sha256']!=definition.binary_sha256
            or PureWindowsPath(document['binary_relative_path'])!=PureWindowsPath(definition.relative_path)):
        raise ValueError('Example profile does not match the selected EX5 path/hash')
    metadata=InputMetadata(definition,tuple(ParameterSpec.from_dict(p) for p in document['inputs']),document['default_provenance'])
    parameters=list(metadata.factory_configuration().parameters);positions=set()
    for override in document['overrides']:
        if not isinstance(override,dict) or set(override)!={'position','value'}:raise ValueError('Invalid template override')
        position=override['position']
        if type(position) is not int or not 0<=position<len(parameters) or position in positions:raise ValueError('Invalid/duplicate override position')
        positions.add(position);parameters[position]=metadata.parameters[position].validate(override['value'])
    config=IndicatorConfiguration(definition,tuple(parameters));key=config.configuration_id
    buffers=BufferProfile(key,tuple(BufferDefinition(configuration_id=key,**{**b,'sentinels':tuple(b['sentinels'])}) for b in document['buffers']))
    columns=BAR_FIELDS|{'buffer_'+str(b.index) for b in buffers.buffers}
    feature=FeatureDefinition.from_expression(key,compile_expression(document['feature_expression'],columns))
    signal=SignalDefinition.from_expressions(key,compile_expression(document['long_expression'],columns),compile_expression(document['short_expression'],columns),document['signal_mode'])
    return BoundProfile(document['name'],document['family'],metadata,config,buffers,feature,signal)
