"""Attach/reload only the verified lab worker on an explicitly named MT5 chart.

Run on the normal Windows desktop. No trading/DLL/security controls are changed.
English MT5 Navigator and this repository's Shared Projects layout are required.
"""
from __future__ import annotations

import argparse
import ctypes
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import site
import sys
import time
import uuid

from diagnose_mt5 import desktop_name

PROGRAM = "IndicatorLabWorker"
PERMISSION_IDS = (10239, 10318)


def button(dialog, control_id):
    matches = [c for c in dialog.children() if c.class_name() == "Button"
               and c.control_id() == control_id]
    if len(matches) != 1:
        raise RuntimeError(f"Expected exactly one dialog button {control_id}")
    return matches[0]


def permission_states(dialog):
    return {str(i): button(dialog, i).get_check_state() for i in PERMISSION_IDS}


def safe_lab_dialog(dialog, chart_label):
    title = dialog.window_text()
    if not title.startswith(PROGRAM + " ") or not title.endswith("(" + chart_label + ")"):
        raise RuntimeError("The properties dialog does not identify the expected lab worker/chart")
    descriptions = [c.window_text() for c in dialog.children() if c.class_name() == "Static"]
    if "Research-only file extraction worker. No order submission." not in descriptions:
        raise RuntimeError("Properties dialog does not identify the supplied research worker")
    if any(c.is_visible() and c.control_id() in (10419, 10575, 10612) for c in dialog.children()):
        raise RuntimeError("Visible Market restriction controls; attachment refused")
    return title


def press_button(dialog, control_id):
    """Invoke an observed button's standard parent command (no coordinates)."""
    import win32gui
    expected = {1: {"OK"}, 2: {"Cancel", "Close"}, 7: {"No"},
                10000: {"Remove"}, 10001: {"Properties"}}
    control = button(dialog, control_id)
    if (control_id not in expected or control.window_text().replace("&", "") not in expected[control_id]
            or not control.is_visible() or not control.is_enabled()):
        raise RuntimeError("The expected labelled dialog button is not available")
    win32gui.PostMessage(dialog.handle, 0x0111, control_id, control.handle)


def cancel_dialog(dialog):
    # In particular, refuse a replacement prompt for some other EA. Never
    # answer Yes to a generic MT5 dialog.
    for control_id in (2, 7):
        controls = [c for c in dialog.children() if c.class_name() == "Button"
                    and c.control_id() == control_id]
        if len(controls) == 1 and controls[0].window_text().replace("&", "") in ("Cancel", "Close", "No"):
            press_button(dialog, control_id)
            return
    raise RuntimeError("Unexpected dialog has no verified cancellation button; nothing confirmed")


def wait_dialog(app, timeout=5, exclude_handle=None):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        dialogs = [d for d in app.windows(class_name="#32770", visible_only=True)
                   if d.handle != exclude_handle]
        if dialogs:
            if len(dialogs) != 1:
                raise RuntimeError("Multiple modal dialogs; automation stopped")
            return dialogs[0]
        time.sleep(.1)
    raise TimeoutError("Expected MT5 properties dialog did not appear")


def worker_running(lock):
    if not lock.exists():
        return False
    try:
        with lock.open("rb"):
            return False
    except PermissionError:
        return True


def focus_terminal(window):
    """Activate the verified terminal before navigating its native controls."""
    import win32gui
    import win32api
    import win32con
    if win32gui.GetClassName(window.handle) != "MetaQuotes::MetaTrader::5.00":
        raise RuntimeError("Focus target is not the selected MT5 terminal")
    # A minimized MT5 can report a visible tree at off-screen icon geometry.
    # Restore only this verified terminal before attempting any native input.
    if win32gui.IsIconic(window.handle):
        win32gui.ShowWindow(window.handle,win32con.SW_RESTORE)
        deadline=time.monotonic()+2
        while win32gui.IsIconic(window.handle) and time.monotonic()<deadline:time.sleep(.05)
        if win32gui.IsIconic(window.handle):raise RuntimeError('Selected terminal remains minimized')
    if win32gui.GetForegroundWindow() != window.handle:
        win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
        win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
        try:
            win32gui.SetForegroundWindow(window.handle)
        except Exception:
            raise RuntimeError("Terminal could not become foreground; dismiss overlapping system panels before retrying") from None
        deadline = time.monotonic() + 1
        while win32gui.GetForegroundWindow() != window.handle and time.monotonic() < deadline:
            time.sleep(.05)
    if win32gui.GetForegroundWindow() != window.handle:
        raise RuntimeError("Terminal could not become foreground")


