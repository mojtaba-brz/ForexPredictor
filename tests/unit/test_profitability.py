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


def test_historical_fx_never_falls_back_to_constant():
    from dataclasses import asdict
    from indicator_lab.fx_rates import FXQuotes
    data,signals=scenario([1,0,0]);data.manifest['clock_semantics']='clock'
    contract=ContractAssumptions('TEST',.1,10.,'EUR','USD',.1,100.,.1,'Synthetic',conversion_rate=1.1,conversion_assumption='Explicit fallback scenario')
    quotes=FXQuotes('EUR','USD',(100000,),(1.1,),(1.2,),'synthetic','clock',0)
    spec=ExecutionSpec(contract,CostAssumptions.gross_only(),lots=1.,fx_quotes=quotes)
    assert ExecutionSpec.from_dict(asdict(spec))==spec
    with pytest.raises(ValueError,match='currencies must match'):
        replace(spec,fx_quotes=replace(quotes,base_currency='GBP'))
    with pytest.raises(ValueError,match='stale'):
        simulate_execution(data,signals,spec)


@pytest.mark.parametrize('direction,expected',[(1,120.),(-1,-125.)])
def test_historical_fx_engine_uses_exit_time_and_preserves_cost_decomposition(direction,expected):
    from indicator_lab.fx_rates import FXQuotes
    from indicator_lab.execution_engine import simulate_policy
    data,signals=scenario([direction,0,0,0],opens=[99.,100.,110.,109.])
    data.manifest['clock_semantics']='clock'
    contract=ContractAssumptions('TEST',.1,10.,'EUR','USD',.1,100.,.1,'Synthetic',conversion_rate=1.1,conversion_assumption='Explicit placeholder')
    quotes=FXQuotes('EUR','USD',(100000,186400,272800),(1.,1.1,1.2),(1.05,1.15,1.25),'synthetic','clock',200000)
    spec=ExecutionSpec(contract,CostAssumptions.gross_only(),lots=1.,fx_quotes=quotes)
    bars=data.bars;opens=bars.bar_open_timestamp.to_numpy();decisions=bars.decision_timestamp.to_numpy();prices=bars[['open','high','low','close']].to_numpy()
    event={'origin_index':0,'decision_timestamp':int(decisions[0]),'action':direction,'entry_index':1,'status':'no_feasible_entry'}
    result=simulate_policy(data,signals[0],signals[1],spec,bars,opens,decisions,prices,{1:[event]},[event],lambda:False,lambda *_:None)
    trade=result['trades'].iloc[0]
    assert trade.net_pnl==pytest.approx(expected)
    assert trade.fx_valuation_timestamp==int(opens[2])
    assert trade.exit_notional_account==pytest.approx(110.*10.*1.25)
    expected_mark=10000.+direction*.5*10.*(1.2 if direction==1 else 1.25)
    assert result['equity'].liquidation_equity.iloc[1]==pytest.approx(expected_mark)
    assert trade.net_pnl==pytest.approx(trade.gross_pnl-trade.spread_cost-trade.slippage_cost-trade.commission+trade.financing+trade.fx_conversion_effect)
    stale=replace(spec,fx_quotes=replace(quotes,timestamps=(99999,186399,272799),max_age_seconds=0))
    with pytest.raises(ValueError,match='recent'):
        simulate_policy(data,signals[0],signals[1],stale,bars,opens,decisions,prices,{1:[dict(event)]},[dict(event)],lambda:False,lambda *_:None)
    wrong_clock=replace(spec,fx_quotes=replace(quotes,clock_semantics='other clock'))
    with pytest.raises(ValueError,match='clock'):
        simulate_policy(data,signals[0],signals[1],wrong_clock,bars,opens,decisions,prices,{1:[dict(event)]},[dict(event)],lambda:False,lambda *_:None)


def test_intrabar_exit_uses_fx_available_at_bar_open():
    from indicator_lab.fx_rates import FXQuotes
    from indicator_lab.execution_engine import simulate_policy
    data,signals=scenario([1,0,0],opens=[99.,100.,101.],closes=[99.,100.,101.]);data.manifest['clock_semantics']='clock'
    contract=ContractAssumptions('TEST',.1,10.,'EUR','USD',.1,100.,.1,'Synthetic')
    quotes=FXQuotes('EUR','USD',(100000,186400,200000),(1.,1.1,9.),(1.,1.1,9.),'synthetic','clock',200000)
    spec=ExecutionSpec(contract,CostAssumptions.gross_only(),lots=1.,stop_loss_points=5.,fx_quotes=quotes)
    bars=data.bars;opens=bars.bar_open_timestamp.to_numpy();decisions=bars.decision_timestamp.to_numpy();prices=bars[['open','high','low','close']].to_numpy()
    event={'origin_index':0,'decision_timestamp':int(decisions[0]),'action':1,'entry_index':1,'status':'no_feasible_entry'}
    result=simulate_policy(data,signals[0],signals[1],spec,bars,opens,decisions,prices,{1:[event]},[event],lambda:False,lambda *_:None)
    trade=result['trades'].iloc[0]
    assert trade.fx_valuation_timestamp==186400
    assert trade.net_pnl==pytest.approx(-5.5)


