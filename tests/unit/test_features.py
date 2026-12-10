import numpy as np
import pandas as pd
import pytest

from indicator_lab.features import ExpressionEngine,compile_expression,validate_expression,FeatureCancelled
from indicator_lab.signals import SignalDefinition,evaluate_signals,as_events
from indicator_lab.features import FeatureDefinition
from indicator_lab.storage import load_bundle


def calculate(text,x,y=None):
    frame=pd.DataFrame({'buffer_0':x,'buffer_1':y if y is not None else np.zeros(len(x))})
    return ExpressionEngine(frame).evaluate(compile_expression(text,frame.columns))


@pytest.mark.parametrize('text',[
    '__import__("os")','open("file")','buffer_0.__class__','buffer_0[-1]',
    'lag(buffer_0,-1)','lag(buffer_0,buffer_1)','future_close','return_pct_h1',
    'other.buffer_0','[x for x in buffer_0]','(lambda: 1)()',
    'buffer_0 and True','buffer_0 ** 100','rolling_mean(buffer_0,0)',
    'rolling_mean(buffer_0,5,6)','rolling_quantile(buffer_0,5,1.1)',
])
def test_unsafe_future_or_ill_typed_expression_is_rejected(text):
    with pytest.raises(ValueError):calculate(text,[1.,2.,3.])


def test_crossover_equality_previous_values_and_missingness():
    x=[-1.,0.,1.,1.,-1.,0.,2.]
    above=calculate('cross_above(buffer_0,0)',x)
    below=calculate('cross_below(buffer_0,0)',x)
    assert pd.isna(above.iloc[0])
    assert list(above.iloc[1:])==[0,1,0,0,0,1]
    assert below.iloc[4]==1 and below.iloc[5]==0
    result=calculate('cross_above(buffer_0,0)',[-1.,np.nan,1.])
    assert result.isna().all()


def test_unknown_is_not_implicit_false_or_neutral():
    for expression in ['False and buffer_0>0','True or buffer_0>0','not (buffer_0>0)','buffer_0==1','buffer_0!=1']:
        assert pd.isna(calculate(expression,[np.nan]).iloc[0])


def test_hand_calculated_change_second_difference_and_trailing_ols():
    assert calculate('change(buffer_0,2)',[1.,2.,4.]).iloc[-1]==3
    assert calculate('second_difference(buffer_0,1)',[1.,2.,4.]).iloc[-1]==1
    assert calculate('slope(buffer_0,3)',[1.,2.,4.]).iloc[-1]==1.5
    assert calculate('lag(buffer_0,0)',[1.,2.,4.]).tolist()==[1,2,4]


def test_rolling_population_std_percentile_ties_and_quantile():
    x=[1.,2.,2.]
    assert calculate('rolling_mean(buffer_0,3)',x).iloc[-1]==pytest.approx(5/3)
    assert calculate('rolling_std(buffer_0,3)',x).iloc[-1]==pytest.approx(np.sqrt(2/9))
    assert calculate('rolling_min(buffer_0,3)',x).iloc[-1]==1
    assert calculate('rolling_max(buffer_0,3)',x).iloc[-1]==2
    assert calculate('rolling_percentile(buffer_0,3)',x).iloc[-1]==pytest.approx(2/3)
    assert calculate('rolling_quantile(buffer_0,3,0.5)',x).iloc[-1]==2
    assert calculate('rolling_mean(buffer_0,3,1)',x).iloc[0]==1


def test_percentile_min_periods_counts_known_observations_and_preserves_unknown_current():
    result=calculate('rolling_percentile(buffer_0,3,1)',[1.,np.nan,2.,np.nan])
    np.testing.assert_allclose(result,[.5,np.nan,.75,np.nan],equal_nan=True)


def test_cancellation_stops_before_creating_a_trace():
    engine=ExpressionEngine(pd.DataFrame({'buffer_0':[1.,2.,3.]}),cancelled=lambda:True)
    with pytest.raises(FeatureCancelled):engine.evaluate(compile_expression('bars_since(buffer_0>0)'))
    assert not engine.cache


