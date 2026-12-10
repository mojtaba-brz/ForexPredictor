"""Fully closed source observations on another actual decision timeline.

One configured indicator supplies buffers; the other input supplies prices only.
The derived artifact retains both native inputs and never claims to be an MT5
extraction or invents future higher-timeframe closes.
"""
from __future__ import annotations

from dataclasses import asdict,dataclass,replace
import json
from pathlib import Path
import shutil
import uuid

import numpy as np
import pandas as pd

from .domain import canonical_json,digest
from .library import confined_hash,is_link_or_reparse
from .storage import Dataset,COLUMNS,MAX_BUNDLE_BYTES,load_bundle,reject_nonfinite_json
from .timing import causal_buffer_view

FORMAT='causal_alignment'
ENGINE='closed_source_asof_v1'
NATIVE_MEMBERS=('COMPLETE','manifest.json','data.csv')
ALIGNMENT_MEMBERS=('alignment.json','aligned.parquet','diagnostics.json',
    *(f'inputs/{kind}/{name}' for kind in ('price','indicator') for name in NATIVE_MEMBERS))


class AlignmentCancelled(RuntimeError):pass


@dataclass(frozen=True)
class AlignmentPolicy:
    holding:str='last_closed'
    max_age_seconds:int|None=None
    outside_coverage:str='missing'
    missing_value_policy:str='preserve_new_missing'
    schema_version:int=1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version!=1 or self.holding not in ('last_closed','at_close_only'):
            raise ValueError('Choose a supported closed-source holding policy')
        if self.outside_coverage not in ('missing','error') or self.missing_value_policy!='preserve_new_missing':
            raise ValueError('Unsupported coverage/missing policy')
        if self.max_age_seconds is not None and (type(self.max_age_seconds) is not int or not 0<=self.max_age_seconds<=3155760000):
            raise ValueError('Maximum age must be a nonnegative integer in seconds, or explicit no expiry')

    def to_dict(self):return asdict(self)

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,dict) or set(value)!=set(cls.__dataclass_fields__):raise ValueError('Unexpected alignment policy fields')
        return cls(**value)


@dataclass
class AlignedDataset(Dataset):
    @property
    def buffer_definitions(self):
        from .configurations import BufferDefinition
        return tuple(BufferDefinition(**{**b,'sentinels':tuple(b['sentinels'])}) for b in self.manifest['indicator']['buffers'])

    def feature_frame(self):
        # Native shifts/delays were applied before mapping. Only the sentinel
        # interpretation remains derived; applying the lag again would leak the
        # intended time policy and change its units to target bars.
        definitions=tuple(replace(b,plot_shift=0,availability_lag_bars=0) for b in self.buffer_definitions)
        return causal_buffer_view(self.bars,definitions)

    def analysis_bars(self,buffer_column):
        if buffer_column not in self.buffer_columns:raise ValueError('Unknown selected buffer column')
        return self.feature_frame()


def recipe_for(price,indicator,policy):
    return {'dataset_format':FORMAT,'schema_version':1,'engine':ENGINE,
            'price_dataset_id':price.dataset_id,'indicator_dataset_id':indicator.dataset_id,'policy':policy.to_dict()}


