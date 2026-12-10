"""Validated immutable CSV bundles, Parquet data and migrated SQLite metadata."""
from __future__ import annotations

from dataclasses import dataclass
import io
import json
from pathlib import Path
import shutil
import sqlite3
import uuid

import numpy as np
import pandas as pd

from .domain import PROTOCOL_VERSION, TIMEFRAMES, canonical_json, digest

COLUMNS = ["bar_open_timestamp", "decision_timestamp", "open", "high", "low", "close",
           "tick_volume", "real_volume", "spread_points", "buffer_0"]
MAX_BUNDLE_BYTES = 256 * 1024 * 1024


def reject_nonfinite_json(value):
    raise ValueError(f"nonfinite JSON value: {value}")


@dataclass
class Dataset:
    bars: pd.DataFrame
    manifest: dict
    diagnostics: dict
    dataset_id: str

    @property
    def buffer_columns(self):
        import re
        return [c for c in self.bars if re.fullmatch(r'buffer_\d+',c)]

    @property
    def buffer_definitions(self):
        if self.manifest.get('protocol_version') not in (2,3):return ()
        from .configurations import BufferDefinition
        return tuple(BufferDefinition(**{**b,'sentinels':tuple(b['sentinels'])})
                     for b in self.manifest['indicator'].get('buffers',()))

    @property
    def configuration_id(self):
        indicator=self.manifest['indicator']
        return indicator['configuration_id'] if self.buffer_definitions else digest(canonical_json({'legacy_indicator':indicator}))

    def feature_frame(self):
        if self.buffer_definitions:
            from .timing import causal_buffer_view
            return causal_buffer_view(self.bars,self.buffer_definitions)
        return self.bars.copy()

    def analysis_bars(self, buffer_column: str):
        if buffer_column not in self.buffer_columns:
            raise ValueError("Unknown selected buffer column")
        derived = self.bars.copy()
        if self.manifest["protocol_version"] in (2,3):
            index = int(buffer_column.removeprefix("buffer_"))
            definition = next(b for b in self.manifest["indicator"]["buffers"] if b["index"] == index)
            from .configurations import BufferDefinition
            from .timing import causal_buffer_view
            definition=BufferDefinition(**{**definition,'sentinels':tuple(definition['sentinels'])})
            derived=causal_buffer_view(self.bars,(definition,))
        return derived


