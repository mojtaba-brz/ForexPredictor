import json

import numpy as np
import pandas as pd
import pytest

from indicator_lab.regimes import RegimeSpec,SessionWindow,fit_regimes,regime_frame,trailing_regime_features,parse_sessions


def prices(close):
    n=len(close)
    return pd.DataFrame({'bar_open_timestamp':1704067200+np.arange(n)*3600,
        'decision_timestamp':1704070800+np.arange(n)*3600,'close':close,'is_warmup':False})


def test_hand_trend_volatility_ties_and_discovery_only_fits():
    bars=prices([100.,102.,101.,103.,103.,99.,100.,101.]);spec=RegimeSpec(2,.5,2)
    fit=fit_regimes(bars,spec,5);frame=regime_frame(bars,fit);state=json.loads(fit.state_json)
    np.testing.assert_allclose(frame.trend_efficiency.iloc[2:],[1/3,1/3,1,1,3/5,1],atol=1e-14)
    returns=100*(bars.close/bars.close.shift()-1)
    assert frame.volatility_pct.iloc[2]==pytest.approx(np.std(returns.iloc[1:3],ddof=0))
    assert state['trend_threshold']==pytest.approx(1/3) and state['trend_fit_n']==3
    assert frame.trend_regime.iloc[2:6].tolist()==['range','range','up_trend','down_trend']
    changed=bars.copy();changed.loc[5:,'close']*=3
    assert fit_regimes(changed,spec,5).to_dict()==fit.to_dict()
    pd.testing.assert_frame_equal(regime_frame(changed,fit).iloc[:5],frame.iloc[:5])
    flat=prices([100.]*8);trace=regime_frame(flat,fit_regimes(flat,spec,5))
    assert trace.trend_regime.dropna().eq('range').all() and trace.volatility_regime.dropna().eq('low').all()
    assert trace.trend_efficiency.dropna().eq(0).all()


def test_invalid_prices_missing_windows_source_clock_sessions_overlap_and_wrap():
    bars=prices([100.,101.,102.,0.,104.,105.,106.,107.]);spec=RegimeSpec(2,.5,2)
    features=trailing_regime_features(bars,spec)
    assert features.iloc[3:6].trend_efficiency.isna().all() and features.iloc[3:6].volatility_pct.isna().all()
    assert np.isfinite(features.iloc[6].volatility_pct)
    negative=prices([-100.,-101.,-102.,-103.,-102.,-101.])
    assert trailing_regime_features(negative,spec).trend_efficiency.iloc[2]==1
    hours=np.array([21,22,23,0,1,2,3,4]);bars=prices([100.]*8)
    bars.decision_timestamp=1704067200+hours*3600
    sessions=parse_sessions('Overnight=22:00-02:00; Overlap=01:00-03:00')
    fit=fit_regimes(bars,RegimeSpec(2,.5,2,sessions=sessions),5);frame=regime_frame(bars,fit)
    assert frame.session_0.tolist()==[False,True,True,True,True,False,False,False]
    assert frame.session_1.tolist()==[False,False,False,False,True,True,False,False]
    assert frame.session_memberships.eq(2).sum()==1 and frame.session_outside.sum()==3
    for text in ['x=00:00-24:01','x=12:61-14:00','x=01:00-01:00','x=25:00-00:00']:
        with pytest.raises(ValueError):parse_sessions(text)
    with pytest.raises(ValueError):RegimeSpec(sessions=(SessionWindow('x',0,10),SessionWindow('x',10,20)))
    no_fit=fit_regimes(prices([100.,101.,102.]),RegimeSpec(),1)
    assert len(json.loads(no_fit.state_json)['warnings'])==2
    assert regime_frame(prices([100.,101.,102.]),no_fit).trend_regime.isna().all()
