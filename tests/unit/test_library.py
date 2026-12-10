import hashlib
import os
import sqlite3
import subprocess

import pytest

from indicator_lab.library import LibraryStore, ScanCancelled, scan_indicators


def binary(root, relative, content=b"test fixture, not a compiled EX5"):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def test_duplicate_basenames_are_separate_definitions_with_exact_hashes(tmp_path):
    binary(tmp_path, "first/same.ex5", b"first")
    binary(tmp_path, "second/same.EX5", b"second")
    binary(tmp_path, "ignored.mq5", b"not read as binary")
    report = scan_indicators(tmp_path)
    records = report["records"]
    assert [r["relative_path"] for r in records] == ["first/same.ex5", "second/same.EX5"]
    assert all(r["duplicate_filename"] and r["capability"] == "unprobed" for r in records)
    assert len({r["definition_id"] for r in records}) == 2
    assert records[0]["binary_sha256"] == hashlib.sha256(b"first").hexdigest()


def test_hash_identity_changes_with_binary_but_preserves_user_location_choices(tmp_path):
    root = tmp_path / "Indicators"
    path = binary(root, "nested/test.ex5", b"old")
    store = LibraryStore(tmp_path / "library.sqlite3")
    before = store.refresh(root)["records"][0]
    store.set_preferences(before["location_id"], enabled=False, favourite=True)
    path.write_bytes(b"new")
    after = store.refresh(root)["records"][0]
    assert before["definition_id"] != after["definition_id"]
    assert before["location_id"] == after["location_id"]
    saved = LibraryStore(store.path).entries()[0]
    assert saved["favourite"] and not saved["enabled"]
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM definitions").fetchone()[0] == 2


def test_cancelled_refresh_retains_previous_inventory_and_audits_cancellation(tmp_path):
    root = tmp_path / "Indicators"
    binary(root, "a.ex5")
    store = LibraryStore(tmp_path / "library.sqlite3")
    store.refresh(root)
    original = store.entries()
    binary(root, "b.ex5")
    state = {"cancel": False}
    def progress(count, path):
        state["cancel"] = True
    with pytest.raises(ScanCancelled):
        store.refresh(root, cancelled=lambda: state["cancel"], progress=progress)
    assert store.entries() == original
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM scans WHERE status='cancelled'").fetchone()[0] == 1


def test_disappeared_file_is_reported_as_unobserved_without_erasing_definition(tmp_path):
    root = tmp_path / "Indicators"
    path = binary(root, "old.ex5")
    store = LibraryStore(tmp_path / "library.sqlite3")
    store.refresh(root)
    key = store.entries()[0]["location_id"]
    store.set_preferences(key, favourite=True)
    path.unlink()
    store.refresh(root)
    row = store.entries()[0]
    assert not row["observed"] and row["favourite"] and row["location_id"] == key


def test_permission_failure_and_oversized_binary_are_explicit_issues(tmp_path, monkeypatch):
    from indicator_lab import library
    binary(tmp_path, "oversized.ex5", b"x" * 100)
    binary(tmp_path, "denied.ex5", b"x")
    binary(tmp_path, "valid.ex5", b"v")
    actual = library.confined_hash
    def fail_one(path, *args):
        if path.name == "denied.ex5":
            raise PermissionError("test permission failure")
        return actual(path, *args)
    monkeypatch.setattr(library, "confined_hash", fail_one)
    report = scan_indicators(tmp_path, max_binary_bytes=10)
    assert report["status"] == "complete_with_issues"
    assert [r["relative_path"] for r in report["records"]] == ["valid.ex5"]
    assert {i["path"] for i in report["issues"]} == {"oversized.ex5", "denied.ex5"}


