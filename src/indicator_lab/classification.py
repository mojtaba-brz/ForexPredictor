"""Purged chronological logistic-regression previews, never a final holdout."""
from __future__ import annotations

from dataclasses import asdict,dataclass
from importlib.metadata import version
import json
import warnings

import numpy as np
import pandas as pd

from .domain import canonical_json,digest
from .normalization import NormalizationSpec,fit_normalization,normalize_feature
from .targets import TargetPolicy,research_targets


@dataclass(frozen=True)
class LogisticSpec:
    regularization_c:float=1.
    max_iterations:int=1000
    tolerance:float=1e-8
    probability_threshold:float=.5
    calibration_bins:int=10
    embargo_rows:int=0
    seed:int=1729

    def __post_init__(self):
        for value in (self.regularization_c,self.tolerance,self.probability_threshold):
            if type(value) not in (int,float) or not np.isfinite(value):raise ValueError('Model parameters must be finite numbers')
        if self.regularization_c<=0 or self.tolerance<=0 or not 0<=self.probability_threshold<=1:
            raise ValueError('Require positive C/tolerance and a probability threshold in [0,1]')
        if (type(self.max_iterations) is not int or not 1<=self.max_iterations<=10000
                or type(self.calibration_bins) is not int or not 2<=self.calibration_bins<=50
                or type(self.embargo_rows) is not int or not 0<=self.embargo_rows<=100000
                or type(self.seed) is not int or not 0<=self.seed<=2**32-1):raise ValueError('Invalid iteration/bin/embargo/seed setting')

    def to_dict(self):return asdict(self)


def probabilities_from_state(inputs,state):
    """Replay numeric coefficients without deserializing executable model objects."""
    from scipy.special import expit,softmax
    values=np.asarray(inputs,dtype=float)
    scores=values@np.asarray(state['coefficients'],dtype=float).T+np.asarray(state['intercepts'],dtype=float)
    if len(state['fitted_classes'])==2:
        positive=expit(scores[:,0]);return np.column_stack([1-positive,positive])
    return softmax(scores,axis=1)


