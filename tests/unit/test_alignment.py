from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from indicator_lab.alignment import AlignmentPolicy,align_datasets,AlignmentCancelled
from indicator_lab.storage import load_bundle


def pair(factory,*,values=(10.,20.,30.),**source_options):
    price=load_bundle(factory('price',np.arange(12)*3600+100,np.arange(12.),configured=False))
    source=load_bundle(factory('source',[100,14500,28900],values,timeframe='H4',**source_options))
    return price,source


def test_hand_reference_never_uses_the_still_forming_higher_candle(native_time_bundle):
    price,source=pair(native_time_bundle)
    result=align_datasets(price,source,AlignmentPolicy())
    expected=[np.nan]*3+[10.]*4+[20.]*4+[30.]
    np.testing.assert_allclose(result.bars.buffer_0,expected,equal_nan=True)
    assert result.bars.buffer_0_source_timestamp.iloc[3]==100
    assert result.bars.buffer_0_source_close_timestamp.iloc[3]==14500
    assert result.bars.buffer_0_availability_timestamp.iloc[3]==14500
    assert result.configuration_id==source.configuration_id
    assert result.manifest['timeframe']=='H1' and result.manifest['source_timeframe']=='H4'
    pd.testing.assert_frame_equal(result.bars[price.bars.columns[:9]],price.bars.iloc[:,:9])
    assert result.diagnostics['alignment_status_counts']=={'available':9,'before_source_available':3}


def test_source_future_mutation_cannot_change_earlier_decisions(native_time_bundle):
    price,source=pair(native_time_bundle)
    before=align_datasets(price,source,AlignmentPolicy())
    source.bars.loc[1:,'buffer_0']=99999.
    after=align_datasets(price,source,AlignmentPolicy())
    pd.testing.assert_frame_equal(before.bars.iloc[:7],after.bars.iloc[:7])


def test_new_source_missing_value_does_not_fall_back_to_old_valid_value(native_time_bundle):
    price,source=pair(native_time_bundle,values=(10.,np.nan,30.))
    result=align_datasets(price,source,AlignmentPolicy())
    assert result.bars.buffer_0.iloc[7:11].isna().all()
    assert result.bars.buffer_0.iloc[6]==10 and result.bars.buffer_0.iloc[11]==30


def test_valid_zero_and_custom_sentinel_are_preserved_raw(native_time_bundle):
    price,source=pair(native_time_bundle,values=(0.,-999.,30.),sentinels=(-999.,))
    raw=source.bars.copy(deep=True)
    result=align_datasets(price,source,AlignmentPolicy())
    assert result.bars.buffer_0.iloc[3:7].eq(0).all()
    assert result.bars.buffer_0.iloc[7:11].eq(-999).all()
    assert result.feature_frame().buffer_0.iloc[7:11].isna().all()
    assert result.buffer_columns==['buffer_0']
    pd.testing.assert_frame_equal(source.bars,raw)


def test_publication_delay_counts_source_bars_and_is_not_applied_twice(native_time_bundle):
    price,source=pair(native_time_bundle,lag=2)
    result=align_datasets(price,source,AlignmentPolicy())
    assert result.bars.buffer_0.iloc[:-1].isna().all() and result.bars.buffer_0.iloc[-1]==10
    assert result.feature_frame().buffer_0.iloc[-1]==10
    assert result.bars.buffer_0_source_timestamp.iloc[-1]==100
    assert result.bars.buffer_0_availability_timestamp.iloc[-1]==43300


def test_source_warmup_is_retained_on_target_rows(native_time_bundle):
    price,source=pair(native_time_bundle,warmup=1)
    result=align_datasets(price,source,AlignmentPolicy())
    assert result.bars.is_warmup.iloc[3:7].all() and not result.bars.is_warmup.iloc[7:].any()
    assert result.diagnostics['indicator_warmup_rows']==4


def test_delayed_source_warmup_does_not_become_eligible_after_publication(native_time_bundle):
    price,source=pair(native_time_bundle,warmup=1,lag=2)
    result=align_datasets(price,source,AlignmentPolicy())
    assert result.bars.buffer_0.iloc[-1]==10 and result.bars.is_warmup.iloc[-1]