def load_bundle(folder: Path, *, native_only=False) -> Dataset:
    folder = folder.resolve(strict=True)
    if (folder/'alignment.json').exists():
        if native_only:raise ValueError('Alignment inputs must be native bundles; select their retained raw input directories')
        from .alignment import load_alignment
        return load_alignment(folder)
    for name in ("COMPLETE", "manifest.json", "data.csv"):
        path = folder / name
        if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_BUNDLE_BYTES:
            raise ValueError(f"incomplete, unsafe or oversized bundle member: {name}")
    manifest_bytes = (folder / "manifest.json").read_bytes()
    expected_manifest_hash = (folder / "COMPLETE").read_text(encoding="utf-8").strip()
    if digest(manifest_bytes) != expected_manifest_hash:
        raise ValueError("manifest checksum mismatch")
    manifest = json.loads(manifest_bytes, parse_constant=reject_nonfinite_json)
    if (not isinstance(manifest, dict) or type(manifest.get("protocol_version")) is not int
            or manifest["protocol_version"] not in (1, 2, 3)):
        raise ValueError("unsupported dataset protocol version")
    required = ("source_id", "symbol", "timeframe", "clock_semantics", "snapshot_time",
                "indicator", "warmup_rows", "row_count", "data_sha256", "synthetic",
                "extracted_at", "provenance")
    if any(key not in manifest for key in required):
        raise ValueError("missing required provenance field")
    for key in ("source_id", "symbol", "clock_semantics", "extracted_at"):
        if not isinstance(manifest[key], str) or not manifest[key].strip():
            raise ValueError(f"invalid provenance field: {key}")
    if manifest["timeframe"] not in TIMEFRAMES:
        raise ValueError("unsupported timeframe")
    if type(manifest["synthetic"]) is not bool:
        raise ValueError("synthetic must be an explicit boolean")
    if (type(manifest["warmup_rows"]) is not int or manifest["warmup_rows"] < 0
            or type(manifest["row_count"]) is not int or manifest["row_count"] <= 0):
        raise ValueError("invalid counts")
    raw = (folder / "data.csv").read_bytes()
    if digest(raw) != manifest["data_sha256"]:
        raise ValueError("data checksum mismatch")
    if not isinstance(manifest["indicator"], dict) or not isinstance(manifest["provenance"], dict):
        raise ValueError("indicator and provenance must be objects")
    if type(manifest["snapshot_time"]) is not int or manifest["snapshot_time"] <= 0:
        raise ValueError("invalid source-clock snapshot time")
    buffer_columns = ["buffer_0"]
    if manifest["protocol_version"] in (2, 3):
        from .configurations import IndicatorConfiguration, BufferDefinition, ConfiguredExtractionRequest
        indicator = manifest["indicator"]
        try:
            configuration = IndicatorConfiguration.from_dict(indicator["configuration"])
            definitions = tuple(BufferDefinition(**{**b, "sentinels": tuple(b["sentinels"])}) for b in indicator["buffers"])
            from .timing import validate_native_timing
            validate_native_timing(definitions, manifest['provenance'])
            request = ConfiguredExtractionRequest(manifest["job_id"], manifest["provenance"]["terminal_id"],
                manifest["symbol"], manifest["timeframe"], manifest["provenance"]["requested_start"],
                manifest["provenance"]["requested_stop"], configuration, definitions, warmup_rows=manifest["warmup_rows"])
            expected_kind = 'custom_sources' if manifest['protocol_version'] == 3 else 'custom_configured'
            if (request.protocol_version != manifest['protocol_version'] or indicator["kind"] != expected_kind or configuration.configuration_id != indicator["configuration_id"]
                    or request.indicator_sha256 != indicator["sha256"] or request.indicator_path != indicator["relative_path"]
                    or digest(configuration.parameters_csv()) != indicator["parameters_sha256"]
                    or digest(request.buffers_csv()) != indicator["buffers_sha256"]):
                raise ValueError("Configuration, buffer metadata or sidecar identity mismatch")
            returned = indicator["typed_parameters"]
            if manifest['protocol_version'] == 3:
                if digest(configuration.sources_csv()) != indicator['sources_sha256']:
                    raise ValueError('Source graph sidecar identity mismatch')
                configuration.validate_native_records(indicator['source_nodes'])
                if returned != indicator['source_nodes'][-1]['typed_parameters']:
                    raise ValueError('Root descriptors differ from source graph provenance')
                # Source bindings are resolved and checked using this job's own
                # handle records, never against saved zero placeholders.
                expected_parameters = []
            else:
                expected_parameters = configuration.parameters
            if (len(returned) != len(configuration.parameters) + 1 or returned[0]["mql_type"] != 14
                    or returned[0]["position"] != 0 or returned[0]["value"] != "\\Indicators\\" + request.indicator_path):
                raise ValueError("Returned input count or indicator-name slot mismatch")
            for position, parameter in enumerate(expected_parameters, 1):
                native = returned[position]
                if native["position"] != position or not parameter.matches_returned(native):
                    raise ValueError("Returned typed inputs differ from configuration")
            buffer_columns = ["buffer_" + str(b.index) for b in definitions]
        except (KeyError, TypeError, AttributeError) as error:
            raise ValueError("Invalid configured bundle metadata") from error
    bars = pd.read_csv(io.BytesIO(raw), keep_default_na=False, na_values=["NA"], float_precision="round_trip")
    columns = COLUMNS[:-1] + buffer_columns
    if list(bars.columns) != columns or len(bars) != manifest["row_count"]:
        raise ValueError("CSV columns or row count do not match protocol")
    if bars.empty or manifest["warmup_rows"] >= len(bars):
        raise ValueError("no bars remaining after declared warmup")
    for column in columns:
        bars[column] = pd.to_numeric(bars[column], errors="raise")
    for column in COLUMNS[:-1]:
        if not np.isfinite(bars[column]).all():
            raise ValueError(f"nonfinite required column: {column}")
    if np.isinf(bars[buffer_columns]).any().any() or (bars[buffer_columns].abs() >= 1e308).any().any():
        raise ValueError("buffer sentinels must be encoded as NA, never numeric EMPTY_VALUE")
    if manifest["protocol_version"] in (2,3) and manifest["provenance"].get("missing_buffer_cells") != int(bars[buffer_columns].isna().sum().sum()):
        raise ValueError("Declared missing buffer cell count differs from raw data")
    for column in ("bar_open_timestamp", "decision_timestamp", "tick_volume", "real_volume", "spread_points"):
        if ((bars[column] % 1 != 0) | (bars[column] < 0)).any():
            raise ValueError(f"invalid integer values: {column}")
        bars[column] = bars[column].astype("int64")
    opened = bars["bar_open_timestamp"]
    if not opened.is_monotonic_increasing or opened.duplicated().any():
        raise ValueError("bars must be ascending and unique, never silently sorted")
    if (opened <= 0).any() or (bars["decision_timestamp"] <= opened).any():
        raise ValueError("invalid decision availability")
    if (bars["decision_timestamp"] > manifest["snapshot_time"]).any():
        raise ValueError("forming or future candle detected")
    # Phase 1 has one timeframe and uses the next actual open as conservative
    # decision time. Delayed/MTF/shifted indicators require a later adapter.
    if not np.array_equal(bars["decision_timestamp"].iloc[:-1], opened.iloc[1:]):
        raise ValueError("decision timestamp does not align with next actual bar")
    price = bars[["open", "high", "low", "close"]]
    if (price == 0).any().any():
        raise ValueError("zero price: no implicit repair or row removal")
    if ((bars.high < price.max(axis=1)) | (bars.low > price.min(axis=1))).any():
        raise ValueError("OHLC bounds invalid")
    if manifest["indicator"].get("plot_shift") != 0 or manifest["indicator"].get("availability_lag_bars") != 0:
        raise ValueError("Phase 1 cannot accept shifted or delayed indicator profiles")
    bars["is_warmup"] = np.arange(len(bars)) < manifest["warmup_rows"]
    seconds = TIMEFRAMES[manifest["timeframe"]][1]
    differences = opened.diff()
    if seconds is None:
        from .domain import next_month_open
        expected=opened.shift(1).map(lambda value:next_month_open(int(value)) if pd.notna(value) else np.nan)
        gaps=opened>expected
        irregular=expected.notna()&(opened!=expected)
    else:
        gaps=differences>seconds
        irregular=differences.notna()&(differences!=seconds)
    diagnostics = {
        "rows": len(bars), "warmup_rows": manifest["warmup_rows"],
        "buffer_columns": buffer_columns,
        "missing_buffer_rows": int(bars[buffer_columns[0]].isna().sum()),
        "constant_buffer": bool(bars[buffer_columns[0]].nunique(dropna=True) <= 1),
        "per_buffer": {c: {"missing_rows": int(bars[c].isna().sum()),
                           "constant": bool(bars[c].nunique(dropna=True) <= 1)} for c in buffer_columns},
        "gap_count": int(gaps.sum()),
        "irregular_spacing_count": int(irregular.sum()),
        "clock_semantics": manifest["clock_semantics"],
        "utc_mapping_verified": manifest["provenance"].get("utc_mapping_verified", False),
        "synthetic": manifest["synthetic"],
        "negative_price_rows": int((price < 0).any(axis=1).sum()),
        "range_coverage": manifest["provenance"].get("range_coverage", "synthetic fixture"),
    }
    if manifest['protocol_version'] in (2,3):
        causal_warmup=bars.is_warmup.copy()
        for definition in definitions:
            causal_warmup |= bars.is_warmup.shift(definition.availability_lag_bars,fill_value=False)
            column='buffer_'+str(definition.index)
            diagnostics['per_buffer'][column].update(plot_shift=definition.plot_shift,
                availability_lag_bars=definition.availability_lag_bars,
                lag_boundary_rows=min(definition.availability_lag_bars,len(bars)),
                missing_in_causal_view=int(bars[column].mask(bars[column].isin(definition.sentinels)).shift(definition.availability_lag_bars).isna().sum()))
        diagnostics['causal_warmup_rows']=int(causal_warmup.sum())
    return Dataset(bars, manifest, diagnostics, digest(manifest_bytes + raw))


