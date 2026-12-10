"""Stable calculation dependencies. Runtime MT5 handles never enter saved inputs."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import PureWindowsPath

from .configurations import IndicatorConfiguration, TypedParameter
from .domain import canonical_json, digest
from .library import IndicatorDefinition

BUILTINS = frozenset('AC AD ADX ADXW ALLIGATOR AMA AO ATR BANDS BEARS BULLS BWMFI CCI CHAIKIN DEMA DEMARKER ENVELOPES FORCE FRACTALS FRAMA GATOR ICHIMOKU MA MACD MFI MOMENTUM OBV OSMA RSI RVI SAR STDDEV STOCHASTIC TEMA TRIX VIDYA VOLUMES WPR'.split())
TIMING_CONTRACT = 'same_symbol_timeframe_unshifted_closed'
SOURCE_FIELDS = ('sources_sha256',)


@dataclass(frozen=True)
class SourceBinding:
    position: int
    source_node: int
    buffer_index: int = 0

    def __post_init__(self):
        if (type(self.position) is not int or not 0 <= self.position <= 63
                or type(self.source_node) is not int or not 0 <= self.source_node <= 15):
            raise ValueError('Invalid source input position/node')
        if type(self.buffer_index) is not int or self.buffer_index != 0:
            raise ValueError('Native Apply to consumes buffer 0; a different buffer requires a validated adapter')


@dataclass(frozen=True)
class SourceNode:
    indicator_type: str
    parameters: tuple[TypedParameter, ...]
    definition: IndicatorDefinition | None = None
    bindings: tuple[SourceBinding, ...] = ()
    input_contract: str = 'explicit_inputs'
    timing_contract: str = TIMING_CONTRACT

    def __post_init__(self):
        if self.indicator_type != 'CUSTOM' and self.indicator_type not in BUILTINS:
            raise ValueError('Unsupported native indicator type')
        if self.indicator_type == 'CUSTOM':
            IndicatorConfiguration(self.definition, self.parameters)
        elif self.definition is not None:
            raise ValueError('Built-in sources have no EX5 definition')
        if (type(self.parameters) is not tuple or len(self.parameters) > (63 if self.definition else 64)
                or any(not isinstance(p, TypedParameter) for p in self.parameters)):
            raise ValueError('Invalid bounded native inputs')
        if self.timing_contract != TIMING_CONTRACT:
            raise ValueError('Shifted, delayed or cross-grid upstream sources require a validated adapter')
        if self.input_contract not in ('explicit_inputs', 'short_apply_to', 'declared_handle_inputs'):
            raise ValueError('Declare the native input contract explicitly')
        if self.input_contract == 'short_apply_to':
            if self.indicator_type != 'CUSTOM' or not self.parameters or self.parameters[-1].mql_type != 7:
                raise ValueError('Short OnCalculate requires the explicit final integer Apply to slot')
            if not any(b.position == len(self.parameters)-1 for b in self.bindings) and self.parameters[-1].value not in range(1, 8):
                raise ValueError('Apply to must be a price 1..7 or a declared source binding')
        if type(self.bindings) is not tuple or any(not isinstance(b, SourceBinding) for b in self.bindings):
            raise ValueError('Invalid source bindings')
        if self.bindings and self.input_contract == 'explicit_inputs':
            raise ValueError('Handle inputs require an explicit short/declared-handle contract')
        if self.bindings and self.definition and self.input_contract != 'short_apply_to':
            raise ValueError('Custom integer inputs cannot receive EA-local handles; use short Apply to or a validated adapter')
        if self.indicator_type == 'MA' and len(self.parameters)>1 and self.parameters[1].value != 0:
            raise ValueError('Shifted upstream MA requires a validated causal adapter')
        if len({b.position for b in self.bindings}) != len(self.bindings):
            raise ValueError('Duplicate source input position')
        for binding in self.bindings:
            if (binding.position >= len(self.parameters) or self.parameters[binding.position].mql_type != 7
                    or self.parameters[binding.position].value != 0):
                raise ValueError('Bound inputs must be reserved int zero placeholders, never persisted runtime handles')
            if self.input_contract == 'short_apply_to' and binding.position != len(self.parameters)-1:
                raise ValueError('Native short Apply to is the final extra input only')

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict) or set(value) != {'indicator_type', 'parameters', 'definition', 'bindings', 'input_contract', 'timing_contract'}:
            raise ValueError('Unexpected source node fields')
        return cls(**{**value, 'definition': IndicatorDefinition(**value['definition']) if value['definition'] else None,
                      'parameters': tuple(TypedParameter(**p) for p in value['parameters']),
                      'bindings': tuple(SourceBinding(**b) for b in value['bindings'])})


@dataclass(frozen=True)
class SourceGraphConfiguration:
    nodes: tuple[SourceNode, ...]
    schema_version: int = 2

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version != 2:
            raise ValueError('Unsupported source graph schema')
        if type(self.nodes) is not tuple or not 1 <= len(self.nodes) <= 17 or any(not isinstance(n, SourceNode) for n in self.nodes):
            raise ValueError('A source graph has at most 16 upstream nodes and one root')
        if self.nodes[-1].indicator_type != 'CUSTOM':
            raise ValueError('The selected root must be one custom indicator configuration')
        depths = []
        for index, node in enumerate(self.nodes):
            if any(b.source_node >= index for b in node.bindings):
                raise ValueError('Sources must precede consumers; cycles and forward/unknown references are forbidden')
            depths.append(1 + max((depths[b.source_node] for b in node.bindings), default=0))
            if depths[-1] > 8:
                raise ValueError('Source graph exceeds the eight-node depth budget')
        reachable = {len(self.nodes)-1}
        for index in reversed(range(len(self.nodes))):
            if index in reachable:
                reachable.update(b.source_node for b in self.nodes[index].bindings)
        if len(reachable) != len(self.nodes):
            raise ValueError('Every source must feed the selected root; unused nodes are forbidden')
        if len(canonical_json(self.to_dict())) > 1024*1024:
            raise ValueError('Source graph exceeds the 1-MiB limit')
        if len(self.sources_csv()) > 1024*1024:
            raise ValueError('Source sidecar exceeds the 1-MiB limit')

    @property
    def definition(self):
        return self.nodes[-1].definition

    @property
    def parameters(self):
        return self.nodes[-1].parameters

    @property
    def custom_configurations(self):
        return tuple(IndicatorConfiguration(n.definition, n.parameters) for n in self.nodes if n.definition)

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, value):
        try:
            if not isinstance(value, dict) or set(value) != {'nodes', 'schema_version'}:
                raise ValueError('Unexpected source graph fields')
            return cls(tuple(SourceNode.from_dict(n) for n in value['nodes']), value['schema_version'])
        except (KeyError, TypeError, AttributeError) as error:
            raise ValueError('Invalid source graph') from error

    @property
    def configuration_id(self):
        return digest(canonical_json(self.to_dict()))

    def parameters_csv(self):
        return self.custom_configurations[-1].parameters_csv()

    def sources_csv(self):
        rows = ['record,node,position,type,value_utf8_hex']
        for index, node in enumerate(self.nodes):
            path = str(PureWindowsPath(node.definition.relative_path).with_suffix('')) if node.definition else ''
            rows.append(f'node,{index},{node.indicator_type},{node.input_contract},{path.encode().hex() or "-"}')
            if node.definition:
                rows.append(f'sha256,{index},-,-,{node.definition.binary_sha256}')
            for position, parameter in enumerate(node.parameters):
                rows.append(f'parameter,{index},{position},{parameter.mql_type},{parameter.wire_text().encode().hex() or "-"}')
            for binding in node.bindings:
                rows.append(f'link,{index},{binding.position},{binding.source_node},0')
        return ('\n'.join(rows)+'\n').encode()

    def validate_native_records(self, records):
        """Check returned descriptors against stable inputs plus this job's handles."""
        if not isinstance(records, list) or len(records) != len(self.nodes):
            raise ValueError('Incomplete native source graph provenance')
        for index, (node, record) in enumerate(zip(self.nodes, records)):
            if (not isinstance(record,dict) or set(record) != {'node', 'indicator_type', 'handle', 'effective_parameters', 'typed_parameters'} or type(record['node']) is not int or record['node'] != index
                    or record['indicator_type'] != node.indicator_type or type(record['handle']) is not int or record['handle'] < 10):
                raise ValueError('Invalid native source node identity/handle')
            expected = list(node.parameters)
            for binding in node.bindings:
                expected[binding.position] = TypedParameter(7, records[binding.source_node]['handle'])
            if node.definition:
                path = str(PureWindowsPath(node.definition.relative_path).with_suffix(''))
                expected.insert(0, TypedParameter(14, '\\Indicators\\'+path))
            returned = record['typed_parameters']
            effective = record['effective_parameters']
            if (not isinstance(effective, list) or len(effective)!=len(expected)
                    or any(not isinstance(p,dict) or type(p.get('position')) is not int or p['position']!=i
                           or type(p.get('mql_type')) is not int or p['mql_type']!=value.mql_type or p.get('value')!=value.value
                           for i,(value,p) in enumerate(zip(expected,effective)))):
                raise ValueError('Effective creation inputs differ from the declared calculation graph')
            source_positions={b.position + (1 if node.definition else 0) for b in node.bindings}
            if (not isinstance(returned, list) or len(returned) != len(expected)
                    or any(not isinstance(p,dict) or type(p.get('position')) is not int or p['position'] != i
                           or not (value.matches_returned(p) or ((node.input_contract=='short_apply_to' or not node.definition) and i in source_positions
                               and p.get('mql_type')==7 and type(p.get('value')) is int and p['value']==8))
                           for i, (value, p) in enumerate(zip(expected, returned)))):
                raise ValueError('Native source descriptors differ from the declared calculation graph')
