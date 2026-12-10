import numpy as np
import pandas as pd
import pytest

from indicator_lab.storage import load_bundle
from indicator_lab.targets import analysis_summary, close_targets


def test_target_work_budget_rejects_oversized_requests_before_allocation():
    from indicator_lab.targets import research_targets
    large = pd.DataFrame(index=range(100_000))
    with pytest.raises(ValueError, match='work budget'):
        close_targets(large, list(range(1, 29)))
    with pytest.raises(ValueError, match='work budget'):
        research_targets(large, list(range(1, 7)))


def bars():
    return pd.DataFrame({"bar_open_timestamp": [100, 160, 220, 1000, 1060],
                         "close": [100., 110., 99., 99., 108.],
                         "buffer_0": [0., 1., np.nan, -1., 0.],
                         "is_warmup": [True, False, False, False, False]})


def test_hand_calculated_targets_and_actual_bar_gap():
    result = close_targets(bars(), [1, 2])
    assert result.raw_change_h1.tolist()[:4] == [10, -11, 0, 9]
    np.testing.assert_allclose(result.return_pct_h1[:4], [10, -10, 0, 100 * 9 / 99], atol=1e-12)
    assert result.raw_change_h2.iloc[0] == -1
    assert result.return_pct_h2.iloc[0] == pytest.approx(-1)
    assert result.endpoint_time_h2.iloc[1] == 1000
    assert result.return_pct_h2.tail(2).isna().all()
    assert result.direction_h1.iloc[2] == 0


@pytest.mark.parametrize("horizons", [[], [0], [-1], [1.5], [True], [1, 1]])
def test_invalid_horizons_rejected(horizons):
    with pytest.raises(ValueError):
        close_targets(bars(), horizons)


def test_invalid_prices_remain_missing_not_infinite():
    frame = bars()
    frame["close"] = [100, 0, np.inf, -1, np.nan]
    result = close_targets(frame, [1])
    assert result.return_pct_h1.isna().all()
    assert result.direction_h1.isna().all()


def test_eligibility_counts_preserve_zero_and_flat():
    frame, summary = analysis_summary(bars(), [1])
    result = summary["1"]
    assert result["n_eligible"] == 2  # row 1 and row 3
    assert result["n_missing_buffer"] == 1
    assert result["n_missing_endpoint_or_price"] == 1
    assert result["n_warmup"] == 1
    assert result["up"] == result["down"] == 1
    assert frame.eligible_h1.tolist() == [False, True, False, True, False]


def test_future_mutation_affects_only_labels_with_changed_endpoint():
    original = bars()
    changed = original.copy()
    changed.loc[4, "close"] = 10000.
    before, after = close_targets(original, [1, 2]), close_targets(changed, [1, 2])
    pd.testing.assert_series_equal(before.return_pct_h1[:3], after.return_pct_h1[:3])
    pd.testing.assert_series_equal(before.return_pct_h2[:2], after.return_pct_h2[:2])
    pd.testing.assert_series_equal(original.buffer_0, changed.buffer_0)


def test_negative_prices_preserve_specified_arithmetic_and_overflow_is_missing():
    frame = bars()
    frame["close"] = [-100., -90., 1e-310, 1e308, -1e308]
    result = close_targets(frame, [1, 10**30])
    assert result.return_pct_h1.iloc[0] == pytest.approx(-10)
    assert result.direction_h1.iloc[0] == 1
    assert pd.isna(result.return_pct_h1.iloc[2])
    assert pd.isna(result.raw_change_h1.iloc[3])
    assert result.direction_h1.iloc[3] == -1
    assert result[f"return_pct_h{10**30}"].isna().all()


def test_known_causal_fixture_relation(bundle):
    dataset = load_bundle(bundle)
    result = close_targets(dataset.bars, [1])
    valid = dataset.bars.buffer_0.notna() & result.return_pct_h1.notna()
    np.testing.assert_allclose(result.loc[valid, "return_pct_h1"],
                               0.1 * dataset.bars.loc[valid, "buffer_0"], atol=1e-12)
