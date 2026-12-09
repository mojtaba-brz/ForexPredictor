import json
import sqlite3

import duckdb
import pandas as pd
import pytest

from indicator_lab.domain import canonical_json, digest
from indicator_lab.storage import import_bundle, load_bundle


def rewrite(bundle, mutate_bars=None, mutate_manifest=None):
    manifest = json.loads((bundle / "manifest.json").read_text())
    if mutate_bars:
        bars = pd.read_csv(bundle / "data.csv")
        # Permit deliberate fractional corruption without relying on pandas'
        # deprecated implicit assignment into integer columns.
        bars["tick_volume"] = bars["tick_volume"].astype(float)
        mutate_bars(bars)
        bars.to_csv(bundle / "data.csv", index=False, na_rep="NA", float_format="%.17g")
        manifest["data_sha256"] = digest((bundle / "data.csv").read_bytes())
    if mutate_manifest:
        mutate_manifest(manifest)
    content = canonical_json(manifest)
    (bundle / "manifest.json").write_bytes(content)
    (bundle / "COMPLETE").write_text(digest(content) + "\n")


def test_fixture_diagnostics(bundle):
    dataset = load_bundle(bundle)
    assert dataset.diagnostics["gap_count"] == 1
    assert dataset.diagnostics["missing_buffer_rows"] == 2
    assert dataset.manifest["synthetic"] is True
    assert (dataset.bars.buffer_0 == 0).any()


@pytest.mark.parametrize("mutation,match", [
    (lambda b: b.loc.__setitem__((2, "bar_open_timestamp"), b.bar_open_timestamp.iloc[1]), "ascending"),
    (lambda b: b.loc.__setitem__((0, "decision_timestamp"), b.bar_open_timestamp.iloc[0]), "decision"),
    (lambda b: b.loc.__setitem__((3, "open"), 0), "zero price"),
    (lambda b: b.loc.__setitem__((3, "high"), .1), "bounds"),
    (lambda b: b.loc.__setitem__((3, "buffer_0"), float("inf")), "sentinels"),
    (lambda b: b.loc.__setitem__((3, "buffer_0"), 1.7976931348623157e308), "sentinels"),
    (lambda b: b.loc.__setitem__((3, "close"), float("nan")), "nonfinite"),
    (lambda b: b.loc.__setitem__((3, "spread_points"), -1), "integer"),
    (lambda b: b.loc.__setitem__((3, "tick_volume"), 1.5), "integer"),
])
def test_invalid_import_never_silently_repaired(bundle, mutation, match):
    rewrite(bundle, mutate_bars=mutation)
    with pytest.raises(ValueError, match=match):
        load_bundle(bundle)


def test_forming_bar_injection_is_rejected(bundle):
    rewrite(bundle, mutate_manifest=lambda m: m.update(snapshot_time=1704067201))
    with pytest.raises(ValueError, match="forming"):
        load_bundle(bundle)


def test_explicit_shift_is_rejected_in_pilot(bundle):
    rewrite(bundle, mutate_manifest=lambda m: m["indicator"].update(plot_shift=1))
    with pytest.raises(ValueError, match="shifted"):
        load_bundle(bundle)


def test_marker_and_checksums_are_required(bundle):
    (bundle / "data.csv").write_bytes((bundle / "data.csv").read_bytes() + b"\n")
    with pytest.raises(ValueError, match="checksum"):
        load_bundle(bundle)
    (bundle / "COMPLETE").unlink()
    with pytest.raises(ValueError, match="incomplete"):
        load_bundle(bundle)


def test_manifest_tamper_is_rejected(bundle):
    (bundle / "manifest.json").write_text("{}")
    with pytest.raises(ValueError, match="manifest checksum"):
        load_bundle(bundle)


@pytest.mark.parametrize("changes", [
    {"protocol_version": True}, {"source_id": ""}, {"synthetic": "false"},
    {"snapshot_time": False}, {"indicator": []},
])
def test_invalid_metadata_types_are_rejected(bundle, changes):
    rewrite(bundle, mutate_manifest=lambda m: m.update(changes))
    with pytest.raises(ValueError):
        load_bundle(bundle)


def test_immutable_import_parquet_sqlite_and_duckdb(bundle, tmp_path):
    store = tmp_path / "store"
    dataset, location = import_bundle(bundle, store)
    again, second = import_bundle(bundle, store)
    assert dataset.dataset_id == again.dataset_id
    assert second == location
    assert (location / "raw" / "data.csv").read_bytes() == (bundle / "data.csv").read_bytes()
    pd.testing.assert_frame_equal(pd.read_parquet(location / "bars.parquet"), dataset.bars)
    with sqlite3.connect(store / "catalog.sqlite3") as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
        assert connection.execute("SELECT COUNT(*) FROM datasets").fetchone()[0] == 1
    with duckdb.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM read_parquet(?)",
                                  [str(location / "bars.parquet")]).fetchone()[0] == 36
