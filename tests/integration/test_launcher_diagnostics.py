"""Exercise the windowless launcher's diagnostics in separate interpreters."""
from pathlib import Path
import subprocess
import sys


def test_windowless_callback_exception_is_saved_without_stderr(tmp_path):
    launcher = Path(__file__).resolve().parents[2] / "Open_Indicator_Lab.pyw"
    script = f"""
import faulthandler, pathlib, runpy, sys
launcher = runpy.run_path({str(launcher)!r})
launcher['_enable_diagnostics'](pathlib.Path({str(tmp_path)!r}))
assert faulthandler.is_enabled()
sys.stderr = None
raise RuntimeError('launcher diagnostic regression sentinel')
"""
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, timeout=20)
    assert result.returncode == 1, result.stderr
    logs = list((tmp_path / "artifacts/runtime").glob("gui-*.log"))
    assert len(logs) == 1
    text = logs[0].read_text(encoding="utf-8")
    assert "START executable=" in text and "prefix=" in text
    assert "Traceback (most recent call last)" in text
    assert "RuntimeError: launcher diagnostic regression sentinel" in text


def test_launcher_keeps_native_fault_handler_and_log_until_clean_exit(tmp_path):
    launcher = Path(__file__).resolve().parents[2] / "Open_Indicator_Lab.pyw"
    script = f"""
import faulthandler, pathlib, runpy
launcher = runpy.run_path({str(launcher)!r})
folder = pathlib.Path({str(tmp_path)!r})
launcher['_enable_diagnostics'](folder)
launcher['_enable_diagnostics'](folder)
assert faulthandler.is_enabled()
launcher['_record']('CLEAN_EXIT_PROBE')
"""
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr
    logs = list((tmp_path / "artifacts/runtime").glob("gui-*.log"))
    assert len(logs) == 1
    text = logs[0].read_text(encoding="utf-8")
    assert text.count("START executable=") == 1
    assert "CLEAN_EXIT_PROBE" in text