def score_probabilities(truth,probabilities,classes,*,threshold=.5,calibration_bins=10):
    """Explicit metrics/denominators on one matched evaluation sample."""
    from sklearn.metrics import log_loss,roc_auc_score,roc_curve
    raw_truth=np.asarray(truth);classes=np.asarray(classes)
    if (type(threshold) not in (int,float) or not np.isfinite(threshold) or not 0<=threshold<=1
            or type(calibration_bins) is not int or not 2<=calibration_bins<=50):raise ValueError('Declare a valid probability threshold and calibration bin count')
    if classes.tolist() not in ([-1,1],[-1,0,1]) or raw_truth.ndim!=1 or raw_truth.dtype.kind not in 'iuf' or not np.isfinite(raw_truth).all() or not np.isin(raw_truth,classes).all():
        raise ValueError('Truth and class order must use the declared direction labels without coercion')
    truth=raw_truth.astype(int);probabilities=np.asarray(probabilities,dtype=float);classes=classes.astype(int)
    if (probabilities.shape!=(len(truth),len(classes)) or not np.isfinite(probabilities).all()
            or np.any((probabilities<0)|(probabilities>1)) or not np.allclose(probabilities.sum(axis=1),1,atol=1e-12,rtol=0)
            or not np.isin(truth,classes).all()):raise ValueError('Scores require valid class probabilities on the same matched observations')
    metrics={name:None for name in ('brier','log_loss','roc_auc_up','roc_auc_macro','accuracy','balanced_accuracy','precision_macro','recall_macro')}
    metrics.update(n=len(truth),prediction_coverage=None,reason=None)
    per_class=[];curves=[];calibration=[]
    if not len(truth):
        metrics['reason']='No eligible validation observations'
        calibration=[{'class':int(label),'bin':index,'left':index/calibration_bins,'right':(index+1)/calibration_bins,
                      'n':0,'mean_probability':None,'observed_frequency':None} for label in classes for index in range(calibration_bins)]
        return metrics,per_class,curves,calibration
    binary=len(classes)==2
    predicted=np.where(probabilities[:,1]>=threshold,classes[1],classes[0]) if binary else classes[probabilities.argmax(axis=1)]
    one_hot=truth[:,None]==classes[None,:]
    metrics['brier']=float(np.mean((probabilities[:,1]-one_hot[:,1])**2)) if binary else float(np.mean(np.sum((probabilities-one_hot)**2,axis=1)))
    metrics['log_loss']=float(log_loss(truth,probabilities,labels=classes))
    metrics['accuracy']=float(np.mean(predicted==truth));metrics['prediction_coverage']=1.
    aucs=[];precisions=[];recalls=[];supported_recalls=[]
    for j,label in enumerate(classes):
        actual=truth==label;forecast=predicted==label;tp=int(np.sum(actual&forecast))
        precision=tp/int(forecast.sum()) if forecast.any() else None
        recall=tp/int(actual.sum()) if actual.any() else None
        precisions.append(precision);recalls.append(recall)
        if recall is not None:supported_recalls.append(recall)
        per_class.append({'class':int(label),'support':int(actual.sum()),'predicted_count':int(forecast.sum()),'true_positive':tp,
            'precision':precision,'recall':recall,'precision_reason':None if precision is not None else 'No predictions for this class',
            'recall_reason':None if recall is not None else 'No validation observations of this class',
            **{f'predicted_{int(other)}':int(np.sum(actual&(predicted==other))) for other in classes}})
        if actual.any() and (~actual).any():
            auc=float(roc_auc_score(actual,probabilities[:,j]));fpr,tpr,limits=roc_curve(actual,probabilities[:,j])
            curves += [{'class':int(label),'fpr':float(a),'tpr':float(b),'threshold':float(c)} for a,b,c in zip(fpr,tpr,limits)]
        else:auc=None
        aucs.append(auc)
        if label==1:metrics['roc_auc_up']=auc
        assignments=np.minimum((probabilities[:,j]*calibration_bins).astype(int),calibration_bins-1)
        for index in range(calibration_bins):
            selected=assignments==index;count=int(selected.sum())
            calibration.append({'class':int(label),'bin':index,'left':index/calibration_bins,'right':(index+1)/calibration_bins,'n':count,
                'mean_probability':float(probabilities[selected,j].mean()) if count else None,
                'observed_frequency':float(actual[selected].mean()) if count else None})
    metrics['balanced_accuracy']=float(np.mean(supported_recalls)) if supported_recalls else None
    metrics['precision_macro']=float(np.mean(precisions)) if all(v is not None for v in precisions) else None
    metrics['recall_macro']=float(np.mean(recalls)) if all(v is not None for v in recalls) else None
    metrics['roc_auc_macro']=float(np.mean(aucs)) if all(v is not None for v in aucs) else None
    undefined=[]
    if metrics['precision_macro'] is None:undefined.append('Macro precision undefined: class with no predictions')
    if metrics['recall_macro'] is None:undefined.append('Macro recall undefined: validation class absent')
    if metrics['roc_auc_macro'] is None:undefined.append('Macro ROC-AUC undefined: one-vs-rest class absent or constant')
    metrics['reason']='; '.join(undefined) or None
    return metrics,per_class,curves,calibration


