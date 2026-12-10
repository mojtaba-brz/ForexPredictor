"""Conservative source-backed input labels; never execute or compile source.

A neighboring MQ5 is not proof of the EX5 build. Use its names only if the
entire ordered type/default sequence matches native observations, and retain
that distinction in provenance. Unsupported syntax fails closed.
"""
import json
from pathlib import Path, PureWindowsPath
import re

from .configurations import TYPE_NAMES, TypedParameter
from .domain import digest, TIMEFRAMES
from .input_metadata import InputMetadata, ParameterSpec
from .library import confined_hash


_TYPES = {name: code for code, name in TYPE_NAMES.items()}
_ENUMS = {
    "ENUM_APPLIED_PRICE": dict(zip(
        ("PRICE_CLOSE","PRICE_OPEN","PRICE_HIGH","PRICE_LOW","PRICE_MEDIAN",
         "PRICE_TYPICAL","PRICE_WEIGHTED"), range(1,8))),
    "ENUM_MA_METHOD": dict(zip(("MODE_SMA","MODE_EMA","MODE_SMMA","MODE_LWMA"), range(4))),
    "ENUM_TIMEFRAMES": {"PERIOD_CURRENT":0, **{
        "PERIOD_"+name: code for name, (code, _) in TIMEFRAMES.items()}},
}
_TOKEN = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')
_DECL = re.compile(
    r'^\s*(?:input|sinput)\s*(?:\(\s*name\s*=\s*("(?:\\.|[^"\\])*")\s*\))?'
    r'\s+([A-Za-z_]\w*)\s+([A-Za-z_]\w*)\s*=\s*'
    r'("(?:\\.|[^"\\])*"|[^;"]+)\s*;', re.MULTILINE)


def _literal(text, kind, constants):
    text = text.strip()
    if text in constants:
        return constants[text]
    if kind == 14:
        return json.loads(text)
    if kind == 1:
        if text not in ("true", "false"):
            raise ValueError("unsupported boolean expression")
        return text == "true"
    if kind in (12,13):
        if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", text):
            raise ValueError("unsupported numeric expression")
        return float(text)
    if not re.fullmatch(r"[+-]?(?:0[xX][0-9a-fA-F]+|[0-9]+)", text):
        raise ValueError("unsupported integer expression")
    return int(text,16) if "0x" in text.lower() else int(text,10)


def source_parameters(source, observed):
    # Strip comments while leaving literal strings untouched. Reject conditional
    # layouts rather than guessing which declarations the compiler selected.
    text = _TOKEN.sub(lambda m: re.sub(r"[^\n]", " ", m.group())
                      if m.group().startswith(("//","/*")) else m.group(), source)
    if re.search(r"(?m)^\s*#\s*(?:if|ifdef|ifndef|elif|else|endif)\b", text):
        return None
    enums = {name: dict(values) for name, values in _ENUMS.items()}
    try:
        for declaration in re.finditer(r"\benum\s+([A-Za-z_]\w*)\s*\{([^{}]*)\}\s*;", text):
            values = {}
            value = -1
            for member in declaration[2].split(","):
                if not member.strip():
                    continue
                match = re.fullmatch(r"\s*([A-Za-z_]\w*)\s*(?:=\s*(.+?))?\s*", member)
                if not match:
                    raise ValueError("unsupported enum")
                value = _literal(match[2], 7, values) if match[2] else value+1
                values[match[1]] = value
            enums[declaration[1]] = values
        # Ignore group headings, which are not ordinary typed values. If the
        # native build reports additional group slots, count matching fails.
        masked = re.sub(r'\b(?:input|sinput)\s+group\s+"(?:\\.|[^"\\])*"', "", text)
        declarations = list(_DECL.finditer(masked))
        remainder = _DECL.sub("", masked)
        remainder = _TOKEN.sub("", remainder)
        if re.search(r"\b(?:input|sinput)\b", remainder) or len(declarations) != len(observed):
            return None
        result = []
        for match, actual in zip(declarations, observed):
            label, type_name, name, default = match.groups()
            kind = _TYPES.get(type_name, 7 if type_name in enums else None)
            if kind is None:
                return None
            value = _literal(default, kind, enums.get(type_name, {}))
            declared = TypedParameter(kind, value, name)
            if not declared.matches_returned({"mql_type":actual.mql_type,"value":actual.value}):
                return None
            result.append(ParameterSpec(name, actual.mql_type, actual.value,
                label=json.loads(label) if label else "",
                description="Name from adjacent source; binary build provenance not verified."))
        return tuple(result)
    except (ValueError,TypeError,OverflowError,KeyError):
        return None


