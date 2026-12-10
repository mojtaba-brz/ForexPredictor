from dataclasses import replace,asdict
import json

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from indicator_lab.profitability import simulate_execution
from indicator_lab.profitability_research import ProfitResearchSpec,annualized_risk,research_execution,return_arrays,trade_arrays
from indicator_lab.statistics import ReliabilitySpec
from indicator_lab.research_audit import ResearchAudit
from test_profitability import scenario,specification


def plan(**options):
    return ProfitResearchSpec(ReliabilitySpec(minimum_support=2,minimum_blocks=2,hac_lags=0,block_lengths=(1,2),replicates=99),cost_grid_mode=options.pop('cost_grid_mode','multiplier'),**options)


def test_full_grid_portfolio_and_matched_benchmark_reference_and_trial_denominator(tmp_path):
    data,signals=scenario([1,-1,1,-1,1,0],opens=[100.,102.,99.,103.,98.,104.])
    spec=specification();base=simulate_execution(data,signals,spec);path=tmp_path/'audit.sqlite3'
    result=research_execution(data,signals,spec,plan(cost_values=(0.,1.,2.)),path,base=base)
    samples=result['samples'];expected=100*(base['equity'].liquidation_equity.to_numpy()/np.r_[spec.initial_equity,base['equity'].liquidation_equity.to_numpy()[:-1]]-1)
    np.testing.assert_array_equal(samples.strategy_return_pct,expected)
    net=result['summary'].query('metric=="mean_net_pct"').iloc[0]
    assert net.estimate==pytest.approx(expected.mean())
    assert result['metadata']['family']['planned']==2
    assert result['scenarios'].query('factor==1').cached.item()
    ledger=ResearchAudit(path).detail(result['metadata']['audit_run_id'])
    assert ledger[0]['planned']==3+1+7 and len(ledger[1])==11
    assert sum(r['recorded_status'] in ('valid','empty','excluded') for r in ledger[1])==11
    actual=result['benchmark']['input_signals'];original=signals[0]
    assert actual.signal_action[original.signal_action.isin([-1,1])].eq(1).all()
    assert result['break_even']['scope'].startswith('Fixed recorded trade ledger only')


def test_independent_inference_excludes_early_closed_endpoints_without_full_maximum_window(tmp_path):
    data,signals=scenario([1]*8)
    # Every event can close early, but the last maximum holding windows remain
    # unavailable for inference, regardless of which early outcomes look good.
    spec=replace(specification(horizon=3),overlap_policy='independent',take_profit_points=.1)
    base=simulate_execution(data,signals,spec)
    _,_,mask,_=trade_arrays(base)
    assert mask.sum()<base['summary']['closed_trades']
    result=research_execution(data,signals,spec,plan(cost_values=(1.,)),tmp_path/'audit.sqlite3',base=base)
    assert result['metadata']['analysis_timeline_rows']==8
    assert result['summary'].query('metric=="mean_net_pct"').iloc[0].n==mask.sum()
    assert result['summary'].query('metric=="total_return_pct"').estimate.isna().all()
    assert result['annualized_risk']['sharpe'] is None


def test_annualized_metrics_require_regular_positive_portfolio_marks_and_declared_frequency():
    data,signals=scenario([1,-1,1,-1,1,0],opens=[100.,102.,99.,103.,98.,104.])
    base=simulate_execution(data,signals,specification())
    assert annualized_risk(base)['sharpe'] is None
    actual=annualized_risk(base,252.,.02)
    values=base['equity'].liquidation_equity.to_numpy();r=values/np.r_[10000.,values[:-1]]-1
    excess=r-((1.02)**(1/252)-1)
    assert actual['sharpe']==pytest.approx(np.sqrt(252)*excess.mean()/excess.std(ddof=1))
    assert actual['sortino']==pytest.approx(np.sqrt(252)*excess.mean()/np.sqrt(np.mean(np.minimum(excess,0)**2)))
    broken={**base,'equity':base['equity'].copy()};broken['equity'].loc[3:,'decision_timestamp']+=10
    assert 'not equally spaced' in annualized_risk(broken,252.)['reason']


