"""Frozen static logistic finalists on the existing one-opening native holdout ledger."""
import json
from pathlib import Path
import os
import uuid
import numpy as np
import pandas as pd
from .domain import canonical_json,digest
from .storage import load_bundle,Dataset
from .classification import logistic_preview,LogisticSpec,probabilities_from_state
from .normalization import NormalizationSpec,NormalizationFit,normalize_feature
from .targets import TargetPolicy,research_targets
from .forecast_inference import LossSample,LOSS_METRICS,analyse_loss_samples
from .statistics import ReliabilitySpec


def freeze_models(store,plan_id,candidates,horizons,spec,*,target_policy=TargetPolicy(0,'conditional_binary'),cancelled=lambda:False):
    entry=store.detail(plan_id);plan=entry['plan']
    if entry['status']!='reserved':raise ValueError('Freeze fitted models only on a reserved plan')
    if not isinstance(spec,ReliabilitySpec) or not 1<=len(candidates)<=16:raise ValueError('Declare inference settings and 1-16 model finalists')
    if not horizons or len(set(horizons))!=len(horizons) or any(type(h) is not int or h<=0 for h in horizons):raise ValueError('Declare unique positive actual-bar horizons')
    raw=load_bundle(Path(plan['source_path']))
    if raw.dataset_id!=plan['source_dataset_id']:raise ValueError('Reserved source changed')
    prefix=store.research_view(raw,plan['source_path'],'frozen logistic training');models=[]
    for options in candidates:
        if set(options)-{'normalization','model','all_buffers','buffer_column'}:raise ValueError('Unsupported static finalist option')
        if cancelled():raise RuntimeError('Model freeze cancelled before final opening')
        model=options.get('model',LogisticSpec());normalization=options.get('normalization',NormalizationSpec())
        preview=logistic_preview(prefix,horizons,normalization,model,discovery_rows=plan['split']['discovery_rows'],
            target_policy=target_policy,buffer_column=options.get('buffer_column'),all_buffers=options.get('all_buffers',False),predict_unlabelled=True,cancelled=cancelled)
        metadata=preview['metadata']
        # Training state and preprocessing only. No preliminary validation scores
        # or values are carried forward as fitted final-period inputs.
        candidate={key:metadata[key] for key in ['normalization','feature_names','input_buffers','class_order','models']}
        candidate.update(model_spec=model.to_dict(),configuration_id=raw.configuration_id)
        candidate['candidate_id']=digest(canonical_json(candidate));models.append(candidate)
    if len({c['candidate_id'] for c in models})!=len(models):raise ValueError('Do not freeze duplicate model aliases')
    tests=[{'candidate_id':c['candidate_id'],'horizon':h,'metric':metric,'null':0.} for c in models for h in horizons for metric in LOSS_METRICS]
    family={'schema_version':1,'engine':'frozen-logistic.v1','plan_sha256':digest(canonical_json(plan)),
        'candidates':models,'horizons':list(horizons),'target_policy':target_policy.to_dict(),'specification':spec.to_dict(),'tests':tests,
        'training_policy':'Static discovery-only coefficients, normalization and purged training-frequency baseline; validation may guide selection before freezing; no refit during final opening',
        'sample_policy':'Complete final-origin grid; common paired availability per horizon before loss estimation',
        'input_exposure_start':plan['source_first_open']}
    store.freeze(plan_id,family);return family


