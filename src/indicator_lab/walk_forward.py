"""Purged expanding/rolling logistic forecasts with one origin per fold/horizon."""
from dataclasses import dataclass,asdict
from importlib.metadata import version

import numpy as np
import pandas as pd

from .classification import LogisticSpec,logistic_preview,score_probabilities
from .domain import canonical_json,digest
from .normalization import NormalizationSpec
from .targets import TargetPolicy,research_targets


@dataclass(frozen=True)
class WalkForwardSpec:
    window:str='expanding'
    initial_train_rows:int=200
    test_rows:int=50
    rolling_train_rows:int=200
    minimum_train_samples:int=20
    max_folds:int=1000

    def __post_init__(self):
        if self.window not in ('expanding','rolling'):raise ValueError('Choose expanding or rolling training windows')
        for value,lower,upper in [(self.initial_train_rows,2,1000000),(self.test_rows,1,1000000),
                (self.rolling_train_rows,2,1000000),(self.minimum_train_samples,2,1000000),(self.max_folds,1,1000)]:
            if type(value) is not int or not lower<=value<=upper:raise ValueError('Declare bounded integer fold, window and training-support settings')
        if self.window=='rolling' and self.rolling_train_rows>self.initial_train_rows:raise ValueError('The initial training history must cover the rolling training window')
    def to_dict(self):return asdict(self)


def fold_plan(dataset,horizons,spec,model_spec=LogisticSpec()):
    if not isinstance(spec,WalkForwardSpec) or not isinstance(model_spec,LogisticSpec):raise ValueError('Declare walk-forward and model settings')
    if not horizons or len(set(horizons))!=len(horizons) or any(type(h) is not int or h<=0 for h in horizons):raise ValueError('Use unique positive actual-bar horizons')
    n=len(dataset.bars);first=spec.initial_train_rows+model_spec.embargo_rows
    if first>=n:raise ValueError('Initial training and embargo leave no test origins')
    count=int(np.ceil((n-first)/spec.test_rows))
    if count>spec.max_folds or count*len(horizons)>20000:raise ValueError('Fold plan exceeds the explicit budget; increase test length or reduce dates/horizons')
    if n*count*len(horizons)>20000000:raise ValueError('Walk-forward work budget exceeded; reduce dates/folds/horizons')
    plan=[];bars=dataset.bars
    for fold_id,start in enumerate(range(first,n,spec.test_rows)):
        stop=min(n,start+spec.test_rows);train_stop=start-model_spec.embargo_rows
        train_start=0 if spec.window=='expanding' else train_stop-spec.rolling_train_rows
        for h in horizons:
            definition={'dataset_id':dataset.dataset_id,'configuration_id':dataset.configuration_id,'fold_id':fold_id,'horizon':h,
                'train_start_row':train_start,'train_stop_row':train_stop,'test_start_row':start,'test_stop_row':stop,
                'train_first_decision':int(bars.decision_timestamp.iloc[train_start]),'train_last_decision':int(bars.decision_timestamp.iloc[train_stop-1]),
                'test_first_decision':int(bars.decision_timestamp.iloc[start]),'test_last_decision':int(bars.decision_timestamp.iloc[stop-1])}
            plan.append({**definition,'trial_id':digest(canonical_json(definition))})
    return plan


def probability_losses(truth,probabilities,classes):
    """The same binary/multiclass Brier and clipped log loss as score_probabilities."""
    truth=np.asarray(truth);probabilities=np.asarray(probabilities,dtype=float);classes=np.asarray(classes)
    hot=truth[:,None]==classes[None,:]
    brier=(probabilities[:,1]-hot[:,1])**2 if len(classes)==2 else ((probabilities-hot)**2).sum(axis=1)
    epsilon=np.finfo(float).eps;clipped=np.clip(probabilities,epsilon,1-epsilon)
    return brier,-np.sum(hot*np.log(clipped),axis=1)


