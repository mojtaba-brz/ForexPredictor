"""Explicit bounded protocol-3 graph variants for one root indicator."""
from dataclasses import dataclass
from pathlib import Path
import json

from .domain import canonical_json
from .source_graph import SourceGraphConfiguration

MAX_GRAPH_FAMILY_BYTES=1024*1024


def _structure(graph):
    doc=json.loads(canonical_json(graph.to_dict()))
    for node in doc['nodes']:
        for parameter in node['parameters']:
            del parameter['value']
    return canonical_json(doc)


@dataclass(frozen=True)
class GraphFamily:
    variants: tuple[SourceGraphConfiguration,...]
    schema_version:int=1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version!=1:
            raise ValueError('Unsupported graph family version')
        if type(self.variants) is not tuple or not 1<=len(self.variants)<=10000 or any(not isinstance(g,SourceGraphConfiguration) for g in self.variants):
            raise ValueError('Declare 1-10000 validated source graph variants')
        base=_structure(self.variants[0])
        if any(_structure(graph)!=base for graph in self.variants):
            raise ValueError('Graph variants must retain the root, dependency definitions, topology, timing and ordered input types')
        if len({g.configuration_id for g in self.variants})!=len(self.variants):
            raise ValueError('Graph family contains duplicate variants')
        if len(canonical_json(self.to_dict()))>MAX_GRAPH_FAMILY_BYTES:
            raise ValueError('Graph family exceeds 1 MiB')

    @property
    def configuration(self):return self.variants[0]

    def configurations(self):return iter(self.variants)

    def estimate(self):
        return {'planned_configurations':len(self.variants),'execution':'explicit graph variants; no MT5 jobs submitted'}

    def to_dict(self):
        return {'kind':'source_graph_family','schema_version':self.schema_version,
                'variants':[g.to_dict() for g in self.variants]}

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,dict) or set(value)!={'kind','schema_version','variants'} or value['kind']!='source_graph_family':
            raise ValueError('Invalid source graph family document')
        if not isinstance(value['variants'],list) or not 1<=len(value['variants'])<=10000:
            raise ValueError('Declare a bounded graph variant list')
        if len(canonical_json(value))>MAX_GRAPH_FAMILY_BYTES:
            raise ValueError('Graph family exceeds 1 MiB')
        return cls(tuple(SourceGraphConfiguration.from_dict(g) for g in value['variants']),value['schema_version'])

    def verify_reference(self,reference):
        from .configurations import IndicatorConfiguration
        graph=IndicatorConfiguration.from_dict(reference['indicator']['configuration'])
        if not isinstance(graph,SourceGraphConfiguration) or _structure(graph)!=_structure(self.configuration):
            raise ValueError('Reference belongs to a different source graph structure')


def load_graph_family(path):
    with Path(path).open('rb') as stream:raw=stream.read(MAX_GRAPH_FAMILY_BYTES+1)
    if len(raw)>MAX_GRAPH_FAMILY_BYTES:raise ValueError('Graph family exceeds 1 MiB')
    return GraphFamily.from_dict(json.loads(raw))
