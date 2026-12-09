"""Deterministic, explicitly synthetic offline pilot; never broker evidence."""
import csv
import io
from pathlib import Path

from .domain import DefaultProfile, canonical_json, digest
from .storage import COLUMNS


def create_synthetic_bundle(destination: Path) -> Path:
    destination.mkdir(parents=True, exist_ok=False)
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(COLUMNS)
    timestamps = [1704067200 + i * 3600 + (48 * 3600 if i >= 12 else 0) for i in range(36)]
    timestamps.append(timestamps[-1] + 3600)
    close = 1.1
    pattern = (-1, 0, 1, 1, 0, -1)
    for i, opened in enumerate(timestamps[:-1]):
        previous = close
        if i:
            close = previous * (1 + 0.001 * pattern[(i - 1) % len(pattern)])
        signal = pattern[i % len(pattern)]
        writer.writerow([opened, timestamps[i + 1], format(previous, '.17g'),
                         format(max(previous, close) + .0002, '.17g'),
                         format(min(previous, close) - .0002, '.17g'), format(close, '.17g'),
                         100 + i, 0, 12, "NA" if i in (0, 9) else signal])
    raw = output.getvalue().encode("utf-8")
    profile = DefaultProfile("synthetic_reference", "", 0, "synthetic_causal_driver")
    manifest = {
        "protocol_version": 1, "source_id": "synthetic-fixture-v1", "symbol": "EURUSD",
        "timeframe": "H1", "clock_semantics": "synthetic integer source clock; no broker or UTC claim",
        "snapshot_time": timestamps[-1], "synthetic": True,
        "extracted_at": "2026-12-08T00:00:00Z", "warmup_rows": 2, "row_count": 36,
        "data_sha256": digest(raw),
        "indicator": {**profile.__dict__, "configuration_id": profile.configuration_id,
                      "typed_parameters": [], "sha256": None},
        "provenance": {"generator": "indicator_lab.fixtures:v1", "seed": 0,
                       "utc_mapping_verified": False,
                       "known_relation": "next close percentage return = 0.1 * previous declared driver",
                       "missing_buffer_indices": [0, 9], "gap_before_index": 12},
    }
    manifest_bytes = canonical_json(manifest)
    (destination / "data.csv").write_bytes(raw)
    (destination / "manifest.json").write_bytes(manifest_bytes)
    (destination / "COMPLETE").write_text(digest(manifest_bytes) + "\n", encoding="utf-8")
    return destination
