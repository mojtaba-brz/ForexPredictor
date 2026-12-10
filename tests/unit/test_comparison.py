import numpy as np
import pandas as pd
import pytest

from indicator_lab.comparison import ComparisonSelection,ComparisonSpec,comparison_results,comparison_trial_plan
from indicator_lab.features import FeatureDefinition,compile_expression
from indicator_lab.signals import SignalDefinition
from indicator_lab.storage import load_bundle,Dataset
from indicator_lab.targets import TargetPolicy


def rule(dataset,reverse=False):
    positive=compile_expression('buffer_0 > 0');negative=compile_expression('buffer_0 < 0')
    return SignalDefinition.from_expressions(dataset.configuration_id,negative if reverse else positive,positive if reverse else negative)


def test_own_common_missing_availability_and_paired_forecasts_have_exact_samples(bundle):
    data=load_bundle(bundle)
    a=ComparisonSelection(data,'Causal rules',signal=rule(data))
    b=ComparisonSelection(data,'Opposite rules',signal=rule(data,True))
    result=comparison_results([a,b],[1,5],ComparisonSpec(minimum_support=2,stability_window=8,stability_stride=2,rank_metric='direction_accuracy'))
    pair=result['pairs'].query('horizon==1').iloc[0]
    assert pair.paired_prediction_n>0 and pair.paired_accuracy_gap_pp==-100
    joint=result['paired_predictions'].query('horizon==1 and paired_prediction')
    assert joint.correctness_difference.eq(-1).all() and joint.direction_selection.eq(joint.direction_reference).all()
    assert pair.conditional_mean_gap_pct==pytest.approx(0)
    means=result['estimates'].query('horizon==1 and sample=="common"').set_index('selection_id')
    assert means.loc[a.selection_id,'direction_accuracy']==1 and means.loc[b.selection_id,'direction_accuracy']==0
    assert means.loc[a.selection_id,'rank']==1 and means.loc[b.selection_id,'rank']==2
    # A feature's missing rows change availability, not its raw price history.
    bars=data.bars.copy();bars.loc[11:15,'buffer_0']=np.nan
    missing=Dataset(bars,data.manifest,data.diagnostics,'explicit-missing-feature')
    c=ComparisonSelection(data,'Original buffer');d=ComparisonSelection(missing,'Missing buffer')
    comparison=comparison_results([c,d],[1],ComparisonSpec(minimum_support=2,rank_metric='pearson'))
    rows=comparison['estimates'];own=rows.query('sample=="own"');common=rows.query('sample=="common"')
    assert own.n.max()>own.n.min() and common.n.nunique()==1
    assert common.pearson.max()==pytest.approx(common.pearson.min())
    assert common.common_base_coverage.min()<1
    assert len(comparison['summary'])==len(comparison_trial_plan([c,d],[1],ComparisonSpec(minimum_support=2,rank_metric='pearson')))


def test_market_cohorts_endpoint_mismatches_and_price_revisions_never_silently_pool(bundle):
    data=load_bundle(bundle);a=ComparisonSelection(data,'Original')
    other=Dataset(data.bars.copy(),{**data.manifest,'symbol':'GBPUSD'},data.diagnostics,'explicit-other-market')
    b=ComparisonSelection(other,'Other market')
    separate=comparison_results([a,b],[1],ComparisonSpec(minimum_support=2))
    assert len(separate['metadata']['cohorts'])==2 and separate['pairs'].empty
    assert separate['estimates']['rank'].isna().all()
    bars=data.bars.copy();bars.loc[12,'close']+=.00001
    revised=ComparisonSelection(Dataset(bars,data.manifest,data.diagnostics,'explicit-price-revision'),'Revised')
    result=comparison_results([a,revised],[1],ComparisonSpec(minimum_support=2))
    assert result['metadata']['cohorts'][a.cohort_id]['price_conflict_timestamps']==[int(bars.bar_open_timestamp.iloc[12])]
    samples=result['samples'];assert samples.loc[samples.price_history_conflict,'eligible_common'].eq(False).all()
    assert samples.loc[samples.price_history_conflict,'eligible_own'].any()
    # Removing a real intermediate bar changes some actual-bar endpoints.
    short=data.bars.drop(index=12).reset_index(drop=True)
    subset=ComparisonSelection(Dataset(short,data.manifest,data.diagnostics,'explicit-missing-market-bar'),'Missing market bar')
    mismatch=comparison_results([a,subset],[1],ComparisonSpec(minimum_support=2))
    grid=mismatch['samples'].query('selection_id==@a.selection_id')
    assert not grid.iloc[11].eligible_common and grid.iloc[11].eligible_own
    assert grid.eligible_common.sum()<grid.eligible_own.sum()


