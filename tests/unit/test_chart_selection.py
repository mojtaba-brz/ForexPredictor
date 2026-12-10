from pathlib import Path
from types import SimpleNamespace

import pytest

from indicator_lab.chart_selection import active_chart,choose_chart


def test_choose_only_unique_active_or_single_chart():
    assert choose_chart([(1,'EURUSD,M5'),(2,'GBPUSD,H1')],2)=='GBPUSD,H1'
    assert choose_chart([(1,'EURUSD,M5')],None)=='EURUSD,M5'
    assert choose_chart([(1,'EURUSD,M5'),(2,'Other,window')],2)=='EURUSD,M5'
    with pytest.raises(ValueError,match='Cannot identify'):choose_chart([(1,'EURUSD,M5'),(2,'EURUSD,M5')],1)
    with pytest.raises(ValueError,match='Cannot identify'):choose_chart([(1,'EURUSD,M5'),(2,'GBPUSD,H1')],None)


def test_chart_selection_checks_terminal_and_shuts_down(tmp_path):
    executable=tmp_path/'terminal64.exe';data=tmp_path/'data';data.mkdir();calls=[]
    api=SimpleNamespace(initialize=lambda *a,**k:True,terminal_info=lambda:SimpleNamespace(data_path=str(data),path=str(tmp_path)),shutdown=lambda:calls.append('shutdown'))
    classes={1:'MetaQuotes::MetaTrader::5.00',2:'MDIClient',3:'Chart'}
    gui=SimpleNamespace(EnumWindows=lambda callback,arg:callback(1,arg),GetClassName=lambda handle:classes[handle],
        IsWindowVisible=lambda handle:True,EnumChildWindows=lambda parent,callback,arg:[callback(handle,arg) for handle in (2,3)],
        GetParent=lambda handle:2 if handle==3 else 1,GetWindowText=lambda handle:'EURUSD,M5',SendMessage=lambda *args:3)
    assert active_chart(executable,data,api,gui)=='EURUSD,M5'
    with pytest.raises(ValueError,match='does not match'):active_chart(executable,tmp_path,api,gui)
    assert calls==['shutdown','shutdown']
