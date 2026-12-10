"""Explicit source-backed example templates bound to an exact EX5 definition."""
from dataclasses import dataclass,replace
from pathlib import Path,PureWindowsPath
import json
import re

from .configurations import IndicatorConfiguration,BufferDefinition,configuration_from_profile
from .input_metadata import InputMetadata,ParameterSpec
from .features import BAR_FIELDS,FeatureDefinition,compile_expression
from .probing import BufferProfile
from .signals import SignalDefinition
from .domain import digest
from .library import confined_hash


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


def known_output_profile(configuration,directory=None):
    """Use explicit bundled output contracts, never data-based role inference.

    Contracts declare which inputs determine the output layout. Changing another
    input creates new buffer definitions for the current configuration; it does
    not carry a different family's rules or modify any saved profile.
    """
    if type(configuration) is not IndicatorConfiguration:return None
    root=Path(directory) if directory is not None else Path(__file__).resolve().parents[2]/'examples/profiles'
    def read(path):
        sha,_=confined_hash(path,root.resolve(strict=True),lambda:False,1024*1024)
        with path.open('rb') as stream:raw=stream.read(1024*1024+1)
        if len(raw)>1024*1024 or digest(raw)!=sha:raise ValueError('Unstable output metadata')
        return json.loads(raw.decode('utf-8-sig')),sha
    try:
        manifest,contract_sha=read(root/'output_contracts.json')
        if (set(manifest)!={'schema','schema_version','contracts'} or manifest['schema']!='indicator_lab.output_contracts'
            or type(manifest['schema_version']) is not int or manifest['schema_version']!=1
            or not isinstance(manifest['contracts'],list) or len(manifest['contracts'])>64):return None
    except (OSError,ValueError,TypeError):return None
    matches={}
    for contract in manifest['contracts']:
        try:
            if not isinstance(contract,dict) or set(contract)!={'profile','fixed_input_positions'}:continue
            relative=PureWindowsPath(contract['profile'])
            if relative.is_absolute() or '..' in relative.parts or relative.suffix!='.json':continue
            document,profile_sha=read(root.joinpath(*relative.parts))
            if not re.fullmatch('[a-f0-9]{64}',document['source_sha256']):continue
            if document['schema']=='indicator_lab.example_profile':
                bound=bind_template(configuration.definition,document)
                expected=bound.configuration;buffers=bound.buffers.buffers
                bound.metadata.validate_configuration(configuration)
            elif document['schema']=='phase1-source-backed-indicator-profile':
                expected=configuration_from_profile(configuration.definition,document)
                timing=document['timing']
                if timing['same_timeframe'] is not True or timing['closed_bars_only'] is not True:continue
                buffers=tuple(BufferDefinition(expected.configuration_id,b['index'],b['name'],b['role'],
                    (b['source_declared_plot_empty'],) if 'source_declared_plot_empty' in b else (),
                    timing['plot_shift'],timing['availability_lag_bars']) for b in document['buffers'] if b['usable'] is True)
            else:continue
            actual=configuration.parameters;declared=expected.parameters;fixed=contract['fixed_input_positions']
            if (not isinstance(fixed,list) or len(set(fixed))!=len(fixed)
                or any(type(i) is not int or not 0<=i<len(declared) for i in fixed)
                or len(actual)!=len(declared) or any(a.mql_type!=b.mql_type for a,b in zip(actual,declared))
                or any(actual[i].value!=declared[i].value for i in fixed)):continue
            profile=BufferProfile(configuration.configuration_id,tuple(replace(b,configuration_id=configuration.configuration_id) for b in buffers))
            origin=('Output layout declared by exact EX5 path/hash and input-layout contract; source SHA-256 '+document['source_sha256']
                    +'; profile SHA-256 '+profile_sha+'; contract SHA-256 '+contract_sha)
            matches[profile.profile_id]=(profile,origin)
        except (OSError,ValueError,TypeError,KeyError,AttributeError):continue
    return next(iter(matches.values())) if len(matches)==1 else None
