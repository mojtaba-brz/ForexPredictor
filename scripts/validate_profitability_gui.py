"""Native Windows GUI execution-scenario acceptance, not market profitability evidence."""
import argparse
import json
import os
from pathlib import Path
import time

from PySide6.QtTest import QTest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication,QScrollArea,QCheckBox
from indicator_lab.domain import digest
from indicator_lab.gui import MainWindow


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--bundle',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=False)
    app=QApplication([])
    if app.platformName()!='windows':raise RuntimeError('Native Windows Qt required')
    import win32gui,win32process,win32api,win32con
    window=MainWindow(library_database=args.output/'library.sqlite3')
    # Actual source reads must honour the existing workspace exposure ledger.
    window.locks_path=Path('data/research_locks.sqlite3').resolve()
    window.show();app.processEvents();started=time.monotonic()
    result={'human_acceptance':False,'market_profitability_claim':False,'input_method':'Guarded Win32 mouse actions; explicit test cost values entered programmatically',
        'platform':app.platformName(),'device_pixel_ratio':window.devicePixelRatioF(),'passed':False}
    def wait(predicate,seconds=35):
        end=time.monotonic()+seconds
        while not predicate() and time.monotonic()<end:app.processEvents();time.sleep(.02)
        if not predicate():raise TimeoutError(window.statusBar().currentMessage()+' | '+window.profitability.status.text())
        app.processEvents()
    def click(widget,point=None):
        parent=widget.parentWidget()
        while parent:
            if isinstance(parent,QScrollArea):parent.ensureWidgetVisible(widget)
            parent=parent.parentWidget()
        app.processEvents()
        assert widget.isVisible() and widget.isEnabled()
        window.raise_();window.activateWindow();app.processEvents();handle=int(window.winId())
        if win32gui.GetForegroundWindow()!=handle:
            win32api.keybd_event(win32con.VK_MENU,0,0,0);win32api.keybd_event(win32con.VK_MENU,0,win32con.KEYEVENTF_KEYUP,0)
            win32gui.SetForegroundWindow(handle);QTest.qWait(100)
        assert win32process.GetWindowThreadProcessId(win32gui.GetForegroundWindow())[1]==os.getpid()
        if point is None and isinstance(widget,QCheckBox):point=QPoint(10,widget.height()//2)
        point=widget.mapTo(window,point if point is not None else widget.rect().center())
        origin=win32gui.ClientToScreen(handle,(0,0));ratio=window.devicePixelRatioF();position=(origin[0]+round(point.x()*ratio),origin[1]+round(point.y()*ratio))
        assert win32process.GetWindowThreadProcessId(win32gui.WindowFromPoint(position))[1]==os.getpid()
        win32api.SetCursorPos(position);win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN,0,0,0,0);win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP,0,0,0,0);QTest.qWait(40)
    def navigate(index):
        item=window.navigation.item(index);window.navigation.scrollToItem(item);app.processEvents()
        click(window.navigation.viewport(),window.navigation.visualItemRect(item).center())
        assert window.tabs.currentIndex()==index
    try:
        original=digest((args.bundle/'data.csv').read_bytes())
        click(window.data_page.connect_button);wait(lambda:not window.data_page.busy())
        assert window.data_page.terminal,window.data_page.status.text()
        window.load_path(args.bundle);wait(lambda:window.bundle_path is not None and not window.worker.isRunning())
        navigate(2);click(window.signals.apply_template_button);click(window.signals.run_button)
        wait(lambda:not window.signals.worker.isRunning())
        page=window.profitability
        assert page.signals is not None,'The actual signal-preview Qt connection must reach Profitability'
        navigate(8);click(page.contract_button);wait(lambda:not page.busy())
        assert page.fields['multiplier'].text(),page.status.text()
        result['current_contract_snapshot']={key:control.text() for key,control in page.fields.items() if key in ('point','multiplier','profit_currency','account_currency','volume_min','volume_max','volume_step')}
        click(page.gross);assert page.gross.isChecked();click(page.run);wait(lambda:not page.busy())
        assert page.result is not None,page.status.text()
        result['gross']=page.result['summary'];assert result['gross']['closed_trades']>0
        assert window.grab().save(str(args.output/'gross.png'))
        click(page.settings.toggle);click(page.gross);assert not page.gross.isChecked()
        values={'spread_points':'20','slippage_points_per_side':'1','commission_account_per_lot_per_side':'3.5',
            'financing_long_account_per_lot_per_day':'-5','financing_short_account_per_lot_per_day':'-3'}
        for key,value in values.items():page.fields[key].setText(value)
        page.declaration.setText(page.declaration.text()+'; artificial acceptance cost scenario, not actual broker charges')
        click(page.run);wait(lambda:not page.busy())
        assert page.result['metadata']['specification']['costs']['mode']=='declared_cost_scenario'
        assert page.result['summary']['net_closed_pnl']<result['gross']['net_closed_pnl']
        result['declared_cost']=page.result['summary'];result['simulation_id']=page.result['metadata']['simulation_id']
        QTest.qWait(300);app.processEvents()
        result['layout']={'settings_height':page.settings.height(),'settings_content_visible':page.settings.content.isVisible(),'canvas_height':page.canvas.height(),'canvas_width':page.canvas.width()}
        page.export_to(args.output/'export')
        marker=json.loads((args.output/'export/COMPLETE').read_text())
        assert all(digest((args.output/'export'/name).read_bytes())==sha for name,sha in marker['members'].items())
        assert digest((args.bundle/'data.csv').read_bytes())==original
        result['raw_unchanged']=True;result['frame_inside_screen']=window.screen().availableGeometry().contains(window.frameGeometry())
        assert result['frame_inside_screen']
        assert window.grab().save(str(args.output/'declared-cost.png'))
        parent=page.canvas.parentWidget()
        while parent:
            if isinstance(parent,QScrollArea):parent.ensureWidgetVisible(page.canvas)
            parent=parent.parentWidget()
        QTest.qWait(150);app.processEvents()
        parent=page.canvas.parentWidget()
        while parent:
            assert parent.rect().contains(page.canvas.mapTo(parent,page.canvas.rect().topLeft()))
            assert parent.rect().contains(page.canvas.mapTo(parent,page.canvas.rect().bottomRight()))
            if parent is window:break
            parent=parent.parentWidget()
        result['chart_reachable_after_scroll']=True
        assert window.grab().save(str(args.output/'visible-chart.png'));result['passed']=True
    finally:
        for owner in (window.data_page,window.signals,window.profitability,window):
            worker=getattr(owner,'worker',None)
            if worker and worker.isRunning():worker.requestInterruption();wait(lambda:not worker.isRunning(),40)
        result['elapsed_seconds']=time.monotonic()-started
        (args.output/'results.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
        window.close();app.processEvents()
    print(json.dumps({'passed':result['passed'],'elapsed_seconds':result['elapsed_seconds']}))


if __name__=='__main__':main()
