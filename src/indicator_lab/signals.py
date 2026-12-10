"""Versioned causal signal rules, explicit event/state and conflict semantics."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re

import numpy as np
import pandas as pd

from .domain import canonical_json,digest
from .features import ExpressionEngine,FeatureDefinition,validate_expression


@dataclass(frozen=True)
class SignalDefinition:
    configuration_id: str
    long_json: str
    short_json: str
    mode: str='state'
    conflict_policy: str='ambiguous'
    schema_version: int=1

    def __post_init__(self):
        if not isinstance(self.configuration_id,str) or not re.fullmatch('[a-f0-9]{64}',self.configuration_id):
            raise ValueError('Invalid signal configuration identity')
        if type(self.schema_version) is not int or self.schema_version!=1 or self.mode not in ('state','event'):
            raise ValueError('Unsupported signal schema/mode')
        if self.conflict_policy not in ('ambiguous','long_priority','short_priority','neutral'):
            raise ValueError('Choose an explicit conflict policy')
        for field in ('long_json','short_json'):
            text=getattr(self,field)
            if not isinstance(text,str) or len(text)>65536:
                raise ValueError('Signal expression exceeds bounds')
            node=json.loads(text)
            validate_expression(node,required_type='bool')
            object.__setattr__(self,field,canonical_json(node).decode())

    @classmethod
    def from_expressions(cls,configuration_id,long,short,mode='state',conflict_policy='ambiguous'):
        return cls(configuration_id,canonical_json(long).decode(),canonical_json(short).decode(),mode,conflict_policy)

    def to_dict(self):
        return {'schema_version':1,'configuration_id':self.configuration_id,'long':json.loads(self.long_json),
                'short':json.loads(self.short_json),'mode':self.mode,'conflict_policy':self.conflict_policy}

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,dict) or set(value)!={'schema_version','configuration_id','long','short','mode','conflict_policy'}:
            raise ValueError('Unexpected signal fields')
        if type(value['schema_version']) is not int or value['schema_version']!=1:
            raise ValueError('Unsupported signal schema')
        return cls.from_expressions(value['configuration_id'],value['long'],value['short'],value['mode'],value['conflict_policy'])

    @property
    def signal_id(self):
        return digest(canonical_json(self.to_dict()))


def as_events(state):
    return (state.eq(1)&state.shift().eq(0)).astype(float).where(state.notna()&state.shift().notna())


def definitions_from_schema(document):
    if (not isinstance(document,dict) or set(document)!={'schema_version','feature','signal'}
            or type(document['schema_version']) is not int or document['schema_version']!=1):
        raise ValueError('Unsupported exported feature/signal schema')
    feature=FeatureDefinition.from_dict(document['feature'])
    signal=SignalDefinition.from_dict(document['signal'])
    if feature.configuration_id!=signal.configuration_id:
        raise ValueError('Feature and signal must belong to one configuration')
    return feature,signal


def evaluate_signals(dataset,feature:FeatureDefinition,signal:SignalDefinition,*,max_trace_cells=8000000,cancelled=lambda:False):
    if feature.configuration_id!=dataset.configuration_id or signal.configuration_id!=dataset.configuration_id:
        raise ValueError('Features/signals may reference only this single indicator configuration')
    bars=dataset.feature_frame()
    engine=ExpressionEngine(bars,max_trace_cells=max_trace_cells,cancelled=cancelled)
    values=engine.evaluate(json.loads(feature.expression_json))
    long_state=engine.evaluate(json.loads(signal.long_json))
    short_state=engine.evaluate(json.loads(signal.short_json))
    long,short=(as_events(long_state),as_events(short_state)) if signal.mode=='event' else (long_state,short_state)
    known=long.notna()&short.notna()
    ambiguous=known&long.eq(1)&short.eq(1)
    action=pd.Series(np.where(long.eq(1)&~short.eq(1),1.,np.where(short.eq(1)&~long.eq(1),-1.,0.)),index=bars.index).where(known)
    if signal.conflict_policy=='long_priority':action=action.mask(ambiguous,1.)
    elif signal.conflict_policy=='short_priority':action=action.mask(ambiguous,-1.)
    eligible=known&~bars.is_warmup
    frame=bars.copy()
    frame['feature_value']=values
    frame['long_state']=long_state
    frame['short_state']=short_state
    frame['long_rule']=long
    frame['short_rule']=short
    frame['signal_known']=known
    frame['signal_eligible']=eligible
    frame['signal_ambiguous']=ambiguous
    frame['signal_action']=action.where(eligible)
    traces=engine.traces()
    frame=pd.concat([frame,traces],axis=1)
    summary={'configuration_id':dataset.configuration_id,'dataset_id':dataset.dataset_id,
             'feature_id':feature.feature_id,'signal_id':signal.signal_id,'mode':signal.mode,
             'conflict_policy':signal.conflict_policy,'missing_policy':'strict unknown propagation; never implicit false',
             'n_rows':len(bars),'n_warmup':int(bars.is_warmup.sum()),'n_known':int(known.sum()),
             'n_eligible':int(eligible.sum()),'n_missing':int((~known).sum()),
             'n_missing_feature':int(values.isna().sum()),
             'n_long':int((frame.signal_action==1).sum()),'n_short':int((frame.signal_action==-1).sum()),
             'n_neutral':int(((frame.signal_action==0)&~ambiguous).sum()),'n_ambiguous':int((ambiguous&eligible).sum()),
             'node_traces':{'node_'+key:node for key,node in engine.nodes.items()},
             'inference':'causal rule trace only; no significance, profitability or trade submission'}
    return frame,summary