def chart_menu_command(main_handle, caption):
    """Resolve the command from actual native menu text; never guess IDs."""
    from ctypes import wintypes as w
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.GetMenu.argtypes = [w.HWND]
    user.GetMenu.restype = w.HMENU
    user.GetSubMenu.argtypes = [w.HMENU, ctypes.c_int]
    user.GetSubMenu.restype = w.HMENU
    user.GetMenuItemCount.argtypes = [w.HMENU]
    user.GetMenuItemCount.restype = ctypes.c_int
    user.GetMenuItemID.argtypes = [w.HMENU, ctypes.c_int]
    user.GetMenuItemID.restype = w.UINT
    user.GetMenuStringW.argtypes = [w.HMENU, w.UINT, w.LPWSTR, ctypes.c_int, w.UINT]
    user.GetMenuStringW.restype = ctypes.c_int

    def text(menu, index):
        value = ctypes.create_unicode_buffer(256)
        user.GetMenuStringW(menu, index, value, len(value), 0x400)
        return value.value.replace("&", "").split("\t")[0]
    menu = user.GetMenu(main_handle)
    charts = [user.GetSubMenu(menu, i) for i in range(user.GetMenuItemCount(menu))
              if text(menu, i) == "Charts"]
    if len(charts) != 1:
        raise RuntimeError("Cannot identify the Charts menu")
    commands = [user.GetMenuItemID(charts[0], i)
                for i in range(user.GetMenuItemCount(charts[0])) if text(charts[0], i) == caption]
    if len(commands) != 1 or commands[0] in (0, 0xFFFFFFFF):
        raise RuntimeError("Requested chart command is absent or ambiguous")
    return commands[0]


def navigator_command(tree, selected_item, caption, process_id):
    """Open the resolved node's menu; dispatch only a whitelisted observed command."""
    import win32gui
    import win32process
    from ctypes import wintypes as w
    if caption not in ("Refresh", "Attach to Chart"):
        raise RuntimeError("Navigator command is outside the lab automation scope")
    if win32process.GetWindowThreadProcessId(tree.handle)[1] != process_id:
        raise RuntimeError("Navigator belongs to another process")
    parent = win32gui.GetParent(tree.handle)
    if win32process.GetWindowThreadProcessId(parent)[1] != process_id:
        raise RuntimeError("Navigator parent belongs to another process")
    # MT5 build 6380 does not consistently expose a menu for posted
    # WM_CONTEXTMENU. Right-click the resolved tree item (no fixed coordinates).
    selected_item.ensure_visible()
    selected_item.select()
    selected_item.click_input(button="right")
    popups = []
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        popups = []
        win32gui.EnumWindows(lambda h, _: popups.append(h)
                            if win32gui.GetClassName(h) == "#32768" and win32gui.IsWindowVisible(h)
                            and win32process.GetWindowThreadProcessId(h)[1] == process_id else None, None)
        if popups:
            break
        time.sleep(.1)
    if len(popups) != 1:
        raise RuntimeError(f"Expected one terminal-owned Navigator context menu; found {len(popups)}")
    user = ctypes.WinDLL("user32")
    user.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
    user.SendMessageW.restype = w.LPARAM
    user.GetMenuItemCount.argtypes = [w.HMENU]
    user.GetMenuItemCount.restype = ctypes.c_int
    user.GetMenuStringW.argtypes = [w.HMENU, w.UINT, w.LPWSTR, ctypes.c_int, w.UINT]
    user.GetMenuStringW.restype = ctypes.c_int
    user.GetMenuItemID.argtypes = [w.HMENU, ctypes.c_int]
    user.GetMenuItemID.restype = w.UINT
    menu = user.SendMessageW(popups[0], 0x01E1, 0, 0)
    commands = []
    for i in range(user.GetMenuItemCount(menu)):
        text = ctypes.create_unicode_buffer(256)
        user.GetMenuStringW(menu, i, text, len(text), 0x400)
        if text.value.replace("&", "").split("\t")[0] == caption:
            commands.append(user.GetMenuItemID(menu, i))
    if len(commands) != 1 or commands[0] in (0, 0xFFFFFFFF):
        raise RuntimeError("Requested Navigator command is absent or ambiguous")
    win32gui.PostMessage(parent, 0x001F, 0, 0)
    win32gui.PostMessage(parent, 0x0111, commands[0], 0)
    return commands[0]