def final_predictions(plan,family,*,cancelled=lambda:False):
    raw=load_bundle(Path(plan['source_path']))
    if raw.dataset_id!=plan['source_dataset_id']:raise ValueError('Frozen source changed; final remains consumed')
    data=Dataset(raw.bars.loc[raw.bars.decision_timestamp.le(plan['split']['research_end'])].reset_index(drop=True),raw.manifest,raw.diagnostics,raw.dataset_id)
    bars=data.feature_frame();inside=bars.decision_timestamp.ge(plan['split']['holdout_first_decision'])
    targets=research_targets(bars,family['horizons'],TargetPolicy(**family['target_policy']),cancelled=cancelled)
    predictions=[];matrices=[];prepared=[]
    for candidate in family['candidates']:
        if cancelled():raise RuntimeError('Frozen model evaluation cancelled; final remains consumed')
        pieces=[]
        for name in candidate['input_buffers']:
            saved=candidate['normalization'][name]
            fit=NormalizationFit(NormalizationSpec(**saved['specification']),canonical_json(saved['state']).decode())
            if fit.fit_id!=saved['fit_id']:raise ValueError('Frozen normalization identity mismatch')
            pieces.append(normalize_feature(bars,bars[name],fit).rename(columns=lambda c:name+'::'+c))
        inputs=pd.concat(pieces,axis=1)[candidate['feature_names']];finite=np.isfinite(inputs).all(axis=1)&~bars.is_warmup
        matrices.append(pd.concat([bars[['decision_timestamp']],inputs],axis=1).assign(candidate_id=candidate['candidate_id']))
        classes=candidate['class_order']
        for h in family['horizons']:
            state=candidate['models'][str(h)];probs=np.full((len(bars),len(classes)),np.nan);base=probs.copy()
            if state['status']=='fitted':
                available=inside&finite
                native=probabilities_from_state(inputs.loc[available],state)
                for j,cls in enumerate(classes):probs[available,j]=native[:,state['fitted_classes'].index(cls)] if cls in state['fitted_classes'] else 0.
                base[available]=state['baseline_class_probabilities']
            truth=targets[f'close_direction_h{h}'];eligible=inside&finite&truth.notna()&np.isfinite(probs).all(axis=1)
            frame=pd.DataFrame({'decision_timestamp':bars.decision_timestamp,'target_direction':truth,'eligible':eligible,
                'candidate_id':candidate['candidate_id'],'horizon':h})
            for j,cls in enumerate(classes):frame[f'model_p_{cls}']=probs[:,j];frame[f'baseline_p_{cls}']=base[:,j]
            predictions.append(frame.loc[inside].reset_index(drop=True));prepared.append((candidate,h,probs[inside],base[inside],truth[inside].to_numpy(),eligible[inside].to_numpy()))
    from .walk_forward import probability_losses
    samples=[]
    for candidate,h,probs,base,truth,eligible in prepared:
        common=np.logical_and.reduce([item[-1] for item in prepared if item[1]==h])
        model_losses=probability_losses(truth[common],probs[common],candidate['class_order']);base_losses=probability_losses(truth[common],base[common],candidate['class_order'])
        for metric,a,b in zip(LOSS_METRICS,model_losses,base_losses):
            x=np.full(len(common),np.nan);y=x.copy();x[common]=a;y[common]=b
            frame=pd.DataFrame({'decision_timestamp':bars.loc[inside,'decision_timestamp'].to_numpy(),'model_loss':x,'baseline_loss':y,'eligible':common})
            samples.append(LossSample.from_frame(frame,{'candidate_id':candidate['candidate_id'],'cohort_id':digest(canonical_json(plan['market'])),
                'group':'Frozen model '+candidate['candidate_id'][:12],'horizon':h,'metric':metric,'class_count':len(candidate['class_order']),
                'units':'Brier score difference' if metric=='brier_improvement' else 'natural-log score difference (nats)'}))
    return samples,pd.concat(predictions,ignore_index=True),pd.concat(matrices,ignore_index=True),data.bars


TABLES=('samples','summary','intervals','influences','draws','predictions','model_inputs','input_bars')


def evaluate_models(store,plan_id,*,cancelled=lambda:False,progress=lambda done,total:None):
    if (store.detail(plan_id)['frozen'] or {}).get('engine')!='frozen-logistic.v1':raise ValueError('This evaluator requires a frozen logistic family')
    plan,family=store.open_final(plan_id)
    try:
        samples,predictions,inputs,bars=final_predictions(plan,family,cancelled=cancelled)
        options=dict(family['specification']);options['block_lengths']=tuple(options['block_lengths'])
        result=analyse_loss_samples(samples,ReliabilitySpec(**options),cancelled=cancelled,progress=progress)
        if len(result['summary'])!=len(family['tests']):raise ValueError('Incomplete frozen hypothesis family')
        result.update(predictions=predictions,model_inputs=inputs,input_bars=bars)
        result['metadata'].update(engine='frozen-logistic.v1',plan=plan,frozen_family=family,source={'horizons':family['horizons'],'cohort':plan['market']})
        result['metadata']['family'].update(family_id=store.detail(plan_id)['frozen_sha256'],tests=family['tests'],scope='Previously frozen static model/horizon/loss family on the one opened final period')
        destination=store.path.parent/'validation_results'/plan_id;destination.parent.mkdir(parents=True,exist_ok=True)
        staging=destination.parent/(plan_id+'.'+uuid.uuid4().hex+'.tmp');staging.mkdir();names=[]
        for name in TABLES:result[name].to_parquet(staging/(name+'.parquet'),index=False);names.append(name+'.parquet')
        (staging/'result.json').write_bytes(canonical_json(result['metadata']));names.append('result.json')
        (staging/'COMPLETE').write_bytes(canonical_json({'family_id':result['metadata']['family']['family_id'],'members':{n:digest((staging/n).read_bytes()) for n in names}}))
        if cancelled():raise RuntimeError('Frozen model evaluation cancelled; final remains consumed')
        if destination.exists():raise ValueError('Never overwrite a final result')
        os.replace(staging,destination);store.finish(plan_id,result_path=destination);return result
    except Exception as error:store.finish(plan_id,error=str(error));raise


def load_model_result(store,plan_id):
    entry=store.detail(plan_id)
    if entry['status']!='completed' or entry['frozen']['engine']!='frozen-logistic.v1':raise ValueError('No completed frozen logistic result')
    folder=Path(entry['result_path']);marker=json.loads((folder/'COMPLETE').read_text())
    expected={n+'.parquet' for n in TABLES}|{'result.json'}
    if set(marker['members'])!=expected or marker['family_id']!=entry['frozen_sha256']:raise ValueError('Final model result manifest mismatch')
    for name,sha in marker['members'].items():
        path=folder/name
        if path.is_symlink() or digest(path.read_bytes())!=sha:raise ValueError('Final model result checksum mismatch')
    metadata=json.loads((folder/'result.json').read_text())
    metadata.setdefault('source',{'horizons':entry['frozen']['horizons'],'cohort':entry['plan']['market']})
    return {**{n:pd.read_parquet(folder/(n+'.parquet')) for n in TABLES},'metadata':metadata}