def test_unresolved_outcomes_stay_unavailable_and_failed_benchmark_is_not_cash(tmp_path,monkeypatch):
    from indicator_lab import profitability_research as module
    data,signals=scenario([1]*8)
    base=simulate_execution(data,signals,specification())
    original=module.registered_execution
    def fail_benchmark(dataset,signals,spec,*args,**kwargs):
        if 'benchmark' in signals[1]:raise ValueError('Explicit benchmark failure')
        return original(dataset,signals,spec,*args,**kwargs)
    monkeypatch.setattr(module,'registered_execution',fail_benchmark)
    result=research_execution(data,signals,specification(),plan(cost_values=(1.,)),tmp_path/'audit.sqlite3',base=base)
    excess=result['summary'].query('metric=="mean_excess_pct"').iloc[0]
    assert pd.isna(excess.estimate) and 'Explicit benchmark failure' in excess.hac_reason
    assert result['metadata']['family']['planned']==2 and result['metadata']['family']['excluded']>=1


def test_warmup_is_outside_resampling_and_inputs_remain_immutable(tmp_path):
    data,signals=scenario([1,-1,1,-1,1,1,1,0]);data.bars.loc[:1,'is_warmup']=True
    before=data.bars.copy();spec=specification();base=simulate_execution(data,signals,spec)
    result=research_execution(data,signals,spec,plan(cost_values=(1.,),benchmark='cash_zero'),tmp_path/'audit.sqlite3',base=base)
    assert result['metadata']['leading_warmup_rows_excluded']==2
    assert len(result['samples'])==6
    pd.testing.assert_frame_equal(data.bars,before)
    with pytest.raises(RuntimeError,match='cancelled'):
        research_execution(data,signals,spec,plan(cost_values=(1.,)),tmp_path/'cancel.sqlite3',base=base,cancelled=lambda:True)
    assert ResearchAudit(tmp_path/'cancel.sqlite3').recent()[0]['status']=='cancelled'


def test_joint_block_means_and_bartlett_variance_match_independent_references(tmp_path):
    from indicator_lab.profitability import CostAssumptions
    prices=[100.,102.,99.,103.,98.,104.,101.,105.,99.,102.,98.,103.]
    data,signals=scenario([1,-1]*6,opens=prices)
    spec=replace(specification(),costs=CostAssumptions.gross_only());base=simulate_execution(data,signals,spec)
    options=replace(plan(cost_values=(1.,),benchmark='cash_zero'),reliability=ReliabilitySpec(minimum_support=2,minimum_blocks=2,hac_lags=2,block_lengths=(2,),replicates=199,seed=13))
    result=research_execution(data,signals,spec,options,tmp_path/'audit.sqlite3',base=base)
    y=result['samples'].strategy_return_pct.to_numpy();phi=y-y.mean();n=len(y)
    variance=(phi@phi+sum(2*(1-lag/3)*(phi[lag:]@phi[:-lag]) for lag in (1,2)))/(n*(n-1))
    interval=result['intervals'].query('metric=="mean_net_pct" and method.str.startswith("HAC")').iloc[0]
    assert interval.standard_error==pytest.approx(np.sqrt(variance))
    critical=stats.norm.ppf(.975)
    np.testing.assert_allclose([interval.low,interval.high],[y.mean()-critical*np.sqrt(variance),y.mean()+critical*np.sqrt(variance)],rtol=1e-12)
    rng=np.random.default_rng(13);expected=[]
    for _ in range(199):
        indices=(rng.integers(n-1,size=int(np.ceil(n/2)))[:,None]+np.arange(2)).reshape(-1)[:n]
        expected.append(y[indices].mean())
    np.testing.assert_allclose(result['draws'].mean_net_pct,expected,rtol=1e-13,atol=1e-13)
    np.testing.assert_array_equal(result['draws'].mean_net_pct,result['draws'].mean_excess_pct)
    ci=result['intervals'].query('metric=="mean_net_pct" and method=="Moving-block percentile"').iloc[0]
    np.testing.assert_allclose([ci.low,ci.high],np.quantile(expected,[.025,.975]),rtol=1e-12)


def test_additive_spread_grid_does_not_mistake_unknown_gross_costs_for_cost_robustness(tmp_path):
    from indicator_lab.profitability import CostAssumptions
    data,signals=scenario([1]*8)
    spec=replace(specification(),costs=CostAssumptions.gross_only());base=simulate_execution(data,signals,spec)
    result=research_execution(data,signals,spec,plan(cost_values=(0.,1.,2.),cost_grid_mode='add_spread_points'),tmp_path/'audit.sqlite3',base=base)
    values=result['scenarios'].net_closed_pnl.tolist()
    assert values[0]>values[1]>values[2]
    assert result['scenarios'].iloc[0].cached
    assert ProfitResearchSpec.from_dict(json.loads(json.dumps(asdict(plan()))))==plan()
