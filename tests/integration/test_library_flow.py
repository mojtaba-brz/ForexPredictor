import json
import time

from indicator_lab.cli import main
from indicator_lab.library import LibraryStore


def test_cli_library_choices_survive_refresh(tmp_path, capsys):
    root = tmp_path / "Indicators"
    root.mkdir()
    (root / "test.ex5").write_bytes(b"synthetic file, not compilation evidence")
    base = ["library", "--database", str(tmp_path / "library.sqlite3")]
    assert main([*base, "scan", str(root)]) == 0
    row = json.loads(capsys.readouterr().out)["records"][0]
    assert main([*base, "set", row["location_id"], "--favourite", "yes", "--enabled", "no"]) == 0
    capsys.readouterr()
    assert main([*base, "scan", str(root)]) == 0
    capsys.readouterr()
    assert main([*base, "list", "--favourites", "--search", "TEST"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert len(result) == 1 and result[0]["favourite"] and not result[0]["enabled"]


def test_qt_library_background_scan_search_and_persistent_favourite(tmp_path):
    from PySide6.QtWidgets import QApplication, QTreeWidgetItemIterator
    from PySide6.QtCore import Qt
    from indicator_lab.gui import MainWindow
    app = QApplication.instance() or QApplication([])
    root = tmp_path / "Indicators"
    (root / "one").mkdir(parents=True)
    (root / "two").mkdir()
    (root / "one/same.ex5").write_bytes(b"one")
    (root / "two/same.ex5").write_bytes(b"two")
    db = tmp_path / "library.sqlite3"
    window = MainWindow(library_database=db)
    window.show()
    page = window.library
    page.set_directory(root)
    window.tabs.setCurrentIndex(1)
    page.start_scan()
    deadline = time.monotonic() + 10
    while page.is_scanning() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.01)
    assert page.worker.wait(1000)
    app.processEvents()
    assert "Found 2 indicators" in page.status.text()
    assert window.tabs.count() == 10
    iterator = QTreeWidgetItemIterator(page.tree)
    leaves = []
    while iterator.value():
        item = iterator.value()
        if item.data(0, Qt.UserRole):
            leaves.append(item)
        iterator += 1
    assert len(leaves) == 2
    key = leaves[0].data(0, Qt.UserRole)
    leaves[0].setCheckState(2, Qt.Checked)
    app.processEvents()
    assert LibraryStore(db).entries(favourites_only=True)[0]["location_id"] == key
    page.search.setText("does-not-exist")
    app.processEvents()
    assert page.tree.topLevelItemCount() == 0
    window.close()
    reopened = MainWindow(library_database=db)
    assert reopened.library.root == root.resolve()
    assert reopened.library.scan.isEnabled()
    reopened.close()
