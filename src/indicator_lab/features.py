"""Causal single-configuration expression DAGs. No eval or executable Python."""
from __future__ import annotations

import ast
from dataclasses import dataclass
import json
import math
import re

import numpy as np
import pandas as pd

from .domain import canonical_json, digest

BAR_FIELDS = {'open','high','low','close','tick_volume','real_volume','spread_points','bar_open_timestamp'}
ARITHMETIC = {'add','sub','mul','div','mod','pow'}
COMPARISONS = {'gt','ge','lt','le','eq','ne'}
FUNCTION_ARITY = {
    'abs':1,'sign':1,'minimum':2,'maximum':2,'lag':2,'change':2,'slope':2,
    'second_difference':2,'cross_above':2,'cross_below':2,'distance':2,'distance_pct':2,
    'relative_band':3,'rolling_min':(2,3),'rolling_max':(2,3),'rolling_mean':(2,3),'rolling_std':(2,3),
    'rolling_percentile':(2,3),'rolling_quantile':(3,4),'persistence':2,'bars_since':1,
    'color_change':1,'state_transition':3,'rising':2,'falling':2,'divergence':3,
}
BOOL_FUNCTIONS = {'cross_above','cross_below','persistence','color_change','state_transition','rising','falling'}
WINDOW_FUNCTIONS = {'lag','change','slope','second_difference','rolling_min','rolling_max','rolling_mean',
                    'rolling_std','rolling_percentile','rolling_quantile','persistence','rising','falling','divergence'}


class FeatureCancelled(RuntimeError):pass


def validate_expression(node: dict, columns=None, *, required_type=None):
    visited = 0
    def walk(value, depth=0):
        nonlocal visited
        visited += 1
        if visited > 512 or depth > 32 or not isinstance(value, dict):
            raise ValueError('Expression exceeds bounded DAG depth/size or has an invalid node')
        op = value.get('op')
        if op == 'const':
            if set(value) != {'op','value'} or type(value['value']) not in (int,float,bool):
                raise ValueError('Constants must be finite numbers or booleans')
            try:
                valid = math.isfinite(value['value']) and abs(value['value']) <= 1e100
            except OverflowError:
                valid = False
            if not valid:
                raise ValueError('Constant outside finite expression bounds')
            return 'bool' if type(value['value']) is bool else 'numeric'
        if op == 'column':
            name = value.get('name')
            if (set(value) != {'op','name'} or not isinstance(name,str)
                    or (name not in BAR_FIELDS and not re.fullmatch(r'buffer_\d+',name))
                    or (columns is not None and name not in columns)):
                raise ValueError('Unknown/future/external column: ' + str(name))
            return 'numeric'
        if set(value) != {'op','args'} or not isinstance(value.get('args'),list):
            raise ValueError('Only explicit operation nodes and argument lists are allowed')
        args = value['args']
        if op in ARITHMETIC | COMPARISONS:
            arity = 2
        elif op in {'neg','not'}:
            arity = 1
        elif op in {'and','or'}:
            arity = len(args)
            if arity < 2:
                raise ValueError('AND/OR groups need at least two conditions')
        else:
            arity = FUNCTION_ARITY.get(op)
        if arity is None or (len(args) not in arity if isinstance(arity,tuple) else len(args)!=arity):
            raise ValueError('Unsupported operator/argument count: ' + str(op))
        kinds = [walk(a,depth+1) for a in args]
        if op in {'and','or','not'}:
            if any(k != 'bool' for k in kinds):
                raise ValueError('Boolean groups require explicit conditions, not numeric truthiness')
            return 'bool'
        if op in {'eq','ne'} and len(set(kinds))==1:
            return 'bool'
        if op in {'persistence','bars_since'}:
            if kinds[0] != 'bool':
                raise ValueError(op + ' requires a boolean condition')
        elif any(k != 'numeric' for k in kinds):
            raise ValueError(op + ' requires numeric arguments')
        if op in WINDOW_FUNCTIONS:
            window_position = 2 if op == 'divergence' else 1
            window = args[window_position]
            low = 0 if op == 'lag' else 2 if op == 'slope' or op == 'divergence' else 1
            if window.get('op') != 'const' or type(window.get('value')) is not int or not low <= window['value'] <= 100000:
                raise ValueError('Past-only integer window/lag required; no negative/future lag')
        if op == 'rolling_quantile' and (args[2].get('op') != 'const' or type(args[2].get('value')) not in (float,int) or not 0 <= args[2]['value'] <= 1):
            raise ValueError('Rolling quantile must be a fixed value in [0,1]')
        if op.startswith('rolling_'):
            base=3 if op=='rolling_quantile' else 2
            if len(args)>base and (args[base].get('op')!='const' or type(args[base].get('value')) is not int or not 1<=args[base]['value']<=args[1]['value']):
                raise ValueError('Rolling min_periods must be an explicit integer in [1,window]')
        if op == 'pow' and (args[1].get('op') != 'const' or abs(args[1]['value']) > 16):
            raise ValueError('Power requires a bounded constant exponent')
        if op == 'state_transition' and any(a.get('op') != 'const' for a in args[1:]):
            raise ValueError('Transition states must be explicit numeric constants')
        return 'bool' if op in COMPARISONS | BOOL_FUNCTIONS else 'numeric'
    result = walk(node)
    if required_type is not None and result != required_type:
        raise ValueError('Expression must produce ' + required_type)
    return result


