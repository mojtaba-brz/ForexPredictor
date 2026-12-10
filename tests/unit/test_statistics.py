import numpy as np
import pandas as pd
import pytest
from scipy import stats
from statsmodels.stats.proportion import proportion_confint
from statsmodels.stats.multitest import multipletests
from statsmodels.regression.linear_model import OLS
from statsmodels.stats.sandwich_covariance import cov_hac
from arch.bootstrap import MovingBlockBootstrap

from indicator_lab.statistics import (InferenceSample,ReliabilitySpec,statistic_vector,influence,wilson_interval,
    hac_interval,ordinary_mean_reference,adjust_family,analyse_samples)


def sample(n=160):
    rng=np.random.default_rng(42);y=rng.normal(size=n);x=.2*y+rng.normal(size=n)
    eligible=np.ones(n,dtype=bool);eligible[::13]=False;condition=np.arange(n)%3!=0
    frame=pd.DataFrame({'decision_timestamp':1000+np.arange(n)*60,'outcome':y,'direction':np.sign(y),'feature':x,
        'eligible':eligible,'condition':condition})
    return InferenceSample.from_frame(frame,{'cohort_id':'explicit-synthetic','horizon':1,'group':'Condition'})


@pytest.mark.parametrize('successes,count',[(0,0),(0,10),(10,10),(4,10),(1,1)])
def test_wilson_exact_reference_and_empty(successes,count):
    for confidence in [.9,.95,.99]:
        actual=wilson_interval(successes,count,confidence)
        if count:np.testing.assert_allclose(actual,proportion_confint(successes,count,alpha=1-confidence,method='wilson'),atol=1e-15,rtol=0)
        else:assert actual==(None,None)


def test_full_grid_ratio_influence_hac_matches_direct_bartlett_and_library():
    data=sample();y=data.outcome;base=data.eligible;selected=base&data.condition;n=len(y)
    ms=y[selected].mean();mb=y[base].mean()
    expected=np.where(selected,y-ms,0)*n/selected.sum()-np.where(base,y-mb,0)*n/base.sum()
    phi,reason=influence(data,'mean_excess_return_pct');assert reason is None
    np.testing.assert_allclose(phi,expected,atol=1e-14,rtol=0)
    assert np.abs(phi.mean())<1e-14 and np.all(phi[~base]==0)
    point=ms-mb;lag=8;actual=hac_interval(point,phi,lag,null=0)
    reference=cov_hac(OLS(phi,np.ones((n,1))).fit(),nlags=lag,use_correction=True)[0,0]
    centered=phi-phi.mean();total=np.dot(centered,centered)
    for j in range(1,lag+1):total+=2*(1-j/(lag+1))*np.dot(centered[j:],centered[:-j])
    manual=total/n**2*n/(n-1)
    assert actual['standard_error']==pytest.approx(np.sqrt(reference))
    assert reference==pytest.approx(manual)
    assert actual['p_value']==pytest.approx(2*stats.norm.sf(abs(point/np.sqrt(manual))))
    compressed=hac_interval(point,phi[base],lag,null=0)
    assert not np.isclose(actual['standard_error'],compressed['standard_error'])
    # Probability lift uses correlated conditional and baseline masks, not independent proportions.
    up=(data.direction==1).astype(float);ps=up[selected].mean();pb=up[base].mean()
    expected=100*(np.where(selected,up-ps,0)*n/selected.sum()-np.where(base,up-pb,0)*n/base.sum())
    np.testing.assert_allclose(influence(data,'lift_up_pp')[0],expected,atol=1e-12,rtol=0)


def test_ordinary_t_and_predeclared_correction_padding_match_references():
    values=np.array([1.,2.,-1.,4.,5.]);actual=ordinary_mean_reference(values,.99)
    assert actual['p_value']==pytest.approx(stats.ttest_1samp(values,0).pvalue)
    se=stats.sem(values);critical=stats.t.ppf(.995,len(values)-1)
    np.testing.assert_allclose([actual['low'],actual['high']],[values.mean()-critical*se,values.mean()+critical*se])
    assert ordinary_mean_reference([1.,1.])['low'] is None
    for method in ['holm','fdr_bh','fdr_by']:
        actual,counts=adjust_family([.01,.04,.03,None],method)
        expected=multipletests([.01,.04,.03,1],method=method)[1]
        np.testing.assert_allclose(actual[:3],expected[:3]);assert np.isnan(actual[3])
        assert counts['planned']==4 and counts['valid']==3 and counts['excluded']==1


