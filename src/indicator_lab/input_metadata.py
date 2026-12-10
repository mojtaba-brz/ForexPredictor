"""Explicit input semantics and bounded parameter plans, separate from execution.

No EX5 names, enum meanings, defaults or legal ranges are inferred. Metadata is
bound to an inventoried immutable definition; configuration schema 1 stays intact.
"""
from __future__ import annotations

from dataclasses import asdict,dataclass
from decimal import Decimal,localcontext,ROUND_FLOOR
import itertools
import json
import math

from .configurations import IndicatorConfiguration,TypedParameter,INTEGER_BOUNDS
from .domain import canonical_json,digest
from .library import IndicatorDefinition


def label_text(value,limit=1000):
    if not isinstance(value,str) or len(value)>limit or any(ord(c)<32 for c in value):raise ValueError('Invalid input metadata text')
    return value


@dataclass(frozen=True)
class EnumChoice:
    label:str
    value:object

    def __post_init__(self):
        if not label_text(self.label,200).strip():raise ValueError('Choice labels must be nonempty')


@dataclass(frozen=True)
class ParameterSpec:
    name:str
    mql_type:int
    default:object
    label:str=''
    description:str=''
    unit:str=''
    choices:tuple[EnumChoice,...]=()
    minimum:object=None
    maximum:object=None

    def __post_init__(self):
        if not label_text(self.name,200).strip():raise ValueError('Declare an input name or explicit unknown-position label')
        label_text(self.label,200);label_text(self.description);label_text(self.unit,100)
        default=TypedParameter(self.mql_type,self.default,self.name)
        object.__setattr__(self,'default',default.value)
        if type(self.choices) is not tuple or len(self.choices)>256 or any(not isinstance(c,EnumChoice) for c in self.choices):raise ValueError('At most 256 explicit typed choices')
        choices=tuple(EnumChoice(c.label,TypedParameter(self.mql_type,c.value,self.name).value) for c in self.choices)
        if len({c.label for c in choices})!=len(choices) or len({c.value for c in choices})!=len(choices):raise ValueError('Duplicate choice label/value after type normalization')
        object.__setattr__(self,'choices',choices)
        for field in ('minimum','maximum'):
            value=getattr(self,field)
            if value is not None:
                if self.mql_type in (1,14):raise ValueError('Numeric bounds are not boolean/string metadata')
                object.__setattr__(self,field,TypedParameter(self.mql_type,value,self.name).value)
        if self.minimum is not None and self.maximum is not None and self.minimum>self.maximum:raise ValueError('Minimum exceeds maximum')
        self.validate(self.default)
        for choice in choices:self.validate(choice.value)

    def validate(self,value):
        parameter=TypedParameter(self.mql_type,value,self.name)
        if self.choices and not any(parameter.value==c.value for c in self.choices):raise ValueError(self.name+': value is outside declared enum choices')
        if self.minimum is not None and parameter.value<self.minimum:raise ValueError(self.name+': below declared minimum')
        if self.maximum is not None and parameter.value>self.maximum:raise ValueError(self.name+': above declared maximum')
        return parameter

    def to_dict(self):return asdict(self)

    @classmethod
    def from_dict(cls,value):
        try:
            if not isinstance(value,dict) or set(value)!=set(cls.__dataclass_fields__):raise ValueError('Unexpected parameter metadata fields')
            return cls(**{**value,'choices':tuple(EnumChoice(**c) for c in value['choices'])})
        except (TypeError,KeyError) as error:raise ValueError('Invalid typed input metadata') from error


@dataclass(frozen=True)
class InputMetadata:
    definition:IndicatorDefinition
    parameters:tuple[ParameterSpec,...]
    default_provenance:str
    schema_version:int=1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version!=1 or type(self.parameters) is not tuple or len(self.parameters)>63 or any(not isinstance(p,ParameterSpec) for p in self.parameters):raise ValueError('Unsupported input metadata schema/parameters')
        if not label_text(self.default_provenance,2000).strip():raise ValueError('Declare the origin of these defaults')
        self.factory_configuration()
        if len(canonical_json(self.to_dict()))>1048576:raise ValueError('Input metadata exceeds 1 MiB')

    def factory_configuration(self):
        return IndicatorConfiguration(self.definition,tuple(p.validate(p.default) for p in self.parameters))

    def validate_configuration(self,configuration):
        if configuration.definition!=self.definition or len(configuration.parameters)!=len(self.parameters):raise ValueError('Input metadata belongs to another definition/input layout')
        for actual,spec in zip(configuration.parameters,self.parameters):
            if actual.mql_type!=spec.mql_type:raise ValueError('Declared input type differs from metadata')
            spec.validate(actual.value)
        return configuration

    def to_dict(self):
        return {'schema_version':1,'definition':asdict(self.definition),'parameters':[p.to_dict() for p in self.parameters],'default_provenance':self.default_provenance}

    @classmethod
    def from_dict(cls,value):
        try:
            if not isinstance(value,dict) or set(value)!={'schema_version','definition','parameters','default_provenance'}:raise ValueError('Unexpected input metadata fields')
            return cls(IndicatorDefinition(**value['definition']),tuple(ParameterSpec.from_dict(p) for p in value['parameters']),value['default_provenance'],value['schema_version'])
        except (TypeError,KeyError) as error:raise ValueError('Invalid input metadata') from error

    @property
    def metadata_id(self):return digest(canonical_json(self.to_dict()))