def compile_expression(text: str, columns=None):
    if not isinstance(text,str) or len(text) > 16384:
        raise ValueError('Expression text exceeds 16384 characters')
    try:
        parsed = ast.parse(text,mode='eval')
    except (SyntaxError, RecursionError) as error:
        raise ValueError('Invalid restricted expression syntax') from error
    binary = {ast.Add:'add',ast.Sub:'sub',ast.Mult:'mul',ast.Div:'div',ast.Mod:'mod',ast.Pow:'pow'}
    compare = {ast.Gt:'gt',ast.GtE:'ge',ast.Lt:'lt',ast.LtE:'le',ast.Eq:'eq',ast.NotEq:'ne'}
    count = 0
    def convert(value,depth=0):
        nonlocal count
        count += 1
        if count > 512 or depth > 32:
            raise ValueError('Expression too large/deep')
        if isinstance(value,ast.Constant) and type(value.value) in (float,int,bool):
            return {'op':'const','value':value.value}
        if isinstance(value,ast.Name):
            return {'op':'column','name':value.id}
        if isinstance(value,ast.UnaryOp):
            inner = convert(value.operand,depth+1)
            if isinstance(value.op,ast.USub):
                if inner['op']=='const' and type(inner['value']) in (int,float):
                    return {'op':'const','value':-inner['value']}
                return {'op':'neg','args':[inner]}
            if isinstance(value.op,ast.Not):
                return {'op':'not','args':[inner]}
        if isinstance(value,ast.BinOp) and type(value.op) in binary:
            return {'op':binary[type(value.op)],'args':[convert(value.left,depth+1),convert(value.right,depth+1)]}
        if isinstance(value,ast.BoolOp) and isinstance(value.op,(ast.And,ast.Or)):
            return {'op':'and' if isinstance(value.op,ast.And) else 'or','args':[convert(v,depth+1) for v in value.values]}
        if isinstance(value,ast.Compare):
            if any(type(o) not in compare for o in value.ops):
                raise ValueError('Unsupported comparison')
            operands = [value.left,*value.comparators]
            nodes = [{'op':compare[type(op)],'args':[convert(operands[i],depth+1),convert(operands[i+1],depth+1)]} for i,op in enumerate(value.ops)]
            return nodes[0] if len(nodes)==1 else {'op':'and','args':nodes}
        if isinstance(value,ast.Call) and isinstance(value.func,ast.Name) and value.func.id in FUNCTION_ARITY and not value.keywords:
            return {'op':value.func.id,'args':[convert(v,depth+1) for v in value.args]}
        raise ValueError('Only approved causal expressions are allowed; no attributes, subscripts, calls or future references')
    node = convert(parsed.body)
    validate_expression(node,columns)
    return node