def import_bundle(folder: Path, store: Path) -> tuple[Dataset, Path]:
    dataset = load_bundle(folder)
    store.mkdir(parents=True, exist_ok=True)
    datasets = store / "datasets"
    datasets.mkdir(exist_ok=True)
    destination = datasets / dataset.dataset_id
    if not destination.exists():
        staging = datasets / ("." + uuid.uuid4().hex + ".tmp")
        staging.mkdir()
        try:
            raw_dir = staging / "raw"
            raw_dir.mkdir()
            names=("COMPLETE", "manifest.json", "data.csv")
            if dataset.manifest.get('dataset_format')=='causal_alignment':
                from .alignment import ALIGNMENT_MEMBERS
                names=(*ALIGNMENT_MEMBERS,'COMPLETE')
            for name in names:
                (raw_dir/name).parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(folder / name, raw_dir / name)
            # Verify the copied snapshot too, catching any concurrent source mutation.
            copied = load_bundle(raw_dir)
            if copied.dataset_id != dataset.dataset_id:
                raise ValueError("source changed while importing")
            dataset.bars.to_parquet(staging / "bars.parquet", index=False)
            (staging / "diagnostics.json").write_bytes(canonical_json(dataset.diagnostics))
            staging.rename(destination)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
    else:
        if load_bundle(destination / "raw").dataset_id != dataset.dataset_id:
            raise ValueError("immutable store was modified")
    with sqlite3.connect(store / "catalog.sqlite3") as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, 1):
            raise ValueError("unknown catalog schema version")
        if version == 0:
            connection.execute("CREATE TABLE datasets (id TEXT PRIMARY KEY, source_id TEXT NOT NULL, "
                               "symbol TEXT NOT NULL, timeframe TEXT NOT NULL, synthetic INTEGER NOT NULL)")
            connection.execute("PRAGMA user_version = 1")
        connection.execute("INSERT OR IGNORE INTO datasets VALUES (?, ?, ?, ?, ?)",
                           (dataset.dataset_id, dataset.manifest["source_id"], dataset.manifest["symbol"],
                            dataset.manifest["timeframe"], int(dataset.manifest["synthetic"])))
    return dataset, destination
