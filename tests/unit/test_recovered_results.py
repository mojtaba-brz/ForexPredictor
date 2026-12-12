import pandas as pd
import pytest
from pathlib import Path

from indicator_lab import recovered_results
from indicator_lab.batch import BatchStore
from indicator_lab.domain import canonical_json, digest
from indicator_lab.research_stages import ResearchStages


def test_archived_case_result(tmp_path, monkeypatch):
    monkeypatch.setattr(recovered_results, "recovered_source_choices", lambda *a, **k: [])
    data = tmp_path / "data"
    research = ResearchStages(data / "research_stages.sqlite3", None, None)
    with research.db() as db:
        db.execute("INSERT INTO stages VALUES(?,?,?,?,?,?,?,?)",
                   ("stage", "campaign", 0, "coarse", "flow", "completed", "{}", None))
        db.execute("INSERT INTO cases VALUES(?,?,?,?)", ("campaign", 0, "stage", 0))
    # The registry is read-only for the actual retrieval; create fixture schemas directly.
    import sqlite3
    with sqlite3.connect(data / "workflows.sqlite3") as db:
        db.executescript("CREATE TABLE workflows(id TEXT,discovery_id TEXT);"
                         "CREATE TABLE trials(workflow TEXT,ordinal INTEGER); PRAGMA user_version=1;")
        db.execute("INSERT INTO workflows VALUES(?,?)", ("flow", "batch"))
        db.execute("INSERT INTO trials VALUES(?,?)", ("flow", 0))
    spec = {"horizon": 1}
    task = digest(canonical_json(spec))
    name = task + "-" + "1" * 32
    old_path = "C:/unavailable/batch_results/" + name
    store = BatchStore(data / "batches.sqlite3", data / "research_locks.sqlite3")
    with store.db() as db:
        db.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?)",
                   ("batch", 0, task, "{}", "completed", None, old_path, 0))
    status, result = recovered_results.archived_case_result(tmp_path, "campaign", "stage", 0)
    assert result is None and "unavailable" in status
    folder = data / "batch_results" / name
    folder.mkdir(parents=True)
    pd.DataFrame({"value": [42]}).to_parquet(folder / "summary.parquet")
    pd.DataFrame({"value": [1]}).to_parquet(folder / "targets.parquet")
    (folder / "result.json").write_bytes(canonical_json({"task_spec": spec}))
    names = ("summary.parquet", "targets.parquet", "result.json")
    (folder / "COMPLETE").write_bytes(canonical_json({
        "task_id": task, "members": {n: digest((folder / n).read_bytes()) for n in names}
    }))
    ledger = data / "research_locks.sqlite3"
    ledger.write_bytes(b"existing exposure ledger sentinel")
    protected = [data / name for name in ("research_stages.sqlite3", "workflows.sqlite3", "batches.sqlite3", "research_locks.sqlite3")]
    before = {path: path.read_bytes() for path in protected}
    status, result = recovered_results.archived_case_result(tmp_path, "campaign", "stage", 0)
    assert {path: path.read_bytes() for path in protected} == before
    assert result[0]["value"].tolist() == [42]
    # Summary verification must not load a potentially huge target into memory.
    original_bytes = Path.read_bytes
    def forbid_whole_target(path):
        if path.name == "targets.parquet":
            raise AssertionError("unselected target was read into memory")
        return original_bytes(path)
    with monkeypatch.context() as context:
        context.setattr(Path, "read_bytes", forbid_whole_target)
        assert recovered_results.archived_case_result(tmp_path, "campaign", "stage", 0)[1][0]["value"].tolist() == [42]
    _, detailed = recovered_results.archived_case_result(tmp_path, "campaign", "stage", 0, include_targets=True)
    assert detailed[2]["value"].tolist() == [1]
    assert {path: path.read_bytes() for path in protected} == before
    _, identified = recovered_results.archived_case_result(tmp_path, "campaign", "stage", 0, include_identity=True)
    _, identified_targets = recovered_results.archived_case_result(tmp_path, "campaign", "stage", 0, include_targets=True, include_identity=True)
    assert identified[2] == identified_targets[3]
    assert identified[2].startswith(name + ":")
    # The consumed data must be the same bytes whose checksum was verified.
    original_read = pd.read_parquet
    summary_bytes = (folder / "summary.parquet").read_bytes()
    changed = False
    def mutate_after_verification(source, *args, **kwargs):
        nonlocal changed
        if not changed:
            (folder / "summary.parquet").write_bytes(b"changed after verification")
            changed = True
        return original_read(source, *args, **kwargs)
    with monkeypatch.context() as context:
        context.setattr(pd, "read_parquet", mutate_after_verification)
        _, verified = recovered_results.archived_case_result(tmp_path, "campaign", "stage", 0)
        assert verified[0]["value"].tolist() == [42]
    (folder / "summary.parquet").write_bytes(summary_bytes)
    target_bytes = (folder / "targets.parquet").read_bytes()
    # A size check made before opening cannot be trusted if a file grows.
    from indicator_lab import batch as batch_module
    original_stat = Path.stat
    def stale_target_stat(path, *args, **kwargs):
        if path == folder / "targets.parquet":
            class StaleSize:
                st_size = 0
                def __getattr__(self, key):
                    return getattr(original_stat(path, *args, **kwargs), key)
            return StaleSize()
        return original_stat(path, *args, **kwargs)
    with monkeypatch.context() as context:
        context.setattr(batch_module, "MAX_ARCHIVED_TARGET_BYTES", len(target_bytes) - 1)
        context.setattr(Path, "stat", stale_target_stat)
        with pytest.raises(ValueError, match="viewing budget"):
            recovered_results.archived_case_result(tmp_path, "campaign", "stage", 0, include_targets=True)
    changed = False
    def mutate_target_after_verification(source, *args, **kwargs):
        nonlocal changed
        if not changed:
            (folder / "targets.parquet").write_bytes(b"changed after verification")
            changed = True
        return original_read(source, *args, **kwargs)
    with monkeypatch.context() as context:
        context.setattr(pd, "read_parquet", mutate_target_after_verification)
        _, verified = recovered_results.archived_case_result(tmp_path, "campaign", "stage", 0, include_targets=True)
        assert verified[2]["value"].tolist() == [1]
    (folder / "targets.parquet").write_bytes(target_bytes)
    marker_bytes = (folder / "COMPLETE").read_bytes()
    import json
    pd.DataFrame({"value": range(100001)}).to_parquet(folder / "targets.parquet")
    marker = json.loads(marker_bytes)
    marker["members"]["targets.parquet"] = digest((folder / "targets.parquet").read_bytes())
    (folder / "COMPLETE").write_bytes(canonical_json(marker))
    with pytest.raises(ValueError, match="viewing budget"):
        recovered_results.archived_case_result(tmp_path, "campaign", "stage", 0, include_targets=True)
    # The existing summary view remains accessible without loading the target table.
    assert recovered_results.archived_case_result(tmp_path, "campaign", "stage", 0)[1][0]["value"].tolist() == [42]
    pd.DataFrame({"value": ["unexpected text"]}).to_parquet(folder / "targets.parquet")
    marker["members"]["targets.parquet"] = digest((folder / "targets.parquet").read_bytes())
    (folder / "COMPLETE").write_bytes(canonical_json(marker))
    with pytest.raises(ValueError, match="unsupported field types"):
        recovered_results.archived_case_result(tmp_path, "campaign", "stage", 0, include_targets=True)
    (folder / "targets.parquet").write_bytes(target_bytes)
    (folder / "COMPLETE").write_bytes(marker_bytes)
    with pytest.raises(ValueError):
        recovered_results.archived_case_result(tmp_path, "other", "stage", 0)
    (folder / "targets.parquet").write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum"):
        recovered_results.archived_case_result(tmp_path, "campaign", "stage", 0)
