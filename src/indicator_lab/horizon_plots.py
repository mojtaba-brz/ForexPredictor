"""Figures on exactly the retained horizon/regime samples; no equity curves."""
import json

import numpy as np
import pandas as pd


HORIZON_PLOTS=('Horizon heatmap','Forward return curves','Up probability curves','Rolling stability','Regime traces')
METRICS={'lift_up_pp':'Upward lift (percentage points)','mean_excess_return_pct':'Mean return minus baseline (%)',
         'mean_return_pct':'Mean forward return (%)','p_up':'P(up)','coverage':'Selected / baseline count','n':'Eligible count'}


def draw_horizons(figure,result,mode,*,axis='trend',group='All eligible',category=None,metric='lift_up_pp',horizon=None):
    if mode not in HORIZON_PLOTS or metric not in METRICS:raise ValueError('Choose a supported horizon plot and metric')
    figure.clear();metadata=result['metadata'];table=result['summary'];horizons=sorted(metadata['horizons'])
    categories=[v for v in metadata['categories'] if v['axis']==axis and (category is None or v['category']==category)]
    selected=table.loc[table.axis.eq(axis)&table.group.eq(group)]
    if category is not None:selected=selected.loc[selected.category.eq(category)]
    if mode=='Horizon heatmap':
        ax=figure.add_subplot(111);columns=[v['category'] for v in categories]
        matrix=selected.pivot(index='category',columns='horizon',values=metric).reindex(index=columns,columns=horizons).to_numpy(dtype=float)
        counts=selected.pivot(index='category',columns='horizon',values='n').reindex(index=columns,columns=horizons).to_numpy(dtype=float)
        finite=matrix[np.isfinite(matrix)];options={}
        if metric in ('p_up','coverage'):options={'vmin':0,'vmax':1}
        elif metric not in ('n',):
            limit=max(float(np.abs(finite).max()) if finite.size else 0,1e-12);options={'vmin':-limit,'vmax':limit}
        image=ax.imshow(np.ma.masked_invalid(matrix),aspect='auto',cmap='viridis' if metric in ('n','coverage','p_up') else 'RdBu_r',**options)
        figure.colorbar(image,ax=ax,label=METRICS[metric]);ax.set_xticks(range(len(horizons)),horizons)
        ax.set_yticks(range(len(categories)),[v['label'] for v in categories]);ax.set_xlabel('Horizon (actual bars)')
        if matrix.size<=400:
            for i in range(len(categories)):
                for j in range(len(horizons)):
                    value=matrix[i,j];count=counts[i,j]
                    text=f'{value:.3g}\nN={int(count)}' if np.isfinite(value) else f'N/A\nN={int(count)}'
                    ax.text(j,i,text,ha='center',va='center',fontsize=8,bbox={'facecolor':'white','alpha':.65,'edgecolor':'none','pad':1})
        ax.set_title(f'{group} | {axis} | {METRICS[metric]} (descriptive)')
    elif mode in ('Forward return curves','Up probability curves'):
        ax=figure.add_subplot(111);column='mean_return_pct' if mode=='Forward return curves' else 'p_up'
        baseline='baseline_mean_return_pct' if mode=='Forward return curves' else 'baseline_p_up'
        for item in categories:
            rows=selected.loc[selected.category.eq(item['category'])].sort_values('horizon')
            line=ax.plot(rows.horizon,rows[column],marker='o',label=item['label'])[0]
            ax.plot(rows.horizon,rows[baseline],linestyle='--',color=line.get_color(),alpha=.7,label=item['label']+' baseline')
            if len(categories)==1 and mode=='Forward return curves':
                ax.fill_between(rows.horizon.to_numpy(),rows.q25_return_pct.to_numpy(dtype=float),rows.q75_return_pct.to_numpy(dtype=float),
                    alpha=.12,color=line.get_color(),label='25-75% outcome quantiles (not CI)')
        ax.set(xlabel='Horizon (actual bars)',ylabel='Mean forward '+('body ' if metadata['target']=='body' else '')+'return (%)' if column=='mean_return_pct' else 'P(up)')
        if column=='p_up':ax.set_ylim(0,1)
        ax.set_xticks(horizons);ax.set_title(f'{group} | {axis} | forward outcomes; not compounded equity');ax.legend(fontsize=8,ncol=2)
        ax.grid(alpha=.2)
    elif mode=='Rolling stability':
        horizon=horizon or horizons[0];rows=result['rolling'].loc[lambda values:values.horizon.eq(horizon)&values.group.eq(group)]
        ax,support=figure.subplots(2,1,sharex=True,height_ratios=[3,1])
        dates=pd.to_datetime(rows.asof_decision_timestamp,unit='s',utc=True).dt.tz_localize(None)
        values=rows[metric] if metric in rows else rows.n/rows.baseline_n.replace(0,np.nan)
        ax.plot(dates,values,label=METRICS[metric]);ax.set_ylabel(METRICS[metric]);ax.legend(fontsize=8);ax.grid(alpha=.2)
        ax.set_title(f'{group} | h={horizon} | all regimes | only outcomes known by plotted time')
        support.plot(dates,rows.n,label='Selected N');support.plot(dates,rows.baseline_n,label='Baseline N',linestyle='--')
        support.set(ylabel='Count',xlabel='Decision/source time; UTC mapping unverified');support.legend(fontsize=8);support.grid(alpha=.2)
        figure.autofmt_xdate()
    else:
        rows=result['regimes'];state=metadata['regime_fit']['state'];axes=figure.subplots(3,1,sharex=True)
        dates=pd.to_datetime(rows.decision_timestamp,unit='s',utc=True).dt.tz_localize(None)
        axes[0].plot(dates,rows.trend_efficiency,color='#4269a5');axes[0].set_ylabel('Efficiency (0-1)')
        if state['trend_threshold'] is not None:axes[0].axhline(state['trend_threshold'],color='grey',linestyle='--',label='Discovery threshold')
        axes[1].plot(dates,rows.volatility_pct,color='#8b579d');axes[1].set_ylabel('Trailing volatility (%)')
        for value in state['volatility_thresholds'] or []:axes[1].axhline(value,color='grey',linestyle='--')
        axes[2].plot(dates,rows.source_hour,color='#359f68');axes[2].set(ylabel='Source-clock hour',xlabel='Decision/source time; UTC mapping unverified')
        end=pd.to_datetime(state['last_discovery_decision_timestamp'],unit='s',utc=True).tz_localize(None)
        for ax in axes:ax.axvspan(dates.iloc[0],end,color='grey',alpha=.1);ax.grid(alpha=.2)
        axes[0].set_title('Trailing price regimes | shaded discovery fits thresholds; full windows only');figure.autofmt_xdate()
