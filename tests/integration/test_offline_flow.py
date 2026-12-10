from pathlib import Path
import json
import time

import pandas as pd

from indicator_lab.cli import main
from indicator_lab.storage import load_bundle


def test_cli_import_analyze_end_to_end(tmp_path, capsys):
    bundle = tmp_path / "demo"
    assert main(["demo", str(bundle)]) == 0
    before = (bundle / "data.csv").read_bytes()
    assert main(["import", str(bundle), "--store", str(tmp_path / "store")]) == 0
    output = tmp_path / "analysis"
    assert main(["analyze", str(bundle), "--horizons", "1", "5", "--output", str(output)]) == 0
    results = json.loads((output / "summary.json").read_text())
    assert results["diagnostics"]["synthetic"] is True
    assert results["results"]["1"]["n_eligible"] == 32
    assert results["results"]["5"]["n_eligible"] == 28
    frame = pd.read_parquet(output / "targets.parquet")
    assert frame.return_pct_h5.tail(5).isna().all()
    assert (bundle / "data.csv").read_bytes() == before
    assert main(["analyze", str(bundle), "--horizons", "-1", "--output", str(tmp_path / "bad")]) == 2
    assert not (tmp_path / "bad").exists()


def test_qt_shell_background_import_and_error_state(bundle):
    from PySide6.QtWidgets import QApplication
    from indicator_lab.gui import MainWindow
    app = QApplication.instance() or QApplication([])
    window = MainWindow(library_database=bundle.parent / "test-library.sqlite3")
    window.show()
    window.load_path(bundle)
    deadline = time.monotonic() + 10
    while window.worker.isRunning() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.01)
    window.worker.wait(1000)
    app.processEvents()
    assert window.tabs.count() == 10
    assert window.data_table.rowCount() == 36
    assert "SYNTHETIC" in window.context.text()
    assert window.return_table.rowCount() == 36
    assert window.open_button.isEnabled()
    window.load_path(bundle / "does-not-exist")
    while window.worker.isRunning() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.01)
    window.worker.wait(1000)
    app.processEvents()
    assert "ERROR" in window.statusBar().currentMessage()
    window.close()


def test_research_code_has_no_order_submission_calls():
    import re
    root = Path(__file__).resolve().parents[2]
    for folder, suffix in (("src", "*.py"), ("mt5", "*.mq5"), ("mt5", "*.mqh"), ("scripts", "*.py")):
        for path in (root / folder).rglob(suffix):
            assert not re.search(r"\b(OrderSend|OrderSendAsync|order_send|CTrade)\s*[\(.]", path.read_text())