@dataclass(frozen=True)
class FeatureDefinition:
    configuration_id: str
    expression_json: str
    schema_version: int = 1

    def __post_init__(self):
        if not isinstance(self.configuration_id,str) or not re.fullmatch('[a-f0-9]{64}',self.configuration_id) or type(self.schema_version) is not int or self.schema_version != 1 or not isinstance(self.expression_json,str) or len(self.expression_json)>65536:
            raise ValueError('Invalid feature identity/schema')
        node = json.loads(self.expression_json)
        validate_expression(node)
        object.__setattr__(self,'expression_json',canonical_json(node).decode())

    @classmethod
    def from_expression(cls, configuration_id, node):
        return cls(configuration_id,canonical_json(node).decode())

    def to_dict(self):
        return {'schema_version':1,'configuration_id':self.configuration_id,'expression':json.loads(self.expression_json)}

    @classmethod
    def from_dict(cls,value):
        if not isinstance(value,dict) or set(value)!={'schema_version','configuration_id','expression'} or type(value['schema_version']) is not int or value['schema_version']!=1:
            raise ValueError('Unsupported feature schema/fields')
        return cls.from_expression(value['configuration_id'],value['expression'])

    @property
    def feature_id(self):
        return digest(canonical_json(self.to_dict()))


def trailing_slope(series,window,cancelled=lambda:False):
    x = np.arange(window,dtype=float)
    centered = x-x.mean()
    denominator = np.dot(centered,centered)
    def calculate(y):
        if cancelled():raise FeatureCancelled('Feature calculation cancelled')
        return float(np.dot(centered,y-y.mean())/denominator)
    return series.rolling(window,min_periods=window).apply(calculate,raw=True)


