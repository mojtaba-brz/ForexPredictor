"""Render the real Qt window offscreen; this is not interactive acceptance."""
import argparse
import json
import os
from pathlib import Path
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from indicator_lab.gui import MainWindow

parser = argparse.ArgumentParser()
parser.add_argument("--bundle", type=Path, default=Path("examples/synthetic"))
parser.add_argument("--output", type=Path, default=Path("artifacts/gui-smoke.png"))
parser.add_argument("--expected-rows", type=int, default=36)
parser.add_argument("--expected-source", choices=("synthetic", "mt5"), default="synthetic")
parser.add_argument("--tab", choices=("data", "returns"), default="data")
parser.add_argument("--expected-indicator")
parser.add_argument("--expected-buffer", type=int)
parser.add_argument("--select-buffer-column")
args = parser.parse_args()
app = QApplication([])
window = MainWindow()
window.show()
window.load_path(args.bundle)
deadline = time.monotonic() + 10
while window.worker.isRunning() and time.monotonic() < deadline:
    app.processEvents()
    time.sleep(.01)
if not window.worker.wait(1000):
    raise RuntimeError("Qt smoke worker timed out")
app.processEvents()
if args.select_buffer_column:
    index = window.buffer.findData(args.select_buffer_column)
    assert index >= 0
    window.buffer.setCurrentIndex(index)
    while window.worker.isRunning() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.01)
    assert window.worker.wait(1000)
    app.processEvents()
assert window.data_table.rowCount() == args.expected_rows, window.statusBar().currentMessage()
assert ("SYNTHETIC" if args.expected_source == "synthetic" else "MT5 HISTORICAL") in window.context.text()
if args.expected_indicator is not None:
    assert args.expected_indicator in window.context.text()
if args.expected_buffer is not None:
    assert f"[buffer {args.expected_buffer}]" in window.context.text()
window.tabs.setCurrentIndex(0 if args.tab == "data" else 4)
app.processEvents()
args.output.parent.mkdir(parents=True, exist_ok=True)
assert window.grab().save(str(args.output))
print(json.dumps({"qt_rows": window.data_table.rowCount(), "tabs": window.tabs.count(),
                  "screenshot": str(args.output), "context": window.context.text(),
                  "interactive_acceptance": False}))
window.close()
