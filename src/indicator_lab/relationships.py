"""Feature/return relationships with discovery-fitted transforms and bins."""
from __future__ import annotations

import warnings
from importlib.metadata import version
import numpy as np
import pandas as pd

from .normalization import (NormalizationSpec,BinningSpec,fit_normalization,normalize_feature,
                            fit_bins,assign_bins,bin_label)
from .targets import TargetPolicy,research_targets


def correlation_diagnostics(x,y,*,discrete=False,neighbors=3,seed=1729):
    from scipy import stats
    from sklearn.feature_selection import mutual_info_regression
    x=np.asarray(x,dtype=float);y=np.asarray(y,dtype=float)
    if len(x)!=len(y) or not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError('Diagnostics require the same finite paired observations')
    result={'n':len(x),'pearson':None,'spearman':None,'kendall_tau_b':None,'mutual_information_nats':None,'warnings':[]}
    if len(x)<2:result['warnings'].append('Fewer than two paired observations');return result
    if len(np.unique(x))<2 or len(np.unique(y))<2:result['warnings'].append('Constant feature or return; dependence measures undefined');return result
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        for name,value in [('pearson',stats.pearsonr(x,y).statistic),('spearman',stats.spearmanr(x,y).statistic),
                           ('kendall_tau_b',stats.kendalltau(x,y,variant='b',method='asymptotic').statistic)]:
            result[name]=float(value) if np.isfinite(value) else None
        result['warnings'] += [str(item.message) for item in caught]
    if len(x)>neighbors:
        # Rare singleton discrete levels have no within-class neighbour; report
        # the estimator's inability rather than discard them without notice.
        _,counts=np.unique(x,return_counts=True)
        if discrete and np.any(counts<2):result['warnings'].append('MI unavailable: a discrete level has fewer than two observations')
        else:
            result['mutual_information_nats']=float(mutual_info_regression(x[:,None],y,discrete_features=discrete,
                n_neighbors=neighbors,random_state=seed,n_jobs=1)[0])
    else:result['warnings'].append(f'MI needs more than {neighbors} paired observations')
    return result


