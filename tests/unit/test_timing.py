from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from indicator_lab.configurations import BufferDefinition
from indicator_lab.timing import NATIVE_TIMING_CONTRACT, causal_buffer_view, validate_native_timing


@pytest.mark.parametrize('shift,lag', [(100001,0),(-100001,0),(0,-1),(0,100001),(True,0),(0,False),(1.5,0),(0,1.5)])
def test_offsets_have_exact_bounded_integer_types(shift,lag):
    with pytest.raises(ValueError):BufferDefinition('a'*64,0,plot_shift=shift,availability_lag_bars=lag)


def test_publication_delay_counts_actual_bars_across_gaps_and_keeps_raw_values():
    # A deliberate weekend-sized gap; the delay is two observations, not seconds.
    bars=pd.DataFrame({'bar_open_timestamp':[100,200,30000,30100],
                       'decision_timestamp':[200,30000,30100,30200],
                       'buffer_0':[0.,-999.,10.,20.]})
    raw=bars.copy(deep=True)
    definition=BufferDefinition('a'*64,0,sentinels=(-999.,),availability_lag_bars=2)
    derived=causal_buffer_view(bars,(definition,))
    np.testing.assert_allclose(derived.buffer_0,[np.nan,np.nan,0.,np.nan],equal_nan=True)
    np.testing.assert_allclose(derived.buffer_0_source_timestamp,[np.nan,np.nan,100,200],equal_nan=True)
    np.testing.assert_allclose(derived.buffer_0_availability_timestamp,[np.nan,np.nan,30100,30200],equal_nan=True)
    pd.testing.assert_frame_equal(bars,raw)


@pytest.mark.parametrize('shift',[-5,0,5])
def test_display_shift_is_not_applied_twice_to_calculation_bar_values(shift):
    bars=pd.DataFrame({'bar_open_timestamp':[1,2,3], 'decision_timestamp':[2,3,4], 'buffer_0':[10.,20.,30.]})
    definition=BufferDefinition('a'*64,0,plot_shift=shift)
    pd.testing.assert_frame_equal(causal_buffer_view(bars,(definition,)),bars)


def test_delay_longer_than_extraction_does_not_invent_pre_range_history():
    bars=pd.DataFrame({'bar_open_timestamp':[1,2,3], 'decision_timestamp':[2,3,4], 'buffer_0':[10.,20.,30.]})
    definition=BufferDefinition('a'*64,0,availability_lag_bars=100)
    derived=causal_buffer_view(bars,(definition,))
    assert derived.buffer_0.isna().all() and derived.buffer_0_source_timestamp.isna().all()


def test_publication_delay_is_invariant_to_future_value_mutation():
    bars=pd.DataFrame({'bar_open_timestamp':np.arange(20)+1, 'decision_timestamp':np.arange(20)+2, 'buffer_0':np.arange(20.)})
    definition=BufferDefinition('a'*64,0,availability_lag_bars=3)
    before=causal_buffer_view(bars,(definition,))
    bars.loc[15:,'buffer_0']=99999.
    pd.testing.assert_frame_equal(before.iloc[:15],causal_buffer_view(bars,(definition,)).iloc[:15])


def test_delayed_warmup_values_remain_excluded_after_the_raw_warmup_boundary():
    bars=pd.DataFrame({'bar_open_timestamp':[1,2,3,4], 'decision_timestamp':[2,3,4,5],
                       'buffer_0':[10.,20.,30.,40.], 'is_warmup':[True,False,False,False]})
    definition=BufferDefinition('a'*64,0,availability_lag_bars=2)
    result=causal_buffer_view(bars,(definition,))
    assert result.is_warmup.tolist()==[True,False,True,False]
    assert result.buffer_0.iloc[2]==10. and result.is_warmup.iloc[2]


@pytest.mark.parametrize('declared',[None,{}, {'schema_version':99}, {**NATIVE_TIMING_CONTRACT,'schema_version':True},
                                    {**NATIVE_TIMING_CONTRACT,'raw_buffer_indexing':'plot_bar'}])
def test_nonzero_timing_requires_exact_native_contract(declared):
    definition=BufferDefinition('a'*64,0,plot_shift=-3,availability_lag_bars=2)
    with pytest.raises(ValueError):validate_native_timing((definition,),{'buffer_alignment':declared})
    validate_native_timing((definition,),{'buffer_alignment':dict(NATIVE_TIMING_CONTRACT)})
    validate_native_timing((replace(definition,plot_shift=0,availability_lag_bars=0),),{})
