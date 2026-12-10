"""Bounded, checksummed walk-forward result reopening without estimator fitting."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from .domain import digest
from .storage import Dataset,reject_nonfinite_json
from .validation import ValidationStore,default_locks
from .walk_forward import WalkForwardSpec,replay_predictions,fold_plan
from .classification import LogisticSpec
from .normalization import NormalizationSpec
from .targets import TargetPolicy

TABLES=('summary','folds','predictions','metrics','classes','roc','calibration','fold_inputs','stability','input_bars')
MEMBERS={n+'.parquet' for n in TABLES}|{'walk-forward.json','walk-forward.png','walk-forward.svg'}


def load_walk_forward(path,locks=None,*,cancelled=lambda:False):
    folder=Path(path).resolve(strict=True)
    marker_path=folder/'COMPLETE'
    if marker_path.is_symlink() or marker_path.stat().st_size>100000:raise ValueError('Unsafe archive marker')
    marker=json.loads(marker_path.read_text(),parse_constant=reject_nonfinite_json)
    if set(marker['members'])!=MEMBERS:raise ValueError('Walk-forward archive member set mismatch')
    total=0
    for name in MEMBERS:
        if cancelled():raise RuntimeError('Saved-run import cancelled')
        member=folder/name
        if member.is_symlink() or not member.is_file() or member.stat().st_size>256*1024**2:raise ValueError('Unsafe or oversized saved-run member')
        total+=member.stat().st_size
        if total>512*1024**2:raise ValueError('Saved-run archive exceeds the byte budget')
        if digest(member.read_bytes())!=marker['members'][name]:raise ValueError('Saved-run checksum mismatch: '+name)
    metadata=json.loads((folder/'walk-forward.json').read_text(),parse_constant=reject_nonfinite_json)
    if metadata.get('schema_version')!=1 or metadata.get('engine')!='walk-forward.v1' or metadata.get('preview_id')!=marker['preview_id']:raise ValueError('Unsupported or inconsistent walk-forward identity')
    required={'walk_spec','model_spec','normalization_spec','target_policy','class_order','feature_definition','all_buffers_same_configuration','input_buffers','buffer_column','horizons','models','normalization','source_manifest','data_diagnostics','dataset_id','configuration_id','feature_names_by_fold'}
    if not required.issubset(metadata):raise ValueError('Saved-run definitions are incomplete')
    WalkForwardSpec(**metadata['walk_spec']);LogisticSpec(**metadata['model_spec']);NormalizationSpec(**metadata['normalization_spec']);TargetPolicy(**metadata['target_policy'])
    if metadata['class_order'] not in ([-1,1],[-1,0,1]):raise ValueError('Invalid saved class order')
    total_cells=0;uncompressed=0
    for name in TABLES:
        info=pq.ParquetFile(folder/(name+'.parquet')).metadata;cells=info.num_rows*info.num_columns;total_cells+=cells
        uncompressed+=sum(info.row_group(i).column(j).total_uncompressed_size for i in range(info.num_row_groups) for j in range(info.num_columns))
        if cells>8000000 or total_cells>24000000 or uncompressed>512*1024**2:raise ValueError('Saved arrays exceed explicit cell/decompression budget')
    result={}
    for name in TABLES:
        if cancelled():raise RuntimeError('Saved-run import cancelled')
        result[name]=pd.read_parquet(folder/(name+'.parquet'))
    result['metadata']=metadata;bars=result['input_bars'];forecasts=result['predictions'];folds=result['folds']
    if bars.empty or not bars.decision_timestamp.is_monotonic_increasing or bars.decision_timestamp.duplicated().any():raise ValueError('Invalid saved input chronology')
    if forecasts.duplicated(['horizon','decision_timestamp']).any() or folds.duplicated(['fold_id','horizon']).any():raise ValueError('Duplicate saved forecast/fold identities')
    if set(forecasts.horizon)!=set(metadata['horizons']):raise ValueError('Saved forecast horizons mismatch')
    if set(zip(forecasts.fold_id,forecasts.horizon))!=set(zip(folds.fold_id,folds.horizon)):raise ValueError('Saved forecasts contain unplanned fold/horizon pairs')
    data=Dataset(bars,metadata['source_manifest'],metadata['data_diagnostics'],metadata['dataset_id'])
    expected=pd.DataFrame(fold_plan(data,metadata['horizons'],WalkForwardSpec(**metadata['walk_spec']),LogisticSpec(**metadata['model_spec'])))
    keys=['fold_id','horizon'];columns=list(expected.columns)
    if not folds.sort_values(keys).reset_index(drop=True)[columns].equals(expected.sort_values(keys).reset_index(drop=True)):raise ValueError('Saved fold plan is incomplete or differs from its settings')
    for row in folds.itertuples():
        if not 0<=row.train_start_row<row.train_stop_row<=row.test_start_row<row.test_stop_row<=len(bars):raise ValueError('Saved fold crosses its declared boundary')
        predicted=forecasts.loc[forecasts.fold_id.eq(row.fold_id)&forecasts.horizon.eq(row.horizon)].sort_values('source_row')
        if not np.array_equal(predicted.source_row,np.arange(row.test_start_row,row.test_stop_row)) or not np.array_equal(predicted.decision_timestamp,bars.decision_timestamp.iloc[row.test_start_row:row.test_stop_row]):raise ValueError('Saved forecast origins are missing or misaligned')
        state=metadata['models'][str(row.fold_id)][str(row.horizon)]
        if state['training_label_end_decision_max'] is not None and state['training_label_end_decision_max']>int(bars.decision_timestamp.iloc[row.train_stop_row-1]):raise ValueError('Saved training labels cross the fold cutoff')
    replay=replay_predictions(result);keys=['fold_id','horizon','source_row','decision_timestamp'];columns=[f'{source}_p_{c}' for source in ('model','baseline') for c in metadata['class_order']]
    actual=forecasts.sort_values(keys).reset_index(drop=True);replayed=replay.sort_values(keys).reset_index(drop=True)
    if not actual[keys].equals(replayed[keys]) or not np.allclose(actual[columns],replayed[columns],atol=1e-12,rtol=1e-12,equal_nan=True):raise ValueError('Saved probabilities do not replay from the numeric model states')
    if cancelled():raise RuntimeError('Saved-run import cancelled')
    data=Dataset(bars,metadata['source_manifest'],metadata['data_diagnostics'],metadata['dataset_id'])
    ValidationStore(locks if locks is not None else default_locks()).observe(data,'saved walk-forward result reopening')
    return result
