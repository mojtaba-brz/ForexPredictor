"""Campaign history must keep every saved identity reachable without loading plans."""
from indicator_lab.campaign_history import campaign_history
from indicator_lab.research_stages import ResearchStages
import pytest


@pytest.fixture
def history(tmp_path):
    store = ResearchStages(tmp_path / "campaigns.sqlite3", None, None)
    with store.db() as db:
        # Identical timestamps deliberately exercise the stable ID tie-breaker.
        db.executemany("INSERT INTO campaigns VALUES(?,?,?,?,?)", [
            (f"{i:032x}", "Special %_ campaign" if i == 7 else f"Campaign {i}",
             "2026-12-10", f"reservation-{i}", "large definition not returned")
            for i in range(205)
        ])
    return store


def test_every_campaign_is_reachable_in_stable_bounded_pages(history):
    packets = [campaign_history(history, page=i) for i in range(3)]
    assert [len(p["rows"]) for p in packets] == [100, 100, 5]
    assert all(p["total"] == 205 and p["pages"] == 3 for p in packets)
    rows = [r for p in packets for r in p["rows"]]
    assert [r["id"] for r in rows] == [f"{i:032x}" for i in reversed(range(205))]
    assert all(set(r) == {"id", "label", "created"} for r in rows)
    assert campaign_history(history, page=999)["page"] == 2


def test_literal_search_and_exact_identity_relocation(history):
    result = campaign_history(history, "SPECIAL %_")
    assert result["total"] == 1
    assert result["rows"][0]["id"] == f"{7:032x}"
    assert campaign_history(history, "%_")["total"] == 1
    assert campaign_history(history, "%")["total"] == 1
    assert campaign_history(history, f"{3:032x}")["rows"][0]["id"] == f"{3:032x}"
    assert campaign_history(history, selected=f"{3:032x}")["page"] == 2
    assert campaign_history(history, "not found", page=2)["rows"] == []
    with pytest.raises(ValueError):
        campaign_history(history, page=-1)
