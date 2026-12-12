import pandas as pd
import pytest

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
    status, result = recovered_results.archived_case_result(tmp_path, "campaign", "stage", 0)
    assert result[0]["value"].tolist() == [42]
    with pytest.raises(ValueError):
        recovered_results.archived_case_result(tmp_path, "other", "stage", 0)
    (folder / "targets.parquet").write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="checksum"):
        recovered_results.archived_case_result(tmp_path, "campaign", "stage", 0)
