import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def reference():
    path = Path(__file__).resolve().parents[2] / "scripts" / "validate_waddah_pilot.py"
    spec = importlib.util.spec_from_file_location("waddah_reference_tests", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.independent_buffers


def test_population_bands_on_hand_calculated_linear_prices(reference):
    result = reference(pd.Series(np.arange(1., 21.)))
    assert result.signal_line.iloc[-1] == pytest.approx(-4 * np.sqrt((20**2 - 1) / 12))
    assert result.signal_line.iloc[:19].isna().all()


@pytest.mark.parametrize("final_price,magnitude,color", [
    (2., 6000 / 861, 1),
    (.5, 3000 / 861, 2),
])
def test_hand_calculated_ema_step_keeps_magnitude_negative_and_color_separate(
        reference, final_price, magnitude, color):
    result = reference(pd.Series([1.] * 40 + [final_price]))
    assert result.negative_trend_magnitude.iloc[-1] == pytest.approx(-magnitude)
    assert result.color_index.iloc[-1] == color


def test_flat_macd_does_not_invent_a_neutral_color(reference):
    result = reference(pd.Series([1.] * 50))
    assert (result.signal_line.iloc[19:] == 0).all()
    assert (result.negative_trend_magnitude.iloc[1:] == 0).all()
    assert result.color_index.isna().all()


def test_later_price_mutation_does_not_change_earlier_reference_values(reference):
    prices = pd.Series(np.linspace(1., 2., 100))
    before = reference(prices)
    prices.iloc[80:] = 100.
    after = reference(prices)
    pd.testing.assert_frame_equal(before.iloc[:80], after.iloc[:80])
