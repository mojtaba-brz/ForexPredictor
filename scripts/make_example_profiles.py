"""Pin the five source-available family templates to a freshly compiled EX5."""
import argparse
from pathlib import Path

from indicator_lab.domain import canonical_json,digest
from indicator_lab.input_metadata import ParameterSpec,EnumChoice

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--binary',type=Path,default=Path('build/mt5/ReferenceProfiles.ex5'))
parser.add_argument('--output',type=Path,default=Path('examples/profiles/families'))
args=parser.parse_args()
families=['moving_average','zero_centred_oscillator','two_line_crossover','colour_index','multi_buffer_bands']
inputs=[ParameterSpec('InpFamily',7,0,label='Example family',choices=tuple(EnumChoice(name.replace('_',' ').title(),i) for i,name in enumerate(families))),
        ParameterSpec('InpFastPeriod',7,5,label='Fast period',unit='actual source bars',minimum=1,maximum=5000),
        ParameterSpec('InpSlowPeriod',7,10,label='Slow period',description='Equal or reversed periods are permitted; flat outputs remain valid.',unit='actual source bars',minimum=1,maximum=5000),
        ParameterSpec('InpBandWidth',13,2.,label='Band standard deviations',minimum=0.,maximum=20.),
        ParameterSpec('InpPrice',7,1,label='Applied price',choices=tuple(EnumChoice(name,i) for i,name in enumerate(['Close','Open','High','Low','Median (H+L)/2','Typical (H+L+C)/3','Weighted (H+L+2C)/4'],1)))]
source=Path('mt5/ReferenceProfiles.mq5');source_hash=digest(source.read_bytes())
roles=[[(0,'Moving average','numeric_line')],[(0,'Fast minus slow SMA','numeric_histogram')],
       [(0,'Fast SMA','numeric_line'),(1,'Slow SMA','numeric_line')],
       [(0,'Applied-price change','numeric_histogram'),(1,'0 positive / 1 negative / 2 flat','color_index')],
       [(0,'Band centre','numeric_line'),(1,'Upper band','band'),(2,'Lower band','band')]]
rules=[('buffer_0','close>buffer_0','close<buffer_0','state'),
       ('buffer_0','buffer_0>0','buffer_0<0','state'),
       ('buffer_0-buffer_1','cross_above(buffer_0,buffer_1)','cross_below(buffer_0,buffer_1)','state'),
       ('buffer_0','buffer_1==0','buffer_1==1','state'),
       ('relative_band(close,buffer_2,buffer_1)','close>buffer_1','close<buffer_2','event')]
args.output.mkdir(parents=True,exist_ok=True)
for i,family in enumerate(families):
    feature,long,short,mode=rules[i]
    value={'schema':'indicator_lab.example_profile','schema_version':1,'name':'Reference '+family.replace('_',' '),'family':family,
        'binary_relative_path':'Shared Projects/ForexPredictor/mt5/ReferenceProfiles.ex5','binary_sha256':digest(args.binary.read_bytes()),
        'source_sha256':source_hash,'default_provenance':'Supplied ReferenceProfiles source defaults; source SHA-256 '+source_hash,
        'inputs':[p.to_dict() for p in inputs],'overrides':[{'position':0,'value':i}],
        'buffers':[{'index':index,'name':name,'role':role,'sentinels':[],'plot_shift':0,'availability_lag_bars':0} for index,name,role in roles[i]],
        'feature_expression':feature,'long_expression':long,'short_expression':short,'signal_mode':mode}
    (args.output/(family+'.json')).write_bytes(canonical_json(value))
    print(family)
