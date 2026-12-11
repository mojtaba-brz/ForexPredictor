from dataclasses import replace
import hashlib

import numpy as np
import pandas as pd
import pytest
from scipy import stats
from statsmodels.stats.multitest import multipletests

from indicator_lab.comparison_inference import (ContrastSample,METRICS,prepare_contrasts,contrast_value,
    contrast_influence,analyse_contrasts,contrast_plan,contrast_family_plan)
from indicator_lab.statistics import ReliabilitySpec,ordinary_paired_reference
from indicator_lab.comparison import ComparisonSelection,ComparisonSpec,comparison_results
from indicator_lab.signals import SignalDefinition
from indicator_lab.features import compile_expression
from indicator_lab.storage import load_bundle,Dataset


def sample(horizon=1,cohort='explicit-synthetic-cohort'):
    rng=np.random.default_rng(814);n=240
    y=rng.normal(.02,.2,n);y[1:]+=.5*y[:-1]
    a=rng.random(n)>.35;b=rng.random(n)>.45;base=np.ones(n,dtype=bool);base[60:65]=False
    prediction=base&a&b;event=prediction.copy();event[20:23]=False
    frame=pd.DataFrame({'decision_timestamp':10000+np.arange(n)*3600,'outcome':y,'direction':np.sign(y),
        'correct_selection':rng.integers(0,2,n).astype(float),'correct_reference':rng.integers(0,2,n).astype(float),
        'event_selection':y*rng.choice([-1,1],n),'event_reference':y*rng.choice([-1,1],n),
        'base':base,'condition_selection':a,'condition_reference':b,'paired_prediction':prediction,'paired_event':event})
    return ContrastSample.from_frame(frame,{'cohort_id':cohort,'selection_id':'synthetic-a','reference_id':'synthetic-b','horizon':horizon,'group':'A minus B'})


def arrays(s):return {key:s.frame[key].to_numpy() for key in s.frame if key!='decision_timestamp'}


def test_joint_conditional_and_paired_influences_match_hand_moments_and_delta():
    s=sample();data=arrays(s);n=len(s.frame);base=data['base'];a=base&data['condition_selection'];b=base&data['condition_reference'];y=data['outcome']
    delta=data['correct_selection']-data['correct_reference'];event=data['event_selection']-data['event_reference']
    expected=[y[a].mean()-y[b].mean(),100*((y[a]>0).mean()-(y[b]>0).mean()),100*delta[data['paired_prediction']].mean(),event[data['paired_event']].mean()]
    for metric,point in zip(METRICS,expected):assert contrast_value(data,metric)==pytest.approx(point)
    def phi(v,mask):return n*mask*(v-v[mask].mean())/mask.sum()
    influences=[phi(y,a)-phi(y,b),100*(phi((y>0).astype(float),a)-phi((y>0).astype(float),b)),
        100*phi(delta,data['paired_prediction']),phi(event,data['paired_event'])]
    for metric,expected_phi in zip(METRICS,influences):
        actual,reason=contrast_influence(data,metric);assert reason is None
        np.testing.assert_allclose(actual,expected_phi,atol=1e-13)
        assert actual.mean()==pytest.approx(0,abs=1e-12)
    # Numerical weighted ratio derivative validates shared-observation covariance.
    index=10;epsilon=1e-6;weights=np.ones(n);weights[index]+=epsilon
    statistic=lambda w:np.sum(w*a*y)/np.sum(w*a)-np.sum(w*b*y)/np.sum(w*b)
    assert (statistic(weights)-statistic(np.ones(n)))/epsilon==pytest.approx(influences[0][index]/n,abs=1e-8)
    # The sample owns immutable arrays; mutating a returned frame cannot change its identity.
    identity=s.sample_id;view=s.frame;view.loc[0,'outcome']=999
    assert s.sample_id==identity and not s.numeric.flags.writeable


