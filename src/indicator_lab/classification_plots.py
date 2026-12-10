"""Shared forecast score plots; no GUI or fitting dependencies."""
import pandas as pd


def draw_forecast_scores(figure,result,mode,h,label,*,title=None):
    figure.clear();ax=figure.add_subplot(111)
    meta=result['metadata'];ax.set_title(title or f'h={h} | chronological validation preview (not final holdout)',fontsize=10)
    if mode in ('ROC','Calibration'):
        rows=result['roc' if mode=='ROC' else 'calibration']
        rows=rows.loc[rows.horizon.eq(h)&rows['class'].eq(label)]
        drawn=False
        for source in ['model','baseline']:
            selected=rows.loc[rows.source.eq(source)]
            if mode=='ROC' and len(selected):ax.plot(selected.fpr,selected.tpr,label=source);drawn=True
            elif mode=='Calibration':
                selected=selected.loc[selected.n.gt(0)]
                if len(selected):ax.plot(selected.mean_probability,selected.observed_frequency,marker='o',label=source);drawn=True
        ax.plot([0,1],[0,1],'--',color='grey',label='Reference diagonal');ax.set(xlim=(0,1),ylim=(0,1))
        ax.set_xlabel('False positive rate' if mode=='ROC' else 'Mean predicted probability');ax.set_ylabel('True positive rate' if mode=='ROC' else 'Observed class frequency')
        if not drawn:ax.text(.5,.4,'N/A — missing class or unavailable fit',ha='center',transform=ax.transAxes)
        ax.legend()
    elif mode=='Validation probabilities':
        rows=result['predictions'].loc[lambda values:values.horizon.eq(h)]
        name=f'model_p_{label}';base=f'baseline_p_{label}'
        dates=pd.to_datetime(rows.decision_timestamp,unit='s',utc=True).dt.tz_localize(None)
        if name in rows:
            ax.plot(dates,rows[name],label='Model');ax.plot(dates,rows[base],label='Training-frequency baseline');ax.legend()
        else:ax.text(.5,.5,'N/A — this class is excluded by the target policy',ha='center',transform=ax.transAxes)
        ax.set(ylabel='Predicted class probability',ylim=(0,1),xlabel='Decision/source time; UTC mapping unverified');figure.autofmt_xdate()
    else:
        rows=result['classes'];rows=rows.loc[rows.horizon.eq(h)&rows.source.eq('model')];classes=meta['class_order']
        if len(rows):
            matrix=rows.set_index('class')[[f'predicted_{v}' for v in classes]].reindex(classes).to_numpy()
            image=ax.imshow(matrix,cmap='Blues');figure.colorbar(image,ax=ax,label='Count')
            for i in range(len(classes)):
                for j in range(len(classes)):ax.text(j,i,str(int(matrix[i,j])),ha='center',va='center')
            ax.set_xticks(range(len(classes)),classes);ax.set_yticks(range(len(classes)),classes)
            ax.set(xlabel='Predicted direction',ylabel='Actual direction')
        else:ax.text(.5,.5,'N/A — no fitted validation predictions',ha='center',transform=ax.transAxes)
    ax.grid(alpha=.15)
