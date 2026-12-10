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
            'swap':{'mode':getattr(info,'swap_mode',None),'long':getattr(info,'swap_long',None),
                'short':getattr(info,'swap_short',None),'triple_day_sunday_zero':getattr(info,'swap_rollover3days',None)},
            'current_spread_points':info.spread,'note':'Scenario currency defaults to the symbol profit currency; no account was inspected. Spread is a current observation, not historical fill evidence.'}
    finally:api.shutdown()


def read_contract_snapshot(executable,data_path,symbol):
    runtime=Path(sys.executable)
    if runtime.name.lower()=='pythonw.exe':runtime=runtime.with_name('python.exe')
    command=[str(runtime),'-m','indicator_lab.profitability_contracts','--terminal',str(executable),'--data',str(data_path),'--symbol',symbol]
    result=subprocess.run(command,capture_output=True,text=True,timeout=25,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    value=json.loads(result.stdout)
    if result.returncode or 'error' in value:raise ValueError(value.get('error','Contract metadata subprocess failed'))
    return value


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--terminal',required=True);parser.add_argument('--data',required=True);parser.add_argument('--symbol',required=True)
    args=parser.parse_args()
    try:print(json.dumps(contract_snapshot(args.terminal,args.data,args.symbol)))
    except Exception as error:print(json.dumps({'error':str(error)}));raise SystemExit(1)


if __name__=='__main__':main()
