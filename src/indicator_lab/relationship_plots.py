"""Scientific plots of the exact paired observations; no analysis-time clipping."""
import numpy as np
import pandas as pd

PLOTS=('Scatter','Hexbin density','Return histogram','Return ECDF','Box by bin','Violin by bin',
       'Bin mean / median','Bin frequency','Up probability by bin','Paired time series')
ALL_BIN_PLOTS=('Box by bin','Violin by bin','Bin mean / median','Bin frequency','Up probability by bin')


def draw_relationship(figure,result,horizon,mode,selected_bin=None):
    frame,summary,metadata=result
    rows=frame.loc[frame.horizon.eq(horizon)];paired=rows.loc[rows.eligible]
    if mode in ALL_BIN_PLOTS:selected_bin=None
    selected=paired if selected_bin is None else paired.loc[paired.bin_id.eq(selected_bin)]
    bins=summary.loc[summary.horizon.eq(horizon)]
    figure.clear();ax=figure.add_subplot(111)
    scope={'post_discovery':'Post-discovery preview','discovery':'Discovery','all':'All dates (exploratory)'}[metadata['scope']]
    title=f"h={horizon} actual bars | {scope} | N={len(selected)}"
    ax.set_title(title,fontsize=10)
    x=selected.normalized_feature.to_numpy();y=selected.forward_return_pct.to_numpy()
    if not len(selected) and mode not in ('Box by bin','Violin by bin','Bin mean / median','Bin frequency','Up probability by bin','Paired time series'):
        ax.text(.5,.5,'N/A — no eligible observations',ha='center',transform=ax.transAxes);return
    if mode=='Scatter':
        ax.scatter(x,y,s=12,alpha=.5,rasterized=True,picker=5)
        ax.set(xlabel='Normalized feature',ylabel='Forward simple return (%)')
    elif mode=='Hexbin density':
        artist=ax.hexbin(x,y,gridsize=35,mincnt=1,bins='log');figure.colorbar(artist,ax=ax,label='Count (log colour scale)')
        ax.set(xlabel='Normalized feature',ylabel='Forward simple return (%)')
    elif mode=='Return histogram':
        edges=np.histogram_bin_edges(paired.forward_return_pct,bins=30)
        ax.hist(paired.forward_return_pct,bins=edges,alpha=.3,label=f'Matched baseline N={len(paired)}',density=True)
        ax.hist(y,bins=edges,alpha=.55,label=f'Selected N={len(y)}',density=True)
        ax.set(xlabel='Forward simple return (%)',ylabel='Density');ax.legend()
    elif mode=='Return ECDF':
        for values,label in [(paired.forward_return_pct.to_numpy(),'Matched baseline'),(y,'Selected')]:
            ordered=np.sort(values);ax.step(ordered,np.arange(1,len(ordered)+1)/len(ordered),where='post',label=label)
        ax.set(xlabel='Forward simple return (%)',ylabel='Empirical cumulative probability');ax.legend()
    elif mode in ('Box by bin','Violin by bin'):
        positions=[];groups=[]
        for position,(_,row) in enumerate(bins.iterrows()):
            values=paired.loc[paired.bin_id.eq(row.bin_id),'forward_return_pct'].to_numpy()
            if len(values):
                if mode=='Violin by bin' and (len(values)<2 or np.ptp(values)==0):ax.scatter([position],[values[0]],color='#2855a2')
                else:positions.append(position);groups.append(values)
        if groups:
            if mode=='Box by bin':ax.boxplot(groups,positions=positions,showfliers=True,whis=1.5)
            else:ax.violinplot(groups,positions=positions,showmedians=True,showextrema=True,bw_method='scott')
        ax.set_xticks(np.arange(len(bins)),[f"{v}\nN={n}" for v,n in zip(bins['bin'],bins.n)],rotation=35,ha='right')
        ax.set_ylabel('Forward simple return (%)')
    elif mode in ('Bin mean / median','Bin frequency','Up probability by bin'):
        positions=np.arange(len(bins));labels=[f"{v}\nN={n}" for v,n in zip(bins['bin'],bins.n)]
        if mode=='Bin mean / median':
            ax.plot(positions,bins.mean_return_pct,marker='o',label='Mean');ax.plot(positions,bins.median_return_pct,marker='s',label='Median')
            ax.set_ylabel('Forward simple return (%)');ax.legend()
        elif mode=='Bin frequency':ax.bar(positions,bins.frequency);ax.set_ylabel('Fraction of paired sample')
        else:
            ax.bar(positions,bins.p_up,color='#359f68')
            baseline=bins.baseline_p_up.dropna()
            if len(baseline):ax.axhline(baseline.iloc[0],color='black',linestyle='--',label='Matched baseline');ax.legend()
            ax.set(ylabel='P(up), descriptive',ylim=(0,1))
        ax.set_xticks(positions,labels,rotation=35,ha='right')
    elif mode=='Paired time series':
        # Both series share observation/decision t. Future labels are displayed
        # for retrospective research, never exposed as causal feature inputs.
        dates=pd.to_datetime(rows.decision_timestamp,unit='s',utc=True).dt.tz_localize(None)
        mask=rows.eligible if selected_bin is None else rows.eligible&rows.bin_id.eq(selected_bin)
        ax.plot(dates,rows.normalized_feature.where(mask),color='#2855a2',label='Feature at t')
        other=ax.twinx();other.plot(dates,rows.forward_return_pct.where(mask),color='#bb5d25',alpha=.7,label=f'Forward return h={horizon}')
        ax.set(xlabel='Decision/source time; UTC mapping unverified',ylabel='Normalized feature (own scale)')
        other.set_ylabel('Forward simple return (%)')
        ax.legend(loc='upper left');other.legend(loc='upper right');figure.autofmt_xdate()
    else:raise ValueError('Unknown relationship plot')
    ax.grid(alpha=.2)

