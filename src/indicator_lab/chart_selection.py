"""Read the active chart of one verified visible MT5 terminal."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from .domain import TIMEFRAMES


def choose_chart(charts,active):
    eligible=[(handle,title) for handle,title in charts if isinstance(title,str) and ',' in title
              and title.rsplit(',',1)[0].strip() and title.rsplit(',',1)[1] in TIMEFRAMES]
    selected=[title for handle,title in eligible if handle==active]
    if len(selected)==1 and sum(title==selected[0] for _,title in eligible)==1:return selected[0]
    if len(eligible)==1:return eligible[0][1]
    raise ValueError('Cannot identify one active MT5 chart; select a chart in MT5 and try again')


def active_chart(executable,data_path,api=None,gui=None):
    if api is None:import MetaTrader5 as api
    if gui is None:import win32gui as gui
    executable=Path(executable).resolve();data_path=Path(data_path).resolve()
    try:
        if not api.initialize(str(executable),timeout=10000):raise RuntimeError('MT5 connection failed: '+str(api.last_error()))
        info=api.terminal_info()
        if info is None or Path(info.data_path).resolve()!=data_path or Path(info.path).resolve()!=executable.parent:
            raise ValueError('Visible chart terminal does not match the selected terminal')
        windows=[]
        gui.EnumWindows(lambda handle,_:windows.append(handle) if gui.GetClassName(handle)=='MetaQuotes::MetaTrader::5.00' and gui.IsWindowVisible(handle) else None,None)
        if len(windows)!=1:raise ValueError('Expected exactly one visible MT5 terminal')
        children=[];gui.EnumChildWindows(windows[0],lambda handle,_:children.append(handle),None)
        mdi=[handle for handle in children if gui.GetClassName(handle)=='MDIClient']
        if len(mdi)!=1:raise ValueError('Cannot identify the MT5 chart workspace')
        charts=[(handle,gui.GetWindowText(handle)) for handle in children if gui.GetParent(handle)==mdi[0]]
        return choose_chart(charts,gui.SendMessage(mdi[0],0x0229,0,0))
    finally:api.shutdown()


def resolve_active_chart(executable,data_path):
    runtime=Path(sys.executable)
    if runtime.name.lower()=='pythonw.exe':runtime=runtime.with_name('python.exe')
    result=subprocess.run([str(runtime),'-m','indicator_lab.chart_selection','--terminal',str(executable),'--data',str(data_path)],
        capture_output=True,text=True,timeout=30,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    try:value=json.loads(result.stdout)
    except (ValueError,TypeError) as error:raise ValueError('Could not read the active MT5 chart') from error
    if result.returncode or 'error' in value:raise ValueError(value.get('error','Could not read the active MT5 chart'))
    if not isinstance(value.get('chart'),str) or not value['chart'].strip():raise ValueError('Invalid MT5 chart selection')
    return value['chart']


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--terminal',required=True);parser.add_argument('--data',required=True);args=parser.parse_args()
    try:print(json.dumps({'chart':active_chart(args.terminal,args.data)}))
    except Exception as error:print(json.dumps({'error':str(error)}));raise SystemExit(1)


if __name__=='__main__':main()
