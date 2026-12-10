from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from indicator_lab.profitability import ContractAssumptions,CostAssumptions,ExecutionSpec,simulate_execution
from indicator_lab.storage import Dataset


def scenario(actions,opens=None,closes=None,times=None):
    n=len(actions);opens=np.array(opens if opens is not None else [100.+i for i in range(n)])
    closes=np.array(closes if closes is not None else opens+.5)
    times=np.array(times if times is not None else [100000+i*86400 for i in range(n)])
    bars=pd.DataFrame({'bar_open_timestamp':times,'decision_timestamp':np.r_[times[1:],times[-1]+86400],
        'open':opens,'high':np.maximum(opens,closes)+1,'low':np.minimum(opens,closes)-1,'close':closes,'is_warmup':False})
    dataset=Dataset(bars,{'protocol_version':1,'symbol':'TEST','synthetic':True,'indicator':{'kind':'hand_execution'}},{},'explicit-synthetic-execution')
    trace=pd.DataFrame({'bar_open_timestamp':times,'signal_action':actions,'signal_eligible':True})
    summary={'dataset_id':dataset.dataset_id,'configuration_id':dataset.configuration_id,'signal_id':'explicit_hand_fixture'}
    return dataset,(trace,summary)


def specification(**overrides):
    contract=ContractAssumptions('TEST',.1,10.,'USD','USD',.1,100.,.1,'Explicit hand-calculated linear bid-price scenario')
    costs=CostAssumptions(2.,1.,3.,-4.,2.,'Explicit synthetic spread/slippage/commission and elapsed-day financing')
    return ExecutionSpec(contract,costs,**{'lots':1.,**overrides})


@pytest.mark.parametrize('direction',[1,-1])
def test_hand_long_short_fills_cost_decomposition_and_equity(direction):
    data,signals=scenario([direction,0,0,0],opens=[99.,100.,110.,109.])
    result=simulate_execution(data,signals,specification())
    trade=result['trades'].iloc[0]
    # Long ask=100+.2+.1, exit bid=110-.1. Short bid=100-.1,
    # exit ask=110+.2+.1. Spread=.2*10, slippage=2*.1*10,
    # commission=2*3 and financing=-4 (long) / +2 (short).
    expected=100.-2.-2.-6.-4. if direction==1 else -100.-2.-2.-6.+2.
    assert trade.entry_timestamp==data.bars.bar_open_timestamp.iloc[1]
    assert trade.exit_timestamp==data.bars.bar_open_timestamp.iloc[2]
    assert trade.net_pnl==pytest.approx(expected)
    assert trade.gross_pnl-trade.spread_cost-trade.slippage_cost-trade.commission+trade.financing==pytest.approx(expected)
    assert result['equity'].balance.iloc[-1]==pytest.approx(10000+expected)
    assert result['equity'].liquidation_equity.iloc[-1]==pytest.approx(10000+expected)
    assert result['summary']['closed_trades']==1 and result['summary']['open_trades']==0


def test_gap_execution_uses_actual_next_open_and_elapsed_financing():
    times=[100000,186400,445600,532000]  # Three elapsed days between entry/exit.
    data,signals=scenario([1,0,0,0],opens=[99.,100.,80.,81.],times=times)
    result=simulate_execution(data,signals,specification())
    trade=result['trades'].iloc[0]
    assert trade.reference_exit_bid==80. and trade.financing==-12.
    assert trade.net_pnl==pytest.approx(-200.-2.-2.-6.-12.)
    assert result['summary']['max_drawdown_account']>=222.


def test_overlap_actions_are_recorded_and_end_positions_are_not_selected_away():
    data,signals=scenario([1,-1,-1,1,1])
    result=simulate_execution(data,signals,specification(horizon=3))
    assert result['events'].status.tolist()==['entered','skipped_open_position','skipped_open_position','entered','no_feasible_entry']
    assert result['trades'].status.tolist()==['closed','open_at_end']
    assert result['summary']['open_trades']==1 and pd.isna(result['trades'].iloc[-1].net_pnl)
    pending=result['trades'].iloc[-1]
    assert pending.entry_commission==pending.commission==3. and pd.isna(pending.exit_commission)
    assert result['summary']['realized_balance']==pytest.approx(10000+result['summary']['net_closed_pnl']-3.)
    last=result['equity'].iloc[-1]
    assert last.liquidation_equity==pytest.approx(last.balance+last.unrealized_price_pnl+last.accrued_financing-last.estimated_exit_commission)