def test_joint_bootstrap_and_hac_match_independent_manual_references():
    from statsmodels.regression.linear_model import OLS
    from statsmodels.stats.sandwich_covariance import cov_hac
    samples=[sample(),sample(3)];spec=ReliabilitySpec(minimum_support=10,minimum_blocks=3,hac_lags=4,block_lengths=(6,12),replicates=199,seed=91)
    output=analyse_contrasts(samples,spec);summary=output['summary'];intervals=output['intervals']
    for s in samples:
        data=arrays(s)
        for metric in METRICS:
            row=summary.loc[lambda x:x.sample_id.eq(s.sample_id)&x.metric.eq(metric)].iloc[0]
            phi,reason=contrast_influence(data,metric);assert reason is None
            variance=float(cov_hac(OLS(phi,np.ones((len(phi),1))).fit(),nlags=4,use_correction=True)[0,0]);se=np.sqrt(variance)
            assert row.raw_p==pytest.approx(2*stats.norm.sf(abs(row.estimate/se)))
            # Direct Bartlett sum, independent of statsmodels' implementation.
            centered=phi-phi.mean();n=len(phi);meat=np.dot(centered,centered)
            for lag in range(1,5):meat+=2*(1-lag/5)*np.dot(centered[lag:],centered[:-lag])
            assert variance==pytest.approx(meat/n**2*n/(n-1))
    for length in spec.block_lengths:
        # Manual nonwrapping block starts, independent of arch's update_indices.
        rng=np.random.default_rng(spec.seed);n=len(samples[0].frame);indices_hash=hashlib.sha256();expected={row.trial_id:[] for row in summary.itertuples()}
        for _ in range(spec.replicates):
            starts=rng.integers(n-length+1,size=int(np.ceil(n/length)))
            indices=(starts[:,None]+np.arange(length)).reshape(-1)[:n];indices_hash.update(indices.astype('<i8').tobytes())
            for s in samples:
                data={key:value[indices] for key,value in arrays(s).items()}
                for row in summary.loc[lambda x:x.sample_id.eq(s.sample_id)].itertuples():expected[row.trial_id].append(contrast_value(data,row.metric))
        for row in summary.itertuples():
            actual=output['draws'].loc[lambda x:x.block_length.eq(length),row.trial_id].to_numpy()
            np.testing.assert_allclose(actual,expected[row.trial_id],atol=1e-12)
            ci=intervals.loc[lambda x:x.trial_id.eq(row.trial_id)&x.block_length.eq(length)].iloc[0]
            np.testing.assert_allclose([ci.low,ci.high],np.quantile(expected[row.trial_id],[.025,.975]),atol=1e-12)
        assert next(row for row in output['metadata']['bootstrap'] if row['block_length']==length)['index_sha256']==indices_hash.hexdigest()
    raw=summary.raw_p.to_numpy();np.testing.assert_allclose(summary.adjusted_p,multipletests(raw,method='fdr_by')[1])
    assert output['metadata']['family']['family_id']==contrast_family_plan(contrast_plan(samples),spec)['family_id']
    again=analyse_contrasts(samples,spec)
    pd.testing.assert_frame_equal(output['draws'],again['draws'])


@pytest.mark.parametrize('confidence',[.9,.95,.99])
def test_paired_t_reference_matches_scipy(confidence):
    a=np.array([.1,.3,-.4,.8,.2,.1]);b=np.array([.2,.1,-.2,.4,.1,.3])
    reference=stats.ttest_rel(a,b);ci=reference.confidence_interval(confidence)
    result=ordinary_paired_reference(a,b,confidence)
    assert result['p_value']==pytest.approx(reference.pvalue)
    np.testing.assert_allclose([result['low'],result['high']],[ci.low,ci.high])
    assert ordinary_paired_reference(a,a,confidence)['reason']=='Degenerate paired differences'
    assert ordinary_paired_reference([],[],confidence)['low'] is None
    with pytest.raises(ValueError):ordinary_paired_reference(a,b[:-1],confidence)