def wait_condition(predicate, message, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.1)
    raise TimeoutError(message)


def log_snapshot(log_root):
    return {p: p.stat().st_size for p in log_root.glob("20*.log")}


def wait_readiness(log_root, before, bridge, chart_label, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for path in log_root.glob("20*.log"):
            with path.open("rb") as stream:
                stream.seek(before.get(path, 0))
                text = stream.read().decode("utf-16-le", errors="replace")
            for line in text.splitlines():
                if (f"{PROGRAM} ({chart_label})" in line
                        and f"IndicatorLab: research-only worker ready; bridge {bridge};" in line):
                    return line
        time.sleep(.2)
    raise TimeoutError("No fresh readiness event for the requested worker/bridge/chart")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--terminal-data", type=Path, required=True)
    parser.add_argument("--chart", required=True, help="exact existing lab chart caption, e.g. EURUSD_o,M1")
    parser.add_argument("--expected-bridge", default="0.16")
    parser.add_argument("--reload", action="store_true", help="reinitialize an already attached verified lab worker")
    parser.add_argument("--output", type=Path, default=Path("artifacts/mt5-worker-automation.json"))
    args = parser.parse_args(argv)
    if desktop_name() != "Default":
        raise RuntimeError("Run this UI helper on the normal Windows Default desktop")
    project = Path(__file__).resolve().parents[1]
    site.addsitedir(str(project / "artifacts" / "windows-ui-tools"))
    from pywinauto.application import Application
    import win32gui
    import win32process

    data = args.terminal_data.resolve(strict=True)
    mql = data / "MQL5"
    source_relative = (project / "mt5" / (PROGRAM + ".mq5")).relative_to(mql)
    program_relative = source_relative.with_suffix("")
    installed = mql / "Experts" / program_relative.with_suffix(".ex5")
    staged = project / "build" / "mt5" / (PROGRAM + ".ex5")
    installed_bytes = installed.read_bytes()
    if installed_bytes != staged.read_bytes():
        raise RuntimeError("Installed lab worker does not match the reviewed staged binary")
    mailbox = mql / "Files" / "IndicatorLab" / "v1"
    if not mailbox.is_dir():
        raise RuntimeError("The selected terminal has no initialized lab mailbox")

    main_windows = []
    def top_window(hwnd, _):
        if win32gui.GetClassName(hwnd) == "MetaQuotes::MetaTrader::5.00" and win32gui.IsWindowVisible(hwnd):
            main_windows.append(hwnd)
    win32gui.EnumWindows(top_window, None)
    if len(main_windows) != 1:
        raise RuntimeError("Expected one visible MT5 terminal; refusing ambiguous selection")
    main_handle = main_windows[0]
    process_id = win32process.GetWindowThreadProcessId(main_handle)[1]
    app = Application(backend="win32").connect(process=process_id)
    window = app.window(handle=main_handle)
    if app.windows(class_name="#32770", visible_only=True):
        raise RuntimeError("Close the existing MT5 modal dialog before running this helper")

    # Whitelisted terminal metadata verifies the selected data folder. No account
    # information is requested, and no new terminal is started (one is visible).
    import MetaTrader5 as mt5
    try:
        if not mt5.initialize(timeout=60000):
            raise RuntimeError(f"MT5 initialization failed: {mt5.last_error()}")
        info = mt5.terminal_info()
        if info is None or Path(info.data_path).resolve() != data:
            raise RuntimeError("Visible terminal does not match the selected data directory")
    finally:
        mt5.shutdown()

    children = []
    win32gui.EnumChildWindows(main_handle, lambda h, _: children.append(h), None)
    mdi = [h for h in children if win32gui.GetClassName(h) == "MDIClient"]
    if len(mdi) != 1:
        raise RuntimeError("Expected one MT5 chart workspace")
    charts = [h for h in children if win32gui.GetParent(h) == mdi[0]
              and win32gui.GetWindowText(h) == args.chart]
    if len(charts) != 1:
        raise RuntimeError("Expected exactly one chart with the requested caption")
    chart_handle = charts[0]
    navigators = [h for h in children if win32gui.GetWindowText(h) == "Navigator"]
    tree_handles = []
    for nav in navigators:
        win32gui.EnumChildWindows(nav, lambda h, _: tree_handles.append(h)
                                 if win32gui.GetClassName(h) == "SysTreeView32" else None, None)
    if len(tree_handles) != 1:
        raise RuntimeError("Expected one English Navigator tree")

    # Coordinate Python clients: keep new jobs out of the mailbox during reload.
    # Windows requires closing the file before deleting it.
    guard = mailbox / "enqueue.lock"
    owned = False
    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "chart": args.chart, "chart_handle": chart_handle,
        "worker": PROGRAM, "binary_sha256": hashlib.sha256(installed_bytes).hexdigest(),
        "expected_bridge": args.expected_bridge, "reload_requested": args.reload,
        "settings_changed": False,
    }
    try:
        with guard.open("x", encoding="utf-8") as stream:
            owned = True
            stream.write("lab-ui-" + uuid.uuid4().hex)
            stream.flush()
            if (mailbox / "request.csv").exists():
                raise RuntimeError("Research job is active; wait for its completion before reload")
            running = worker_running(mailbox / "worker.lock")
            if running and not args.reload:
                raise RuntimeError("A worker is running; use --reload for a verified lab-worker reinitialization")
            focus_terminal(window)
            win32gui.SendMessage(mdi[0], 0x0222, chart_handle, 0)  # WM_MDIACTIVATE
            chart = app.window(handle=chart_handle)
            chart.set_focus()
            if win32gui.SendMessage(mdi[0], 0x0229, 0, 0) != chart_handle:
                raise RuntimeError("The intended lab chart did not become active")
            log_root = mql / "Logs"
            before = log_snapshot(log_root)
            previous_permissions = None
            if running:
                command = chart_menu_command(main_handle, "Expert List")
                win32gui.PostMessage(main_handle, 0x0111, command, 0)
                expert_dialog = wait_dialog(app)
                if expert_dialog.window_text() != "Experts":
                    raise RuntimeError("Expected the Experts list")
                tables = [c for c in expert_dialog.children() if c.class_name() == "SysListView32"]
                if len(tables) != 1:
                    raise RuntimeError("Expected one Experts list table")
                table = tables[0]
                matching_rows = [i for i in range(table.item_count())
                                 if table.get_item(i, 0).text() == PROGRAM
                                 and table.get_item(i, 1).text() == args.chart]
                if len(matching_rows) != 1:
                    raise RuntimeError("No unique lab-worker row; nothing removed")
                table.get_item(matching_rows[0]).select()
                press_button(expert_dialog, 10001)
                dialog = wait_dialog(app, exclude_handle=expert_dialog.handle)
                try:
                    report["dialog"] = safe_lab_dialog(dialog, args.chart)
                except Exception:
                    cancel_dialog(dialog)
                    raise
                previous_permissions = permission_states(dialog)
                press_button(dialog, 2)
                wait_condition(lambda: not win32gui.IsWindow(dialog.handle),
                               "Lab properties did not close")
                remove = button(expert_dialog, 10000)
                if remove.window_text() != "Remove":
                    raise RuntimeError("Expected the labelled Remove button")
                press_button(expert_dialog, 10000)
                wait_condition(lambda: not worker_running(mailbox / "worker.lock"),
                               "The old lab worker did not release its exclusive lock")
                report["old_worker_stopped"] = True
                press_button(expert_dialog, 2)
                wait_condition(lambda: not app.windows(class_name="#32770", visible_only=True),
                               "Experts list did not close")
            tree = window.child_window(handle=tree_handles[0]).wrapper_object()
            components = ["MetaTrader 5", "Expert Advisors", *program_relative.parts]
            nodes = tree.roots()
            for index, name in enumerate(components):
                matches = [n for n in nodes if n.text().removesuffix(".ex5") == name]
                if len(matches) != 1:
                    raise RuntimeError(f"Navigator component is absent/ambiguous: {name}")
                item = matches[0]
                if index < len(components) - 1:
                    item.expand()
                    nodes = item.children()
            focus_terminal(window)
            win32gui.SendMessage(mdi[0], 0x0222, chart_handle, 0)
            if win32gui.SendMessage(mdi[0], 0x0229, 0, 0) != chart_handle:
                raise RuntimeError("Target chart changed before attachment")
            item.select()
            report["observed_attach_command"] = navigator_command(tree, item, "Attach to Chart", process_id)
            dialog = wait_dialog(app)
            try:
                report["dialog"] = safe_lab_dialog(dialog, args.chart)
                current_permissions = permission_states(dialog)
                if previous_permissions is not None and current_permissions != previous_permissions:
                    raise RuntimeError("Permission defaults changed; new worker not confirmed")
            except Exception:
                cancel_dialog(dialog)
                raise
            report["permission_states_left_unchanged"] = current_permissions
            press_button(dialog, 1)
            report["action"] = "verified_lab_remove_and_reattach" if running else "verified_navigator_attachment"
            wait_condition(lambda: worker_running(mailbox / "worker.lock"),
                           "New worker did not acquire its exclusive lock")
        # Journal writes may be buffered. Verify the actual running version via
        # a two-closed-bar SMA job, rather than relying solely on log flush timing.
        guard.unlink()
        owned = False
        from indicator_lab.bridge import submit, wait_for_job, terminal_identity
        from indicator_lab.domain import ExtractionRequest
        from indicator_lab.storage import load_bundle
        symbol = args.chart.rsplit(",", 1)[0]
        try:
            if not mt5.initialize(timeout=60000):
                raise RuntimeError(f"Readiness history probe could not connect: {mt5.last_error()}")
            rates = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_H1, 1, 2)
            if rates is None or len(rates) != 2:
                raise RuntimeError("Two closed H1 bars required for readiness probe")
        finally:
            mt5.shutdown()
        request = ExtractionRequest(uuid.uuid4().hex, terminal_identity(data), symbol, "H1",
                                    int(rates[0]["time"]), int(rates[-1]["time"]),
                                    ma_period=1, warmup_rows=0, max_attempts=3)
        job = submit(mailbox, request)
        report["readiness_probe_job_id"] = request.job_id
        wait_for_job(mailbox, request.job_id, timeout=15)
        dataset = load_bundle(job)
        report["running_bridge"] = dataset.manifest["provenance"]["bridge_version"]
        if report["running_bridge"] != args.expected_bridge or len(dataset.bars) != 2:
            raise RuntimeError("The live readiness probe did not match the requested bridge")
        report["readiness_probe_rows"] = len(dataset.bars)
        try:
            report["readiness_line"] = wait_readiness(log_root, before, args.expected_bridge,
                                                     args.chart, timeout=1)
        except TimeoutError:
            report["readiness_line"] = None
            report["log_note"] = "Journal not flushed yet; live probe verified the running bridge"
        report["success"] = True
    except Exception as error:
        report["success"] = False
        report["error"] = str(error)
        raise
    finally:
        if owned:
            guard.unlink()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
