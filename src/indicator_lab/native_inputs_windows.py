"""Observe an exact indicator through MT5's own Save Inputs operation.

No OK, Reset, trading, security or account commands are dispatched. English
MT5 build 6380 is the initial supported native interface. Unexpected UI fails
closed. Optional dependencies are imported only during an explicit discovery.
"""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path, PureWindowsPath
import re
import uuid

from .bridge import terminal_mailbox
from .library import confined_hash
from .native_input_metadata import NativeDialogCleanupError
from .windows_controls import focus_terminal, navigator_command, press_button, wait_condition, wait_dialog


def process_path(pid):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                                wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        raise OSError("Cannot verify terminal process executable")
    try:
        text = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(text))
        if not kernel.QueryFullProcessImageNameW(handle, 0, text, ctypes.byref(size)):
            raise OSError("Cannot read terminal process executable")
        return Path(text.value).resolve(strict=True)
    finally:
        kernel.CloseHandle(handle)


def desktop_name():
    kernel = ctypes.WinDLL("kernel32")
    user = ctypes.WinDLL("user32", use_last_error=True)
    kernel.GetCurrentThreadId.restype = wintypes.DWORD
    user.GetThreadDesktop.argtypes = [wintypes.DWORD]
    user.GetThreadDesktop.restype = wintypes.HANDLE
    user.GetUserObjectInformationW.argtypes = [wintypes.HANDLE, ctypes.c_int,
        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    text = ctypes.create_unicode_buffer(512)
    size = wintypes.DWORD()
    if not user.GetUserObjectInformationW(user.GetThreadDesktop(kernel.GetCurrentThreadId()),
                                         2, text, ctypes.sizeof(text), ctypes.byref(size)):
        raise OSError("Cannot identify the Windows desktop")
    return text.value


def validate_dialog_title(title, stem, chart):
    if not re.fullmatch(re.escape(stem) + r"(?: \d+(?:\.\d+)*)? \(" + re.escape(chart) + r"\)", title):
        raise RuntimeError("Native dialog does not identify the exact indicator and chart")


def export_inputs(configuration, executable, data, chart=None, *,
                  output_directory, cancelled=lambda: False):
    if os.name != "nt" or desktop_name() != "Default":
        raise RuntimeError("Automatic native input names require the Windows interactive desktop")
    import win32gui
    import win32process
    from pywinauto.application import Application
    import MetaTrader5 as mt5

    executable = Path(executable).resolve(strict=True)
    data = Path(data).resolve(strict=True)
    relative = PureWindowsPath(configuration.definition.relative_path)
    root = data / "MQL5/Indicators"
    binary = root.joinpath(*relative.parts)

    def verify_binary():
        sha, _ = confined_hash(binary, root.resolve(strict=True), cancelled, 128 * 1024**2)
        if sha != configuration.definition.binary_sha256:
            raise ValueError("Indicator binary changed during native input discovery")

    verify_binary()
    windows = []
    win32gui.EnumWindows(lambda h, _: windows.append(h)
        if win32gui.GetClassName(h) == "MetaQuotes::MetaTrader::5.00"
        and process_path(win32process.GetWindowThreadProcessId(h)[1]) == executable else None, None)
    if len(windows) != 1 or not win32gui.IsWindowVisible(windows[0]):
        raise RuntimeError("Native input names require one unambiguous running selected terminal")
    handle = windows[0]
    pid = win32process.GetWindowThreadProcessId(handle)[1]
    app = Application(backend="win32").connect(process=pid)
    window = app.window(handle=handle)
    if app.windows(class_name="#32770", visible_only=True):
        raise RuntimeError("An MT5 dialog is already open; no native controls were changed")
    try:
        if not mt5.initialize(str(executable), timeout=10000):
            raise RuntimeError("Cannot verify selected running MT5 terminal")
        info = mt5.terminal_info()
        if info is None or Path(info.data_path).resolve() != data or Path(info.path).resolve() != executable.parent:
            raise RuntimeError("Native terminal and selected data directory do not match")
        build = info.build
    finally:
        mt5.shutdown()

    children = window.descendants()
    mdi = [c for c in children if c.class_name() == "MDIClient"]
    if len(mdi) != 1:
        raise RuntimeError("Expected one selected terminal chart workspace")
    mdi = mdi[0]
    original = win32gui.SendMessage(mdi.handle, 0x0229, 0, 0)
    if chart is None:
        chart = win32gui.GetWindowText(original)
    charts = [c for c in children if win32gui.GetParent(c.handle) == mdi.handle and c.window_text() == chart]
    trees = [c for c in children if c.class_name() == "SysTreeView32"
             and win32gui.GetWindowText(win32gui.GetParent(c.handle)) == "Navigator"]
    if not chart or len(charts) != 1 or len(trees) != 1:
        raise RuntimeError("Cannot identify the exact chart and Navigator for native input discovery")
    tree = trees[0]
    minimized = win32gui.IsIconic(handle)
    destination = Path(output_directory).resolve() / uuid.uuid4().hex
    destination.mkdir(parents=True, exist_ok=False)
    output = destination / "inputs.set"
    report = {"terminal_pid": pid, "terminal_build": build, "chart": chart,
              "definition_id": configuration.definition.definition_id, "cancel_verified": False}
    dialog = save = None
    guard = terminal_mailbox(data) / "enqueue.lock"
    owned = False
    try:
        with guard.open("x", encoding="utf-8") as lock:
            owned = True
            lock.write("native-inputs-" + destination.name)
            lock.flush()
            if (guard.parent / "request.csv").exists():
                raise RuntimeError("An extraction is active; native input discovery was not started")
            if cancelled():
                raise InterruptedError("Input-name discovery cancelled")
            focus_terminal(window)
            nodes = tree.roots()
            parts = ["MetaTrader 5", "Indicators", *relative.with_suffix("").parts]
            for index, name in enumerate(parts):
                matching = [n for n in nodes if n.text().removesuffix(".ex5") == name]
                if len(matching) != 1:
                    raise RuntimeError("Exact indicator path is unavailable or ambiguous in MT5 Navigator")
                item = matching[0]
                if index < len(parts) - 1:
                    item.expand()
                    nodes = item.children()
            verify_binary()
            if cancelled():
                raise InterruptedError("Input-name discovery cancelled")
            win32gui.SendMessage(mdi.handle, 0x0222, charts[0].handle, 0)
            if win32gui.SendMessage(mdi.handle, 0x0229, 0, 0) != charts[0].handle:
                raise RuntimeError("Selected research chart changed")
            navigator_command(tree, item, "Attach to Chart", pid)
            dialog = wait_dialog(app)
            report["dialog"] = dialog.window_text()
            validate_dialog_title(report["dialog"], relative.stem, chart)
            if any(c.is_visible() and c.control_id() in (10419, 10575, 10612) for c in dialog.children()):
                raise RuntimeError("Restricted indicator dialog; native export refused")
            tabs = [c for c in dialog.children() if c.class_name() == "SysTabControl32"]
            if len(tabs) != 1 or "Inputs" not in tabs[0].texts():
                raise RuntimeError("Native indicator Inputs tab unavailable")
            tabs[0].select("Inputs")
            if cancelled():
                raise InterruptedError("Input-name discovery cancelled")
            buttons = [c for c in dialog.children() if c.class_name() == "Button"
                       and c.control_id() == 10324 and c.window_text().replace("&", "") == "Save"]
            if len(buttons) != 1 or not buttons[0].is_visible() or not buttons[0].is_enabled():
                raise RuntimeError("Native input Save button unavailable")
            win32gui.PostMessage(dialog.handle, 0x0111, 10324, buttons[0].handle)
            save = wait_dialog(app, exclude_handle=dialog.handle)
            if save.window_text() != "Save As":
                raise RuntimeError("Unexpected native preset export dialog")
            edits = [c for c in save.descendants() if c.class_name() == "Edit" and c.control_id() == 1001]
            buttons = [c for c in save.descendants() if c.class_name() == "Button"
                       and c.control_id() == 1 and c.window_text().replace("&", "") == "Save"]
            if len(edits) != 1 or len(buttons) != 1 or output.exists():
                raise RuntimeError("Cannot safely address the native preset export destination")
            edits[0].set_edit_text(str(output))
            if cancelled():
                raise InterruptedError("Input-name discovery cancelled")
            win32gui.PostMessage(save.handle, 0x0111, 1, buttons[0].handle)
            wait_condition(lambda: not win32gui.IsWindow(save.handle), "Preset Save As did not close")
            wait_condition(output.is_file, "Native input preset was not written")
    finally:
        try:
            if save is not None and win32gui.IsWindow(save.handle):
                press_button(save, 2)
                wait_condition(lambda: not win32gui.IsWindow(save.handle), "Preset export cancellation not verified")
            if dialog is not None and win32gui.IsWindow(dialog.handle):
                press_button(dialog, 2)
                wait_condition(lambda: not win32gui.IsWindow(dialog.handle), "Indicator cancellation not verified")
                report["cancel_verified"] = True
        except Exception as error:
            raise NativeDialogCleanupError("MT5 dialog cancellation was not verified. Close that dialog before retrying.") from error
        finally:
            if owned:
                guard.unlink()
            if original and win32gui.IsWindow(original):
                win32gui.SendMessage(mdi.handle, 0x0222, original, 0)
            if minimized:
                win32gui.ShowWindow(handle, 6)
            (destination / "observation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if not report["cancel_verified"]:
        raise NativeDialogCleanupError("Native indicator cancellation could not be verified; metadata not accepted")
    verify_binary()
    if output.is_symlink() or output.stat().st_size > 1024 * 1024:
        raise ValueError("Unsafe or oversized native input preset")
    return output.read_bytes()