def relationship_results(dataset,horizons,normalization=NormalizationSpec(),binning=BinningSpec(),*,
                         discovery_rows,scope='post_discovery',buffer_column=None,signals=None,
                         category_index=0,discrete=False,target_policy=TargetPolicy(),cancelled=lambda:False):
    if scope not in ('discovery','post_discovery','all'):raise ValueError('Choose an explicit sample scope')
    bars=dataset.feature_frame();n=len(bars)
    if n*(20*len(horizons)+32)>8000000:raise ValueError('Relationship analysis exceeds the cell budget; reduce range/horizons')
    column=buffer_column or dataset.buffer_columns[0]
    if column not in dataset.buffer_columns:raise ValueError('Choose a buffer from this configuration')
    if signals is not None:
        trace,summary=signals
        if (summary['dataset_id']!=dataset.dataset_id or summary['configuration_id']!=dataset.configuration_id
                or not trace.index.equals(bars.index) or not trace.bar_open_timestamp.equals(bars.bar_open_timestamp)):
            raise ValueError('Computed feature does not match the dataset/configuration/bar grid')
        values=trace.feature_value.copy();feature_id=summary['feature_id']
    else:values=bars[column].copy();feature_id=column
    if cancelled():raise RuntimeError('Relationship calculation cancelled')
    fitted=fit_normalization(bars,values,normalization,discovery_rows)
    normalized=normalize_feature(bars,values,fitted)
    if type(category_index) is not int or not 0<=category_index<len(normalized.columns):raise ValueError('Choose an available encoded feature column')
    x=normalized.iloc[:,category_index]
    bins=fit_bins(bars,x,binning,discovery_rows);assignment=assign_bins(x,bins)
    targets=research_targets(bars,horizons,target_policy,cancelled=cancelled)
    frames=[];summaries=[];diagnostics=[]
    for h in horizons:
        if cancelled():raise RuntimeError('Relationship calculation cancelled')
        y=targets[f'return_pct_h{h}'];direction=targets[f'close_direction_h{h}']
        selected=np.ones(n,dtype=bool)
        if scope=='discovery':selected=(np.arange(n)<discovery_rows)&(np.arange(n)+min(h,n)<discovery_rows)
        elif scope=='post_discovery':selected=np.arange(n)>=discovery_rows
        eligible=selected&~bars.is_warmup&np.isfinite(x)&np.isfinite(y)&direction.notna()
        frame=pd.DataFrame({'bar_open_timestamp':bars.bar_open_timestamp,'decision_timestamp':bars.decision_timestamp,
            'horizon':h,'raw_feature':values,'normalized_feature':x,'forward_return_pct':y,
            'direction':direction,'bin_id':assignment,'is_discovery':np.arange(n)<discovery_rows,
            'is_warmup':bars.is_warmup,'in_selected_scope':selected,'eligible':eligible,
            'endpoint_timestamp':targets[f'endpoint_time_h{h}']})
        frames.append(frame)
        diagnostic=correlation_diagnostics(x[eligible],y[eligible],discrete=discrete or normalization.method=='discrete_one_hot')
        diagnostic.update(horizon=h,missing_feature=int(x.isna().sum()),missing_target=int(y.isna().sum()),
            warmup_rows=int(bars.is_warmup.sum()),neutral_excluded=int((selected&~bars.is_warmup&targets[f'close_neutral_h{h}'].fillna(False)).sum())
            if target_policy.neutral_mode=='conditional_binary' else 0)
        diagnostics.append(diagnostic)
        baseline=float(direction[eligible].eq(1).mean()) if eligible.any() else None
        for index in range(-1,len(bins.edges)):
            mask=eligible&assignment.eq(index).fillna(False);returns=y[mask];count=len(returns)
            p_up=float(direction[mask].eq(1).mean()) if count else None
            summaries.append({'horizon':h,'bin_id':index,'bin':bin_label(index,bins),'n':count,
                'frequency':count/int(eligible.sum()) if eligible.any() else None,
                'mean_return_pct':float(returns.mean()) if count else None,'median_return_pct':float(returns.median()) if count else None,
                'std_return_pct':float(returns.std(ddof=1)) if count>1 else None,
                **{f'q{q:02d}_return_pct':float(returns.quantile(q/100)) if count else None for q in (5,25,75,95)},
                'p_up':p_up,'p_down':float(direction[mask].eq(-1).mean()) if count else None,'p_flat':float(direction[mask].eq(0).mean()) if count else None,
                'baseline_p_up':baseline,'lift_up_pp':100*(p_up-baseline) if count else None})
    metadata={'schema_version':1,'engine':'relationships.v1','dataset_id':dataset.dataset_id,'configuration_id':dataset.configuration_id,'feature_id':feature_id,
        'feature_definition':signals[1].get('feature_definition') if signals else {'buffer_column':column},
        'feature_source':'last computed feature; no signal-action filter' if signals else 'selected buffer',
        'libraries':{name:version(name) for name in ('numpy','pandas','scipy','scikit-learn','matplotlib')},
        'horizons':list(horizons),'scope':scope,'discovery_rows':discovery_rows,
        'discovery_stop_decision_timestamp':int(bars.decision_timestamp.iloc[discovery_rows-1]),
        'normalization':fitted.to_dict(),'normalization_fit_id':fitted.fit_id,'encoded_columns':list(normalized.columns),
        'encoded_column':normalized.columns[category_index],'binning':bins.to_dict(),'bin_fit_id':bins.fit_id,
        'target_policy':target_policy.to_dict(),'correlations':diagnostics,
        'target_units':'simple percentage return, never ATR-normalized',
        'normalization_definitions':{'rolling_std':'population ddof=0','percentile':'midrank (less + 0.5*equal)/valid trailing count',
            'atr':'feature divided by causal SMA of true range; previous close required; no target scaling',
            'price_distance':'100*(feature-close)/abs(close)','fixed_scaling':'no clipping; out-of-range values retained',
            'unknown_category':'all encoded columns missing; no invented category'},
        'sample_definition':'Same finite paired rows in all diagnostics/plots; warm-up and declared neutral exclusions; discovery endpoints purged at discovery boundary',
        'fit_policy':'Only discovery feature values fit categories/scalers/bins; rolling windows use current and past known values',
        'preview_status':'Exploratory; post-discovery preview is not a locked final holdout',
        'inference':'Coefficients and MI estimates only; no significance test, confidence interval or economic conclusion',
        'mi_settings':{'estimator':'sklearn mutual_info_regression','neighbors':3,'seed':1729,'discrete_feature':discrete or normalization.method=='discrete_one_hot'}}
    return pd.concat(frames,ignore_index=True),pd.DataFrame(summaries),metadata
