"""Read only current symbol contract metadata, never account or order state."""
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import subprocess
import sys

from .profitability import ContractAssumptions


def contract_snapshot(executable,data_path,symbol,api=None):
    if api is None:import MetaTrader5 as api
    executable=Path(executable).resolve();data_path=Path(data_path).resolve()
    try:
        if not api.initialize(str(executable),timeout=10000):raise RuntimeError('MT5 contract connection failed: '+str(api.last_error()))
        terminal=api.terminal_info()
        if terminal is None or Path(terminal.data_path).resolve()!=data_path or Path(terminal.path).resolve()!=executable.parent:
            raise ValueError('Contract snapshot terminal does not match the selected executable/data directory')
        info=api.symbol_info(symbol)
        if info is None or info.name!=symbol:raise ValueError('Exact broker symbol metadata unavailable')
        # Official ENUM_SYMBOL_CALC_MODE: Forex=0, CFD=2, CFD leverage=4,
        # Forex without leverage=5. Other profit formulas need separate adapters.
        if info.trade_calc_mode not in (0,2,4,5) or info.chart_mode!=0:
            raise ValueError('Automatic contract snapshot supports linear Forex/CFD bid charts only; this symbol needs a separate calculation adapter')
        provenance='Current MT5 symbol snapshot, build '+str(terminal.build)+' at '+datetime.now(timezone.utc).isoformat()+'; not historical contract/cost evidence'
        values={'symbol':symbol,'point':info.point,'multiplier':info.trade_contract_size,'profit_currency':info.currency_profit,
            'account_currency':info.currency_profit,'volume_min':info.volume_min,'volume_max':info.volume_max,
            'volume_step':info.volume_step,'provenance':provenance}
        ContractAssumptions(**values)
        return {'contract':values,'calculation_mode':info.trade_calc_mode,'chart_mode':info.chart_mode,
            'base_currency':getattr(info,'currency_base',None),
            'swap':{'mode':getattr(info,'swap_mode',None),'long':getattr(info,'swap_long',None),
                'short':getattr(info,'swap_short',None),'triple_day_sunday_zero':getattr(info,'swap_rollover3days',None)},
            'current_spread_points':info.spread,'note':'Scenario currency defaults to the symbol profit currency; no account was inspected. Spread is a current observation, not historical fill evidence.'}
    finally:api.shutdown()


def historical_fx_ticks(executable,data_path,symbol,start,end,api=None):
    """Read a bounded UTC tick interval; callers must verify clock alignment."""
    import pandas as pd
    if api is None:import MetaTrader5 as api
    if type(start) is not int or type(end) is not int or not 0<start<end or end-start>31*86400:
        raise ValueError('FX tick request must cover at most 31 days')
    executable=Path(executable).resolve();data_path=Path(data_path).resolve()
    try:
        if not api.initialize(str(executable),timeout=10000):raise RuntimeError('MT5 FX connection failed: '+str(api.last_error()))
        terminal=api.terminal_info()
        if terminal is None or Path(terminal.data_path).resolve()!=data_path or Path(terminal.path).resolve()!=executable.parent:
            raise ValueError('FX terminal does not match the selected executable/data directory')
        info=api.symbol_info(symbol)
        if info is None or info.name!=symbol or not info.currency_base or not info.currency_profit:
            raise ValueError('Exact FX symbol and currency metadata unavailable')
        ticks=api.copy_ticks_range(symbol,datetime.fromtimestamp(start,timezone.utc),datetime.fromtimestamp(end,timezone.utc),api.COPY_TICKS_INFO)
        if ticks is None:raise RuntimeError('MT5 FX tick request failed: '+str(api.last_error()))
        if len(ticks)>100000:raise ValueError('FX tick result exceeds 100000 ticks; reduce the interval')
        return {'base_currency':info.currency_base,'quote_currency':info.currency_profit,'symbol':symbol,
                'ticks':pd.DataFrame(ticks)[['time','bid','ask']], 'terminal_build':terminal.build}
    finally:api.shutdown()


def discover_fx_symbols(executable,data_path,from_currency,to_currency,api=None):
    from .fx_rates import matching_symbols
    if api is None:import MetaTrader5 as api
    executable=Path(executable).resolve();data_path=Path(data_path).resolve()
    try:
        if not api.initialize(str(executable),timeout=10000):raise RuntimeError('MT5 FX connection failed: '+str(api.last_error()))
        terminal=api.terminal_info()
        if terminal is None or Path(terminal.data_path).resolve()!=data_path or Path(terminal.path).resolve()!=executable.parent:
            raise ValueError('FX terminal does not match the selected executable/data directory')
        symbols=api.symbols_get()
        if symbols is None:raise RuntimeError('MT5 symbol discovery failed: '+str(api.last_error()))
        return matching_symbols(symbols,from_currency,to_currency)
    finally:api.shutdown()


def read_contract_snapshot(executable,data_path,symbol):
    runtime=Path(sys.executable)
    if runtime.name.lower()=='pythonw.exe':runtime=runtime.with_name('python.exe')
    command=[str(runtime),'-m','indicator_lab.profitability_contracts','--terminal',str(executable),'--data',str(data_path),'--symbol',symbol]
    result=subprocess.run(command,capture_output=True,text=True,timeout=25,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    value=json.loads(result.stdout)
    if result.returncode or 'error' in value:raise ValueError(value.get('error','Contract metadata subprocess failed'))
    return value


def read_fx_subprocess(executable,data_path,*,from_currency=None,to_currency=None,symbol=None,start=None,end=None):
    runtime=Path(sys.executable)
    if runtime.name.lower()=='pythonw.exe':runtime=runtime.with_name('python.exe')
    command=[str(runtime),'-m','indicator_lab.profitability_contracts','--terminal',str(executable),'--data',str(data_path)]
    if from_currency is not None and to_currency is not None:
        command+=['--from-currency',from_currency,'--to-currency',to_currency]
    elif symbol is not None and start is not None and end is not None:
        command+=['--symbol',symbol,'--start',str(start),'--end',str(end)]
    else:raise ValueError('Declare a currency pair or a bounded symbol interval')
    result=subprocess.run(command,capture_output=True,text=True,timeout=45,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    try:value=json.loads(result.stdout)
    except (ValueError,TypeError) as error:raise ValueError('FX metadata subprocess returned invalid output') from error
    if result.returncode or 'error' in value:raise ValueError(value.get('error','FX metadata subprocess failed'))
    return value


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--terminal',required=True);parser.add_argument('--data',required=True);parser.add_argument('--symbol');parser.add_argument('--from-currency');parser.add_argument('--to-currency');parser.add_argument('--start',type=int);parser.add_argument('--end',type=int)
    args=parser.parse_args()
    try:
        if args.from_currency and args.to_currency:
            value={'symbols':discover_fx_symbols(args.terminal,args.data,args.from_currency,args.to_currency)}
        elif args.start is not None and args.end is not None and args.symbol:
            value=historical_fx_ticks(args.terminal,args.data,args.symbol,args.start,args.end);value['ticks']=value['ticks'].to_dict('records')
        elif args.symbol:value=contract_snapshot(args.terminal,args.data,args.symbol)
        else:raise ValueError('Declare a symbol or currency pair')
        print(json.dumps(value))
    except Exception as error:print(json.dumps({'error':str(error)}));raise SystemExit(1)


if __name__=='__main__':main()
