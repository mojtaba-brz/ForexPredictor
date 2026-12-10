"""Read factory input values through the existing bounded legacy MT5 request.

This operation discovers inputs only. It never interprets the sample buffer or
opens its price data for research. Returned types may be MT5 aliases; names,
enums, plot shifts and availability remain explicitly declared by the user.
"""
from dataclasses import replace
from pathlib import PureWindowsPath
import uuid

from .bridge import submit, terminal_identity, terminal_mailbox
from .configurations import IndicatorConfiguration, TypedParameter
from .domain import ExtractionRequest
from .library import IndicatorDefinition
from .probing import observe_request, verify_configuration_location
from .storage import load_bundle
from .terminal_jobs import recent_closed_range


def definition_for(entry):
    return IndicatorDefinition(**{key: entry[key] for key in
        ("schema_version", "scope_id", "relative_path", "binary_sha256")})


def read_default_configuration(definition, request, dataset):
    manifest = dataset.manifest
    indicator = manifest["indicator"]
    expected_path = PureWindowsPath(definition.relative_path).with_suffix("")
    if (manifest["synthetic"] or manifest["protocol_version"] != 1
            or manifest["job_id"] != request.job_id
            or manifest["symbol"] != request.symbol
            or manifest["timeframe"] != request.timeframe
            or manifest["provenance"]["terminal_id"] != request.terminal_id
            or manifest["provenance"]["requested_start"] != request.start
            or manifest["provenance"]["requested_stop"] != request.stop
            or indicator["kind"] != "custom_default"
            or PureWindowsPath(indicator["relative_path"]) != expected_path
            or indicator["sha256"] != definition.binary_sha256
            or indicator["buffer_index"] != request.buffer_index):
        raise ValueError("Default input response does not match the selected native request")
    returned = indicator["typed_parameters"]
    if (not isinstance(returned, list) or not 1 <= len(returned) <= 64
            or any(type(p.get("position")) is not int or p["position"] != i
                   for i, p in enumerate(returned))
            or returned[0]["mql_type"] != 14
            or PureWindowsPath(returned[0]["value"]) != PureWindowsPath("\\Indicators") / expected_path):
        raise ValueError("Missing or invalid ordered MT5 indicator input descriptors")
    parameters = []
    for i, p in enumerate(returned[1:]):
        value = p["value"]
        if p["mql_type"] == 1:
            if type(value) not in (int, bool) or value not in (0, 1):
                raise ValueError("Invalid returned boolean input")
            value = bool(value)
        parameters.append(TypedParameter(p["mql_type"], value, f"Input {i + 1}"))
    return IndicatorConfiguration(definition, tuple(parameters))


def discover_defaults(store, entry, executable, data, symbol, timeframe, index,
                      *, cancelled=lambda: False, progress=lambda state: None):
    definition = definition_for(entry)
    identity = IndicatorConfiguration(definition, ())
    verify_configuration_location(store, identity, data)
    path = str(PureWindowsPath(definition.relative_path).with_suffix(""))
    # Validate selection before contacting the terminal. The bounded 20-bar
    # sample is not an indicator warm-up or accuracy test.
    request = ExtractionRequest(uuid.uuid4().hex, terminal_identity(data), symbol,
        timeframe, 1, 2, kind="custom_default", indicator_path=path,
        buffer_index=index, warmup_rows=0, max_attempts=3,
        indicator_sha256=definition.binary_sha256)
    if cancelled():
        return {"status": {"state": "cancelled"}, "configuration": None}
    start, stop = recent_closed_range(executable, data, symbol, timeframe, 20)
    request = replace(request, start=start, stop=stop)
    if cancelled():
        return {"status": {"state": "cancelled"}, "configuration": None}
    verify_configuration_location(store, identity, data)
    root = terminal_mailbox(data)
    folder = submit(root, request)
    progress({"state": "submitted", "job_id": request.job_id})
    status = observe_request(root, request.job_id, 30, cancelled=cancelled, progress=progress)
    config = None
    if status["state"] == "complete":
        verify_configuration_location(store, identity, data)
        config = read_default_configuration(definition, request, load_bundle(folder))
    return {"status": status, "configuration": config}


def discover_defaults_automatically(store, entry, executable, data, symbol, timeframe,
                                    *, cancelled=lambda: False, progress=lambda state: None):
    """Try a small ordered set of actual outputs without asking for an index.

    Continue only after a definitively failed job; a timeout, cancellation,
    integrity error or active mailbox must not cause another submission.
    """
    attempts = []
    for index in range(4):
        if cancelled():
            return {"status": {"state": "cancelled"}, "configuration": None,
                    "attempts": attempts}
        progress({"state": "reading_defaults", "detail": f"Checking output {index + 1} of 4"})
        result = discover_defaults(store, entry, executable, data, symbol, timeframe,
                                   index, cancelled=cancelled, progress=progress)
        attempts.append({"index": index, "status": result["status"]})
        if result["status"]["state"] != "failed":
            return {**result, "attempts": attempts}
        # Only a definitive buffer-read failure justifies trying another
        # output. Initialization/identity/history failures need intervention.
        detail = result["status"].get("detail", "").lower()
        if "copybuffer" not in detail and "buffer" not in detail:
            return {**result, "attempts": attempts}
        if (terminal_mailbox(data) / "request.csv").exists():
            return {**result, "attempts": attempts}
    return {**result, "attempts": attempts}


def observed_input_metadata(store, configuration):
    """Reuse an unambiguous exact matching known schema, or retain observed types.

    The MT5 response has ordered types/values, not human-readable input names,
    enum labels or permitted ranges. Do not fabricate those fields.
    """
    from .input_metadata import InputMetadata, ParameterSpec
    from .native_input_metadata import cached_native_metadata,PROVENANCE
    native = cached_native_metadata(store, configuration)
    matches = {}
    actual = [(p.mql_type, p.value) for p in configuration.parameters]
    for row in store.input_metadata_aliases(configuration.definition.definition_id):
        metadata = InputMetadata.from_dict(row["document"])
        declared = [(p.mql_type, p.default) for p in metadata.parameters]
        if declared == actual:
            matches[metadata.metadata_id] = metadata
    from .input_names import bundled_metadata, adjacent_source_metadata
    # Numbered placeholder schemas are not competing evidence for real names.
    named = {key: metadata for key, metadata in matches.items()
             if any(p.name and p.name != f"Input {i + 1}"
                    for i,p in enumerate(metadata.parameters))}
    if len(named) == 1:
        return next(iter(named.values()))
    # A cached automatic name-only schema must not displace a unique accepted
    # richer schema (labels, enums, bounds). Conflicting rich schemas stay
    # ambiguous rather than being silently merged.
    richer = {key:metadata for key,metadata in named.items()
              if not metadata.default_provenance.startswith(PROVENANCE)}
    if len(richer) == 1:
        return next(iter(richer.values()))
    bundled = bundled_metadata(configuration)
    if bundled is not None:
        return bundled
    if native is not None:
        return native
    if not named:
        source = adjacent_source_metadata(store, configuration)
        if source is not None:
            return source
    if len(matches) == 1:
        return next(iter(matches.values()))
    return InputMetadata(configuration.definition,
        tuple(ParameterSpec(p.name or f"Input {i + 1}", p.mql_type, p.value)
              for i, p in enumerate(configuration.parameters)),
        "Ordered default input values and types returned by MT5; names and enum meanings not inferred.")