def test_persistence_bars_since_and_event_semantics():
    x=[0.,0.,1.,1.,np.nan,0.,1.]
    persistence=calculate('persistence(buffer_0>0,2)',x)
    assert persistence.iloc[3]==1 and pd.isna(persistence.iloc[4])
    since=calculate('bars_since(buffer_0>0)',x)
    np.testing.assert_allclose(since,[np.nan,np.nan,0,0,np.nan,np.nan,0],equal_nan=True)
    np.testing.assert_allclose(as_events(pd.Series(x)),[np.nan,0,1,0,np.nan,np.nan,1],equal_nan=True)


def test_band_distance_zero_denominator_colors_and_trailing_divergence():
    assert calculate('relative_band(buffer_0,0,10)',[5.]).iloc[0]==.5
    assert pd.isna(calculate('relative_band(buffer_0,10,0)',[5.]).iloc[0])
    assert pd.isna(calculate('distance_pct(buffer_0,0)',[5.]).iloc[0])
    assert calculate('distance_pct(buffer_0,2)',[3.]).iloc[0]==50
    assert calculate('divergence(buffer_0,buffer_1,3)',[3.,2.,1.],[1.,2.,3.]).iloc[-1]==1
    assert calculate('state_transition(buffer_0,1,2)',[1.,2.]).iloc[-1]==1
    assert calculate('color_change(buffer_0)',[1.,2.]).iloc[-1]==1
    assert calculate('rising(buffer_0,2)',[1.,2.,3.]).iloc[-1]==1
    assert calculate('falling(buffer_0,2)',[3.,2.,1.]).iloc[-1]==1


@pytest.mark.parametrize('expression',[
    'lag(buffer_0,2)','change(buffer_0,2)','second_difference(buffer_0,2)','slope(buffer_0,3)',
    'cross_above(buffer_0,0)','rolling_mean(buffer_0,3)','rolling_std(buffer_0,3)',
    'rolling_percentile(buffer_0,3)','rolling_quantile(buffer_0,3,0.5)',
    'persistence(buffer_0>0,2)','bars_since(buffer_0>0)','color_change(buffer_0)',
    'state_transition(buffer_0,1,2)','rising(buffer_0,2)','divergence(buffer_0,buffer_1,3)',
])
def test_mutating_future_rows_cannot_change_earlier_features(expression):
    frame=pd.DataFrame({'buffer_0':np.sin(np.arange(20)),'buffer_1':np.arange(20,dtype=float)})
    node=compile_expression(expression)
    before=ExpressionEngine(frame).evaluate(node)
    frame.iloc[15:]=99999.
    after=ExpressionEngine(frame).evaluate(node)
    pd.testing.assert_series_equal(before.iloc[:15],after.iloc[:15])


def test_trace_memory_budget_and_unknown_field():
    with pytest.raises(ValueError,match='memory budget'):
        frame=pd.DataFrame({'buffer_0':[1.,2.]})
        ExpressionEngine(frame,max_trace_cells=4).evaluate(compile_expression('buffer_0+1'))
    with pytest.raises(ValueError):validate_expression({'op':'column','name':'close','extra':1})


def test_single_configuration_binding_conflicts_and_warmup(bundle):
    dataset=load_bundle(bundle)
    feature=FeatureDefinition.from_expression(dataset.configuration_id,compile_expression('buffer_0'))
    signal=SignalDefinition.from_expressions(dataset.configuration_id,compile_expression('True'),compile_expression('True'))
    frame,summary=evaluate_signals(dataset,feature,signal)
    assert summary['n_ambiguous']==len(frame)-2
    assert frame.signal_action.iloc[2:].eq(0).all() and frame.signal_action.iloc[:2].isna().all()
    long=SignalDefinition.from_expressions(dataset.configuration_id,compile_expression('True'),compile_expression('True'),conflict_policy='long_priority')
    assert evaluate_signals(dataset,feature,long)[0].signal_action.iloc[2:].eq(1).all()
    wrong=FeatureDefinition.from_expression('a'*64,compile_expression('buffer_0'))
    with pytest.raises(ValueError,match='single indicator'):
        evaluate_signals(dataset,wrong,signal)
