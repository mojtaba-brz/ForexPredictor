"""Exploratory FX valuation from supplied ticks and independently declared clocks.

The trading bars retain their immutable source coordinates. Quote staleness is
tested in UTC, then one exact-valuation quote is pinned per source timestamp.
No native terminal access, clock verification claim or deferred final source.
"""
from bisect import bisect_right
from dataclasses import asdict
import json
from pathlib import Path

import pandas as pd

from .domain import canonical_json, digest
from .fx_rates import FXQuotes, MAX_FX_TICKS_PER_CHUNK, MAX_FX_VALUATIONS, quotes_from_ticks
from .fx_history import MAX_FX_LOOKBACK_SECONDS
from .historical_clock import HistoricalClockMap

MAX_EVIDENCE_BYTES = 32 * 1024**2
FIELDS = {'version', 'traded_clock', 'quote_clock', 'quote_source_id',
          'quote_clock_semantics', 'base_currency', 'quote_currency',
          'max_age_seconds', 'declaration', 'ticks'}


def mapped_fx_quotes(document, dataset, *, cancelled=lambda:False):
    if not isinstance(document,dict) or set(document)!=FIELDS or type(document['version']) is not int or document['version']!=1:
        raise ValueError('Invalid mapped FX evidence document')
    for key in ('quote_source_id','quote_clock_semantics','base_currency','quote_currency','declaration'):
        if not isinstance(document[key],str) or not document[key].strip() or len(document[key])>4096:
            raise ValueError('Declare mapped FX '+key)
    age=document['max_age_seconds']
    if type(age) is not int or not 0<=age<=MAX_FX_LOOKBACK_SECONDS:
        raise ValueError('Invalid maximum UTC quote age')
    if not isinstance(document['ticks'],list) or not 1<=len(document['ticks'])<=MAX_FX_TICKS_PER_CHUNK:
        raise ValueError('Mapped FX requires bounded supplied tick records')
    if len(canonical_json(document))>MAX_EVIDENCE_BYTES:
        raise ValueError('Mapped FX evidence exceeds input budget')
    trade=HistoricalClockMap.from_dict(document['traded_clock'])
    quote=HistoricalClockMap.from_dict(document['quote_clock'])
    manifest=dataset.manifest
    if (quote.source_id,quote.clock_semantics)!=(document['quote_source_id'],document['quote_clock_semantics']):
        raise ValueError('Quote clock mapping belongs to a different source')
    values=pd.concat([dataset.bars.bar_open_timestamp,dataset.bars.decision_timestamp])
    if not pd.api.types.is_integer_dtype(values.dtype) or values.isna().any():
        raise ValueError('Valuation timeline requires integer source timestamps')
    timeline=sorted(set(map(int,values)))
    if not 1<=len(timeline)<=MAX_FX_VALUATIONS:
        raise ValueError('Mapped FX valuation timeline exceeds budget')
    assessment=trade.assess(manifest['source_id'],manifest['clock_semantics'],timeline)
    utc_targets=[row['utc_timestamp'] for row in assessment['rows']]
    ticks=[];previous=None
    for row in document['ticks']:
        if cancelled():raise RuntimeError('Mapped FX cancelled')
        if not isinstance(row,dict) or set(row)!={'time','bid','ask'}:
            raise ValueError('Invalid supplied FX tick fields')
        utc=quote.to_utc(row['time'])
        if previous is not None and utc<previous:
            raise ValueError('Mapped FX ticks must be chronological')
        # Never use the beginning of a second to reveal its later ticks.
        if utc+1>utc_targets[-1]:
            raise ValueError('Supplied FX ticks extend beyond the visible valuation timeline')
        ticks.append({'time':utc,'bid':row['bid'],'ask':row['ask']})
        previous=utc
    full=quotes_from_ticks(pd.DataFrame(ticks),base_currency=document['base_currency'],
        quote_currency=document['quote_currency'],source_id=document['quote_source_id'],
        clock_semantics='UTC evidence scenario',max_age_seconds=age)
    bids=[];asks=[];selected=[]
    for source_time,utc in zip(timeline,utc_targets):
        if cancelled():raise RuntimeError('Mapped FX cancelled')
        index=bisect_right(full.timestamps,utc)-1
        if index<0 or utc-full.timestamps[index]>age:
            raise ValueError('No sufficiently recent supplied FX quote at one or more UTC valuations')
        bids.append(full.bid[index]);asks.append(full.ask[index])
        selected.append({'source_timestamp':source_time,'valuation_utc':utc,
                         'quote_available_utc':full.timestamps[index],
                         'age_seconds':utc-full.timestamps[index]})
    receipt={'version':1,'kind':'declared-clock exploratory FX scenario',
             'dataset_id':dataset.dataset_id,'source_id':manifest['source_id'],
             'clock_semantics':manifest['clock_semantics'],
             'input_sha256':digest(canonical_json(document)),
             'traded_mapping_id':assessment['mapping_id'],
             'quote_mapping_id':digest(canonical_json(quote.as_dict())),
             'native_utc_verified':False,'deferred_final_source':False,
             'max_utc_quote_age_seconds':age,'selected':selected,
             'declaration':document['declaration'],
             'limitations':'The supplied ticks and UTC anchor evidence are operator declarations, not independently authenticated native history.'}
    identity=digest(canonical_json(receipt))
    # A zero coordinate-age budget prevents reuse at an unassessed source time.
    result=FXQuotes(document['base_currency'],document['quote_currency'],tuple(timeline),
        tuple(bids),tuple(asks),manifest['source_id']+':mapped-scenario:'+identity,
        manifest['clock_semantics'],0)
    return result,{**receipt,'receipt_id':identity,'quote_id':result.quote_id,'quotes':asdict(result)}


def load_mapped_fx(path,dataset,*,cancelled=lambda:False):
    with Path(path).open('rb') as stream:raw=stream.read(MAX_EVIDENCE_BYTES+1)
    if len(raw)>MAX_EVIDENCE_BYTES:raise ValueError('Mapped FX evidence exceeds input budget')
    document=json.loads(raw)
    quotes,receipt=mapped_fx_quotes(document,dataset,cancelled=cancelled)
    return quotes,receipt,document


def retain_mapped_evidence(folder,receipt,document):
    """Retain the complete declared evidence and quote receipt, not just its hash."""
    from .bridge import atomic_write
    from .workspace_backup import _check_path
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);_check_path(folder)
    identity=receipt['receipt_id']
    if not isinstance(identity,str) or len(identity)!=64 or any(c not in '0123456789abcdef' for c in identity):
        raise ValueError('Invalid mapped FX receipt identity')
    path=folder/(identity+'.json')
    raw=canonical_json({'receipt':receipt,'document':document})
    if path.exists() or path.is_symlink():
        _check_path(path)
        if not path.is_file() or path.stat().st_size!=len(raw) or path.read_bytes()!=raw:
            raise ValueError('Retained mapped FX evidence differs from its original receipt')
    else:atomic_write(path,raw)
    return path
