"""Descriptive single-indicator research on explicitly matched samples."""
import numpy as np
import pandas as pd

from .targets import TargetPolicy,research_targets


def direction_results(dataset,horizons,policy=TargetPolicy(),*,target='close',buffer_column=None,signals=None,max_cells=8000000,cancelled=lambda:False,_prepared=None):
    if target not in ('close','body'):raise ValueError('Choose close-to-close or future candle body')
    bars=dataset.feature_frame() if _prepared is None else _prepared[0]
    if not bars.index.equals(dataset.bars.index) or not bars.bar_open_timestamp.equals(dataset.bars.bar_open_timestamp):raise ValueError('Prepared feature frame does not match the dataset grid')
    column=buffer_column or dataset.buffer_columns[0]
    if len(bars)*(20*len(horizons)+16)>max_cells:raise ValueError('Research exceeds the memory budget; choose fewer horizons or a smaller dataset')
    if column not in dataset.buffer_columns:raise ValueError('Choose a buffer from this dataset')
    targets=research_targets(bars,horizons,policy,cancelled=cancelled) if _prepared is None else _prepared[1].select(bars,horizons,policy)
    unknown=pd.Series(False,index=bars.index)
    if signals is not None:
        trace,summary=signals
        if summary['dataset_id']!=dataset.dataset_id or summary['configuration_id']!=dataset.configuration_id:
            raise ValueError('Signals belong to a different dataset/configuration')
        if not trace.index.equals(bars.index) or not trace.bar_open_timestamp.equals(bars.bar_open_timestamp):
            raise ValueError('Signals must align exactly to the complete chronological bar grid')
        unknown=~trace.signal_known
        known=trace.signal_eligible&~bars.is_warmup
        groups={'All eligible':pd.Series(True,index=bars.index),'Long':trace.signal_action.eq(1),
                'Short':trace.signal_action.eq(-1),'Neutral':trace.signal_action.eq(0)&~trace.signal_ambiguous,
                'Ambiguous':trace.signal_ambiguous}
    else:
        known=bars[column].notna()&np.isfinite(bars[column])&~bars.is_warmup
        groups={'All eligible':pd.Series(True,index=bars.index)}
    rows=[]
    for h in horizons:
        if cancelled():raise RuntimeError('Research calculation cancelled')
        outcome=targets[f'{target}_direction_h{h}']
        return_column=f'return_pct_h{h}' if target=='close' else f'future_body_pct_h{h}'
        movement=targets[return_column];target_ok=movement.notna()
        neutral=targets[f'{target}_neutral_h{h}'].fillna(False).astype(bool)
        base=known&outcome.notna()
        base_n=int(base.sum())
        baselines={name:float(outcome[base].eq(code).mean()) if base_n else None for name,code in [('up',1),('down',-1),('flat',0)]}
        base_up=baselines['up']
        for label,group in groups.items():
            selected=base&group;n=int(selected.sum());values=movement[selected]
            up=int(outcome[selected].eq(1).sum());down=int(outcome[selected].eq(-1).sum());flat=int(outcome[selected].eq(0).sum())
            p_up=up/n if n else None
            row={'horizon':h,'group':label,'n':n,'up':up,'down':down,'flat':flat,
                'p_up':p_up,'p_down':down/n if n else None,'p_flat':flat/n if n else None,
                'baseline_n':base_n,'baseline_p_up':base_up,
                'lift_up_pp':100*(p_up-base_up) if n and base_up is not None else None,
                'relative_lift_up':p_up/base_up if n and base_up else None,
                'mean_return_pct':float(values.mean()) if n else None,'median_return_pct':float(values.median()) if n else None,
                'std_return_pct':float(values.std(ddof=1)) if n>1 else None,
                **{f'q{q:02d}_return_pct':float(values.quantile(q/100)) if n else None for q in (5,25,75,95)},
                'coverage':n/base_n if base_n else None,'total_rows':len(bars),
                'missing_target':int((~target_ok).sum()),'warmup_rows':int(bars.is_warmup.sum()),
                'unknown_signal_rows':int(unknown.sum()),
                'neutral_excluded':int((known&group&target_ok&neutral).sum()) if policy.neutral_mode=='conditional_binary' else 0}
            for name,count in [('down',down),('flat',flat)]:
                p=count/n if n else None;baseline=baselines[name]
                row.update({f'baseline_p_{name}':baseline,f'lift_{name}_pp':100*(p-baseline) if n else None,
                            f'relative_lift_{name}':p/baseline if n and baseline else None})
            rows.append(row)
    table=pd.DataFrame(rows)
    metadata={'dataset_id':dataset.dataset_id,'configuration_id':dataset.configuration_id,'target':target,
        'horizons':list(horizons),'buffer_column':column,'target_policy':policy.to_dict(),'formulas':targets.attrs['formulas'],
        'sample_definition':'Same eligible dates for condition and baseline; warm-up/unknown inputs excluded; no filling',
        'signals':{k:v for k,v in signals[1].items() if k in ('feature_id','signal_id','mode','conflict_policy','feature_definition','signal_definition')} if signals else None,
        'inference':'Descriptive only. Confidence intervals, dependence-aware inference and multiplicity remain Phase 4.'}
    return table,targets,metadata


def describe_outcomes(values,directions):
    n=len(values)
    def finite(value):return float(value) if np.isfinite(value) else None
    # Scaling protects descriptive summaries from intermediate overflow without trimming.
    scale=float(values.abs().max()) if n else 1.
    scaled=values/(scale if scale else 1.)
    with np.errstate(over='ignore',invalid='ignore'):
        mean=finite(scaled.mean()*scale) if n else None
        std=finite(scaled.std(ddof=1)*scale) if n>1 else None
        quantiles={f'q{q:02d}_return_pct':finite(scaled.quantile(q/100)*scale) if n else None for q in (5,25,75,95)}
    return {'n':n,'up':int(directions.eq(1).sum()),'down':int(directions.eq(-1).sum()),'flat':int(directions.eq(0).sum()),
        'p_up':float(directions.eq(1).mean()) if n else None,'p_down':float(directions.eq(-1).mean()) if n else None,
        'p_flat':float(directions.eq(0).mean()) if n else None,
        'mean_return_pct':mean,'median_return_pct':finite(scaled.median()*scale) if n else None,
        'std_return_pct':std,**quantiles}