def _score_rows(rows,classes,model_spec,*,fold_id,scope):
    records=[];class_rows=[];roc=[];calibration=[]
    truth=rows.target_direction;model=rows[[f'model_p_{value}' for value in classes]].to_numpy(dtype=float)
    baseline=rows[[f'baseline_p_{value}' for value in classes]].to_numpy(dtype=float)
    model_known=np.isfinite(model).all(axis=1);base_known=np.isfinite(baseline).all(axis=1);labels=truth.notna().to_numpy()
    matched=model_known&base_known;target_n=int((rows.validation_scope&~rows.is_warmup&truth.notna()).sum())
    for source,probabilities,available in [('model',model,matched),('baseline',baseline,matched),('available_baseline',baseline,base_known)]:
        scored=available&labels;metrics,per_class,curves,bins=score_probabilities(truth[scored].astype(int),probabilities[scored],classes,
            threshold=model_spec.probability_threshold,calibration_bins=model_spec.calibration_bins)
        metrics.update(source=source,horizon=int(rows.horizon.iloc[0]),fold_id=fold_id,scope=scope,target_n=target_n,
            test_origin_n=len(rows),forecast_n=int(available.sum()),pending_target_forecast_n=int((available&rows.target_pending).sum()),
            prediction_coverage=int(scored.sum())/target_n if target_n else None,forecast_coverage=int(available.sum())/len(rows) if len(rows) else None)
        records.append(metrics)
        for output,items in [(class_rows,per_class),(roc,curves),(calibration,bins)]:output.extend({'source':source,'horizon':int(rows.horizon.iloc[0]),'fold_id':fold_id,'scope':scope,**item} for item in items)
    return records,class_rows,roc,calibration


def _unfitted_predictions(bars,targets,horizons,fold,classes,reason):
    frames=[];models={}
    for h in horizons:
        frame=pd.DataFrame({'bar_open_timestamp':bars.bar_open_timestamp,'decision_timestamp':bars.decision_timestamp,'horizon':h,
            'target_direction':targets[f'close_direction_h{h}'],'return_pct':targets[f'return_pct_h{h}'],
            'endpoint_close_timestamp':bars.decision_timestamp.shift(-min(h,len(bars))),'eligible_train':False,'eligible_validation':False,
            'validation_scope':np.arange(len(bars))>=fold['test_start_row'],'missing_feature':True,'is_warmup':bars.is_warmup})
        for source in ['model','baseline']:
            frame[source+'_predicted_direction']=np.nan
            for value in classes:frame[f'{source}_p_{value}']=np.nan
        frames.append(frame);models[str(h)]={'status':'not_fit','reason':reason,'train_n':0,'validation_n':0,'baseline_class_probabilities':None}
    return {'predictions':pd.concat(frames,ignore_index=True),'inputs':bars[['bar_open_timestamp','decision_timestamp']].copy(),
        'metadata':{'models':models,'normalization':{},'feature_names':[]}}