def adjacent_source_metadata(store, configuration):
    try:
        entry = store.active_location(configuration)
        root = Path(entry["root"]).resolve(strict=True)
        relative = PureWindowsPath(configuration.definition.relative_path).with_suffix(".mq5")
        path = root.joinpath(*relative.parts)
        fingerprint, _ = confined_hash(path, root, lambda:False, 1024*1024)
        with path.open("rb") as stream:
            raw = stream.read(1024*1024+1)
        if len(raw)>1024*1024 or digest(raw)!=fingerprint:
            return None
        source = raw.decode("utf-16" if raw.startswith((b"\xff\xfe",b"\xfe\xff")) else "utf-8-sig")
        parameters = source_parameters(source, configuration.parameters)
        if parameters is None:
            return None
        return InputMetadata(configuration.definition, parameters,
            "Adjacent MQ5 source labels matched all native ordered default types and values; "
            "EX5 build provenance unverified. Source SHA-256 "+fingerprint)
    except (OSError,ValueError,UnicodeError):
        return None


def bundled_metadata(configuration, directory=None):
    """Use only bundled profiles bound to the exact selected path and EX5 hash."""
    directory = Path(directory) if directory is not None else Path(__file__).resolve().parents[2]/"examples/profiles"
    matches = {}
    paths = [directory/"waddah_attar_explosion.default.json", *sorted((directory/"families").glob("*.json"))]
    for path in paths:
        try:
            if path.stat().st_size>1024*1024:
                continue
            document = json.loads(path.read_text(encoding="utf-8"))
            relative = PureWindowsPath(document["binary_relative_path"])
            if relative.suffix.lower()!=".ex5":
                relative=relative.with_suffix(".ex5")
            if relative!=PureWindowsPath(configuration.definition.relative_path) or document["binary_sha256"]!=configuration.definition.binary_sha256:
                continue
            if document["schema"]=="indicator_lab.example_profile":
                specs=tuple(ParameterSpec.from_dict(p) for p in document["inputs"])
            elif document["schema"]=="phase1-source-backed-indicator-profile":
                specs=tuple(ParameterSpec(p["name"],_TYPES[p["type"]],p["value"]) for p in document["inputs"])
            else:
                continue
            if [(p.mql_type,p.default) for p in specs]!=[(p.mql_type,p.value) for p in configuration.parameters]:
                continue
            metadata=InputMetadata(configuration.definition,specs,"Exact EX5 hash and path matched bundled source-backed profile; source SHA-256 "+document["source_sha256"])
            matches[metadata.metadata_id]=metadata
        except (OSError,ValueError,TypeError,KeyError):
            continue
    return next(iter(matches.values())) if len(matches)==1 else None


def saved_named_metadata(store, configuration):
    """Reuse a unique compatible named schema without treating edits as defaults."""
    matches = {}
    actual = configuration.parameters
    for row in store.input_metadata_aliases(configuration.definition.definition_id):
        metadata = InputMetadata.from_dict(row["document"])
        if len(metadata.parameters) != len(actual):
            continue
        if not any(spec.name != f"Input {i+1}" for i,spec in enumerate(metadata.parameters)):
            continue
        if any(p.mql_type != spec.mql_type or
               p.name not in ("", f"Input {i+1}", f"MQL input {i}", spec.name)
               for i,(p,spec) in enumerate(zip(actual,metadata.parameters))):
            continue
        try:
            metadata.validate_configuration(configuration)
        except ValueError:
            continue
        matches[metadata.metadata_id] = metadata
    from .native_input_metadata import PROVENANCE
    richer={key:metadata for key,metadata in matches.items()
            if not metadata.default_provenance.startswith(PROVENANCE)}
    if len(richer)==1:return next(iter(richer.values()))
    return next(iter(matches.values())) if len(matches)==1 else None
