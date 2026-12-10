"""Names from MT5's supported input preset export, checked against native values.

Preset optimizer bounds are not legal input ranges. Exported names are actual
identifiers, not necessarily the owner-drawn human labels displayed by MT5.
"""
import re

from .configurations import INTEGER_BOUNDS, TypedParameter
from .domain import digest
from .input_metadata import InputMetadata, ParameterSpec


PROVENANCE = "Native MT5 input preset export; ordered values verified against IndicatorParameters. "


class NativeDialogCleanupError(RuntimeError):
    """The native dialog could not be verified closed; do not continue setup."""


def metadata_from_preset(configuration, raw):
    if not isinstance(raw, bytes) or len(raw) > 1024 * 1024:
        raise ValueError("Invalid or oversized native input preset")
    text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
    rows = []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith(";"):
            continue
        name, separator, value = line.partition("=")
        if not separator or not re.fullmatch(r"[^\W\d]\w{0,199}", name, re.UNICODE):
            raise ValueError("Native input preset has an invalid parameter identifier")
        rows.append((name, value))
    if len(rows) != len(configuration.parameters) or len({n for n, _ in rows}) != len(rows):
        raise ValueError("Native input preset does not match the ordered parameter layout")
    specs = []
    for (name, value), observed in zip(rows, configuration.parameters):
        kind = observed.mql_type
        if kind == 14:
            decoded = value
        elif kind == 1:
            if value not in ("true", "false"):
                raise ValueError("Invalid native boolean input")
            decoded = value == "true"
        elif kind in INTEGER_BOUNDS:
            if not re.fullmatch(r"[+-]?\d+", value):
                raise ValueError("Unsupported native integer representation")
            decoded = int(value)
        else:
            decoded = float(value)
        parsed = TypedParameter(kind, decoded, name)
        if parsed.value != observed.value:
            raise ValueError("Native preset values differ from observed factory inputs")
        specs.append(ParameterSpec(name, kind, observed.value,
            description="Actual identifier exported by MT5; human label, enum choices and legal bounds not exposed."))
    return InputMetadata(configuration.definition, tuple(specs),
                         PROVENANCE + "Preset SHA-256 " + digest(raw))


def cached_native_metadata(store, configuration):
    matches = {}
    for row in store.input_metadata_aliases(configuration.definition.definition_id):
        metadata = InputMetadata.from_dict(row["document"])
        if (metadata.default_provenance.startswith(PROVENANCE)
                and [(p.mql_type, p.default) for p in metadata.parameters]
                == [(p.mql_type, p.value) for p in configuration.parameters]):
            matches[metadata.metadata_id] = metadata
    return next(iter(matches.values())) if len(matches) == 1 else None


def discover_native_metadata(store, configuration, executable, data, chart, *,
                             exporter=None, cancelled=lambda: False):
    """Export only when names remain unknown. Cache under the exact EX5 identity."""
    from .default_setup import observed_input_metadata
    from .probing import verify_configuration_location
    metadata = observed_input_metadata(store, configuration)
    if all(p.name != f"Input {i + 1}" for i, p in enumerate(metadata.parameters)):
        return metadata
    if cancelled():
        raise InterruptedError("Input-name discovery cancelled")
    verify_configuration_location(store, configuration, data)
    if exporter is None:
        from .native_inputs_windows import export_inputs
        exporter = export_inputs
    raw = exporter(configuration, executable, data, chart,
                   output_directory=store.path.parent / "native-inputs", cancelled=cancelled)
    verify_configuration_location(store, configuration, data)
    if cancelled():
        raise InterruptedError("Input-name discovery cancelled")
    metadata = metadata_from_preset(configuration, raw)
    store.save_input_metadata(metadata, "MT5 input names " + configuration.definition.definition_id[:16])
    return metadata
