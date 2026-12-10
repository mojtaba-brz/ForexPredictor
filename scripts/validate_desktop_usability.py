"""Exercise real Windows research controls, then audit all pages at three sizes.

Uses only the explicitly synthetic fixture. Native Qt automation and visual
evidence do not establish human acceptance or market/statistical validity.
"""
import argparse
import json
import os
from pathlib import Path
import time

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from indicator_lab.gui import MainWindow
from indicator_lab.ui import fit_initial_window


def reachable(widget,window):
    if not widget.isVisible():raise AssertionError('Expected visible control')
    parent=widget.parentWidget()
    while parent is not None:
        if not (parent.rect().contains(widget.mapTo(parent,widget.rect().topLeft()))
                and parent.rect().contains(widget.mapTo(parent,widget.rect().bottomRight()))):
            raise AssertionError('Primary action lies outside an ancestor viewport: '+widget.text())
        if parent is window:break
        parent=parent.parentWidget()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=False)
    app=QApplication([])
    if app.platformName()!='windows':raise RuntimeError('Native Windows Qt required')
    import win32gui,win32process,win32api,win32con
    window=MainWindow(library_database=args.output/'library.sqlite3');window.show();app.processEvents()
    result={'native_platform':app.platformName(),'device_pixel_ratio':window.devicePixelRatioF(),
            'human_acceptance':False,'synthetic':True,'pages':[],
            'input_method':'Win32 mouse input guarded by acceptance process identity',
            'startup_frame_inside_screen':window.screen().availableGeometry().contains(window.frameGeometry())}
    started=time.monotonic()
    def click(widget,point=None):
        if not widget.isVisible() or not widget.isEnabled():raise AssertionError('Expected available control')
        window.raise_();window.activateWindow();app.processEvents()
        handle=int(window.winId())
        if win32gui.GetForegroundWindow()!=handle:
            # Windows may refuse activation by a newly spawned helper. A
            # released Alt key permits activation without selecting a command.
            win32api.keybd_event(win32con.VK_MENU,0,0,0)
            win32api.keybd_event(win32con.VK_MENU,0,win32con.KEYEVENTF_KEYUP,0)
            win32gui.SetForegroundWindow(handle);QTest.qWait(100)
        if win32process.GetWindowThreadProcessId(win32gui.GetForegroundWindow())[1]!=os.getpid():
            raise RuntimeError('Acceptance window is not foreground; no mouse input sent')
        point=widget.mapTo(window,point if point is not None else widget.rect().center())
        origin=win32gui.ClientToScreen(handle,(0,0));ratio=window.devicePixelRatioF()
        position=(origin[0]+round(point.x()*ratio),origin[1]+round(point.y()*ratio))
        if win32process.GetWindowThreadProcessId(win32gui.WindowFromPoint(position))[1]!=os.getpid():
            raise RuntimeError('Control is covered by another process; no mouse input sent')
        win32api.SetCursorPos(position)
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN,0,0,0,0)
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP,0,0,0,0)
        QTest.qWait(30)
    def wait(worker,seconds=30):
        deadline=time.monotonic()+seconds
        while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.02)
        if not worker.wait(1000):raise TimeoutError('Desktop operation exceeded acceptance timeout')
        app.processEvents()
    try:
        click(window.data_page.sample_button);wait(window.worker)
        original=(window.bundle_path/'data.csv').read_bytes()
        assert window.data_table.rowCount()==36 and window.source_badge.text()=='SYNTHETIC SAMPLE'
        click(window.next_step);app.processEvents()
        click(window.signals.apply_template_button)
        reachable(window.signals.run_button,window)
        click(window.signals.run_button);wait(window.signals.worker)
        assert window.signals.result is not None,window.signals.status.text()
        assert window.signals.result[1]['n_long']>0 and window.signals.result[1]['n_short']>0
        result['signals']={key:window.signals.result[1][key] for key in ('n_long','n_short','n_eligible')}
        click(window.next_step);app.processEvents()
        for index,page in [(3,window.research),(4,window.relationships),(5,window.horizon_research),(6,window.reliability)]:
            window.tabs.setCurrentIndex(index);app.processEvents();reachable(page.run,window)
            click(page.run);wait(page.worker)
            assert page.result is not None,page.status.text()
        window.tabs.setCurrentIndex(7);app.processEvents();page=window.comparison
        page.alias.setText('Raw output');click(page.add)
        page.source_kind.setCurrentIndex(page.source_kind.findData('feature'));page.alias.setText('Computed feature')
        click(page.add)
        assert len(page.selections)==2,page.status.text()
        reachable(page.run,window);click(page.run);wait(page.worker)
        assert page.result is not None,page.status.text()
        assert (window.bundle_path/'data.csv').read_bytes()==original
        for width,height in [(1280,820),(1366,768),(1280,720)]:
            fit_initial_window(window,width,height);app.processEvents()
            for index in range(window.navigation.count()):
                item=window.navigation.item(index);window.navigation.scrollToItem(item);app.processEvents()
                click(window.navigation.viewport(),window.navigation.visualItemRect(item).center())
                app.processEvents();assert window.tabs.currentIndex()==index
                for page_index,button in [(2,window.signals.run_button),(6,window.reliability.run),(7,window.comparison.run)]:
                    if index==page_index:reachable(button,window)
                name=f'{width}x{height}-{index:02}.png';assert window.grab().save(str(args.output/name))
                result['pages'].append({'page':item.text(),'requested_size':[width,height],
                    'actual_size':[window.width(),window.height()],'screenshot':name,
                    'frame_inside_screen':window.screen().availableGeometry().contains(window.frameGeometry())})
        assert window.history_workspace.currentWidget() is window.batch
        result['passed']=True
    finally:
        for owner in (window,window.signals,window.research,window.relationships,window.horizon_research,window.reliability,window.comparison):
            worker=getattr(owner,'worker',None)
            if worker is not None and worker.isRunning():worker.requestInterruption();wait(worker,35)
        result['elapsed_seconds']=time.monotonic()-started
        (args.output/'results.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
        window.close();app.processEvents()
    print(json.dumps({'passed':result['passed'],'pages':len(result['pages']),
                      'device_pixel_ratio':result['device_pixel_ratio'],'elapsed_seconds':result['elapsed_seconds']}))


if __name__=='__main__':main()