def test_warmup_unknown_and_no_signal_metrics_are_unavailable():
    data,signals=scenario([1,np.nan,0,0])
    data.bars.loc[0,'is_warmup']=True
    signals[0].loc[1,'signal_eligible']=False
    result=simulate_execution(data,signals,specification())
    assert result['trades'].empty and result['events'].empty
    assert result['summary']['win_rate'] is None and result['summary']['profit_factor'] is None
    assert result['summary']['expectancy_account'] is None
    assert result['equity'].liquidation_equity.eq(10000).all()
    assert result['summary']['sharpe'] is None and result['summary']['annualization_reason']


def test_future_price_mutation_cannot_change_prior_entry_and_raw_is_untouched():
    data,signals=scenario([1,0,0,0,0]);before=data.bars.copy(deep=True)
    original=simulate_execution(data,signals,specification(horizon=3))
    pd.testing.assert_frame_equal(data.bars,before)
    changed=data.bars.copy(deep=True);changed.loc[2:,['open','high','low','close']]*=2
    other=replace(data,bars=changed)
    mutated=simulate_execution(other,signals,specification(horizon=3))
    fields=['entry_timestamp','entry_price','lots','direction','origin_index']
    pd.testing.assert_series_equal(original['trades'].iloc[0][fields],mutated['trades'].iloc[0][fields])
    assert original['trades'].iloc[0].net_pnl!=mutated['trades'].iloc[0].net_pnl
    assert original['metadata']['simulation_id']!=mutated['metadata']['simulation_id']


def test_unknown_cost_contract_and_conversion_inputs_fail_explicitly():
    spec=specification()
    with pytest.raises(ValueError,match='explicitly finite'):replace(spec.costs,spread_points=None)
    with pytest.raises(ValueError,match='conversion'):replace(spec.contract,account_currency='EUR')
    with pytest.raises(ValueError,match='grid'):replace(spec,lots=.15)
    with pytest.raises(ValueError,match='linear'):replace(spec.contract,price_basis='last_ohlc')
    with pytest.raises(ValueError,match='position policy'):replace(spec,overlap_policy='portfolio')
    converted=replace(spec.contract,account_currency='EUR',conversion_rate=.9,conversion_assumption='Explicit constant scenario, not historical FX')
    data,signals=scenario([1,0,0])
    result=simulate_execution(data,signals,replace(spec,contract=converted))
    assert result['trades'].iloc[0].gross_pnl==pytest.approx(9.)
    gross=simulate_execution(data,signals,replace(spec,costs=CostAssumptions.gross_only()))
    assert gross['trades'].iloc[0].gross_pnl==gross['trades'].iloc[0].net_pnl
    assert gross['metadata']['specification']['costs']['mode']=='explicit_zero_cost_gross'


def test_mismatched_signals_and_cancel_are_rejected():
    data,signals=scenario([1,0,0]);trace,summary=signals
    with pytest.raises(ValueError,match='exact dataset'):simulate_execution(data,(trace,{**summary,'dataset_id':'other'}),specification())
    with pytest.raises(ValueError,match='grid'):simulate_execution(data,(trace.iloc[:-1],summary),specification())
    with pytest.raises(RuntimeError,match='cancelled'):simulate_execution(data,signals,specification(),cancelled=lambda:True)


def test_cancelled_execution_attempt_remains_registered(tmp_path):
    from indicator_lab.profitability import registered_execution
    from indicator_lab.research_audit import ResearchAudit
    data,signals=scenario([1,0,0]);path=tmp_path/'audit.sqlite3'
    with pytest.raises(RuntimeError,match='cancelled'):
        registered_execution(data,signals,specification(),path,cancelled=lambda:True)
    attempts=ResearchAudit(path).recent()
    assert len(attempts)==1 and attempts[0]['status']=='cancelled' and attempts[0]['planned']==1
