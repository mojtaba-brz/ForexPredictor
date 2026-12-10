from dataclasses import replace
from datetime import datetime

import pandas as pd
import pytest

from indicator_lab.profitability import CostAssumptions,Financing,simulate_execution
from test_profitability import scenario,specification


def gross(**changes):return replace(specification(**changes),costs=CostAssumptions.gross_only())


@pytest.mark.parametrize('direction',[1,-1])
@pytest.mark.parametrize('policy,expected',[('stop_first',-20.),('take_first',30.),('require_ticks',None)])
def test_both_levels_hit_obey_predeclared_policy_and_do_not_invent_intrabar_time(direction,policy,expected):
    data,signals=scenario([direction,0,0],opens=[99.,100.,101.])
    data.bars.loc[1,['high','low']]=[104.,97.]
    result=simulate_execution(data,signals,gross(horizon=2,stop_loss_points=20.,take_profit_points=30.,ambiguous_exit_policy=policy))
    trade=result['trades'].iloc[0]
    assert trade.ambiguous_exit
    if expected is None:
        assert trade.status=='ambiguous_unresolved' and pd.isna(trade.net_pnl)
        assert result['summary']['net_closed_pnl'] is None
        assert result['summary']['max_drawdown_account'] is None
        assert result['equity'].liquidation_equity.iloc[1:].isna().all()
    else:
        assert trade.net_pnl==pytest.approx(expected)
        assert trade.exit_time_lower==data.bars.bar_open_timestamp.iloc[1]
        assert trade.exit_time_upper==data.bars.decision_timestamp.iloc[1]
        assert 'upper bound' in trade.exit_time_kind
        assert pd.isna(trade.mfe_account) and trade.excursion_reason


def test_stop_gap_fills_at_first_quote_not_unavailable_stop_price():
    data,signals=scenario([1,0,0,0],opens=[99.,100.,90.,91.],closes=[99.,100.,90.,91.])
    data.bars.loc[1,['high','low']]=[100.5,99.5]
    result=simulate_execution(data,signals,gross(horizon=3,stop_loss_points=20.))
    trade=result['trades'].iloc[0]
    assert trade.stop_price==98. and trade.exit_price==90.
    assert trade.net_pnl==-100. and trade.exit_reason=='gap_stop_loss'
    assert trade.exit_timestamp==data.bars.bar_open_timestamp.iloc[2]


def test_horizon_close_and_actual_entry_excursions_are_separate_from_predictive_targets():
    data,signals=scenario([1,0,0],opens=[90.,100.,130.],closes=[90.,105.,130.])
    data.bars.loc[1,['high','low']]=[110.,95.]
    result=simulate_execution(data,signals,gross(exit_policy='horizon_bar_close'))
    trade=result['trades'].iloc[0]
    assert trade.entry_price==100. and trade.exit_price==105. and trade.net_pnl==50.
    assert trade.mfe_account==100. and trade.mae_account==-50.
    assert trade.exit_time_kind=='bar-close execution approximation'
    assert result['summary']['exposure_fraction_lower']==pytest.approx(1/3)
    assert result['summary']['exposure_fraction_upper']==pytest.approx(1/3)
    assert result['summary']['turnover_account_notional']==2050.


def test_reversal_happens_at_next_feasible_open_and_charges_each_side():
    data,signals=scenario([1,-1,-1,0,0],opens=[90.,100.,110.,105.,103.])
    result=simulate_execution(data,signals,replace(specification(horizon=4),overlap_policy='reverse'))
    trades=result['trades']
    assert trades.iloc[0].exit_reason=='opposite_signal_reversal'
    assert trades.iloc[0].exit_timestamp==trades.iloc[1].entry_timestamp
    assert trades.iloc[0].commission==6. and trades.iloc[1].entry_commission==3.
    assert result['events'].status.tolist()==['entered','entered','skipped_open_position']


def test_independent_events_retain_overlap_without_a_compounded_equity_curve():
    data,signals=scenario([1,1,-1,1,0])
    result=simulate_execution(data,signals,gross(horizon=3,overlap_policy='independent'))
    assert result['summary']['entries']==4 and result['summary']['open_trades']==3
    assert result['summary']['final_liquidation_equity'] is None
    assert result['summary']['max_drawdown_pct'] is None
    assert result['equity'].liquidation_equity.isna().all()
    assert result['equity'].hypothetical_pnl_sum.notna().all()
    assert result['metadata']['portfolio_curve'] is False


def test_equity_and_stop_risk_sizing_round_down_without_future_price_inputs():
    data,signals=scenario([1,0,0,0],opens=[90.,100.,110.,120.])
    spec=gross(initial_equity=10000.,sizing_policy='equity_notional',equity_fraction=.1234)
    result=simulate_execution(data,signals,spec);trade=result['trades'].iloc[0]
    assert trade.lots==1.2 and trade.entry_notional_account<=1234.
    future=replace(data,bars=data.bars.copy());future.bars.loc[2:,['open','high','low','close']]*=2
    assert simulate_execution(future,signals,spec)['trades'].iloc[0].lots==trade.lots
    risk=simulate_execution(data,signals,gross(sizing_policy='stop_risk',risk_fraction=.01,stop_loss_points=10.))
    assert risk['trades'].iloc[0].lots==10.
    tiny=simulate_execution(data,signals,gross(sizing_policy='equity_notional',initial_equity=1.,equity_fraction=.1))
    assert tiny['trades'].empty and tiny['events'].iloc[0].status=='below_contract_minimum_volume'


def test_calendar_rollover_boundary_triple_day_and_source_clock_gaps():
    # 2026-12-09 Wednesday: explicitly naive source-clock dates, no UTC mapping claim.
    epoch=datetime(1970,1,1)
    stamp=lambda text:int((datetime.fromisoformat(text)-epoch).total_seconds())
    start=stamp('2026-12-08T23:00:00');end=stamp('2026-12-10T00:00:00')
    costs=replace(specification().costs,financing_policy='calendar_rollover',rollover_hour=0)
    calc=Financing(costs,start,end)
    p={'entry_timestamp':start,'direction':1,'lots':2.}
    assert calc.amount(p,end)==-4.*2.*4  # Wednesday triple + Thursday single.
    p['entry_timestamp']=stamp('2026-12-09T00:00:00')
    assert calc.amount(p,end)==-4.*2.  # Entry exactly at rollover excludes that charge.


def test_intrabar_unknown_time_does_not_award_unearned_financing_credit():
    data,signals=scenario([-1,0,0],opens=[99.,100.,101.])
    data.bars.loc[1,['high','low']]=[104.,97.]
    result=simulate_execution(data,signals,replace(specification(horizon=2),stop_loss_points=20.))
    trade=result['trades'].iloc[0]
    assert trade.financing==0.  # Positive carry uses earliest possible exit time.
    assert trade.exit_time_lower<trade.exit_time_upper


def test_unresolved_scenario_stays_in_audit_as_excluded(tmp_path):
    from indicator_lab.profitability import registered_execution
    from indicator_lab.research_audit import ResearchAudit
    data,signals=scenario([1,0,0]);data.bars.loc[1,['high','low']]=[110.,90.]
    spec=gross(stop_loss_points=20.,take_profit_points=20.,ambiguous_exit_policy='require_ticks')
    path=tmp_path/'audit.sqlite3';registered_execution(data,signals,spec,path)
    run=ResearchAudit(path).recent()[0]
    assert run['planned']==1 and run['excluded']==1 and run['valid']==0
