"""Real source-backed profiles, declared factory values and applied-price choices."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import uuid

import MetaTrader5 as mt5
import numpy as np
import pandas as pd

from diagnose_mt5 import desktop_name
from indicator_lab.bridge import submit,terminal_identity,terminal_mailbox
from indicator_lab.configurations import BufferDefinition,ConfiguredExtractionRequest
from indicator_lab.domain import ExtractionRequest,canonical_json,digest
from indicator_lab.library import LibraryStore,IndicatorDefinition
from indicator_lab.profile_templates import bind_template
from indicator_lab.probing import observe_request
from indicator_lab.storage import load_bundle


parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--terminal-data',type=Path,required=True);parser.add_argument('--symbol',required=True)
parser.add_argument('--output',type=Path,required=True)
parser.add_argument('--resume-report',type=Path,help='Revalidate the retained terminal run; never repeat its completed requests')
args=parser.parse_args()
if desktop_name()!='Default':raise RuntimeError('Use the normal Windows desktop for live validation')
args.output.mkdir(parents=True,exist_ok=False)
report={'schema_version':1,'success':False,'symbol':args.symbol,'cases':[]}
def persist():(args.output/'state.json').write_bytes(canonical_json(report))
persist()
try:
    if not mt5.initialize(r'C:\Program Files\MetaTrader 5\terminal64.exe',timeout=60000):raise RuntimeError(str(mt5.last_error()))
    info=mt5.terminal_info();assert Path(info.data_path).resolve()==args.terminal_data.resolve()
    rates=None if args.resume_report else mt5.copy_rates_from_pos(args.symbol,mt5.TIMEFRAME_H1,1,320)
    if not args.resume_report:assert rates is not None and len(rates)==320
finally:mt5.shutdown()
reference=pd.read_parquet(args.resume_report.parent/'reference.parquet') if args.resume_report else pd.DataFrame(rates)
reference.to_parquet(args.output/'reference.parquet',index=False)
root=terminal_mailbox(args.terminal_data);store=LibraryStore(Path('data/library.sqlite3'));store.refresh(args.terminal_data/'MQL5/Indicators')
row=next(r for r in store.entries() if r['relative_path']=='Shared Projects/ForexPredictor/mt5/ReferenceProfiles.ex5')
definition=IndicatorDefinition(**{key:row[key] for key in ('schema_version','scope_id','relative_path','binary_sha256')})
profiles={path.stem:bind_template(definition,json.loads(path.read_text(encoding='utf-8'))) for path in Path('examples/profiles/families').glob('*.json')}
start=int(reference.time.iloc[-80]);stop=int(reference.time.iloc[-1]);identity=terminal_identity(args.terminal_data)
def run(request,name,expected_failure=False,expected_times=None):
    case={'name':name,'job_id':request.job_id,'state':'prepared'};report['cases'].append(case);persist()
    path=submit(root,request)
    while True:
        status=observe_request(root,request.job_id,35);case['status']=status;case['state']=status['state'];persist()
        if status['state']!='observation_timeout':break
        print(json.dumps({'observing_same_job':request.job_id}),flush=True)
    if expected_failure:
        assert status['state']=='failed' and status['attempt']==status['max_attempts'] and '4806' in status['detail'],status
        assert not (path/'COMPLETE').exists()
        case.update(expected_failure=True,interpretation='Unreadable auxiliary buffer; no inferred count or missing-value semantics');persist()
        return None,case
    assert status['state']=='complete',status
    result=load_bundle(path);assert result.manifest['provenance']['bridge_version']=='0.14'
    np.testing.assert_array_equal(result.bars.bar_open_timestamp,reference.time.iloc[-80:] if expected_times is None else expected_times)
    case.update(dataset_id=result.dataset_id,raw_sha256=result.manifest['data_sha256'],rows=len(result.bars))
    return result,case
def price_series(code):
    return {1:reference.close,2:reference.open,3:reference.high,4:reference.low,
        5:(reference.high+reference.low)/2,6:(reference.high+reference.low+reference.close)/3,
        7:(reference.high+reference.low+2*reference.close)/4}[code]
def configured(profile,config,name,extra_empty=False):
    profile.metadata.validate_configuration(config);store.save_configuration(config,name)
    buffers=tuple(replace(b,configuration_id=config.configuration_id) for b in profile.buffers.buffers)
    if extra_empty:buffers=(*buffers,BufferDefinition(config.configuration_id,3,'Explicit unused buffer','auxiliary'))
    request=ConfiguredExtractionRequest(uuid.uuid4().hex,identity,args.symbol,'H1',start,stop,config,buffers,0,2 if extra_empty else 10)
    result,case=run(request,name,expected_failure=extra_empty)
    if extra_empty:return None
    verify_values(result,case,config)
    return result
def verify_values(result,case,config):
    values=[p.value for p in config.parameters];family,fast,slow,width,price=values
    source=price_series(price);a=source.rolling(fast).mean();b=source.rolling(slow).mean()
    expected={0:a} if family==0 else {0:a-b} if family==1 else {0:a,1:b} if family==2 else {
        0:source.diff(),1:pd.Series(np.where(source.diff()>0,0.,np.where(source.diff()<0,1.,2.)))} if family==3 else {
        0:a,1:a+width*source.rolling(fast).std(ddof=0),2:a-width*source.rolling(fast).std(ddof=0)}
    errors={}
    for index,series in expected.items():
        column='buffer_'+str(index);desired=series.iloc[-80:].to_numpy()
        np.testing.assert_allclose(result.bars[column],desired,rtol=0,atol=1e-9)
        errors[column]=float(np.max(np.abs(result.bars[column]-desired)))
    if family==3:
        np.testing.assert_array_equal(result.bars.buffer_1,expected[1].iloc[-80:])
        case['observed_color_counts']={str(int(k)):int(v) for k,v in result.bars.buffer_1.value_counts().items()}
    case.update(configuration_id=config.configuration_id,family=int(family),price_code=int(price),max_errors=errors,
                declared_inputs_exact=True);persist();print(json.dumps({'verified':case['name'],'job_id':case['job_id'],'max_errors':errors}),flush=True)
try:
    ma=profiles['moving_average'];default=ma.metadata.factory_configuration()
    if args.resume_report:
        from indicator_lab.configurations import IndicatorConfiguration
        old=json.loads(args.resume_report.read_text(encoding='utf-8'))
        assert old['symbol']==args.symbol and len(old['cases'])==15
        report['retained_run']=str(args.resume_report)
        for original in old['cases']:
            case=json.loads(json.dumps(original));report['cases'].append(case)
            path=root/'jobs'/case['job_id'];status=json.loads((path/'status.json').read_text())
            assert status==case['status']
            if status['state']=='complete':
                result=load_bundle(path);assert result.dataset_id==case['dataset_id']
                np.testing.assert_array_equal(result.bars.bar_open_timestamp,reference.time.iloc[-80:])
                if result.buffer_definitions:
                    config=IndicatorConfiguration.from_dict(result.manifest['indicator']['configuration'])
                    assert config.definition==definition;ma.metadata.validate_configuration(config);verify_values(result,case,config)
                else:
                    returned=result.manifest['indicator']['typed_parameters'];assert len(returned)==len(default.parameters)+1
                    for p,actual in zip(default.parameters,returned[1:]):assert p.matches_returned(actual)
                    case['declared_factory_values_match_native_defaults']=True
            else:
                assert status['state']=='failed' and '4806' in status['detail'] and status['attempt']==status['max_attempts']
                assert not (path/'COMPLETE').exists()
                case.update(expected_failure=True,interpretation='Retained failed auxiliary test; unreadable is not all-missing or proof of absent buffer')
        persist()
    else:
        request=ExtractionRequest(uuid.uuid4().hex,identity,args.symbol,'H1',start,stop,kind='custom_default',
        indicator_path=str(Path(definition.relative_path).with_suffix('')).replace('/','\\'),indicator_sha256=definition.binary_sha256,
        warmup_rows=0,max_attempts=10)
        native_default,case=run(request,'Native factory/default descriptor probe')
        returned=native_default.manifest['indicator']['typed_parameters'];assert len(returned)==len(default.parameters)+1
        for p,actual in zip(default.parameters,returned[1:]):assert p.matches_returned(actual)
        case['declared_factory_values_match_native_defaults']=True;persist()
        for family,profile in profiles.items():
            profile.save(store,profile.name)
            result=configured(profile,profile.configuration,profile.name)
            if family=='moving_average':np.testing.assert_array_equal(result.bars.buffer_0,native_default.bars.buffer_0)
        for code in range(2,8):
            config=replace(default,parameters=tuple(replace(p,value=code) if i==4 else p for i,p in enumerate(default.parameters)))
            configured(ma,config,f'Reference applied-price {code}')
        osc=profiles['zero_centred_oscillator'];config=replace(osc.configuration,parameters=tuple(replace(p,value=5) if i==2 else p for i,p in enumerate(osc.configuration.parameters)))
        zeros=configured(osc,config,'Reference equal-period oscillator zeros');assert zeros.bars.buffer_0.eq(0).all()
        bands=profiles['multi_buffer_bands'];config=replace(bands.configuration,parameters=tuple(replace(p,value=0.) if i==3 else p for i,p in enumerate(bands.configuration.parameters)))
        flat=configured(bands,config,'Reference zero-width bands')
        np.testing.assert_array_equal(flat.bars.buffer_0,flat.bars.buffer_1);np.testing.assert_array_equal(flat.bars.buffer_0,flat.bars.buffer_2)
        configured(ma,default,'Reference unreadable auxiliary buffer',extra_empty=True)
    missing=next(r for r in store.entries() if r['relative_path']=='Shared Projects/ForexPredictor/mt5/ReferenceMissing.ex5')
    timestamp=int(reference.loc[(reference.time//3600)%5==0,'time'].iloc[-1])
    request=ExtractionRequest(uuid.uuid4().hex,identity,args.symbol,'H1',timestamp,timestamp+1,kind='custom_default',
        indicator_path=missing['relative_path'][:-4].replace('/','\\'),indicator_sha256=missing['binary_sha256'],warmup_rows=0,max_attempts=5)
    result,case=run(request,'Controlled all-missing closed-bar extraction',expected_times=[timestamp])
    assert len(result.bars)==1 and result.bars.buffer_0.isna().all()
    case['all_missing_rows']=1;case['constant_flag_is_not_finite_value_evidence']=True
    report.update(success=True,terminal_build=info.build,bridge_version='0.14',binary_sha256=definition.binary_sha256,
                  source_sha256=digest(Path('mt5/ReferenceProfiles.mq5').read_bytes()),reference_sha256=digest((args.output/'reference.parquet').read_bytes()))
except Exception as error:report['error']=str(error) or repr(error);raise
finally:persist();print(json.dumps({'success':report['success'],'cases':len(report['cases']),'report':str(args.output/'state.json')},indent=2))
