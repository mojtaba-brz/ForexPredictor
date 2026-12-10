"""Immutable typed configurations and protocol-2 multi-buffer requests."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from pathlib import PureWindowsPath
import re
import struct

from .domain import ExtractionRequest, REQUEST_FIELDS, TIMEFRAMES, canonical_json, digest
from .library import IndicatorDefinition

TYPE_NAMES = {1: "bool", 2: "char", 3: "uchar", 4: "short", 5: "ushort", 6: "color", 7: "int",
              8: "uint", 9: "datetime", 10: "long", 11: "ulong", 12: "float", 13: "double", 14: "string"}
INTEGER_BOUNDS = {2: (-128, 127), 3: (0, 255), 4: (-32768, 32767), 5: (0, 65535),
                  6: (-1, 2**32-1), 7: (-2**31, 2**31-1), 8: (0, 2**32-1),
                  9: (0, 32503680000), 10: (-2**63, 2**63-1), 11: (0, 2**64-1)}
CONFIGURED_FIELDS = (*REQUEST_FIELDS, "configuration_id", "parameters_sha256", "buffers_sha256")
ROLES = {"numeric_line", "numeric_histogram", "band", "color_index", "arrow", "auxiliary", "unknown_numeric"}


@dataclass(frozen=True)
class TypedParameter:
    mql_type: int
    value: object
    name: str = ""

    def __post_init__(self):
        if type(self.mql_type) is not int or self.mql_type not in TYPE_NAMES:
            raise ValueError("Unsupported MQL input type; manual adapter required")
        if not isinstance(self.name, str) or len(self.name) > 200 or any(ord(c) < 32 for c in self.name):
            raise ValueError("Invalid parameter name")
        if self.mql_type == 1:
            if type(self.value) is not bool:
                raise ValueError("Boolean input requires true/false")
        elif self.mql_type in INTEGER_BOUNDS:
            low, high = INTEGER_BOUNDS[self.mql_type]
            if type(self.value) is not int or not low <= self.value <= high:
                raise ValueError(f"{TYPE_NAMES[self.mql_type]} input outside exact integer bounds")
        elif self.mql_type in (12, 13):
            if type(self.value) not in (int, float):
                raise ValueError("Floating input requires a finite number")
            try:
                value = float(self.value)
            except OverflowError:
                raise ValueError("Floating input outside finite range") from None
            if self.mql_type == 12:
                try:
                    value = struct.unpack("<f", struct.pack("<f", value))[0]
                except (OverflowError, struct.error):
                    raise ValueError("Float input outside float32 range") from None
            if not math.isfinite(value):
                raise ValueError("Floating input must be finite")
            object.__setattr__(self, "value", value)
        elif not isinstance(self.value, str) or len(self.value.encode("utf-8")) > 16384 or "\0" in self.value:
            raise ValueError("String input must be NUL-free UTF-8, at most 16384 bytes")

    def wire_text(self):
        if self.mql_type == 1:
            return "1" if self.value else "0"
        if self.mql_type in (12, 13):
            return format(self.value, ".17g")
        return str(self.value)

    def matches_returned(self, value):
        # Observed IndicatorParameters aliases on build 6380. Keep the declared
        # type in configuration identity and the actual type in raw provenance.
        aliases = {6: 8, 9: 10, 12: 13}
        expected = (self.value & 0xFFFFFFFF) if self.mql_type == 6 else self.value
        return value["mql_type"] in {self.mql_type, aliases.get(self.mql_type, self.mql_type)} and value["value"] == expected


@dataclass(frozen=True)
class IndicatorConfiguration:
    definition: IndicatorDefinition
    parameters: tuple[TypedParameter, ...]
    schema_version: int = 1

    def __post_init__(self):
        if not isinstance(self.definition, IndicatorDefinition) or type(self.schema_version) is not int or self.schema_version != 1 or type(self.definition.schema_version) is not int or self.definition.schema_version != 1:
            raise ValueError("Unsupported configuration/definition schema")
        if not re.fullmatch("[a-f0-9]{64}", self.definition.scope_id):
            raise ValueError("Invalid indicator scope")
        path = PureWindowsPath(self.definition.relative_path)
        if path.suffix.casefold() != ".ex5":
            raise ValueError("Configuration definition must identify an EX5")
        # Reuse the established safe-path/hash checks, without publishing work.
        ExtractionRequest("0"*32, "0"*16, "validation", "H1", 1, 2, kind="custom_default",
                          indicator_path=str(path.with_suffix("")), indicator_sha256=self.definition.binary_sha256)
        if type(self.parameters) is not tuple or len(self.parameters) > 63 or any(not isinstance(p, TypedParameter) for p in self.parameters):
            raise ValueError("At most 63 ordered custom inputs (plus the IndicatorCreate name slot)")
        if len(canonical_json(self.to_dict())) > 1024*1024:
            raise ValueError("Configuration document exceeds the bounded 1-MiB limit")

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, value):
        if isinstance(value, dict) and value.get('schema_version') == 2:
            from .source_graph import SourceGraphConfiguration
            return SourceGraphConfiguration.from_dict(value)
        try:
            if not isinstance(value, dict) or set(value) != {"schema_version", "definition", "parameters"}:
                raise ValueError("Unexpected configuration fields")
            return cls(IndicatorDefinition(**value["definition"]), tuple(TypedParameter(**p) for p in value["parameters"]), value["schema_version"])
        except (TypeError, KeyError, AttributeError) as error:
            raise ValueError("Invalid typed configuration") from error

    @property
    def configuration_id(self):
        return digest(canonical_json(self.to_dict()))

    def parameters_csv(self):
        rows = ["position,mql_type,value_utf8_hex"]
        rows += [f"{i},{p.mql_type},{p.wire_text().encode('utf-8').hex() or '-'}" for i, p in enumerate(self.parameters)]
        return ("\n".join(rows) + "\n").encode("utf-8")


@dataclass(frozen=True)
class BufferDefinition:
    configuration_id: str
    index: int
    name: str = ""
    role: str = "unknown_numeric"
    sentinels: tuple[float, ...] = ()
    plot_shift: int = 0
    availability_lag_bars: int = 0

    def __post_init__(self):
        if not isinstance(self.configuration_id, str) or not re.fullmatch("[a-f0-9]{64}", self.configuration_id):
            raise ValueError("Invalid buffer configuration identity")
        if type(self.index) is not int or not 0 <= self.index <= 511 or not isinstance(self.role, str) or self.role not in ROLES:
            raise ValueError("Invalid buffer index/role")
        if not isinstance(self.name, str) or len(self.name.encode('utf-8')) > 1000 or any(ord(c) < 32 for c in self.name):
            raise ValueError("Invalid buffer name")
        try:
            invalid = type(self.sentinels) is not tuple or len(self.sentinels) > 16 or any(type(v) not in (float, int) or not math.isfinite(v) for v in self.sentinels)
        except OverflowError:
            invalid = True
        if invalid:
            raise ValueError("Sentinels must be a tuple of at most 16 finite numbers")
        if (type(self.plot_shift) is not int or type(self.availability_lag_bars) is not int
                or not -100000 <= self.plot_shift <= 100000 or not 0 <= self.availability_lag_bars <= 100000):
            raise ValueError("Plot shifts must be integers in [-100000,100000]; availability lags in [0,100000]")

    @property
    def buffer_id(self):
        return digest(canonical_json(asdict(self)))


@dataclass(frozen=True)
class ConfiguredExtractionRequest:
    job_id: str
    terminal_id: str
    symbol: str
    timeframe: str
    start: int
    stop: int
    configuration: IndicatorConfiguration
    buffers: tuple[BufferDefinition, ...]
    warmup_rows: int = 20
    max_attempts: int = 30
    protocol_version: int | None = None

    def __post_init__(self):
        from .source_graph import SourceGraphConfiguration
        version = 3 if isinstance(self.configuration, SourceGraphConfiguration) else 2
        if self.protocol_version is None:
            object.__setattr__(self, 'protocol_version', version)
        if self.protocol_version != version or type(self.protocol_version) is not int:
            raise ValueError("Configured requests require protocol 2; source graphs require protocol 3")
        if not isinstance(self.configuration, (IndicatorConfiguration, SourceGraphConfiguration)):
            raise ValueError("A validated typed configuration is required")
        ExtractionRequest(self.job_id, self.terminal_id, self.symbol, self.timeframe, self.start, self.stop,
                          kind="custom_default", indicator_path=self.indicator_path, indicator_sha256=self.indicator_sha256,
                          warmup_rows=self.warmup_rows, max_attempts=self.max_attempts)
        if type(self.buffers) is not tuple or not 1 <= len(self.buffers) <= 32 or any(not isinstance(b, BufferDefinition) for b in self.buffers):
            raise ValueError("Select 1 to 32 buffers per bounded extraction")
        if len({b.index for b in self.buffers}) != len(self.buffers):
            raise ValueError("Duplicate buffer indices")
        for b in self.buffers:
            if b.configuration_id != self.configuration.configuration_id:
                raise ValueError("Buffers must belong to this single indicator configuration")

    @property
    def indicator_path(self):
        return str(PureWindowsPath(self.configuration.definition.relative_path).with_suffix(""))

    @property
    def indicator_sha256(self):
        return self.configuration.definition.binary_sha256

    def to_dict(self):
        return asdict(self)

    def buffers_csv(self):
        lines = ["index,name_utf8_hex,role,plot_shift,availability_lag_bars,sentinels"]
        for b in self.buffers:
            lines.append(f"{b.index},{b.name.encode('utf-8').hex() or '-'},{b.role},{b.plot_shift},{b.availability_lag_bars}," + ("|".join(format(v,'.17g') for v in b.sentinels) or '-'))
        return ("\n".join(lines) + "\n").encode("utf-8")

    def sidecars(self):
        result = {"parameters.csv": self.configuration.parameters_csv(), "buffers.csv": self.buffers_csv(),
                  "configuration.json": canonical_json(self.configuration.to_dict())}
        if self.protocol_version == 3:
            result['sources.csv'] = self.configuration.sources_csv()
        return result

    def wire_values(self):
        result = {"protocol_version": self.protocol_version, "job_id": self.job_id, "terminal_id": self.terminal_id,
                "symbol": self.symbol, "timeframe_code": TIMEFRAMES[self.timeframe][0], "start": self.start, "stop": self.stop,
                "kind": "custom_sources" if self.protocol_version == 3 else "custom_configured", "indicator_path": self.indicator_path,
                "buffer_index": ";".join(str(b.index) for b in self.buffers), "ma_period": 14,
                "warmup_rows": self.warmup_rows, "max_attempts": self.max_attempts, "indicator_sha256": self.indicator_sha256,
                "configuration_id": self.configuration.configuration_id, "parameters_sha256": digest(self.configuration.parameters_csv()),
                "buffers_sha256": digest(self.buffers_csv())}
        if self.protocol_version == 3:
            result['sources_sha256'] = digest(self.configuration.sources_csv())
        return result


def configuration_from_profile(definition: IndicatorDefinition, document: dict):
    """Explicit source-backed input metadata; never infer names from a filename."""
    try:
        if (document.get("binary_sha256") != definition.binary_sha256
                or PureWindowsPath(document.get("binary_relative_path", "") + ".ex5") != PureWindowsPath(definition.relative_path)):
            raise ValueError("Input profile does not match the selected EX5 path/hash")
        types = {name: key for key, name in TYPE_NAMES.items()}
        return IndicatorConfiguration(definition, tuple(TypedParameter(types[p["type"]], p["value"], p["name"]) for p in document["inputs"]))
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError("Invalid manual input profile; explicit supported input types and names are required") from error