@dataclass(frozen=True)
class ParameterDimension:
    position:int
    selection_json:str

    def __post_init__(self):
        if type(self.position) is not int or not 0<=self.position<63 or not isinstance(self.selection_json,str) or len(self.selection_json)>65536:raise ValueError('Invalid parameter axis position/size')
        selection=json.loads(self.selection_json)
        if not isinstance(selection,dict) or selection.get('mode') not in ('list','range'):raise ValueError('Select an explicit list or numeric range')
        fields={'mode','values'} if selection['mode']=='list' else {'mode','start','stop','step'}
        if set(selection)!=fields:raise ValueError('Unexpected parameter axis fields')
        object.__setattr__(self,'selection_json',canonical_json(selection).decode())

    @classmethod
    def values(cls,position,values):return cls(position,canonical_json({'mode':'list','values':list(values)}).decode())

    @classmethod
    def range(cls,position,start,stop,step):return cls(position,canonical_json({'mode':'range','start':start,'stop':stop,'step':step}).decode())

    def expanded_values(self,spec):
        selection=json.loads(self.selection_json)
        if selection['mode']=='list':
            values=selection['values']
            if not isinstance(values,list) or not 1<=len(values)<=1000:raise ValueError('Explicit lists need 1–1000 values')
        else:
            if spec.mql_type in (1,14):raise ValueError('Boolean/string axes require explicit lists')
            raw=[selection[k] for k in ('start','stop','step')]
            if any(type(v) not in (int,float) for v in raw):raise ValueError('Numeric range endpoints/step required')
            for value in raw[:2]:TypedParameter(spec.mql_type,value,spec.name)
            if spec.mql_type in INTEGER_BOUNDS and type(raw[2]) is not int:raise ValueError('Integer ranges require an integer step')
            TypedParameter(13,raw[2])
            with localcontext() as context:
                context.prec=80
                start,stop,step=(Decimal(str(v)) for v in raw)
                if step==0 or (stop-start)*step<0:raise ValueError('Range step must be nonzero and point toward stop')
                intervals=(stop-start)/step
                if intervals>=1000:raise ValueError('Range exceeds 1000 values')
                count=int(intervals.to_integral_value(rounding=ROUND_FLOOR))+1
                values=[int(start+i*step) if spec.mql_type in INTEGER_BOUNDS else float(start+i*step) for i in range(count)]
        normalized=tuple(spec.validate(v).value for v in values)
        if len(set(normalized))!=len(normalized):raise ValueError('Duplicate axis values after native type normalization')
        return normalized

    def to_dict(self):return {'position':self.position,'selection':json.loads(self.selection_json)}

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,dict) or set(value)!={'position','selection'}:raise ValueError('Unexpected parameter dimension fields')
        return cls(value['position'],canonical_json(value['selection']).decode())


@dataclass(frozen=True)
class ParameterPlan:
    configuration:IndicatorConfiguration
    metadata:InputMetadata
    dimensions:tuple[ParameterDimension,...]
    configuration_budget:int=1000
    schema_version:int=1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version!=1 or type(self.configuration_budget) is not int or not 1<=self.configuration_budget<=100000:raise ValueError('Unsupported plan schema/budget (1–100000)')
        if not isinstance(self.metadata,InputMetadata) or not isinstance(self.configuration,IndicatorConfiguration):raise ValueError('Validated base settings and input metadata are required')
        self.metadata.validate_configuration(self.configuration)
        if type(self.dimensions) is not tuple or not self.dimensions or any(not isinstance(d,ParameterDimension) or d.position>=len(self.configuration.parameters) for d in self.dimensions):raise ValueError('Choose at least one valid ordered input axis')
        if len({d.position for d in self.dimensions})!=len(self.dimensions):raise ValueError('Duplicate parameter positions')
        self.axis_values()
        if len(canonical_json(self.to_dict()))>1048576:raise ValueError('Parameter plan exceeds 1 MiB')

    def axis_values(self):return tuple(d.expanded_values(self.metadata.parameters[d.position]) for d in self.dimensions)

    def estimate(self):
        counts=[len(v) for v in self.axis_values()];total=math.prod(counts)
        return {'axis_counts':counts,'planned_configurations':total,'configuration_budget':self.configuration_budget,
                'within_budget':total<=self.configuration_budget,'execution':'plan only; no MT5 jobs submitted'}

    def configurations(self):
        values=self.axis_values()
        if math.prod(len(v) for v in values)>self.configuration_budget:raise ValueError('Cartesian plan exceeds its explicit configuration budget')
        for combination in itertools.product(*values):
            parameters=list(self.configuration.parameters)
            for dimension,value in zip(self.dimensions,combination):parameters[dimension.position]=self.metadata.parameters[dimension.position].validate(value)
            yield IndicatorConfiguration(self.configuration.definition,tuple(parameters))

    def to_dict(self):
        return {'schema_version':1,'configuration_id':self.configuration.configuration_id,'base_configuration':self.configuration.to_dict(),
                'input_metadata':self.metadata.to_dict(),'dimensions':[d.to_dict() for d in self.dimensions],'configuration_budget':self.configuration_budget}

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,dict) or set(value)!={'schema_version','configuration_id','base_configuration','input_metadata','dimensions','configuration_budget'}:raise ValueError('Unexpected parameter plan fields')
        configuration=IndicatorConfiguration.from_dict(value['base_configuration'])
        if value['configuration_id']!=configuration.configuration_id:raise ValueError('Parameter plan configuration mismatch')
        return cls(configuration,InputMetadata.from_dict(value['input_metadata']),tuple(ParameterDimension.from_dict(d) for d in value['dimensions']),value['configuration_budget'],value['schema_version'])

    @property
    def plan_id(self):return digest(canonical_json(self.to_dict()))
