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


def load_bundle(folder: Path) -> Dataset:
    folder = folder.resolve(strict=True)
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
            or manifest["protocol_version"] != PROTOCOL_VERSION):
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
    bars = pd.read_csv(io.BytesIO(raw), keep_default_na=False, na_values=["NA"], float_precision="round_trip")
    if list(bars.columns) != COLUMNS or len(bars) != manifest["row_count"]:
        raise ValueError("CSV columns or row count do not match protocol")
    if bars.empty or manifest["warmup_rows"] >= len(bars):
        raise ValueError("no bars remaining after declared warmup")
    for column in COLUMNS:
        bars[column] = pd.to_numeric(bars[column], errors="raise")
    for column in COLUMNS[:-1]:
        if not np.isfinite(bars[column]).all():
            raise ValueError(f"nonfinite required column: {column}")
    if np.isinf(bars["buffer_0"]).any() or (bars["buffer_0"].abs() >= 1e308).any():
        raise ValueError("buffer sentinels must be encoded as NA, never numeric EMPTY_VALUE")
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
    diagnostics = {
        "rows": len(bars), "warmup_rows": manifest["warmup_rows"],
        "missing_buffer_rows": int(bars.buffer_0.isna().sum()),
        "constant_buffer": bool(bars.buffer_0.nunique(dropna=True) <= 1),
        "gap_count": int((differences > seconds).sum()),
        "irregular_spacing_count": int((differences.notna() & (differences != seconds)).sum()),
        "clock_semantics": manifest["clock_semantics"],
        "utc_mapping_verified": manifest["provenance"].get("utc_mapping_verified", False),
        "synthetic": manifest["synthetic"],
        "negative_price_rows": int((price < 0).any(axis=1).sum()),
        "range_coverage": manifest["provenance"].get("range_coverage", "synthetic fixture"),
    }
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
            for name in ("COMPLETE", "manifest.json", "data.csv"):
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
