"""Walk-forward validation plots; scores and forecast losses are not trade returns."""
import numpy as np
import pandas as pd

from .classification_plots import draw_forecast_scores

PLOTS=('ROC','Calibration','Forecast probabilities','Confusion matrix','Fold scores','Fold improvement',
       'Cumulative loss improvement','Forecast coverage','Training / test windows')
SCORES={'brier':'Brier loss','log_loss':'Log loss (nats)','accuracy':'Accuracy','balanced_accuracy':'Balanced accuracy','roc_auc_up':'Upward ROC-AUC'}


def draw_walk_forward(figure,result,mode,*,horizon=None,fold_id=-1,label=1,metric='brier'):
    h=horizon or result['metadata']['horizons'][0];title=f'h={h} | walk-forward exploratory evaluation, not final holdout'
    if mode in PLOTS[:4]:
        frames={}
        for key in ['classes','roc','calibration']:
            data=result[key];frames[key]=data.loc[data.fold_id.eq(fold_id)&data.source.isin(['model','baseline'])]
        predictions=result['predictions'];frames['predictions']=predictions if fold_id<0 else predictions.loc[predictions.fold_id.eq(fold_id)]
        frames['metadata']=result['metadata']
        draw_forecast_scores(figure,frames,'Validation probabilities' if mode=='Forecast probabilities' else mode,h,label,
            title=title+(' | all unique origins' if fold_id<0 else f' | fold {fold_id}'))
        return
    figure.clear();ax=figure.add_subplot(111);ax.set_title(title,fontsize=10)
    rows=result['metrics'].loc[lambda data:data.horizon.eq(h)&data.scope.eq('fold')]
    if mode=='Fold scores':
        for source,name in [('model','Model'),('baseline','Matched training-frequency baseline')]:
            data=rows.loc[rows.source.eq(source)];ax.plot(data.fold_id,data[metric],marker='o',label=name)
        ax.set(xlabel='Fold (historical evaluation after labels mature)',ylabel=SCORES[metric]);ax.legend()
    elif mode=='Fold improvement':
        model=rows.loc[rows.source.eq('model')].set_index('fold_id');baseline=rows.loc[rows.source.eq('baseline')].set_index('fold_id')
        delta=baseline[metric]-model[metric]
        if metric not in ('brier','log_loss'):delta=-delta
        ax.bar(delta.index,delta.to_numpy(dtype=float),color='#4269a5');ax.axhline(0,color='black',linewidth=1)
        ax.set(xlabel='Fold',ylabel='Improvement over matched baseline: '+SCORES[metric])
    elif mode=='Cumulative loss improvement':
        data=result['predictions'].loc[lambda values:values.horizon.eq(h)&values.matched_score].sort_values('endpoint_close_timestamp')
        if len(data):
            dates=pd.to_datetime(data.endpoint_close_timestamp,unit='s',utc=True).dt.tz_localize(None)
            values=data['brier_improvement' if metric=='brier' else 'log_loss_improvement']
            ax.plot(dates,values.cumsum(),color='#4269a5');figure.autofmt_xdate()
        else:ax.text(.5,.5,'N/A: no scored forecast pairs',ha='center',transform=ax.transAxes)
        ax.axhline(0,color='grey',linewidth=1);ax.set(xlabel='Label endpoint/source time; UTC mapping unverified',
            ylabel='Cumulative dimensionless loss improvement (not equity)')
    elif mode=='Forecast coverage':
        data=rows.loc[rows.source.eq('model')];ax.bar(data.fold_id,data.forecast_coverage.to_numpy(dtype=float),color='#4269a5',label='Test-origin forecast coverage')
        ax.plot(data.fold_id,data.prediction_coverage,'o-',color='#db7f22',label='Mature-label scoring coverage')
        ax.set(xlabel='Fold',ylabel='Coverage fraction',ylim=(0,1.05));ax.legend()
    else:
        data=result['folds'].loc[lambda values:values.horizon.eq(h)]
        for row in data.itertuples():
            ax.barh(row.fold_id,row.train_stop_row-row.train_start_row,left=row.train_start_row,color='#4269a5',label='Training scope' if row.fold_id==0 else None)
            ax.barh(row.fold_id,row.test_start_row-row.train_stop_row,left=row.train_stop_row,color='grey',label='Embargo' if row.fold_id==0 else None)
            ax.barh(row.fold_id,row.test_stop_row-row.test_start_row,left=row.test_start_row,color='#db7f22',label='Test origins' if row.fold_id==0 else None)
        ax.set(xlabel='Actual source bar row; training labels crossing cutoff are purged',ylabel='Fold');ax.legend()
    ax.grid(alpha=.15)
