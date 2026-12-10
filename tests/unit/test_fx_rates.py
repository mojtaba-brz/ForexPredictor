import pytest
import pandas as pd
from dataclasses import asdict
from indicator_lab.fx_rates import FXQuotes,quotes_from_ticks,matching_symbols,mt5_ticks_to_quotes,mt5_ticks_for_dataset,ValuationQuoteCollector
from types import SimpleNamespace


def test_point_in_time_bid_ask_and_inverse():
    quotes=FXQuotes('EUR','USD',(100,200),(1.1,1.2),(1.2,1.3),'source','source clock',100)
    assert quotes.rate(150,'EUR','USD',10)==1.1
    assert quotes.rate(150,'EUR','USD',-10)==1.2
    assert quotes.convert(150,'EUR','USD',-10)==pytest.approx(-12)
    assert quotes.rate(200,'USD','EUR',10)==pytest.approx(1/1.3)
    assert quotes.rate(200,'USD','EUR',-10)==pytest.approx(1/1.2)
    assert len(quotes.quote_id)==64
    assert FXQuotes.from_dict(asdict(quotes))==quotes
    quotes.require_clock('source clock')
    with pytest.raises(ValueError,match='clock'):quotes.require_clock('different clock')
    assert quotes.quote_id!=FXQuotes('EUR','USD',(100,200),(1.1,1.2),(1.2,1.4),'source','source clock',100).quote_id
    with pytest.raises(ValueError,match='recent'):quotes.rate(99,'EUR','USD',1)
    with pytest.raises(ValueError,match='cover'):quotes.require_coverage([99,100])
    with pytest.raises(ValueError,match='stale'):quotes.require_coverage([100,301])
    with pytest.raises(ValueError,match='recent'):quotes.rate(301,'EUR','USD',1)
    with pytest.raises(ValueError,match='match'):quotes.rate(200,'GBP','USD',1)


def test_invalid_quote_order_and_spread():
    with pytest.raises(ValueError):FXQuotes('EUR','USD',(100,100),(1.,1.),(1.1,1.1),'s','clock',1)
    with pytest.raises(ValueError):FXQuotes('EUR','USD',(100,),(1.2,),(1.1,),'s','clock',1)


def test_tick_adapter_does_not_expose_same_second_future_tick():
    ticks=pd.DataFrame({'time':[100,100,101],'bid':[1.,1.1,1.2],'ask':[1.01,1.11,1.21]})
    quotes=quotes_from_ticks(ticks,base_currency='EUR',quote_currency='USD',source_id='s',clock_semantics='clock',max_age_seconds=10)
    with pytest.raises(ValueError,match='recent'):quotes.rate(100,'EUR','USD',1)
    assert quotes.rate(101,'EUR','USD',1)==1.1
    assert quotes.rate(102,'EUR','USD',1)==1.2
    with pytest.raises(ValueError,match='chronological'):
        quotes_from_ticks(ticks.iloc[::-1],base_currency='EUR',quote_currency='USD',source_id='s',clock_semantics='clock',max_age_seconds=10)


def test_tick_adapter_rejects_incomplete_quote_before_aggregation():
    ticks=pd.DataFrame({'time':[100,100],'bid':[1.,None],'ask':[None,1.1]})
    with pytest.raises(ValueError,match='valid bid and ask'):
        quotes_from_ticks(ticks,base_currency='EUR',quote_currency='USD',source_id='s',clock_semantics='clock',max_age_seconds=10)


def test_streaming_quotes_match_full_history_at_valuation_times():
    ticks=pd.DataFrame({'time':[95,99,100,100,102,105,109],
                        'bid':[1.,1.1,1.2,1.3,1.4,1.5,1.6],
                        'ask':[1.01,1.11,1.21,1.31,1.41,1.51,1.61]})
    kwargs=dict(base_currency='EUR',quote_currency='USD',source_id='s',clock_semantics='clock',max_age_seconds=10)
    full=quotes_from_ticks(ticks,**kwargs)
    collector=ValuationQuoteCollector([100,101,103,106,110],**kwargs)
    collector.add(100,ticks[ticks.time<=100]);collector.add(105,ticks[ticks.time.between(100,105)]);collector.add(110,ticks[ticks.time.between(105,110)])
    sampled=collector.finish()
    for timestamp in (100,101,103,106,110):
        for amount in (-1,1):assert sampled.rate(timestamp,'EUR','USD',amount)==full.rate(timestamp,'EUR','USD',amount)
    assert len(sampled.timestamps)<len(full.timestamps)


