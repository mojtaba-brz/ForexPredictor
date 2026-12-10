"""Refresh only the MT5 Navigator inventory using its observed Refresh command."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import site
import time

from diagnose_mt5 import desktop_name


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--terminal-data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if desktop_name() != "Default":
        raise RuntimeError("Navigator refresh requires the normal Default desktop")
    project = Path(__file__).resolve().parents[1]
    site.addsitedir(str(project / "artifacts/windows-ui-tools"))
    from pywinauto.application import Application
    import win32gui
    import win32process
    import MetaTrader5 as mt5
    from attach_mt5_worker import navigator_command, focus_terminal

    windows = []
    win32gui.EnumWindows(lambda h, _: windows.append(h)
                        if win32gui.GetClassName(h) == "MetaQuotes::MetaTrader::5.00"
                        and win32gui.IsWindowVisible(h) else None, None)
    if len(windows) != 1:
        raise RuntimeError("Expected one visible MT5 terminal")
    pid = win32process.GetWindowThreadProcessId(windows[0])[1]
    app = Application(backend="win32").connect(process=pid)
    if app.windows(class_name="#32770", visible_only=True):
        raise RuntimeError("Existing MT5 dialog; inventory not refreshed")
    try:
        if not mt5.initialize(timeout=60000):
            raise RuntimeError(f"MT5 initialization failed: {mt5.last_error()}")
        info = mt5.terminal_info()
        if info is None or Path(info.data_path).resolve() != args.terminal_data.resolve(strict=True):
            raise RuntimeError("Terminal data directory does not match the selected instance")
    finally:
        mt5.shutdown()
    trees = app.window(handle=windows[0]).descendants(class_name="SysTreeView32")
    if len(trees) != 1:
        raise RuntimeError("Expected one Navigator tree")
    focus_terminal(app.window(handle=windows[0]))
    tree = trees[0]
    roots = [n for n in tree.roots() if n.text() == "MetaTrader 5"]
    if len(roots) != 1:
        raise RuntimeError("Unsupported Navigator root/language")
    indicators = [n for n in roots[0].children() if n.text() == "Indicators"]
    if len(indicators) != 1:
        raise RuntimeError("Indicators branch missing or ambiguous")
    indicators[0].ensure_visible()
    indicators[0].select()
    command = navigator_command(tree, indicators[0], "Refresh", pid)
    time.sleep(.5)
    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "terminal_data": str(args.terminal_data), "command_caption": "Refresh",
        "observed_command_id": command, "refresh_command_sent": True,
        "settings_changed": False,
        "note": "Caller must still verify the requested indicator/job; command dispatch alone is not extraction success.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
