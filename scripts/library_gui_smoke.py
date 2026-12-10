"""Render the real integrated library tab with an actual selected inventory root."""
import argparse
import json
import os
from pathlib import Path
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QTreeWidgetItemIterator
from PySide6.QtCore import Qt
from indicator_lab.gui import MainWindow
from indicator_lab.library import LibraryStore

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--directory", type=Path, required=True)
parser.add_argument("--database", type=Path, default=Path("data/library.sqlite3"))
parser.add_argument("--search", default="waddah_attar_explosion")
parser.add_argument("--output", type=Path, default=Path("artifacts/library-gui.png"))
args = parser.parse_args()
app = QApplication([])
window = MainWindow(library_database=args.database)
window.show()
window.tabs.setCurrentIndex(1)
window.library.set_directory(args.directory)
window.library.start_scan()
deadline = time.monotonic() + 30
while window.library.is_scanning() and time.monotonic() < deadline:
    app.processEvents()
    time.sleep(.01)
if not window.library.worker.wait(1000):
    raise RuntimeError("Library scan did not finish in time")
app.processEvents()
assert "Found " in window.library.status.text(), window.library.status.text()
window.library.search.setText(args.search)
app.processEvents()
iterator, keys = QTreeWidgetItemIterator(window.library.tree), []
while iterator.value():
    value = iterator.value().data(0, Qt.UserRole)
    if value:
        keys.append(value)
    iterator += 1
expected = LibraryStore(args.database).entries(search=args.search)
assert len(keys) == len(expected) and len(keys) > 0
args.output.parent.mkdir(parents=True, exist_ok=True)
assert window.grab().save(str(args.output))
print(json.dumps({"matching_rows": len(keys), "tabs": window.tabs.count(),
                  "status": window.library.status.text(), "screenshot": str(args.output),
                  "interactive_acceptance": False}, indent=2))
window.close()