def logistic_preview(dataset,horizons,normalization=NormalizationSpec(),model_spec=LogisticSpec(),*,
                     discovery_rows,target_policy=TargetPolicy(0,'conditional_binary'),buffer_column=None,
                     signals=None,all_buffers=False,cancelled=lambda:False,training_start_row=0,validation_stop_row=None,
                     minimum_train_samples=2,predict_unlabelled=False,_prepared=None):
    from sklearn.linear_model import LogisticRegression
    from sklearn.exceptions import ConvergenceWarning
    if not isinstance(model_spec,LogisticSpec) or not isinstance(target_policy,TargetPolicy):raise ValueError('Declare model and target settings')
    bars=dataset.feature_frame() if _prepared is None else _prepared[0];n=len(bars)
    if n*(20*len(horizons)+40)>8000000:raise ValueError('Model preview exceeds the cell budget; reduce range/horizons')
    if type(discovery_rows) is not int or not 1<=discovery_rows<n:raise ValueError('Use a proper discovery prefix before validation')
    if discovery_rows+model_spec.embargo_rows>=n:raise ValueError('Embargo leaves no validation observations')
    validation_stop_row=n if validation_stop_row is None else validation_stop_row
    if type(training_start_row) is not int or not 0<=training_start_row<discovery_rows:raise ValueError('Declare a valid past training window')
    if type(validation_stop_row) is not int or not discovery_rows+model_spec.embargo_rows<validation_stop_row<=n:raise ValueError('Declare a nonempty later evaluation window')
    if type(minimum_train_samples) is not int or not 2<=minimum_train_samples<=1000000 or type(predict_unlabelled) is not bool:raise ValueError('Declare minimum training support and pending-label prediction policy')
    if type(all_buffers) is not bool:raise ValueError('Declare single-configuration input selection')
    source_schema=None
    if all_buffers:
        sources={name:bars[name] for name in dataset.buffer_columns}
    elif signals is not None:
        trace,summary=signals
        if (summary['dataset_id']!=dataset.dataset_id or summary['configuration_id']!=dataset.configuration_id
                or not trace.index.equals(bars.index) or not trace.bar_open_timestamp.equals(bars.bar_open_timestamp)):
            raise ValueError('Computed feature belongs to another dataset/configuration/bar grid')
        sources={'computed_feature':trace.feature_value};source_schema=summary.get('feature_definition')
    else:
        column=buffer_column or dataset.buffer_columns[0]
        if column not in dataset.buffer_columns:raise ValueError('Select a buffer of this configuration')
        sources={column:bars[column]}
    fitted={};parts=[];feature_count=0
    for name,values in sources.items():
        if cancelled():raise RuntimeError('Model preview cancelled')
        fit=fit_normalization(bars,values,normalization,discovery_rows,start_row=training_start_row)
        feature_count+=len(json.loads(fit.state_json)['parameters']['categories']) if normalization.method=='discrete_one_hot' else 1
        if feature_count>512 or n*feature_count>8000000:raise ValueError('Model input matrix exceeds the feature/cell budget')
        transformed=normalize_feature(bars,values,fit)
        fitted[name]={'fit_id':fit.fit_id,**fit.to_dict()};parts.append(transformed.rename(columns=lambda column:name+'::'+column))
    inputs=pd.concat(parts,axis=1)
    if inputs.size>8000000 or inputs.shape[1]>512:raise ValueError('Model input matrix exceeds the feature/cell budget')
    finite=pd.Series(np.isfinite(inputs.to_numpy()).all(axis=1),index=bars.index)
    targets=research_targets(bars,horizons,target_policy,cancelled=cancelled) if _prepared is None else _prepared[1]
    classes=np.array([-1,1] if target_policy.neutral_mode=='conditional_binary' else [-1,0,1])
    positions=np.arange(n);validation_scope=(positions>=discovery_rows+model_spec.embargo_rows)&(positions<validation_stop_row)
    train_cutoff=int(bars.decision_timestamp.iloc[discovery_rows-1])
    predictions=[];metrics=[];class_rows=[];roc=[];calibration=[];models={}
    for h in horizons:
        if cancelled():raise RuntimeError('Model preview cancelled')
        label=targets[f'close_direction_h{h}'];endpoint_close=bars.decision_timestamp.shift(-min(h,n))
        train_scope=(positions>=training_start_row)&(positions<discovery_rows)
        purge=train_scope&((positions+min(h,n)>=discovery_rows)|endpoint_close.gt(train_cutoff).to_numpy())
        valid=finite&~bars.is_warmup&label.notna()
        training=train_scope&~purge&valid;validation=validation_scope&valid
        inference_scope=(validation_scope&finite&~bars.is_warmup) if predict_unlabelled else validation
        train_n=int(training.sum());validation_n=int(validation.sum())
        class_frequency=np.array([float(label[training].eq(value).mean()) if train_n else np.nan for value in classes])
        state={'status':'not_fit','reason':None,'train_n':train_n,'validation_n':validation_n,
            'purged_training_rows':int(purge.sum()),'training_label_end_decision_max':int(endpoint_close[training].max()) if train_n else None,
            'train_cutoff_decision_timestamp':train_cutoff,'training_class_counts':{str(int(value)):int(label[training].eq(value).sum()) for value in classes},
            'baseline_class_probabilities':class_frequency.tolist() if train_n else None,'warnings':[]}
        state['unseen_validation_classes']=[int(value) for value in classes if label[validation].eq(value).any() and not label[training].eq(value).any()]
        neutral=targets[f'close_neutral_h{h}'].fillna(False).to_numpy(dtype=bool)
        state.update(total_rows=n,training_scope_rows=int(train_scope.sum()),validation_scope_rows=int(validation_scope.sum()),
            embargo_rows=model_spec.embargo_rows,missing_feature_training=int((train_scope&~finite).sum()),
            missing_feature_validation=int((validation_scope&~finite).sum()),warmup_rows=int(bars.is_warmup.sum()),
            neutral_excluded_training=int((train_scope&neutral).sum()) if target_policy.neutral_mode=='conditional_binary' else 0,
            neutral_excluded_validation=int((validation_scope&neutral).sum()) if target_policy.neutral_mode=='conditional_binary' else 0,
            exclusion_counts_overlap=True)
        if predict_unlabelled:
            state['training_data_sha256']=digest(pd.concat([bars.loc[training,['bar_open_timestamp','decision_timestamp']],
                inputs.loc[training],label.loc[training].rename('target_direction')],axis=1).to_csv(index=False,float_format='%.17g',na_rep='NA').encode())
        probability=np.full((n,len(classes)),np.nan)
        baseline=np.full_like(probability,np.nan)
        if train_n:baseline[inference_scope]=class_frequency
        if train_n<minimum_train_samples:state['reason']=f'Fewer than {minimum_train_samples} eligible training observations'
        elif label[training].nunique()<2:state['reason']='Training labels contain only one class; logistic fit is undefined'
        elif not (inputs.loc[training].nunique()>1).any():state['reason']='All training feature columns are constant'
        else:
            estimator=LogisticRegression(C=model_spec.regularization_c,max_iter=model_spec.max_iterations,tol=model_spec.tolerance,
                solver='lbfgs',penalty='l2',fit_intercept=True,class_weight=None,random_state=model_spec.seed)
            try:
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter('always');estimator.fit(inputs.loc[training],label[training].astype(int))
                state['warnings']=[str(item.message) for item in caught]
                if not np.isfinite(estimator.coef_).all() or not np.isfinite(estimator.intercept_).all():raise ValueError('Solver returned nonfinite coefficients')
                state.update(fitted_classes=[int(v) for v in estimator.classes_],coefficients=estimator.coef_.tolist(),
                             intercepts=estimator.intercept_.tolist(),iterations=estimator.n_iter_.tolist())
                if any(issubclass(item.category,ConvergenceWarning) for item in caught):
                    state.update(status='not_converged',reason='Iteration/convergence limit reached; model predictions are not published')
                else:
                    state['status']='fitted'
                    if inference_scope.any():
                        native=estimator.predict_proba(inputs.loc[inference_scope])
                        if not np.isfinite(native).all():raise ValueError('Solver returned nonfinite probabilities')
                        for j,value in enumerate(estimator.classes_):probability[inference_scope,np.flatnonzero(classes==value)[0]]=native[:,j]
                        # Absent discovery classes are not learned on validation.
                        absent=~np.isin(classes,estimator.classes_);probability[np.ix_(inference_scope.to_numpy(),absent)]=0.
            except Exception as error:
                state.update(status='failed',reason=f'{type(error).__name__}: {error}');probability[:]=np.nan
        if cancelled():raise RuntimeError('Model preview cancelled')
        models[str(h)]=state
        prediction=pd.DataFrame({'bar_open_timestamp':bars.bar_open_timestamp,'decision_timestamp':bars.decision_timestamp,
            'horizon':h,'target_direction':label,'return_pct':targets[f'return_pct_h{h}'],
            'endpoint_close_timestamp':endpoint_close,'train_scope':train_scope,'purged_boundary':purge,
            'eligible_train':training,'validation_scope':validation_scope,'eligible_validation':validation,
            'missing_feature':~finite,'is_warmup':bars.is_warmup})
        for source,probs in [('model',probability),('baseline',baseline)]:
            available=np.isfinite(probs).all(axis=1)&inference_scope.to_numpy();score_available=available&label.notna().to_numpy()
            predicted=np.full(n,np.nan)
            if available.any():
                predicted[available]=np.where(probs[available,1]>=model_spec.probability_threshold,classes[1],classes[0]) if len(classes)==2 else classes[probs[available].argmax(axis=1)]
            prediction[source+'_predicted_direction']=predicted
            for j,value in enumerate(classes):prediction[f'{source}_p_{int(value)}']=probs[:,j]
            score,per_class,curves,calibrated=score_probabilities(label[score_available].astype(int),probs[score_available],classes,
                threshold=model_spec.probability_threshold,calibration_bins=model_spec.calibration_bins)
            score.update(horizon=h,source=source,status=state['status'] if source=='model' else 'training_frequency' if train_n else 'unavailable',
                train_n=train_n,validation_target_n=int((validation_scope&~bars.is_warmup&label.notna()).sum()),
                prediction_coverage=int(score_available.sum())/validation_n if validation_n else None,
                feature_coverage=validation_n/int((validation_scope&~bars.is_warmup&label.notna()).sum()) if (validation_scope&~bars.is_warmup&label.notna()).any() else None)
            if source=='model' and state['reason']:score['reason']=state['reason']
            metrics.append(score)
            class_rows += [{'horizon':h,'source':source,**item} for item in per_class]
            roc += [{'horizon':h,'source':source,**item} for item in curves]
            calibration += [{'horizon':h,'source':source,**item} for item in calibrated]
        predictions.append(prediction)
    recipe={'schema_version':1,'engine':'logistic_preview.v1','dataset_id':dataset.dataset_id,'configuration_id':dataset.configuration_id,
        'horizons':list(horizons),'discovery_rows':discovery_rows,'target_policy':target_policy.to_dict(),'model_spec':model_spec.to_dict(),
        'normalization':fitted,'feature_names':list(inputs.columns),'feature_definition':source_schema,'input_buffers':list(sources),
        'all_buffers_same_configuration':all_buffers,'class_order':[int(v) for v in classes]}
    if training_start_row or validation_stop_row!=n or minimum_train_samples!=2 or predict_unlabelled:
        recipe.update(training_start_row=training_start_row,validation_stop_row=validation_stop_row,
            minimum_train_samples=minimum_train_samples,predict_unlabelled=predict_unlabelled)
    metadata={**recipe,'preview_id':digest(canonical_json(recipe)),'models':models,
        'training_end_decision_timestamp':train_cutoff,'validation_start_decision_timestamp':int(bars.decision_timestamp.iloc[discovery_rows+model_spec.embargo_rows]),
        'libraries':{name:version(name) for name in ('numpy','pandas','scipy','scikit-learn')},
        'scoring_definitions':{'brier':'binary: mean squared P(up) error; three-way: mean sum of squared class errors (range 0–2)',
            'log_loss':'sklearn log_loss; float64 machine-epsilon clipping; identical matched validation dates for model/baseline when fitted',
            'balanced_accuracy':'mean recall over classes present in validation truth',
            'macro_precision_recall':'undefined if a required class denominator is zero; per-class counts/reasons retained',
            'binary_decision':'P(up) >= declared threshold', 'three_way_decision':'argmax; exact ties choose first class in [-1,0,1]',
            'roc':'one-vs-rest; undefined for absent/constant validation class; initial ROC threshold may be infinity',
            'calibration':'fixed equal-width probability bins [left,right), final bin includes 1; empty bins retained'},
        'split_policy':'Discovery training labels purged when their endpoint close crosses the discovery cutoff; optional embargo before later validation',
        'baseline':'Class frequencies on exactly the eligible purged discovery training rows; never validation frequencies',
        'preview_status':'Exploratory chronological validation, not a locked final holdout. Repeated previews may be used for selection and require fresh final evaluation.',
        'inference':'No dependence-aware intervals, hypothesis tests, multiplicity adjustment, or profitability claim',
        'serialization':'Numeric coefficients and input matrix only; no executable pickle/model object'}
    return {'predictions':pd.concat(predictions,ignore_index=True),'metrics':pd.DataFrame(metrics),
        'classes':pd.DataFrame(class_rows,columns=['horizon','source','class','support','predicted_count','true_positive',
            'precision','recall','precision_reason','recall_reason',*[f'predicted_{int(value)}' for value in classes]]),
        'roc':pd.DataFrame(roc,columns=['horizon','source','class','fpr','tpr','threshold']),
        'calibration':pd.DataFrame(calibration,columns=['horizon','source','class','bin','left','right','n','mean_probability','observed_frequency']),
        'inputs':pd.concat([bars[['bar_open_timestamp','decision_timestamp']],inputs],axis=1),'metadata':metadata}