def align_datasets(price:Dataset,indicator:Dataset,policy:AlignmentPolicy,*,max_cells=8000000,
                   cancelled=lambda:False,progress=lambda value:None):
    def checkpoint():
        if cancelled():raise AlignmentCancelled('Timeframe alignment cancelled; inputs retained')
    checkpoint()
    if not isinstance(policy,AlignmentPolicy):raise ValueError('An explicit validated alignment policy is required')
    for data in (price,indicator):
        if data.manifest.get('dataset_format')==FORMAT:raise ValueError('Use native input bundles, not an already aligned dataset')
    if not indicator.buffer_definitions:raise ValueError('Select a configured protocol-2 indicator source bundle')
    pm,im=price.manifest,indicator.manifest
    if (pm['source_id']!=im['source_id'] or pm['symbol']!=im['symbol']
            or pm['clock_semantics']!=im['clock_semantics'] or pm['synthetic']!=im['synthetic']):
        raise ValueError('Price and indicator inputs must share exact feed/source, broker symbol, clock and synthetic status')
    if type(max_cells) is not int or max_cells<=0 or len(price.bars)*(16+6*len(indicator.buffer_definitions))>max_cells:
        raise ValueError('Alignment exceeds the cell budget; select a smaller range or an explicit larger budget')
    target=price.bars.decision_timestamp.to_numpy()
    publication=indicator.bars.decision_timestamp.to_numpy()
    if not np.all(np.diff(publication)>0):raise ValueError('Source publication times must be strictly ascending')
    indices=np.searchsorted(publication,target,side='right')-1
    has_source=indices>=0
    safe_indices=np.maximum(indices,0)
    candidate_time=publication[safe_indices].astype(float)
    candidate_time[~has_source]=np.nan
    # The last copied bar's verified close is usable even if it is later than
    # its requested-open bound. Beyond that, holding is bounded by the explicit
    # query stop and snapshot, never by a fabricated duration/next HTF close.
    requested_stop=im['provenance']['requested_stop']
    coverage_end=max(int(publication[-1]),min(im['snapshot_time'],requested_stop))
    covered=target<=coverage_end
    if policy.outside_coverage=='error' and not covered.all():raise ValueError('Target decisions exceed source observation coverage')
    age=target-candidate_time
    status=np.full(len(target),'available',dtype=object)
    if policy.max_age_seconds is not None:status[has_source&(age>policy.max_age_seconds)]='stale'
    if policy.holding=='at_close_only':status[has_source&(age!=0)]='not_source_close'
    status[~has_source]='before_source_available'
    status[~covered]='outside_source_coverage'
    usable=status=='available'
    frame=price.bars[COLUMNS[:-1]].copy()
    frame['price_is_warmup']=price.bars.is_warmup.to_numpy()
    source_view=indicator.feature_frame()
    source_warmup=source_view.is_warmup.to_numpy()[safe_indices]&has_source
    frame['indicator_is_warmup']=source_warmup
    frame['is_warmup']=frame.price_is_warmup|source_warmup
    frame['alignment_status']=status
    frame['source_publication_timestamp']=candidate_time
    frame['source_age_seconds']=age
    source_open=indicator.bars.bar_open_timestamp
    source_close=indicator.bars.decision_timestamp
    for definition in indicator.buffer_definitions:
        checkpoint();column='buffer_'+str(definition.index);lag=definition.availability_lag_bars
        raw=indicator.bars[column].astype(float).shift(lag).to_numpy()[safe_indices].copy()
        raw[~usable]=np.nan
        frame[column]=raw
        origin=source_open.shift(lag).to_numpy()[safe_indices].astype(float)
        closed=source_close.shift(lag).to_numpy()[safe_indices].astype(float)
        available=publication[safe_indices].astype(float)
        origin[~has_source]=np.nan;closed[~has_source]=np.nan;available[~has_source]=np.nan
        available[np.isnan(origin)]=np.nan
        frame[column+'_source_timestamp']=origin
        frame[column+'_source_close_timestamp']=closed
        frame[column+'_availability_timestamp']=available
        valid=usable&np.isfinite(available)
        if (available[valid]>target[valid]).any() or (closed[valid]>available[valid]).any():
            raise ValueError('Noncausal source availability detected')
        progress({'stage':'aligned_buffer','index':definition.index,'rows':len(frame)})
    recipe=recipe_for(price,indicator,policy);dataset_id=digest(canonical_json(recipe))
    manifest={'dataset_format':FORMAT,'schema_version':1,'engine':ENGINE,
        'source_id':pm['source_id'],'symbol':pm['symbol'],'timeframe':pm['timeframe'],
        'source_timeframe':im['timeframe'],'clock_semantics':pm['clock_semantics'],'synthetic':pm['synthetic'],
        'snapshot_time':pm['snapshot_time'],
        'row_count':len(frame),'warmup_rows':int(frame.is_warmup.sum()),'indicator':im['indicator'],
        'provenance':{'price_dataset_id':price.dataset_id,'indicator_dataset_id':indicator.dataset_id,
            'policy':policy.to_dict(),'source_coverage_end':coverage_end,
            'price_extraction':pm['provenance'],'indicator_extraction':im['provenance'],
            'utc_mapping_verified':pm['provenance'].get('utc_mapping_verified') is True and im['provenance'].get('utc_mapping_verified') is True,
            'price_input_buffers':'discarded; price input contributes no indicator features',
            'data_interpretation':'mapped raw source values; original native bundles retained'}}
    diagnostics={'rows':len(frame),'warmup_rows':int(frame.is_warmup.sum()),'price_warmup_rows':int(frame.price_is_warmup.sum()),
        'indicator_warmup_rows':int(source_warmup.sum()),'source_rows':len(indicator.bars),
        'source_timeframe':im['timeframe'],'target_timeframe':pm['timeframe'],
        'alignment_status_counts':{str(k):int(v) for k,v in pd.Series(status).value_counts().items()},
        'buffer_columns':indicator.buffer_columns,'clock_semantics':pm['clock_semantics'],
        'synthetic':pm['synthetic'],'source_coverage_end':coverage_end,'policy':policy.to_dict(),
        'gap_count':price.diagnostics['gap_count'],'source_gap_count':indicator.diagnostics['gap_count'],
        'utc_mapping_verified':manifest['provenance']['utc_mapping_verified'],
        'per_buffer':{c:{'missing_mapped_raw':int(frame[c].isna().sum()),
            'missing_in_causal_view':int(frame[c].mask(frame[c].isin(b.sentinels)).isna().sum())}
            for c,b in zip(indicator.buffer_columns,indicator.buffer_definitions)},
        'inference':'causal alignment only; no statistical or profitability validation'}
    checkpoint()
    return AlignedDataset(frame,manifest,diagnostics,dataset_id)