def walk_forward_results(dataset,horizons,walk_spec=WalkForwardSpec(),normalization=NormalizationSpec(),model_spec=LogisticSpec(),*,
                         target_policy=TargetPolicy(0,'conditional_binary'),buffer_column=None,signals=None,all_buffers=False,
                         cancelled=lambda:False,progress=lambda done,total:None):
    plan=fold_plan(dataset,horizons,walk_spec,model_spec)
    if not isinstance(normalization,NormalizationSpec) or not isinstance(target_policy,TargetPolicy):raise ValueError('Declare normalization and target policy')
    bars=dataset.feature_frame();n=len(bars)
    if signals is not None:
        trace,summary=signals
        if (summary['dataset_id']!=dataset.dataset_id or summary['configuration_id']!=dataset.configuration_id
                or not trace.index.equals(bars.index) or not trace.bar_open_timestamp.equals(bars.bar_open_timestamp)):
            raise ValueError('Computed feature must match the complete dataset/configuration/bar grid')
    if type(all_buffers) is not bool:raise ValueError('Declare the single-configuration input selection')
    targets=research_targets(bars,horizons,target_policy,cancelled=cancelled);classes=[-1,1] if target_policy.neutral_mode=='conditional_binary' else [-1,0,1]
    forecasts=[];fold_inputs=[];boundaries=[];model_states={};normalizations={};feature_names={};done=0;cells=0
    for fold_id in dict.fromkeys(row['fold_id'] for row in plan):
        if cancelled():raise RuntimeError('Walk-forward cancelled')
        descriptors=[row for row in plan if row['fold_id']==fold_id];fold=descriptors[0]
        try:
            result=logistic_preview(dataset,horizons,normalization,model_spec,discovery_rows=fold['train_stop_row'],target_policy=target_policy,
                buffer_column=buffer_column,signals=signals,all_buffers=all_buffers,cancelled=cancelled,training_start_row=fold['train_start_row'],
                validation_stop_row=fold['test_stop_row'],minimum_train_samples=walk_spec.minimum_train_samples,predict_unlabelled=True,_prepared=(bars,targets))
        except ValueError as error:
            if not str(error).startswith(('No valid discovery values','No valid discovery categories')):raise
            result=_unfitted_predictions(bars,targets,horizons,fold,classes,str(error))
        model_states[str(fold_id)]=result['metadata']['models'];normalizations[str(fold_id)]=result['metadata']['normalization']
        feature_names[str(fold_id)]=result['metadata']['feature_names']
        matrix=result['inputs'];mask=(np.arange(n)>=fold['train_start_row'])&(np.arange(n)<fold['train_stop_row'])|(
            (np.arange(n)>=fold['test_start_row'])&(np.arange(n)<fold['test_stop_row']))
        matrix=matrix.loc[mask].copy();matrix.insert(0,'source_row',np.flatnonzero(mask));matrix.insert(0,'fold_id',fold_id);fold_inputs.append(matrix)
        cells+=matrix.size+len(descriptors)*(fold['test_stop_row']-fold['test_start_row'])*30
        if cells>8000000:raise ValueError('Walk-forward retained matrices exceed the cell budget; reduce dates/folds/inputs')
        for descriptor in descriptors:
            if cancelled():raise RuntimeError('Walk-forward cancelled')
            h=descriptor['horizon'];state=result['metadata']['models'][str(h)]
            original=result['predictions'].loc[result['predictions'].horizon.eq(h)].reset_index(drop=True)
            rows=original.iloc[fold['test_start_row']:fold['test_stop_row']].copy().reset_index(drop=True)
            rows.insert(0,'source_row',np.arange(fold['test_start_row'],fold['test_stop_row']));rows.insert(0,'fold_id',fold_id)
            rows['target_pending']=rows.endpoint_close_timestamp.isna()
            rows['neutral_excluded']=targets[f'close_neutral_h{h}'].iloc[fold['test_start_row']:fold['test_stop_row']].fillna(False).to_numpy()&(target_policy.neutral_mode=='conditional_binary')
            rows['model_status']=state['status'];rows['model_reason']=state['reason']
            known=np.isfinite(rows[[f'model_p_{value}' for value in classes]]).all(axis=1)&np.isfinite(rows[[f'baseline_p_{value}' for value in classes]]).all(axis=1)
            scored=known&rows.target_direction.notna();rows['matched_score']=scored
            for name in ['model_brier_loss','baseline_brier_loss','model_log_loss','baseline_log_loss']:rows[name]=np.nan
            for source in ['model','baseline']:
                losses=probability_losses(rows.loc[scored,'target_direction'].to_numpy(),rows.loc[scored,[f'{source}_p_{value}' for value in classes]].to_numpy(),classes)
                for metric,values in zip(['brier','log'],losses):rows.loc[scored,source+'_'+metric+'_loss']=values
            rows['brier_improvement']=rows.baseline_brier_loss-rows.model_brier_loss;rows['log_loss_improvement']=rows.baseline_log_loss-rows.model_log_loss
            forecasts.append(rows)
            target_n=int((~rows.is_warmup&rows.target_direction.notna()).sum());score_n=int(scored.sum())
            model_id=digest(canonical_json({'fold':descriptor,'spec':model_spec.to_dict(),'normalization':normalizations[str(fold_id)],'state':state}))
            boundaries.append({**descriptor,'n':score_n,'target_n':target_n,'forecast_n':int(known.sum()),'pending_target_forecasts':int((known&rows.target_pending).sum()),
                'train_n':state['train_n'],'train_scope_n':fold['train_stop_row']-fold['train_start_row'],
                'purged_training_rows':state.get('purged_training_rows',0),'training_label_end_max':state.get('training_label_end_decision_max'),
                'test_label_end_max':int(rows.loc[scored,'endpoint_close_timestamp'].max()) if score_n else None,
                'model_id':model_id,'status':state['status'],'reason':state['reason'],
                'trial_status':'empty' if not target_n else 'valid' if score_n else 'excluded'})
            done+=1;progress(done,len(plan))
    predictions=pd.concat(forecasts,ignore_index=True)
    if predictions.duplicated(['horizon','decision_timestamp']).any():raise ValueError('Duplicate test-origin prediction would violate the declared fold policy')
    metrics=[];class_rows=[];roc=[];calibration=[]
    for h,rows in predictions.groupby('horizon',sort=False):
        records,counts,curves,bins=_score_rows(rows,classes,model_spec,fold_id=-1,scope='aggregate')
        metrics.extend(records);class_rows.extend(counts);roc.extend(curves);calibration.extend(bins)
        for fold_id,fold_rows in rows.groupby('fold_id',sort=False):
            records,counts,curves,bins=_score_rows(fold_rows,classes,model_spec,fold_id=int(fold_id),scope='fold')
            metrics.extend(records);class_rows.extend(counts);roc.extend(curves);calibration.extend(bins)
    metrics=pd.DataFrame(metrics);stability=[]
    for h,rows in metrics.loc[metrics.scope.eq('fold')].groupby('horizon',sort=False):
        model=rows.loc[rows.source.eq('model')].set_index('fold_id');baseline=rows.loc[rows.source.eq('baseline')].set_index('fold_id')
        for metric in ['brier','log_loss','accuracy','balanced_accuracy','roc_auc_up']:
            sign=1 if metric in ('brier','log_loss') else -1;delta=sign*(baseline[metric]-model[metric]);valid=delta.notna()
            stability.append({'horizon':int(h),'metric':metric,'planned_folds':len(delta),'supported_folds':int(valid.sum()),
                'improved_folds':int(delta[valid].gt(0).sum()),'tied_folds':int(delta[valid].eq(0).sum()),
                'mean_fold_improvement':float(delta[valid].mean()) if valid.any() else None,
                'min_fold_improvement':float(delta[valid].min()) if valid.any() else None,'max_fold_improvement':float(delta[valid].max()) if valid.any() else None,
                'std_fold_improvement':float(delta[valid].std(ddof=1)) if int(valid.sum())>1 else None})
    recipe={'schema_version':1,'engine':'walk-forward.v1','dataset_id':dataset.dataset_id,'configuration_id':dataset.configuration_id,
        'horizons':list(horizons),'walk_spec':walk_spec.to_dict(),'model_spec':model_spec.to_dict(),'normalization_spec':normalization.to_dict(),
        'target_policy':target_policy.to_dict(),'buffer_column':buffer_column or dataset.buffer_columns[0],
        'input_buffers':list(dataset.buffer_columns) if all_buffers else [] if signals is not None else [buffer_column or dataset.buffer_columns[0]],
        'feature_definition':signals[1].get('feature_definition') if signals is not None else None,'all_buffers_same_configuration':all_buffers,'class_order':classes}
    metadata={**recipe,'preview_id':digest(canonical_json(recipe)),'models':model_states,'normalization':normalizations,'feature_names_by_fold':feature_names,
        'source_manifest':dataset.manifest,'data_diagnostics':dataset.diagnostics,'libraries':{name:version(name) for name in ['numpy','pandas','scipy','scikit-learn','matplotlib']},
        'fold_policy':'Contiguous nonoverlapping test-origin chunks; rolling/expanding training ends before each embargo; one forecast per source decision timestamp and horizon',
        'purging':'Training labels must end at or before that fold training cutoff. Test labels may mature after the test chunk, but remain missing beyond loaded source coverage.',
        'fitting':'Scalers/categories, coefficients and frequency baselines use only each declared past training window. Causal rolling transforms retain earlier history for warm-up. No threshold/C selection on test outcomes.',
        'scoring':'Model and baseline rows match exactly. available_baseline is a separate reference when a model cannot fit. Aggregate scores pool unique scored origins, not unweighted fold metrics.',
        'loss_units':'Brier and natural-log loss are dimensionless proper scoring losses; positive baseline-minus-model improvement is better. These are not trading returns.',
        'limitations':['Exploratory repeated walk-forward previews are not a locked final holdout or globally corrected adaptive search',
            'Fold scores are dependent; no independent-fold t-test or uncertainty/significance claim is inferred',
            'Robust loss-contrast inference, locked fitted-model integration, power/MDE and executable profitability remain required'],
        'serialization':'Numeric coefficients, per-fold normalization state and numeric matrices only; no executable model serialization'}
    return {'summary':pd.DataFrame(boundaries),'folds':pd.DataFrame(boundaries),'predictions':predictions,'metrics':metrics,
        'classes':pd.DataFrame(class_rows,columns=['source','horizon','fold_id','scope','class','support','predicted_count','true_positive',
            'precision','recall','precision_reason','recall_reason',*[f'predicted_{value}' for value in classes]]),
        'roc':pd.DataFrame(roc,columns=['source','horizon','fold_id','scope','class','fpr','tpr','threshold']),
        'calibration':pd.DataFrame(calibration,columns=['source','horizon','fold_id','scope','class','bin','left','right','n','mean_probability','observed_frequency']),
        'fold_inputs':pd.concat(fold_inputs,ignore_index=True),'stability':pd.DataFrame(stability),'input_bars':dataset.bars,'metadata':metadata}