def test_discovery_purging_source_clock_bounds_and_future_rank_mutation(bundle):
    data=load_bundle(bundle);a=ComparisonSelection(data,'Causal',signal=rule(data));b=ComparisonSelection(data,'Opposite',signal=rule(data,True))
    split=int(data.bars.decision_timestamp.iloc[19]);stop=int(data.bars.decision_timestamp.iloc[30])
    spec=ComparisonSpec(scope='discovery',split_timestamp=split,stop_timestamp=stop,minimum_support=2,stability_window=10,stability_stride=1)
    result=comparison_results([a,b],[5],spec)
    assert result['samples'].query('eligible_own').endpoint_decision_timestamp.le(split).all()
    spec=ComparisonSpec(minimum_support=2,rank_metric='direction_accuracy',stability_window=10,stability_stride=1)
    before=comparison_results([a,b],[1,5],spec)
    bars=data.bars.copy();bars.loc[25:,'close']*=2
    changed=Dataset(bars,data.manifest,data.diagnostics,'explicit-future-mutation')
    after=comparison_results([ComparisonSelection(changed,'Causal',signal=rule(changed)),ComparisonSelection(changed,'Opposite',signal=rule(changed,True))],[1,5],spec)
    cutoff=int(bars.decision_timestamp.iloc[24]);columns=['label','horizon','asof_timestamp','n','baseline_n','metric_n','metric_value','rank']
    pd.testing.assert_frame_equal(before['stability'].query('asof_timestamp<=@cutoff')[columns].reset_index(drop=True),after['stability'].query('asof_timestamp<=@cutoff')[columns].reset_index(drop=True))
    binary=comparison_results([a,b],[1],ComparisonSpec(target_policy=TargetPolicy(0,'conditional_binary'),minimum_support=2))
    assert binary['samples'].neutral_excluded.any() and binary['estimates'].flat.eq(0).all()
    with pytest.raises(RuntimeError,match='cancelled'):comparison_results([a,b],[1],spec,cancelled=lambda:True)


def test_feature_selections_are_independent_and_empty_constants_and_ties_are_explicit(bundle):
    data=load_bundle(bundle);feature=FeatureDefinition.from_expression(data.configuration_id,compile_expression('-buffer_0'))
    a=ComparisonSelection(data,'Raw');b=ComparisonSelection(data,'Reversed feature',feature=feature)
    spec=ComparisonSpec(rank_metric='pearson',minimum_support=2,stability_window=8,stability_stride=2)
    result=comparison_results([a,b],[1,1000],spec)
    first=result['estimates'].query('horizon==1 and sample=="common"')
    assert first.pearson.iloc[0]==pytest.approx(-first.pearson.iloc[1]) and first.pearson.iloc[0]>0
    empty=result['estimates'].query('horizon==1000');assert empty.n.eq(0).all() and empty.p_up.isna().all()
    constant=FeatureDefinition.from_expression(data.configuration_id,compile_expression('0'))
    c=ComparisonSelection(data,'Constant',feature=constant)
    result=comparison_results([a,c],[1],spec)
    assert result['estimates'].query('selection_id==@c.selection_id').pearson.isna().all()
    assert result['estimates']['rank'].isna().all() # only one supported coefficient
    equivalent=ComparisonSelection(data,'Same valid values',feature=FeatureDefinition.from_expression(data.configuration_id,compile_expression('buffer_0')))
    tied=comparison_results([a,equivalent],[1],spec)
    assert tied['estimates']['rank'].eq(1.5).all()
    with pytest.raises(ValueError,match='distinct'):comparison_results([a,a],[1],spec)
    with pytest.raises(ValueError,match='source-clock split'):ComparisonSpec(scope='discovery')


def test_paired_forecasts_honor_declared_conflict_priorities_without_auxiliary_feature_filters(bundle):
    data=load_bundle(bundle);always=compile_expression('True')
    a=ComparisonSelection(data,'Long priority',signal=SignalDefinition.from_expressions(data.configuration_id,always,always,conflict_policy='long_priority'),group='Ambiguous')
    b=ComparisonSelection(data,'Short priority',signal=SignalDefinition.from_expressions(data.configuration_id,always,always,conflict_policy='short_priority'),group='Ambiguous')
    c=ComparisonSelection(data,'Unresolved',signal=SignalDefinition.from_expressions(data.configuration_id,always,always),group='Ambiguous')
    result=comparison_results([a,b,c],[1],ComparisonSpec(minimum_support=2,rank_metric='direction_accuracy'))
    rows=result['estimates'].query('sample=="common"').set_index('selection_id')
    assert rows.loc[a.selection_id,'accuracy_n']==rows.loc[a.selection_id,'n']
    assert rows.loc[b.selection_id,'accuracy_n']==rows.loc[b.selection_id,'n']
    assert rows.loc[c.selection_id,'accuracy_n']==0 and pd.isna(rows.loc[c.selection_id,'direction_accuracy'])
    pairs=result['pairs'].set_index('selection_id');assert pairs.loc[b.selection_id,'paired_prediction_n']==rows.loc[a.selection_id,'baseline_n']
    expected=100*(rows.loc[b.selection_id,'direction_accuracy']-rows.loc[a.selection_id,'direction_accuracy'])
    assert pairs.loc[b.selection_id,'paired_accuracy_gap_pp']==pytest.approx(expected)
    assert pairs.loc[c.selection_id,'paired_prediction_n']==0
    # buffer_0 missing at row 9 does not disable constant rules which do not use it.
    assert result['samples'].query('selection_id==@a.selection_id').iloc[9].eligible_own