def test_streaming_rejects_missing_stale_and_future_ticks():
    kwargs=dict(base_currency='EUR',quote_currency='USD',source_id='s',clock_semantics='clock',max_age_seconds=2)
    collector=ValuationQuoteCollector([100,104],**kwargs)
    collector.add(100,pd.DataFrame({'time':[99],'bid':[1.],'ask':[1.1]}))
    collector.add(104,pd.DataFrame())
    with pytest.raises(ValueError,match='cover'):collector.finish()
    collector=ValuationQuoteCollector([100],**kwargs)
    with pytest.raises(ValueError,match='after its endpoint'):
        collector.add(100,pd.DataFrame({'time':[101],'bid':[1.],'ask':[1.1]}))


def test_streaming_retains_only_valuation_quotes_over_tick_budget():
    kwargs=dict(base_currency='EUR',quote_currency='USD',source_id='s',clock_semantics='clock',max_age_seconds=10)
    collector=ValuationQuoteCollector([40001,80001,120001],**kwargs)
    for first in (1,40001,80001):
        times=range(first,first+40000)
        collector.add(first+40000,pd.DataFrame({'time':times,'bid':1.,'ask':1.1}))
    result=collector.finish()
    assert result.timestamps==(40001,80001,120001)


def test_deferred_history_loader_checks_identity_and_coverage(bundle,monkeypatch):
    from indicator_lab.fx_history import FXHistorySource,load_fx_history
    from indicator_lab.storage import load_bundle
    data=load_bundle(bundle);data.manifest['provenance']['utc_mapping_verified']=True
    source=FXHistorySource('terminal','data','EURUSD_test','EUR','USD',data.manifest['clock_semantics'])
    def fake(*args,**kwargs):
        return {'symbol':'EURUSD_test','base_currency':'EUR','quote_currency':'USD',
                'ticks':[{'time':kwargs['start'],'bid':1.1,'ask':1.2}]}
    monkeypatch.setattr('indicator_lab.profitability_contracts.read_fx_subprocess',fake)
    quotes=load_fx_history(source,data)
    quotes.require_coverage(list(data.bars.bar_open_timestamp)+list(data.bars.decision_timestamp))
    assert quotes.source_id==data.manifest['source_id']+':EURUSD_test'
    data.manifest['provenance']['utc_mapping_verified']=False
    with pytest.raises(ValueError,match='verified UTC'):load_fx_history(source,data)


def test_pair_discovery_uses_reported_currencies():
    symbols=[SimpleNamespace(name='broker_suffix',currency_base='EUR',currency_profit='USD'),
             SimpleNamespace(name='EURUSD_fake',currency_base='GBP',currency_profit='USD')]
    assert matching_symbols(symbols,'USD','EUR')==['broker_suffix']


def test_mt5_ticks_require_verified_clock_alignment():
    snapshot={'ticks':pd.DataFrame({'time':[100],'bid':[1.1],'ask':[1.2]}),'base_currency':'EUR','quote_currency':'USD'}
    with pytest.raises(ValueError,match='alignment'):
        mt5_ticks_to_quotes(snapshot,source_id='s',source_clock='clock',utc_mapping_verified=False,max_age_seconds=10)
    assert mt5_ticks_to_quotes(snapshot,source_id='s',source_clock='clock',utc_mapping_verified=True,max_age_seconds=10).timestamps==(101,)
    snapshot['symbol']='EURUSD'
    dataset=SimpleNamespace(manifest={'source_id':'source','clock_semantics':'clock','provenance':{'utc_mapping_verified':False}})
    with pytest.raises(ValueError,match='alignment'):mt5_ticks_for_dataset(snapshot,dataset,max_age_seconds=10)