def replay_predictions(result):
    """Replay exported numeric states/matrices; never refit or deserialize executable objects."""
    from .classification import probabilities_from_state
    metadata=result['metadata'];classes=metadata['class_order'];rows=result['predictions'];output=[]
    if rows.duplicated(['horizon','decision_timestamp']).any():raise ValueError('Replay cannot accept duplicate test origins')
    for (fold_id,h),predictions in rows.groupby(['fold_id','horizon'],sort=False):
        state=metadata['models'][str(fold_id)][str(h)];names=metadata['feature_names_by_fold'][str(fold_id)]
        matrix=result['fold_inputs'].loc[lambda data:data.fold_id.eq(fold_id)].set_index('source_row')
        if matrix.index.duplicated().any():raise ValueError('Replay matrix contains duplicate fold input rows')
        values=matrix.loc[predictions.source_row,names].to_numpy(dtype=float)
        known=np.isfinite(values).all(axis=1)&~predictions.is_warmup.to_numpy()&~predictions.missing_feature.to_numpy()
        record=predictions[['fold_id','horizon','source_row','decision_timestamp']].copy()
        model=np.full((len(record),len(classes)),np.nan);baseline=np.full_like(model,np.nan)
        if state['baseline_class_probabilities'] is not None:baseline[known]=state['baseline_class_probabilities']
        if state['status']=='fitted' and known.any():
            probabilities=probabilities_from_state(values[known],state);model[known]=0.
            for j,label in enumerate(state['fitted_classes']):model[known,classes.index(label)]=probabilities[:,j]
        for source,probabilities in [('model',model),('baseline',baseline)]:
            for j,label in enumerate(classes):record[f'{source}_p_{label}']=probabilities[:,j]
        output.append(record)
    return pd.concat(output,ignore_index=True)
