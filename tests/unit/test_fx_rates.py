import pytest
import pandas as pd
from dataclasses import asdict
from indicator_lab.fx_rates import FXQuotes,quotes_from_ticks,matching_symbols,mt5_ticks_to_quotes,mt5_ticks_for_dataset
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
