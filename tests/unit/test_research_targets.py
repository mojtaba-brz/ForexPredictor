import numpy as np
import pandas as pd
import pytest
from indicator_lab.targets import TargetPolicy,research_targets


def prices():
    return pd.DataFrame({'bar_open_timestamp':[100,200,900,1000],
        'open':[100.,120.,95.,105.],'high':[101.,125.,102.,110.],
        'low':[99.,105.,90.,104.],'close':[100.,110.,99.,108.]})


def test_all_hand_calculated_targets_and_distinct_candle_body():
    values=research_targets(prices(),[1,2,10**20])
    assert values.raw_change_h1.iloc[0]==10 and values.future_body_h1.iloc[0]==-10
    assert values.close_direction_h1.iloc[0]==1 and values.body_direction_h1.iloc[0]==-1
    assert values.future_body_pct_h1.iloc[0]==pytest.approx(-100*10/120)
    assert values.future_high_minus_close_h2.iloc[0]==25
    assert values.close_minus_future_low_h2.iloc[0]==10
    assert values.future_range_h2.iloc[0]==35 and values.future_range_pct_h2.iloc[0]==35
    assert values.future_volatility_pct_h2.iloc[0]==pytest.approx(10)
    assert values.future_volatility_pct_h1.iloc[0]==0
    assert values.endpoint_time_h2.iloc[0]==900
    assert values.future_body_h2.tail(2).isna().all()
    assert values[f'future_range_h{10**20}'].isna().all()


def test_declared_neutral_policy_preserves_numeric_targets_and_counts_flat():
    three=research_targets(prices(),[1],TargetPolicy(11))
    binary=research_targets(prices(),[1],TargetPolicy(11,'conditional_binary'))
    assert three.close_direction_h1.iloc[0]==0 and pd.isna(binary.close_direction_h1.iloc[0])
    assert binary.close_neutral_h1.iloc[0]
    pd.testing.assert_series_equal(three.return_pct_h1,binary.return_pct_h1)
    assert three.direction_h1.iloc[0]==1 # Preserve raw sign separately.
    exact=research_targets(prices(),[1],TargetPolicy(10))
    assert exact.close_direction_h1.iloc[0]==0


def test_invalid_interior_prices_never_get_skipped_in_future_windows():
    bars=prices();bars.loc[1,'close']=0
    values=research_targets(bars,[2])
    assert pd.isna(values.future_volatility_pct_h2.iloc[0])
    assert pd.isna(values.future_range_h2.iloc[0])
    # Endpoint-only targets have their explicitly separate validity definition.
    assert values.raw_change_h2.iloc[0]==-1
    with pytest.raises(ValueError):TargetPolicy(float('nan'))
    with pytest.raises(ValueError):TargetPolicy(-1)
    with pytest.raises(RuntimeError,match='cancelled'):research_targets(prices(),[1],cancelled=lambda:True)


def test_later_mutation_does_not_change_earlier_targets_outside_the_window():
    frame=pd.concat([prices()]*5,ignore_index=True);frame.bar_open_timestamp=np.arange(len(frame))+100
    before=research_targets(frame,[1,3]);frame.loc[15:,'close']=9999
    after=research_targets(frame,[1,3])
    pd.testing.assert_frame_equal(before.iloc[:12],after.iloc[:12])