def test_historical_fx_sizes_at_entry_quote():
    from indicator_lab.fx_rates import FXQuotes
    from indicator_lab.execution_engine import simulate_policy
    data,signals=scenario([1,0,0],opens=[99.,100.,110.]);data.manifest['clock_semantics']='clock'
    contract=ContractAssumptions('TEST',.1,10.,'EUR','USD',.1,100.,.1,'Synthetic',conversion_rate=1.,conversion_assumption='Placeholder')
    quotes=FXQuotes('EUR','USD',(100000,186400,272800),(1.,1.,2.),(1.,2.,2.),'synthetic','clock',200000)
    spec=ExecutionSpec(contract,CostAssumptions.gross_only(),lots=1.,initial_equity=10000.,sizing_policy='equity_notional',equity_fraction=.1,fx_quotes=quotes)
    bars=data.bars;opens=bars.bar_open_timestamp.to_numpy();decisions=bars.decision_timestamp.to_numpy();prices=bars[['open','high','low','close']].to_numpy()
    event={'origin_index':0,'decision_timestamp':int(decisions[0]),'action':1,'entry_index':1,'status':'no_feasible_entry'}
    result=simulate_policy(data,signals[0],signals[1],spec,bars,opens,decisions,prices,{1:[event]},[event],lambda:False,lambda *_:None)
    assert result['trades'].iloc[0].lots==pytest.approx(.5)


def test_public_simulator_historical_fx_records_quote_identity(tmp_path):
    from indicator_lab.fx_rates import FXQuotes
    from indicator_lab.profitability import export_execution
    import json
    data,signals=scenario([1,0,0],opens=[99.,100.,110.]);data.manifest['clock_semantics']='clock'
    contract=ContractAssumptions('TEST',.1,10.,'EUR','USD',.1,100.,.1,'Synthetic',conversion_rate=1.,conversion_assumption='Placeholder')
    quotes=FXQuotes('EUR','USD',(100000,186400,272800),(1.,1.1,1.2),(1.05,1.15,1.25),'synthetic','clock',200000)
    result=simulate_execution(data,signals,ExecutionSpec(contract,CostAssumptions.gross_only(),lots=1.,fx_quotes=quotes))
    assert result['trades'].iloc[0].net_pnl==pytest.approx(120.)
    assert result['metadata']['fx_quote_id']==quotes.quote_id
    changed=replace(quotes,ask=(1.05,1.15,1.3))
    other=simulate_execution(data,signals,ExecutionSpec(contract,CostAssumptions.gross_only(),lots=1.,fx_quotes=changed))
    assert other['metadata']['simulation_id']!=result['metadata']['simulation_id']
    future=replace(quotes,timestamps=quotes.timestamps+(int(data.bars.decision_timestamp.iloc[-1])+1,),bid=quotes.bid+(99.,),ask=quotes.ask+(100.,))
    future_result=simulate_execution(data,signals,ExecutionSpec(contract,CostAssumptions.gross_only(),lots=1.,fx_quotes=future))
    pd.testing.assert_frame_equal(result['equity'],future_result['equity'])
    changed_later=replace(quotes,bid=(1.,1.1,1.9),ask=(1.05,1.15,2.0))
    later_result=simulate_execution(data,signals,ExecutionSpec(contract,CostAssumptions.gross_only(),lots=1.,fx_quotes=changed_later))
    pd.testing.assert_frame_equal(result['equity'].iloc[:1],later_result['equity'].iloc[:1])
    export_execution(result,tmp_path/'fx-export')
    saved=json.loads((tmp_path/'fx-export'/'result.json').read_text())
    assert ExecutionSpec.from_dict(saved['metadata']['specification']).fx_quotes==quotes


def test_historical_fx_cost_decomposition_with_spread_and_commission():
    from indicator_lab.fx_rates import FXQuotes
    from indicator_lab.execution_engine import simulate_policy
    data,signals=scenario([1,0,0],opens=[99.,100.,110.]);data.manifest['clock_semantics']='clock'
    contract=ContractAssumptions('TEST',.1,10.,'EUR','USD',.1,100.,.1,'Synthetic',conversion_rate=1.,conversion_assumption='Placeholder')
    quotes=FXQuotes('EUR','USD',(100000,186400,272800),(1.,1.1,1.2),(1.05,1.15,1.25),'synthetic','clock',200000)
    costs=CostAssumptions(2.,1.,3.,0.,0.,'Synthetic declared costs')
    spec=ExecutionSpec(contract,costs,lots=1.,fx_quotes=quotes)
    bars=data.bars;opens=bars.bar_open_timestamp.to_numpy();decisions=bars.decision_timestamp.to_numpy();prices=bars[['open','high','low','close']].to_numpy()
    event={'origin_index':0,'decision_timestamp':int(decisions[0]),'action':1,'entry_index':1,'status':'no_feasible_entry'}
    result=simulate_policy(data,signals[0],signals[1],spec,bars,opens,decisions,prices,{1:[event]},[event],lambda:False,lambda *_:None)
    trade=result['trades'].iloc[0]
    assert trade.net_pnl==pytest.approx((110.-100.2-.1-.1)*10.*1.2-6.)
    assert trade.net_pnl==pytest.approx(trade.gross_pnl-trade.spread_cost-trade.slippage_cost-trade.commission+trade.financing+trade.fx_conversion_effect)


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
    with pytest.raises(ValueError,match='conversion'):replace(spec,contract=replace(spec.contract,account_currency='EUR'))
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