class ExpressionEngine:
    def __init__(self,frame,*,max_trace_cells=8000000,cancelled=lambda:False):
        if type(max_trace_cells) is not int or max_trace_cells<=0:
            raise ValueError('Trace budget must be a positive integer')
        self.frame = frame
        self.cache,self.nodes = {},{}
        self.max_trace_cells = max_trace_cells
        self.cancelled=cancelled

    def evaluate(self,node):
        validate_expression(node,self.frame.columns)
        return self._evaluate(node)

    def _evaluate(self,node):
        if self.cancelled():raise FeatureCancelled('Feature calculation cancelled')
        key = digest(canonical_json(node))
        if key in self.cache:
            return self.cache[key]
        if (len(self.cache)+1)*len(self.frame) > self.max_trace_cells:
            raise ValueError('Expression trace exceeds memory budget; choose a smaller preview range')
        op = node['op']
        if op=='const':
            result = pd.Series(float(node['value']),index=self.frame.index)
        elif op=='column':
            result = self.frame[node['name']].astype(float).copy()
        else:
            args = [self._evaluate(a) for a in node['args']]
            valid = pd.concat(args,axis=1).notna().all(axis=1)
            a = args[0]
            b = args[1] if len(args)>1 else None
            k = node['args'][2 if op=='divergence' else 1]['value'] if op in WINDOW_FUNCTIONS else None
            with np.errstate(all='ignore'):
                if op=='add': result=a+b
                elif op in {'sub','distance'}: result=a-b
                elif op=='mul': result=a*b
                elif op=='div': result=a/b.where(b!=0)
                elif op=='mod': result=a%b.where(b!=0)
                elif op=='pow': result=a**b
                elif op=='neg': result=-a
                elif op=='abs': result=a.abs()
                elif op=='sign': result=np.sign(a)
                elif op=='minimum': result=np.minimum(a,b)
                elif op=='maximum': result=np.maximum(a,b)
                elif op in COMPARISONS:
                    result = {'gt':a.gt,'ge':a.ge,'lt':a.lt,'le':a.le,'eq':a.eq,'ne':a.ne}[op](b).astype(float).where(valid)
                elif op in {'and','or'}:
                    booleans=pd.concat(args,axis=1)==1
                    result=(booleans.all(axis=1) if op=='and' else booleans.any(axis=1)).astype(float).where(valid)
                elif op=='not': result=(1-a).where(valid)
                elif op=='lag': result=a.shift(k)
                elif op=='change': result=a-a.shift(k)
                elif op=='second_difference': result=a-2*a.shift(k)+a.shift(2*k)
                elif op=='slope': result=trailing_slope(a,k,self.cancelled)
                elif op in {'cross_above','cross_below'}:
                    previous=(a.shift(1).notna() & b.shift(1).notna() & valid)
                    condition=(a.shift(1)<=b.shift(1)) & (a>b) if op=='cross_above' else (a.shift(1)>=b.shift(1)) & (a<b)
                    result=condition.astype(float).where(previous)
                elif op=='distance_pct': result=100*(a/b.where(b!=0)-1)
                elif op=='relative_band':
                    width=args[2]-b
                    result=(a-b)/width.where(width>0)
                elif op.startswith('rolling_'):
                    base=3 if op=='rolling_quantile' else 2
                    periods=node['args'][base]['value'] if len(node['args'])>base else k
                    rolling=a.rolling(k,min_periods=periods)
                    if op=='rolling_min': result=rolling.min()
                    elif op=='rolling_max': result=rolling.max()
                    elif op=='rolling_mean': result=rolling.mean()
                    elif op=='rolling_std': result=rolling.std(ddof=0)
                    elif op=='rolling_quantile': result=rolling.quantile(node['args'][2]['value'])
                    else:
                        def percentile(y):
                            if self.cancelled():raise FeatureCancelled('Feature calculation cancelled')
                            if not np.isfinite(y[-1]):return np.nan
                            known=y[np.isfinite(y)]
                            return float(((known<y[-1]).sum()+.5*(known==y[-1]).sum())/len(known))
                        result=rolling.apply(percentile,raw=True)
                elif op=='persistence': result=a.rolling(k,min_periods=k).sum().eq(k).astype(float).where(a.rolling(k,min_periods=k).count()==k)
                elif op=='bars_since':
                    values=[];last=None
                    for i,value in enumerate(a):
                        if i%1024==0 and self.cancelled():raise FeatureCancelled('Feature calculation cancelled')
                        if pd.isna(value): last=None
                        elif value==1: last=i
                        values.append(float(i-last) if last is not None else np.nan)
                    result=pd.Series(values,index=a.index)
                elif op=='color_change': result=a.ne(a.shift()).astype(float).where(a.notna() & a.shift().notna())
                elif op=='state_transition': result=(a.shift().eq(node['args'][1]['value']) & a.eq(node['args'][2]['value'])).astype(float).where(a.notna() & a.shift().notna())
                elif op in {'rising','falling'}:
                    change=a.diff();comparisons=(change>0) if op=='rising' else (change<0)
                    known=change.rolling(k,min_periods=k).count()==k
                    result=comparisons.rolling(k,min_periods=k).sum().eq(k).astype(float).where(known)
                elif op=='divergence':
                    first,second=trailing_slope(a,k,self.cancelled),trailing_slope(b,k,self.cancelled)
                    result=pd.Series(np.where((first<0)&(second>0),1.,np.where((first>0)&(second<0),-1.,0.)),index=a.index).where(first.notna() & second.notna())
                else: raise ValueError('Unsupported operation')
        result=pd.Series(result,index=self.frame.index,dtype=float)
        result=result.where(np.isfinite(result))
        if (len(self.cache)+1)*len(self.frame) > self.max_trace_cells:
            raise ValueError('Expression trace exceeds memory budget; choose a smaller preview range')
        self.cache[key],self.nodes[key]=result,node
        return result

    def traces(self):
        return pd.DataFrame({'node_'+key: value for key,value in self.cache.items()},index=self.frame.index)