def _safe_member(folder,name):
    if name not in (*ALIGNMENT_MEMBERS,'COMPLETE'):raise ValueError('Unknown alignment artifact member')
    path=folder/name
    for parent in (*path.parents,):
        if parent==folder.parent:break
        if is_link_or_reparse(parent.lstat()):raise ValueError('Alignment directory links/reparse points are not allowed')
    confined_hash(path,folder,lambda:False,MAX_BUNDLE_BYTES)
    return path


def load_alignment(folder):
    folder=Path(folder).resolve(strict=True)
    marker=json.loads(_safe_member(folder,'COMPLETE').read_text(encoding='utf-8'),parse_constant=reject_nonfinite_json)
    if (not isinstance(marker,dict) or set(marker)!={'dataset_format','schema_version','dataset_id','members'}
            or marker['dataset_format']!=FORMAT or type(marker['schema_version']) is not int or marker['schema_version']!=1
            or not isinstance(marker['members'],dict) or set(marker['members'])!=set(ALIGNMENT_MEMBERS)):
        raise ValueError('Invalid alignment completion/schema')
    for name,expected in marker['members'].items():
        if digest(_safe_member(folder,name).read_bytes())!=expected:raise ValueError('Alignment member checksum mismatch: '+name)
    recipe=json.loads((folder/'alignment.json').read_text(encoding='utf-8'),parse_constant=reject_nonfinite_json)
    if (not isinstance(recipe,dict) or set(recipe)!={'dataset_format','schema_version','engine','price_dataset_id','indicator_dataset_id','policy'}
            or recipe['dataset_format']!=FORMAT or type(recipe['schema_version']) is not int or recipe['schema_version']!=1 or recipe['engine']!=ENGINE):
        raise ValueError('Invalid alignment recipe/schema')
    price=load_bundle(folder/'inputs/price',native_only=True);indicator=load_bundle(folder/'inputs/indicator',native_only=True)
    policy=AlignmentPolicy.from_dict(recipe['policy'])
    expected=recipe_for(price,indicator,policy)
    if recipe!=expected or digest(canonical_json(expected))!=marker['dataset_id']:raise ValueError('Alignment input/recipe identity mismatch')
    result=align_datasets(price,indicator,policy)
    import pyarrow.parquet as pq
    metadata=pq.ParquetFile(folder/'aligned.parquet').metadata
    uncompressed=sum(metadata.row_group(i).column(j).total_uncompressed_size
        for i in range(metadata.num_row_groups) for j in range(metadata.num_columns))
    if metadata.num_rows!=len(result.bars) or metadata.num_columns!=len(result.bars.columns) or uncompressed>MAX_BUNDLE_BYTES:
        raise ValueError('Aligned Parquet shape/memory limit differs from the declared result')
    actual=pd.read_parquet(folder/'aligned.parquet')
    try:pd.testing.assert_frame_equal(actual,result.bars,check_exact=True)
    except AssertionError as error:raise ValueError('Aligned values differ from their native inputs/declared causal policy') from error
    if json.loads((folder/'diagnostics.json').read_text(encoding='utf-8'))!=result.diagnostics:raise ValueError('Alignment diagnostics differ from recomputed values')
    return result


