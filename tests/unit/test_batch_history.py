"""History queries remain bounded and resolve exact saved batch identities."""
import pytest
from indicator_lab.batch import BatchStore
from indicator_lab.batch_history import batch_detail, batch_history


@pytest.fixture
def store(tmp_path):
    result = BatchStore(tmp_path / "batches.sqlite3", tmp_path / "locks.sqlite3")
    with result.db() as db:
        db.executemany("INSERT INTO batches VALUES(?,?,?,?,?)", [
            (f"{i:032x}", "2026-12-10", "failed%_" if i == 7 else "completed",
             "definition-" + str(i), None) for i in range(205)
        ])
    return result


def test_discovery_history_pages_are_bounded_and_stable(store):
    packets = [batch_history(store, page=i) for i in range(3)]
    assert [len(p["rows"]) for p in packets] == [100, 100, 5]
    assert all(p["total"] == 205 and p["pages"] == 3 for p in packets)
    rows = [r for p in packets for r in p["rows"]]
    assert [r["id"] for r in rows] == [f"{i:032x}" for i in reversed(range(205))]
    assert all(set(r) == {"id", "created", "status"} for r in rows)
    assert batch_history(store, page=999)["page"] == 2


def test_literal_search_and_exact_old_batch_detail(store):
    old = f"{7:032x}"
    assert batch_history(store, "FAILED%_")["rows"][0]["id"] == old
    assert batch_history(store, "%_")["total"] == 1
    assert batch_history(store, selected=old)["page"] == 1
    assert batch_history(store, selected=f"{0:032x}")["page"] == 2
    assert batch_history(store, old)["rows"][0]["id"] == old
    assert batch_detail(store, old)["request"] == "definition-7"
    assert not batch_history(store, "absent")["rows"]
    with pytest.raises(ValueError, match="Unknown"):
        batch_detail(store, "absent")
    with pytest.raises(ValueError):
        batch_history(store, page=-1)