def test_comparison_adapter_preserves_points_warmup_scope_and_internal_holes(bundle):
    data=load_bundle(bundle)
    a=ComparisonSelection(data,'Long conditions',signal=SignalDefinition.from_expressions(data.configuration_id,compile_expression('buffer_0>0'),compile_expression('buffer_0<0')),group='Long')
    b=ComparisonSelection(data,'Always long',signal=SignalDefinition.from_expressions(data.configuration_id,compile_expression('True'),compile_expression('False')))
    result=comparison_results([a,b],[1,3],ComparisonSpec(minimum_support=2))
    prepared=prepare_contrasts(result)
    for s in prepared:
        point=result['pairs'].loc[lambda x:x.horizon.eq(s.definition['horizon'])].iloc[0]
        for metric in METRICS:
            actual=contrast_value(arrays(s),metric)
            if pd.isna(point[metric]):assert not np.isfinite(actual)
            else:assert actual==pytest.approx(point[metric])
        assert len(s.frame)==len(data.bars)-int(data.feature_frame().is_warmup.sum())
        assert (~s.frame.paired_prediction).any() # no event compression
    stop=int(data.bars.decision_timestamp.iloc[23]);split=int(data.bars.decision_timestamp.iloc[15])
    bounded=comparison_results([a,b],[3],ComparisonSpec(scope='discovery',split_timestamp=split,stop_timestamp=stop,minimum_support=2))
    assert prepare_contrasts(bounded)[0].frame.decision_timestamp.max()<=split
    bars=data.bars.drop(index=12).reset_index(drop=True);subset=Dataset(bars,data.manifest,data.diagnostics,'explicit-missing-market-row')
    c=ComparisonSelection(subset,'Missing row buffer')
    extended=comparison_results([a,b,c],[1],ComparisonSpec(minimum_support=2))
    for s in prepare_contrasts(extended):
        assert int(data.bars.decision_timestamp.iloc[12]) in s.timestamps
    with pytest.raises(RuntimeError,match='cancelled'):prepare_contrasts(result,cancelled=lambda:True)


def test_empty_degenerate_masks_small_blocks_multimarket_and_cancellation():
    s=sample();frame=s.frame;frame['condition_reference']=frame.condition_selection
    frame['paired_prediction']=frame.base&frame.condition_selection;frame['paired_event']=frame.paired_prediction
    same=ContrastSample.from_frame(frame,s.definition)
    spec=ReliabilitySpec(minimum_support=10,minimum_blocks=3,block_lengths=(3,120),replicates=99)
    output=analyse_contrasts([same],spec)
    rows=output['summary'].loc[lambda x:x.metric.str.startswith('conditional')]
    assert rows.hac_reason.str.contains('Identical').all() and rows.raw_p.isna().all()
    assert output['intervals'].loc[lambda x:x.block_length.eq(120),'low'].isna().all()
    assert output['metadata']['family']['planned']==4 and output['metadata']['family']['excluded']>=2
    all_success=s.frame;all_success['direction']=1.
    degenerate=analyse_contrasts([ContrastSample.from_frame(all_success,s.definition)],spec)
    row=degenerate['summary'].loc[lambda x:x.metric.eq('conditional_up_gap_pp')].iloc[0]
    assert pd.isna(row.raw_p) and 'success/failure' in row.hac_reason
    assert degenerate['intervals'].loc[lambda x:x.metric.eq('conditional_up_gap_pp'),'low'].isna().all()
    frame=s.frame
    for key in ['base','paired_prediction','paired_event']:frame[key]=False
    empty=analyse_contrasts([ContrastSample.from_frame(frame,s.definition)],spec)
    assert empty['summary'].trial_status.eq('empty').all() and empty['intervals'].low.isna().all()
    assert empty['metadata']['family']['excluded']==4
    markets=analyse_contrasts([sample(),sample(cohort='another-cohort')],spec)
    assert len(markets['metadata']['bootstrap'])==4 and markets['metadata']['family']['planned']==8
    assert markets['influences'].cohort_id.nunique()==2
    with pytest.raises(RuntimeError,match='cancelled'):analyse_contrasts([s],spec,cancelled=lambda:True)
    bad=s.frame;bad.loc[0,'decision_timestamp']=bad.loc[1,'decision_timestamp']
    with pytest.raises(ValueError,match='ascending'):ContrastSample.from_frame(bad,s.definition)
    with pytest.raises(ValueError,match='same complete timeline'):analyse_contrasts([s,replace(sample(3),timestamps=s.timestamps+1)],spec)


