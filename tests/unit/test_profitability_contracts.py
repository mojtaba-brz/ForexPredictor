from types import SimpleNamespace

import pytest
from indicator_lab.profitability_contracts import contract_snapshot,historical_fx_ticks,discover_fx_symbols
import numpy as np


class API:
    def __init__(self,tmp_path):
        self.exe=tmp_path/'terminal64.exe';self.data=tmp_path/'data';self.calls=[]
        self.symbol=SimpleNamespace(name='EURUSD_test',trade_calc_mode=0,chart_mode=0,point=.00001,
            trade_contract_size=100000.,currency_base='EUR',currency_profit='USD',volume_min=.01,volume_max=100.,volume_step=.01,spread=17,
            swap_mode=1,swap_long=-2.5,swap_short=1.,swap_rollover3days=3)
    def initialize(self,path,timeout):self.calls.append('initialize');return True
    def terminal_info(self):return SimpleNamespace(data_path=str(self.data),path=str(self.exe.parent),build=6380)
    def symbol_info(self,symbol):self.calls.append('symbol_info');return self.symbol
    def shutdown(self):self.calls.append('shutdown')


def test_current_symbol_contract_is_not_account_or_historical_cost_evidence(tmp_path):
    api=API(tmp_path);result=contract_snapshot(api.exe,api.data,'EURUSD_test',api)
    assert api.calls==['initialize','symbol_info','shutdown']
    assert result['contract']['multiplier']==100000.
    assert result['base_currency']=='EUR'
    assert result['contract']['account_currency']=='USD' and result['current_spread_points']==17
    assert 'not historical' in result['contract']['provenance']
    assert 'no account was inspected' in result['note']
    assert result['swap']=={'mode':1,'long':-2.5,'short':1.,'triple_day_sunday_zero':3}


def test_fx_tick_reader_checks_terminal_and_bounds(tmp_path):
    api=API(tmp_path);api.COPY_TICKS_INFO=1
    api.copy_ticks_range=lambda *args:np.array([(100,1.1,1.2)],dtype=[('time','i8'),('bid','f8'),('ask','f8')])
    result=historical_fx_ticks(api.exe,api.data,'EURUSD_test',100,200,api)
    assert result['base_currency']=='EUR' and result['quote_currency']=='USD'
    assert result['ticks'].iloc[0].bid==1.1 and api.calls[-1]=='shutdown'
    api.copy_ticks_range=lambda *args:np.array([],dtype=[('time','i8'),('bid','f8'),('ask','f8')])
    assert historical_fx_ticks(api.exe,api.data,'EURUSD_test',100,200,api)['ticks'].empty
    with pytest.raises(ValueError,match='31 days'):
        historical_fx_ticks(api.exe,api.data,'EURUSD_test',100,100+32*86400,api)
    with pytest.raises(ValueError,match='does not match'):
        historical_fx_ticks(api.exe,tmp_path/'other','EURUSD_test',100,200,api)


def test_fx_discovery_checks_exact_terminal_and_currency_metadata(tmp_path):
    api=API(tmp_path);api.symbols_get=lambda:[api.symbol]
    assert discover_fx_symbols(api.exe,api.data,'USD','EUR',api)==['EURUSD_test']
    with pytest.raises(ValueError,match='does not match'):
        discover_fx_symbols(api.exe,tmp_path/'other','USD','EUR',api)


@pytest.mark.parametrize('change',[{'trade_calc_mode':1},{'chart_mode':1},{'name':'other'}])
def test_unsupported_profit_formula_or_symbol_does_not_get_an_invented_contract(tmp_path,change):
    api=API(tmp_path)
    for key,value in change.items():setattr(api.symbol,key,value)
    with pytest.raises(ValueError):contract_snapshot(api.exe,api.data,'EURUSD_test',api)
    assert api.calls[-1]=='shutdown'


def test_selected_data_directory_must_match_before_symbol_read(tmp_path):
    api=API(tmp_path)
    with pytest.raises(ValueError,match='does not match'):contract_snapshot(api.exe,tmp_path/'other','EURUSD_test',api)
    assert api.calls==['initialize','shutdown']