def test_exact_publication_only_policy_and_maximum_age(native_time_bundle):
    price,source=pair(native_time_bundle)
    exact=align_datasets(price,source,AlignmentPolicy('at_close_only'))
    assert exact.bars.buffer_0.dropna().tolist()==[10,20,30]
    assert exact.bars.buffer_0.dropna().index.tolist()==[3,7,11]
    bounded=align_datasets(price,source,AlignmentPolicy(max_age_seconds=3600))
    assert bounded.diagnostics['alignment_status_counts']['stale']==4
    assert bounded.bars.buffer_0.iloc[4]==10 and pd.isna(bounded.bars.buffer_0.iloc[5])
    assert bounded.dataset_id!=exact.dataset_id


def test_query_snapshot_coverage_is_explicit_and_never_extrapolates_future(native_time_bundle):
    price=load_bundle(native_time_bundle('price',np.arange(13)*3600+100,np.arange(13.),configured=False))
    source=load_bundle(native_time_bundle('source',[100,14500,28900],[10,20,30],timeframe='H4',snapshot=50000))
    result=align_datasets(price,source,AlignmentPolicy())
    assert result.bars.alignment_status.iloc[-1]=='outside_source_coverage'
    assert pd.isna(result.bars.buffer_0.iloc[-1])
    with pytest.raises(ValueError,match='coverage'):align_datasets(price,source,AlignmentPolicy(outside_coverage='error'))
    # An explicit query covering the still-forming interval permits holding the
    # most recently closed value, while the forming value itself is absent.
    source.manifest['provenance']['requested_stop']=46900
    covered=align_datasets(price,source,AlignmentPolicy())
    assert covered.bars.buffer_0.iloc[-1]==30 and covered.diagnostics['source_coverage_end']==46900


def test_finer_source_uses_last_closed_observation_without_aggregation(native_time_bundle):
    price=load_bundle(native_time_bundle('price',np.arange(4)*3600+100,np.arange(4.),configured=False))
    source=load_bundle(native_time_bundle('source',np.arange(16)*900+100,np.arange(16.),timeframe='M15'))
    result=align_datasets(price,source,AlignmentPolicy())
    assert result.bars.buffer_0.tolist()==[3,7,11,15]


@pytest.mark.parametrize('field,value',[('source_id','other-feed'),('symbol','GBPUSD'),('clock_semantics','other-clock'),('synthetic',False)])
def test_unrelated_sources_are_rejected(native_time_bundle,field,value):
    price,source=pair(native_time_bundle)
    source.manifest[field]=value
    with pytest.raises(ValueError,match='share exact'):align_datasets(price,source,AlignmentPolicy())


@pytest.mark.parametrize('options',[{'max_age_seconds':True},{'max_age_seconds':-1},{'max_age_seconds':1.2},
    {'holding':'current_forming'},{'missing_value_policy':'fill_old_valid'},{'schema_version':True},{'outside_coverage':'extrapolate'}])
def test_unsupported_alignment_policies_are_rejected(options):
    with pytest.raises(ValueError):AlignmentPolicy(**options)


def test_alignment_budget_and_cancellation_are_explicit(native_time_bundle):
    price,source=pair(native_time_bundle)
    with pytest.raises(ValueError,match='budget'):align_datasets(price,source,AlignmentPolicy(),max_cells=1)
    with pytest.raises(AlignmentCancelled):align_datasets(price,source,AlignmentPolicy(),cancelled=lambda:True)
    with pytest.raises(ValueError,match='configured'):align_datasets(source,price,AlignmentPolicy())


def test_legacy_extra_fields_cannot_masquerade_as_a_configured_source(native_time_bundle):
    price,source=pair(native_time_bundle)
    price.manifest['indicator']['buffers']=source.manifest['indicator']['buffers']
    price.manifest['indicator']['configuration_id']=source.configuration_id
    assert price.buffer_definitions==()
    with pytest.raises(ValueError,match='configured'):align_datasets(source,price,AlignmentPolicy())
