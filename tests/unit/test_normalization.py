import numpy as np
import pandas as pd
import pytest
from indicator_lab.normalization import (METHODS,NormalizationSpec,BinningSpec,fit_normalization,
    normalize_feature,fit_bins,assign_bins)


def frame(n=12):
    close=pd.Series(np.arange(n,dtype=float)+10)
    return pd.DataFrame({'bar_open_timestamp':np.arange(n)+100,'close':close,'high':close+1,'low':close-1,'is_warmup':False})


@pytest.mark.parametrize('method',METHODS)
def test_future_mutation_never_refits_discovery_or_changes_earlier_values(method):
    bars=frame();values=pd.Series(np.arange(len(bars),dtype=float)%3)
    spec=NormalizationSpec(method,3,3)
    fit=fit_normalization(bars,values,spec,6);before=normalize_feature(bars,values,fit)
    changed=values.copy();changed.iloc[9:]=999
    new_bars=bars.copy();new_bars.loc[9:,'close']=999;new_bars.loc[9:,'high']=1000;new_bars.loc[9:,'low']=998
    repeated=fit_normalization(new_bars,changed,spec,6)
    assert fit.fit_id==repeated.fit_id
    after=normalize_feature(new_bars,changed,repeated)
    pd.testing.assert_frame_equal(before.iloc[:9],after.iloc[:9])


def test_rolling_values_zero_variance_missingness_and_midrank():
    bars=frame(6);values=pd.Series([1.,2.,2.,np.nan,2.,2.])
    spec=NormalizationSpec('rolling_percentile',3,2);fit=fit_normalization(bars,values,spec,3)
    normalized=normalize_feature(bars,values,fit).iloc[:,0]
    assert normalized.iloc[2]==pytest.approx(2/3) and np.isnan(normalized.iloc[3])
    const=pd.Series(np.ones(6))
    for policy in ['missing','zero']:
        spec=NormalizationSpec('rolling_zscore',3,3,zero_variance=policy)
        result=normalize_feature(bars,const,fit_normalization(bars,const,spec,3)).iloc[:,0]
        assert result.iloc[:2].isna().all()
        assert result.iloc[2:].isna().all() if policy=='missing' else result.iloc[2:].eq(0).all()


def test_fitted_range_and_categories_use_discovery_only_without_clipping():
    bars=frame(6);values=pd.Series([0.,1.,0.,2.,np.nan,0.])
    spec=NormalizationSpec('discovery_minmax');fit=fit_normalization(bars,values,spec,3)
    result=normalize_feature(bars,values,fit).iloc[:,0]
    assert result.iloc[3]==2 and pd.isna(result.iloc[4])
    spec=NormalizationSpec('discrete_one_hot');fit=fit_normalization(bars,values,spec,3)
    result=normalize_feature(bars,values,fit)
    assert list(result.columns)==['category_0','category_1']
    assert result.iloc[3:5].isna().all().all() and result.category_0.iloc[0]==1


def test_atr_is_a_causal_feature_denominator_and_does_not_scale_targets():
    bars=frame(5);bars['close']=[10,12,15,16,17];bars['high']=[11,13,16,17,18];bars['low']=[9,11,14,15,16]
    values=pd.Series([2.]*5);spec=NormalizationSpec('atr_scale',2,2)
    result=normalize_feature(bars,values,fit_normalization(bars,values,spec,3)).iloc[:,0]
    assert result.iloc[:2].isna().all() and result.iloc[2]==pytest.approx(2/3.5)
    bars.loc[3,'low']=0
    result=normalize_feature(bars,values,fit_normalization(bars,values,spec,3)).iloc[:,0]
    assert pd.isna(result.iloc[3])


def test_bin_ties_empty_intervals_boundaries_and_overflow_are_preserved():
    bars=frame(8);values=pd.Series([0.,1.,1.,2.,-1.,3.,np.nan,.5])
    fit=fit_bins(bars,values,BinningSpec('manual',boundaries=(0.,1.,1.,2.)),4)
    assigned=assign_bins(values,fit)
    assert assigned.iloc[:6].tolist()==[0,2,2,2,-1,3] and pd.isna(assigned.iloc[6])
    constant=pd.Series([1.]*8);fit=fit_bins(bars,constant,BinningSpec('quantile',4),4)
    assert fit.edges==(1.,)*5 and assign_bins(constant,fit).eq(3).all()
    changed=values.copy();changed.iloc[4:]=10000
    original=fit_bins(bars,values,BinningSpec(),4);updated=fit_bins(bars,changed,BinningSpec(),4)
    assert original.fit_id==updated.fit_id
    assert fit_bins(bars,values,BinningSpec('fixed_width',2),4).edges==(0.,1.,2.)
    with pytest.raises(ValueError):fit_bins(bars,values,BinningSpec(),8)
