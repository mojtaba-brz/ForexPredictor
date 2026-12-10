"""Guarded native controls shared by MT5 setup and input-preset observation."""
import ctypes
import time


def button(dialog, control_id):
    matches = [c for c in dialog.children() if c.class_name() == "Button"
               and c.control_id() == control_id]
    if len(matches) != 1:
        raise RuntimeError(f"Expected exactly one dialog button {control_id}")
    return matches[0]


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

