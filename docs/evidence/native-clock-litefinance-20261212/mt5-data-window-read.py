import ctypes,json,time
from ctypes import wintypes as w
import win32api,win32con,win32gui
from pywinauto.application import Application
from indicator_lab.windows_controls import focus_terminal

windows=[]
win32gui.EnumWindows(lambda h,_:windows.append(h) if win32gui.GetClassName(h)=='MetaQuotes::MetaTrader::5.00' and win32gui.IsWindowVisible(h) else None,None)
if len(windows)!=1: raise RuntimeError('Expected exactly one visible terminal')
main=windows[0]
children=[]; win32gui.EnumChildWindows(main,lambda h,_:children.append(h),None)
mdi=[h for h in children if win32gui.GetClassName(h)=='MDIClient']
data=[h for h in children if win32gui.GetWindowText(h)=='Data Window']
if len(mdi)!=1 or len(data)!=1: raise RuntimeError('Ambiguous chart workspace or Data Window')
chart=win32gui.SendMessage(mdi[0],0x0229,0,0)
if win32gui.GetWindowText(chart)!='EURUSD_o,M5': raise RuntimeError('Unexpected active chart')
if win32gui.IsWindowVisible(data[0]): raise RuntimeError('Data Window is already open; no UI change made')
app=Application(backend='win32').connect(handle=main)
original_cursor=win32api.GetCursorPos()
original_foreground=win32gui.GetForegroundWindow()
opened=False
u=ctypes.WinDLL('user32');u.GetMenu.argtypes=[w.HWND];u.GetMenu.restype=w.HMENU
u.GetSubMenu.argtypes=[w.HMENU,ctypes.c_int];u.GetSubMenu.restype=w.HMENU
u.GetMenuItemCount.argtypes=[w.HMENU];u.GetMenuStringW.argtypes=[w.HMENU,w.UINT,w.LPWSTR,ctypes.c_int,w.UINT]
u.GetMenuItemID.argtypes=[w.HMENU,ctypes.c_int]
def menu_text(menu,index):
    value=ctypes.create_unicode_buffer(256);u.GetMenuStringW(menu,index,value,256,0x400)
    return value.value.replace('&','').split('\t')[0]
menu=u.GetMenu(main)
view=[u.GetSubMenu(menu,i) for i in range(u.GetMenuItemCount(menu)) if menu_text(menu,i)=='View']
if len(view)!=1: raise RuntimeError('No unique View menu')
commands=[u.GetMenuItemID(view[0],i) for i in range(u.GetMenuItemCount(view[0])) if menu_text(view[0],i)=='Data Window']
if len(commands)!=1 or commands[0] in (0,0xffffffff): raise RuntimeError('No unique Data Window command')
try:
    win32gui.PostMessage(main,win32con.WM_COMMAND,commands[0],0)
    opened=True
    time.sleep(1)
    if not win32gui.IsWindowVisible(data[0]): raise RuntimeError('Data Window did not open')
    rect=win32gui.GetClientRect(chart)
    win32gui.PostMessage(chart,win32con.WM_MOUSEMOVE,0,win32api.MAKELONG((rect[2]-rect[0])//2,(rect[3]-rect[1])//2))
    time.sleep(2)
    children=[];win32gui.EnumChildWindows(data[0],lambda h,_:children.append(h),None)
    lists=[h for h in children if win32gui.GetClassName(h)=='SysListView32']
    if len(lists)!=1: raise RuntimeError('No unique Data Window table')
    table=app.window(handle=lists[0]).wrapper_object()
    allowed={'Date','Time','Open','High','Low','Close'}
    values={}
    for i in range(table.item_count()):
        label=table.get_item(i,0).text().strip()
        if label in allowed: values[label]=table.get_item(i,1).text().strip()
    print(json.dumps({'chart':'EURUSD_o,M5','values':values}),flush=True)
    if not {'Date','Time','Open','High','Low','Close'}.issubset(values):
        raise RuntimeError('Data Window did not expose required candle fields')
finally:
    win32api.SetCursorPos(original_cursor)
    if opened and win32gui.IsWindowVisible(data[0]):
        win32gui.PostMessage(main,win32con.WM_COMMAND,commands[0],0);time.sleep(.5)
    if original_foreground and win32gui.IsWindow(original_foreground):
        try:win32gui.SetForegroundWindow(original_foreground)
        except Exception:pass