def test_joint_block_draws_and_percentile_intervals_match_arch_and_manual_generator():
    data=sample();spec=ReliabilitySpec(minimum_support=5,minimum_blocks=3,hac_lags=4,block_lengths=(8,16),replicates=199)
    result=analyse_samples([data],spec);row=result['summary'].query('metric=="mean_excess_return_pct"').iloc[0]
    reference=MovingBlockBootstrap(8,np.arange(len(data.timestamps)),seed=spec.seed)
    expected=[];rng=np.random.default_rng(spec.seed);n=len(data.timestamps)
    for b in range(spec.replicates):
        indices=reference.update_indices();manual=(rng.integers(n-8+1,size=int(np.ceil(n/8)))[:,None]+np.arange(8)).reshape(-1)[:n]
        np.testing.assert_array_equal(indices,manual)
        y=data.outcome[indices];base=data.eligible[indices];selected=base&data.condition[indices]
        expected.append(y[selected].mean()-y[base].mean())
    actual=result['draws'].query('block_length==8')[row.trial_id]
    np.testing.assert_allclose(actual,expected,atol=1e-14,rtol=0)
    ci=result['intervals'].query('metric=="mean_excess_return_pct" and block_length==8').iloc[0]
    np.testing.assert_allclose([ci.low,ci.high],np.quantile(expected,[.025,.975]),atol=1e-14,rtol=0)
    repeat=analyse_samples([data],spec)
    pd.testing.assert_frame_equal(repeat['draws'],result['draws']);assert repeat['metadata']['bootstrap']==result['metadata']['bootstrap']


def test_degenerate_missing_small_blocks_and_invalid_masks_are_explicit():
    data=sample();frame=data.to_frame();frame.outcome=1.;frame.direction=1.;frame.feature=0.
    constant=InferenceSample.from_frame(frame,data.definition)
    result=analyse_samples([constant],ReliabilitySpec(minimum_support=5,minimum_blocks=3,replicates=99,block_lengths=(8,)))
    p=result['intervals'].query('metric=="p_up"');assert p.query('method.str.startswith("Wilson")').low.notna().all()
    assert p.query('method.str.startswith("HAC")').low.isna().all()
    assert p.query('method=="Moving-block percentile"').low.isna().all()
    assert result['summary'].query('metric=="correlation"').estimate.isna().all()
    sparse=analyse_samples([data],ReliabilitySpec(block_lengths=(100,),replicates=99))
    assert sparse['metadata']['bootstrap'][0]['executed_replicates']==0
    assert sparse['intervals'].query('method=="Moving-block percentile"').low.isna().all()
    frame.eligible=frame.eligible.astype(int)
    with pytest.raises(ValueError,match='boolean masks'):InferenceSample.from_frame(frame,data.definition)
    with pytest.raises(RuntimeError,match='cancelled'):analyse_samples([data],cancelled=lambda:True)


def test_pearson_influence_matches_numeric_delta_and_cross_sample_draws_are_joint():
    data=sample();mask=data.eligible&data.condition;x=data.feature;y=data.outcome
    moments=np.column_stack([mask,np.where(mask,x,0),np.where(mask,y,0),np.where(mask,x*x,0),np.where(mask,y*y,0),np.where(mask,x*y,0)])
    mean=moments.mean(axis=0)
    def correlation(m):
        q,mx,my,mxx,myy,mxy=m
        return (mxy/q-mx*my/q**2)/np.sqrt((mxx/q-(mx/q)**2)*(myy/q-(my/q)**2))
    step=1e-6;gradient=np.array([(correlation(mean+np.eye(6)[i]*step)-correlation(mean-np.eye(6)[i]*step))/(2*step) for i in range(6)])
    expected=(moments-mean)@gradient
    np.testing.assert_allclose(influence(data,'correlation')[0],expected,atol=1e-8,rtol=0)
    other=data.to_frame();other.condition=~other.condition
    second=InferenceSample.from_frame(other,{**data.definition,'group':'Other condition'})
    result=analyse_samples([data,second],ReliabilitySpec(minimum_support=5,minimum_blocks=3,block_lengths=(8,),replicates=99))
    columns=result['summary'].query('metric=="baseline_mean_return_pct"').trial_id.tolist()
    np.testing.assert_array_equal(result['draws'][columns[0]],result['draws'][columns[1]])
    all_rows=data.to_frame();all_rows.condition=True
    identity=InferenceSample.from_frame(all_rows,{**data.definition,'group':'All'})
    for metric in ['lift_up_pp','relative_lift_up','mean_excess_return_pct']:
        scores,reason=influence(identity,metric);assert np.all(scores==0) and 'no nontrivial contrast' in reason