def test_symbolic_links_and_loops_are_not_followed(tmp_path):
    root, outside = tmp_path / "Indicators", tmp_path / "outside"
    binary(root, "normal.ex5")
    binary(outside, "secret.ex5")
    junctions = []
    try:
        if os.name == "nt":
            # Junctions exercise actual Windows reparse loops without requiring
            # the OS privilege needed for symbolic links. No shell path interpolation.
            for name, target in (("loop", root), ("external", outside)):
                link = root / name
                result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                                         "New-Item -ItemType Junction -Path $env:INDICATOR_LAB_TEST_LINK -Target $env:INDICATOR_LAB_TEST_TARGET | Out-Null"],
                                        env={**os.environ, "INDICATOR_LAB_TEST_LINK": str(link),
                                             "INDICATOR_LAB_TEST_TARGET": str(target)}, capture_output=True)
                assert result.returncode == 0, result.stderr
                junctions.append(link)
            issue_count = 2
        else:
            (root / "loop").symlink_to(root, target_is_directory=True)
            (root / "external").symlink_to(outside, target_is_directory=True)
            (root / "external.ex5").symlink_to(outside / "secret.ex5")
            issue_count = 3
        report = scan_indicators(root)
        assert [r["relative_path"] for r in report["records"]] == ["normal.ex5"]
        assert len(report["issues"]) == issue_count and report["directories_visited"] == 1
        with pytest.raises(ValueError, match="root cannot"):
            scan_indicators(root / "external")
    finally:
        for link in junctions:
            # Remove only the created junction, without recursion or target removal.
            assert link.absolute().is_relative_to(root.absolute())
            os.rmdir(link)


def test_windows_reparse_points_are_classified_as_links():
    from types import SimpleNamespace
    import stat
    from indicator_lab.library import is_link_or_reparse
    assert is_link_or_reparse(SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400))


def test_search_filters_and_strict_preferences(tmp_path):
    root = tmp_path / "Indicators"
    binary(root, "nested/Needle.ex5")
    binary(root, "other.ex5")
    store = LibraryStore(tmp_path / "library.sqlite3")
    store.refresh(root)
    needle = store.entries(search="NEEDLE")[0]
    store.set_preferences(needle["location_id"], enabled=False, favourite=True)
    assert len(store.entries(favourites_only=True)) == 1
    assert len(store.entries(enabled_only=True)) == 1
    with pytest.raises(ValueError):
        store.set_preferences(needle["location_id"], enabled=1)
    with pytest.raises(ValueError):
        store.set_preferences("unknown", enabled=True)
    with pytest.raises(ValueError):
        store.set_preferences(needle["location_id"])


def test_unknown_future_schema_is_rejected_without_migration(tmp_path):
    path = tmp_path / "library.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA user_version=99")
    with pytest.raises(ValueError, match="Unknown"):
        LibraryStore(path)
    with sqlite3.connect(path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 99


def test_failed_scan_is_audited_without_erasing_existing_inventory(tmp_path):
    root = tmp_path / "Indicators"
    binary(root, "a.ex5")
    store = LibraryStore(tmp_path / "library.sqlite3")
    store.refresh(root)
    with pytest.raises(FileNotFoundError):
        store.refresh(tmp_path / "does-not-exist")
    assert len(store.entries()) == 1
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM scans WHERE status='failed'").fetchone()[0] == 1


def test_changed_binary_during_hash_is_reported_without_publishing_a_definition(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from indicator_lab import library
    path = binary(tmp_path, "changing.ex5", b"x" * (2 * 1024 * 1024))
    actual_open = library.os.fdopen
    @contextmanager
    def changing_reader(descriptor, mode):
        with actual_open(descriptor, mode) as stream:
            class Reader:
                changed = False
                def fileno(self):
                    return stream.fileno()
                def read(self, size):
                    block = stream.read(size)
                    if not self.changed:
                        self.changed = True
                        path.write_bytes(b"new shorter binary")
                    return block
            yield Reader()
    monkeypatch.setattr(library.os, "fdopen", changing_reader)
    report = scan_indicators(tmp_path)
    assert not report["records"]
    assert any("changed" in issue["reason"] for issue in report["issues"])


def test_existing_immutable_definition_mismatch_rolls_back_inventory_publication(tmp_path):
    root = tmp_path / "Indicators"
    binary(root, "a.ex5")
    store = LibraryStore(tmp_path / "library.sqlite3")
    store.refresh(root)
    with store.connect() as db:
        db.execute("UPDATE definitions SET document='corrupt definition'")
    with pytest.raises(ValueError, match="Immutable"):
        store.refresh(root)
    assert store.entries()[0]["observed"] is True
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM scans WHERE status='failed'").fetchone()[0] == 1
