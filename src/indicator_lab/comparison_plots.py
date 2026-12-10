"""Individual outcome comparisons; no indicator-to-indicator correlation plots."""
import numpy as np
import pandas as pd


COMPARISON_PLOTS=('Effects across horizons','Sample coverage','Differences from reference','Rank stability','By market / timeframe',
                  'Conditional return histogram','Conditional return ECDF','Conditional return boxplot','Conditional return violin','Selection / horizon heatmap')
COMPARISON_METRICS={'lift_up_pp':'Upward lift (percentage points)','mean_excess_return_pct':'Mean minus baseline (%)',
    'mean_return_pct':'Mean forward return (%)','p_up':'P(up)','pearson':'Feature / future-return Pearson',
    'spearman':'Feature / future-return Spearman','direction_accuracy':'Directional accuracy','coverage':'Selected / baseline count','rank':'Rank (lower is better)'}
PAIR_METRICS={'paired_accuracy_gap_pp':'Paired accuracy difference (percentage points)',
    'paired_signed_event_gap_pct':'Paired signed predictive event-return difference (%)',
    'conditional_mean_gap_pct':'Conditional mean gap (%); condition dates may differ',
    'conditional_up_gap_pp':'Conditional P(up) gap (pp); condition dates may differ'}


def draw_comparison(figure,result,mode,*,cohort_id=None,sample='common',metric='lift_up_pp',pair_metric='paired_accuracy_gap_pp',horizon=None):
    if mode not in COMPARISON_PLOTS or metric not in COMPARISON_METRICS or sample not in ('own','common','both'):
        raise ValueError('Choose a supported comparison plot/sample/metric')
    figure.clear();metadata=result['metadata'];selections=metadata['selections'];cohort_id=cohort_id or selections[0]['cohort_id']
    cohort=metadata['cohorts'][cohort_id];members=[s for s in selections if s['cohort_id']==cohort_id]
    from matplotlib import colormaps
    horizon=horizon or metadata['horizons'][0];colors={s['selection_id']:colormaps['tab20'](i) for i,s in enumerate(selections)}
    def caption(label):return label if len(label)<=40 else label[:37]+'...'
    title=f"{cohort['symbol']} {cohort['timeframe']} | {cohort['source_id'][:10]} | descriptive preview"
    samples=('own','common') if sample=='both' else (sample,)
    estimates=result['estimates']
    if mode=='Selection / horizon heatmap':
        axes=figure.subplots(1,len(samples),squeeze=False)[0];horizons=sorted(metadata['horizons']);ids=[s['selection_id'] for s in members]
        displayed=estimates.loc[estimates.cohort_id.eq(cohort_id)&estimates['sample'].isin(samples),metric].dropna().to_numpy(dtype=float)
        if metric in ('p_up','direction_accuracy','coverage'):options={'vmin':0,'vmax':1}
        elif metric=='rank':options={'vmin':1,'vmax':max(2.,float(displayed.max()) if displayed.size else len(members))}
        else:
            maximum=max(float(np.abs(displayed).max()) if displayed.size else 0,1e-12);options={'vmin':-maximum,'vmax':maximum}
        for ax,scope in zip(axes,samples):
            rows=estimates.loc[estimates.cohort_id.eq(cohort_id)&estimates['sample'].eq(scope)]
            matrix=rows.pivot(index='selection_id',columns='horizon',values=metric).reindex(index=ids,columns=horizons).to_numpy(dtype=float)
            count_column='accuracy_n' if metric=='direction_accuracy' or (metric=='rank' and metadata['specification']['rank_metric']=='direction_accuracy') else 'n'
            counts=rows.pivot(index='selection_id',columns='horizon',values=count_column).reindex(index=ids,columns=horizons).to_numpy()
            image=ax.imshow(np.ma.masked_invalid(matrix),aspect='auto',cmap='viridis' if metric in ('p_up','direction_accuracy','coverage','rank') else 'RdBu_r',**options)
            figure.colorbar(image,ax=ax,label=COMPARISON_METRICS[metric]);ax.set_xticks(range(len(horizons)),horizons)
            ax.set_yticks(range(len(members)),[caption(s['label']) for s in members]);ax.set(xlabel='Horizon (actual bars)',title=f"{cohort['symbol']} {cohort['timeframe']} | {scope}")
            if matrix.size<=400:
                for i in range(len(members)):
                    for j in range(len(horizons)):
                        value=matrix[i,j];text=(f'{value:.3g}' if np.isfinite(value) else 'N/A')+f'\nN={int(counts[i,j])}'
                        ax.text(j,i,text,ha='center',va='center',fontsize=8,bbox={'facecolor':'white','alpha':.65,'edgecolor':'none','pad':1})
        return
    if mode.startswith('Conditional return '):
        frames=[];baselines=[]
        for selection in members:
            data=result['samples'].loc[lambda values:values.selection_id.eq(selection['selection_id'])&values.horizon.eq(horizon)]
            for scope in samples:
                available=data['eligible_'+scope];selected=data.loc[available&data.condition,'forward_return_pct'].to_numpy(dtype=float)
                label=caption(selection['label'])+' | '+scope
                frames.append((label,selected,colors[selection['selection_id']]))
                baselines.append((label,data.loc[available,'forward_return_pct'].to_numpy(dtype=float),colors[selection['selection_id']]))
        ax=figure.add_subplot(111)
        if mode in ('Conditional return histogram','Conditional return ECDF'):
            pooled=np.concatenate([values for _,values,_ in frames+baselines])
            edges=np.histogram_bin_edges(pooled,bins=30) if len(pooled) else np.linspace(-1,1,31)
            for label,values,color in frames:
                if not len(values):ax.plot([],[],color=color,label=label+' | N=0');continue
                if mode.endswith('histogram'):ax.hist(values,bins=edges,density=True,histtype='step',color=color,label=f'{label} | N={len(values)}')
                else:
                    ordered=np.sort(values);ax.step(ordered,np.arange(1,len(values)+1)/len(values),where='post',color=color,label=f'{label} | N={len(values)}')
            # Each baseline uses that selection's own/common availability; it is not an independent sample.
            for label,values,color in baselines:
                if len(values):
                    if mode.endswith('histogram'):ax.hist(values,bins=edges,density=True,histtype='step',linestyle='--',color=color,alpha=.5,label=label+' baseline')
                    else:
                        ordered=np.sort(values);ax.step(ordered,np.arange(1,len(values)+1)/len(values),where='post',linestyle='--',color=color,alpha=.5,label=label+' baseline')
            ax.set(xlabel='Future '+('candle-body ' if metadata['specification']['target']=='body' else '')+'return (%)',
                ylabel='Probability density' if mode.endswith('histogram') else 'Empirical cumulative probability')
            if mode.endswith('ECDF'):ax.set_ylim(0,1)
            ax.legend(fontsize=7,ncol=2)
        else:
            for i,(label,values,color) in enumerate(frames):
                if not len(values):ax.text(0,i,'N/A',ha='center',va='center');continue
                if mode.endswith('boxplot'):
                    artists=ax.boxplot([values],positions=[i],orientation='horizontal',patch_artist=True,manage_ticks=False,showfliers=True,whis=1.5)
                    artists['boxes'][0].set(facecolor=color,alpha=.35)
                elif len(values)>1 and np.std(values)>0:
                    artists=ax.violinplot([values],positions=[i],orientation='horizontal',showmeans=False,showmedians=True,bw_method='scott')
                    artists['bodies'][0].set(facecolor=color,alpha=.35)
                else:ax.scatter([values[0]],[i],color=color,marker='o')
            ax.set_yticks(range(len(frames)),[label+f' | N={len(values)}' for label,values,_ in frames]);ax.set_xlabel('Future return (%)')
        ax.set_title(title+f' | h={horizon}\nAll selected outcomes retained; distributions are not confidence intervals');ax.grid(alpha=.2);return
    if mode=='Rank stability':
        ax,support=figure.subplots(2,1,sharex=True,height_ratios=[3,1])
        rows=result['stability'].loc[lambda values:values.cohort_id.eq(cohort_id)&values.horizon.eq(horizon)]
        for selection in members:
            data=rows.loc[rows.selection_id.eq(selection['selection_id'])].sort_values('asof_timestamp')
            dates=pd.to_datetime(data.asof_timestamp,unit='s',utc=True).dt.tz_localize(None)
            ax.plot(dates,data['rank'],marker='.',label=caption(selection['label']),color=colors[selection['selection_id']])
            support.plot(dates,data.metric_n,label=caption(selection['label']),color=colors[selection['selection_id']])
        ranking=COMPARISON_METRICS[metadata['specification']['rank_metric']]
        ax.invert_yaxis();ax.set(ylabel='Rank (average ties)',title=f"{title}\nh={horizon}; rank by {ranking}; only realized labels; common availability")
        ax.legend(fontsize=8);ax.grid(alpha=.2);support.set(ylabel='Metric N',xlabel='As-of source time; UTC mapping unverified');support.grid(alpha=.2)
        figure.autofmt_xdate();return
    ax=figure.add_subplot(111)
    if mode=='Effects across horizons':
        for selection in members:
            for scope in samples:
                rows=estimates.loc[estimates.selection_id.eq(selection['selection_id'])&estimates['sample'].eq(scope)].sort_values('horizon')
                ax.plot(rows.horizon,rows[metric],marker='o',linestyle='-' if scope=='common' else '--',
                    color=colors[selection['selection_id']],label=caption(selection['label'])+' | '+scope)
        ax.set(xlabel='Horizon (actual bars)',ylabel=COMPARISON_METRICS[metric],title=title);ax.set_xticks(sorted(metadata['horizons']))
        if metric in ('p_up','direction_accuracy','coverage'):ax.set_ylim(0,1)
        if metric=='rank':ax.invert_yaxis()
        ax.legend(fontsize=8,ncol=2)
    elif mode=='Sample coverage':
        labels=[caption(s['label']) for s in members];x=np.arange(len(members));width=.18
        for offset,(name,column,scope) in enumerate([('Own available','own_base_n','own'),('Common available','common_base_n','common'),
                ('Own condition','n','own'),('Common condition','n','common')]):
            values=[]
            for s in members:
                row=estimates.loc[estimates.selection_id.eq(s['selection_id'])&estimates.horizon.eq(horizon)&estimates['sample'].eq(scope)].iloc[0]
                values.append(row[column])
            ax.barh(x+(offset-1.5)*width,values,width,label=name)
        ax.set_yticks(x,labels);ax.set(xlabel='Count',title=title+f' | h={horizon}');ax.legend(fontsize=8)
    elif mode=='Differences from reference':
        rows=result['pairs'].loc[lambda values:values.cohort_id.eq(cohort_id)&values.horizon.eq(horizon)]
        if rows.empty:ax.text(.5,.5,'N/A: no non-reference selection in this cohort',ha='center',transform=ax.transAxes)
        else:
            values=rows[pair_metric].to_numpy(dtype=float);positions=np.arange(len(rows))
            ax.barh(positions,values,color=[colors[sid] for sid in rows.selection_id])
            for x,value,count in zip(positions,values,rows.paired_prediction_n if pair_metric.startswith('paired_') else rows.n):
                ax.annotate(f'{value:.4g} | N={int(count)}' if np.isfinite(value) else f'N/A | N={int(count)}',(value if np.isfinite(value) else 0,x),ha='left',va='center',fontsize=8)
            ax.set_yticks(positions,[caption(label) for label in rows.label])
            ax.set_title(title+f" | h={horizon}\nReference: {caption(rows.reference_label.iloc[0])}")
        ax.axvline(0,color='grey',linewidth=.8);ax.set_xlabel(PAIR_METRICS[pair_metric]);ax.margins(x=.2)
    else:
        rows=estimates.loc[estimates.horizon.eq(horizon)&estimates['sample'].eq('common' if sample=='both' else sample)]
        x=np.arange(len(rows));values=rows[metric].to_numpy(dtype=float)
        ax.barh(x,values,color=[colors[sid] for sid in rows.selection_id])
        for i,(value,count) in enumerate(zip(values,rows.n)):
            ax.annotate(f'N={int(count)}' if np.isfinite(value) else 'N/A',(value if np.isfinite(value) else 0,i),ha='left',va='center',fontsize=8)
        lookup={s['selection_id']:s for s in selections}
        labels=[f"{lookup[sid]['cohort']['symbol']} {lookup[sid]['cohort']['timeframe']} | {caption(lookup[sid]['label'])}" for sid in rows.selection_id]
        ax.set_yticks(x,labels);ax.set_xlabel(COMPARISON_METRICS[metric]);ax.margins(x=.2)
        ax.set_title(f'h={horizon} | separate market/timeframe samples; no pooled or cross-cohort paired inference')
        if metric=='rank':ax.invert_xaxis()
    ax.grid(axis='y',alpha=.2)