def test_declared_clock_fx_executes_exact_utc_valuations_and_retains_evidence(tmp_path):
    from copy import deepcopy
    from indicator_lab.mapped_fx import mapped_fx_quotes,retain_mapped_evidence
    from indicator_lab.historical_clock import ClockInterval,HistoricalClockMap
    from indicator_lab.domain import canonical_json
    from indicator_lab.fx_rates import FXQuotes
    data,signals=scenario([1,0,0],opens=[99.,100.,110.])
    data.manifest.update(source_id='traded-feed',clock_semantics='source clock',provenance={'utc_mapping_verified':False})
    def interval(start,end,offset):
        return ClockInterval(start,end,offset,((start,start-offset),(end-1,end-1-offset)),'Synthetic independent anchors')
    trade=HistoricalClockMap('traded-feed','source clock',[interval(100000,180000,3600),interval(183600,359201,7200)])
    quote=HistoricalClockMap('quote-feed','quote UTC fixture',[interval(90000,360000,0)])
    timeline=[100000,186400,272800,359200]
    targets=[trade.to_utc(t) for t in timeline]
    document={'version':1,'traded_clock':trade.as_dict(),'quote_clock':quote.as_dict(),
        'quote_source_id':'quote-feed','quote_clock_semantics':'quote UTC fixture',
        'base_currency':'EUR','quote_currency':'USD','max_age_seconds':0,
        'declaration':'Synthetic supplied tick and clock scenario; not native validation',
        'ticks':[{'time':t-1,'bid':b,'ask':b+.05} for t,b in zip(targets,(1.,1.1,1.2,1.3))]}
    # A tick later in the same valuation second must not be used at its start.
    document['ticks'].insert(1,{'time':targets[0],'bid':9.,'ask':9.1})
    before=data.bars.copy();fx,receipt=mapped_fx_quotes(document,data)
    pd.testing.assert_frame_equal(data.bars,before)
    assert data.manifest['provenance']['utc_mapping_verified'] is False
    assert receipt['native_utc_verified'] is False and receipt['deferred_final_source'] is False
    assert fx.timestamps==tuple(timeline) and fx.max_age_seconds==0
    assert fx.rate(timeline[0],'EUR','USD',1)==1.
    with pytest.raises(ValueError,match='recent'):fx.rate(timeline[0]+1,'EUR','USD',1)
    assert all(row['age_seconds']==0 for row in receipt['selected'])
    from json import loads
    path=retain_mapped_evidence(tmp_path/'evidence',receipt,document)
    assert retain_mapped_evidence(tmp_path/'evidence',receipt,document)==path
    saved=loads(path.read_text())
    assert FXQuotes.from_dict(saved['receipt']['quotes'])==fx
    assert saved['document']==document
    contract=ContractAssumptions('TEST',.1,10.,'EUR','USD',.1,100.,.1,'Explicit mapped scenario')
    result=simulate_execution(data,signals,ExecutionSpec(contract,CostAssumptions.gross_only(),lots=1.,fx_quotes=fx))
    assert result['trades'].iloc[0].net_pnl==pytest.approx(120.)
    assert result['metadata']['fx_quote_id']==fx.quote_id
    changed=deepcopy(document);changed['ticks'][-1]['time']-=1
    with pytest.raises(ValueError,match='sufficiently recent'):mapped_fx_quotes(changed,data)
    future=deepcopy(document);future['ticks'].append({'time':targets[-1],'bid':5.,'ask':5.1})
    with pytest.raises(ValueError,match='beyond the visible'):mapped_fx_quotes(future,data)
    wrong=deepcopy(document);wrong['traded_clock']['source_id']='wrong-feed'
    with pytest.raises(ValueError,match='different source'):mapped_fx_quotes(wrong,data)
    with pytest.raises(RuntimeError,match='cancelled'):mapped_fx_quotes(document,data,cancelled=lambda:True)
    path.write_text('tampered')
    with pytest.raises(ValueError,match='differs'):retain_mapped_evidence(tmp_path/'evidence',receipt,document)