def test_null_study_serializes_numpy_group_keys_and_retains_every_trial(tmp_path):
    from scripts.validate_comparison_null import run
    output=tmp_path/'null-study';report=run(output,trials=2,rows=100,replicates=99)
    import json
    saved=json.loads((output/'report.json').read_text())
    assert saved['execution_complete'] is True and saved['nominal_coverage_validated'] is False
    assert saved['plan']['trials']==2 and len(saved['rates'])==40 and len(saved['family_rates'])==6
    recorded=pd.read_parquet(output/'trial-intervals.parquet')
    assert recorded.trial.nunique()==2
    from scripts.calibrate_comparison_hac import trial_scores
    scores=trial_scores(recorded,'stationary',2)
    assert scores.shape==(2,) and not np.isnan(scores).any()
    assert {'estimate','standard_error'}.issubset(recorded.columns)
    assert all(row['planned_trials']==row['valid_trials']+row['unavailable_trials']==2 for row in report['rates'])


def test_fixed_hac_sensitivity_preserves_primary_family_and_uses_original_errors():
    from indicator_lab.hac_sensitivity import with_hac_sensitivity,sensitivity_policy,METHOD,HAC,CRITICAL
    from indicator_lab.statistics import BOUNDS
    samples=[sample(),sample(5)]
    spec=ReliabilitySpec(minimum_support=10,minimum_blocks=3,hac_lags=12,block_lengths=(10,),replicates=99)
    base=analyse_contrasts(samples,spec)
    result=with_hac_sensitivity(base)
    assert 'hac_sensitivity' not in base['metadata']
    pd.testing.assert_frame_equal(result['summary'][base['summary'].columns],base['summary'])
    pd.testing.assert_frame_equal(result['intervals'].iloc[:len(base['intervals'])][base['intervals'].columns],
                                  base['intervals'],check_dtype=False)
    assert result['metadata']['family']==base['metadata']['family']
    assert result['metadata']['preview_id']!=base['metadata']['preview_id']
    assert result['metadata']['hac_sensitivity']['original_preview_id']==base['metadata']['preview_id']
    assert result['metadata']['hac_sensitivity']['primary_inference_changed'] is False
    assert result['metadata']['hac_sensitivity']['nominal_coverage_validated'] is False
    assert result['metadata']['hac_sensitivity']['study_run']==sensitivity_policy()['study_run']
    original=base['intervals'].loc[lambda x:x.method.eq(HAC)].set_index('trial_id')
    extra=result['intervals'].loc[lambda x:x.method.eq(METHOD)]
    assert len(extra)==len(original)==len(base['summary'])
    assert extra[['confidence','p_value','adjusted_p']].isna().all().all()
    assert extra.sensitivity_scope.str.startswith('Outside studied').all()
    assert extra.low.notna().any()
    for row in extra.itertuples():
        prior=original.loc[row.trial_id]
        if pd.isna(prior.low):assert pd.isna(row.low) and pd.isna(row.high);continue
        lo,hi=prior.estimate-CRITICAL*prior.standard_error,prior.estimate+CRITICAL*prior.standard_error
        minimum,maximum=BOUNDS.get(row.metric,(None,None))
        if minimum is not None:lo=max(lo,minimum)
        if maximum is not None:hi=min(hi,maximum)
        assert [row.low,row.high]==pytest.approx([lo,hi])
        assert row.low<=prior.low+1e-12 and row.high>=prior.high-1e-12
    again=with_hac_sensitivity(base)
    assert again['metadata']==result['metadata']
    pd.testing.assert_frame_equal(again['intervals'],result['intervals'])
    with pytest.raises(ValueError,match='unmodified'):with_hac_sensitivity(result)
    with pytest.raises(RuntimeError,match='cancelled'):with_hac_sensitivity(base,cancelled=lambda:True)


def test_fixed_hac_sensitivity_does_not_rescue_unavailable_intervals():
    from indicator_lab.hac_sensitivity import with_hac_sensitivity,METHOD
    s=sample();frame=s.frame
    for key in ['base','paired_prediction','paired_event']:frame[key]=False
    base=analyse_contrasts([ContrastSample.from_frame(frame,s.definition)],
        ReliabilitySpec(minimum_support=10,minimum_blocks=3,block_lengths=(10,),replicates=99))
    result=with_hac_sensitivity(base)
    extra=result['intervals'].loc[lambda x:x.method.eq(METHOD)]
    assert len(extra)==len(METRICS)
    assert extra[['low','high','p_value','adjusted_p']].isna().all().all()
    assert extra.reason.str.startswith('Original HAC unavailable').all()
    assert result['metadata']['hac_sensitivity']['available']==0
    assert result['summary'].trial_status.eq('empty').all()