def write_alignment(price_path,indicator_path,destination,policy,*,cancelled=lambda:False,progress=lambda value:None):
    price_path=Path(price_path);indicator_path=Path(indicator_path);destination=Path(destination).absolute()
    if destination.exists():raise ValueError('Use a new immutable alignment directory')
    price=load_bundle(price_path,native_only=True);indicator=load_bundle(indicator_path,native_only=True)
    result=align_datasets(price,indicator,policy,cancelled=cancelled,progress=progress)
    destination.parent.mkdir(parents=True,exist_ok=True)
    staging=destination.parent/('.alignment-'+uuid.uuid4().hex+'.tmp');staging.mkdir()
    try:
        for kind,source in (('price',price_path),('indicator',indicator_path)):
            target=staging/'inputs'/kind;target.mkdir(parents=True)
            for name in NATIVE_MEMBERS:
                if cancelled():raise AlignmentCancelled('Timeframe alignment cancelled; inputs retained')
                shutil.copyfile(source/name,target/name)
        copied_price=load_bundle(staging/'inputs/price',native_only=True)
        copied_indicator=load_bundle(staging/'inputs/indicator',native_only=True)
        if (copied_price.dataset_id,copied_indicator.dataset_id)!=(price.dataset_id,indicator.dataset_id):raise ValueError('Native input changed while copying')
        (staging/'alignment.json').write_bytes(canonical_json(recipe_for(price,indicator,policy)))
        result.bars.to_parquet(staging/'aligned.parquet',index=False)
        (staging/'diagnostics.json').write_bytes(canonical_json(result.diagnostics))
        members={name:digest((staging/name).read_bytes()) for name in ALIGNMENT_MEMBERS}
        (staging/'COMPLETE').write_bytes(canonical_json({'dataset_format':FORMAT,'schema_version':1,'dataset_id':result.dataset_id,'members':members}))
        if cancelled():raise AlignmentCancelled('Timeframe alignment cancelled; inputs retained')
        load_alignment(staging)
        if cancelled():raise AlignmentCancelled('Timeframe alignment cancelled; inputs retained')
        staging.rename(destination)
    finally:
        if staging.exists():
            # Only this uniquely created, verified sibling staging directory is
            # recursively removed. Never follow a substituted reparse point.
            if staging.resolve().parent!=destination.parent.resolve() or is_link_or_reparse(staging.lstat()):
                raise RuntimeError('Staging path changed; retained for explicit inspection')
            shutil.rmtree(staging)
    return result,destination
