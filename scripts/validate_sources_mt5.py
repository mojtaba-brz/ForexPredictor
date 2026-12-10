"""Actual source dependency values, provenance and bounded failures on MT5."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import uuid

import MetaTrader5 as mt5
import numpy as np
import pandas as pd

from diagnose_mt5 import desktop_name
from indicator_lab.bridge import submit, terminal_identity, terminal_mailbox, cancel
from indicator_lab.configurations import BufferDefinition, ConfiguredExtractionRequest, IndicatorConfiguration, TypedParameter
from indicator_lab.domain import ExtractionRequest, canonical_json, digest
from indicator_lab.library import IndicatorDefinition, LibraryStore
from indicator_lab.probing import observe_request, verify_configuration_location
from indicator_lab.source_graph import SourceBinding, SourceGraphConfiguration, SourceNode
from indicator_lab.storage import load_bundle, import_bundle


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--terminal-data',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if desktop_name()!='Default':raise RuntimeError('Use the normal Windows desktop')
    args.output.mkdir(parents=True,exist_ok=False)
    report={'schema_version':1,'success':False,'cases':[]}
    def persist():(args.output/'state.json').write_bytes(canonical_json(report))
    persist()
    try:
        try:
            if not mt5.initialize(r'C:\Program Files\MetaTrader 5\terminal64.exe',timeout=60000):raise RuntimeError(str(mt5.last_error()))
            assert Path(mt5.terminal_info().data_path).resolve()==args.terminal_data.resolve()
            rates=mt5.copy_rates_from_pos('EURUSD_o',mt5.TIMEFRAME_H1,1,320)
            assert rates is not None and len(rates)==320
        finally:mt5.shutdown()
        reference=pd.DataFrame(rates);reference.to_parquet(args.output/'reference.parquet',index=False)
        store=LibraryStore(Path('data/library.sqlite3'));store.refresh(args.terminal_data/'MQL5/Indicators')
        row=next(r for r in store.entries() if r['relative_path']=='Shared Projects/ForexPredictor/mt5/ReferenceSource.ex5')
        definition=IndicatorDefinition(**{k:row[k] for k in ('schema_version','scope_id','relative_path','binary_sha256')})
        report['fixture_sha256']=definition.binary_sha256
        base=dict(terminal_id=terminal_identity(args.terminal_data),symbol='EURUSD_o',timeframe='H1',
                  start=int(reference.time.iloc[-80]),stop=int(reference.time.iloc[-1]),warmup_rows=0,max_attempts=5)
        root=terminal_mailbox(args.terminal_data)
        def custom(scale=2.,offset=1.,source=None,price=1):
            return SourceNode('CUSTOM',(TypedParameter(13,scale,'InpScale'),TypedParameter(13,offset,'InpOffset'),
                TypedParameter(7,price if source is None else 0,'Apply to')),definition,
                () if source is None else (SourceBinding(2,source),),'short_apply_to')
        def ma(period=3,source=None):
            return SourceNode('MA',tuple(TypedParameter(7,v) for v in (period,0,0,1 if source is None else 0)),
                bindings=() if source is None else (SourceBinding(3,source),),
                input_contract='explicit_inputs' if source is None else 'declared_handle_inputs')
        def request(config,indices=(0,),**changes):
            return ConfiguredExtractionRequest(uuid.uuid4().hex,**{**base,**changes},configuration=config,
                      buffers=tuple(BufferDefinition(config.configuration_id,i) for i in indices))
        def run(req,name,expected=None,negative=None,cancellation=False):
            case={'name':name,'job_id':req.job_id,'state':'prepared'};report['cases'].append(case);persist()
            folder=submit(root,req)
            if cancellation:
                import time
                deadline=time.monotonic()+15
                while True:
                    status_path=folder/'status.json'
                    status=json.loads(status_path.read_text()) if status_path.exists() else {}
                    if status.get('state')=='waiting_history':break
                    assert status.get('state') not in ('failed','complete'),status
                    if time.monotonic()>deadline:raise RuntimeError('No live waiting job observed for cancellation')
                    time.sleep(.1)
                cancel(root,req.job_id)
            while True:
                status=observe_request(root,req.job_id,25);case.update(status=status,state=status['state']);persist()
                if status['state']!='observation_timeout':break
            if negative:
                assert status['state']==negative and not (folder/'COMPLETE').exists(),status
                if negative=='failed':assert status['attempt']==req.max_attempts,status
                cleanup=json.loads((folder/'handle_cleanup.json').read_text())
                assert cleanup and all(e['success'] and e['error']==0 for e in cleanup),cleanup
                case['handle_cleanup']=cleanup;persist()
                return None
            assert status['state']=='complete',status
            result=load_bundle(folder)
            assert result.manifest['provenance']['bridge_version']=='0.15'
            np.testing.assert_array_equal(result.bars.bar_open_timestamp,reference.time.iloc[-80:])
            np.testing.assert_allclose(result.bars.buffer_0,np.asarray(expected)[-80:],rtol=0,atol=1e-10)
            verify_configuration_location(store,req.configuration,args.terminal_data)
            restored,location=import_bundle(folder,args.output/'store')
            assert restored.dataset_id==result.dataset_id
            config=req.configuration
            store.save_configuration(config,name)
            assert store.load_configuration(name)==config
            (args.output/(name+'.json')).write_bytes(canonical_json(config.to_dict()))
            case.update(configuration_id=config.configuration_id,dataset_id=result.dataset_id,
                raw_sha256=result.manifest['data_sha256'],rows=len(result.bars),
                maximum_absolute_error=float(np.max(np.abs(result.bars.buffer_0.to_numpy()-np.asarray(expected)[-80:]))),
                source_nodes=result.manifest['indicator']['source_nodes'],import_reloaded=True)
            cleanup=json.loads((folder/'handle_cleanup.json').read_text())
            assert len(cleanup)==len({n['handle'] for n in case['source_nodes']}) and all(e['success'] and e['error']==0 for e in cleanup),cleanup
            case['handle_cleanup']=cleanup
            persist();print(json.dumps({'verified':name,'job_id':req.job_id,'max_error':case['maximum_absolute_error']}),flush=True)
            return result
        single=SourceGraphConfiguration((custom(price=5),))
        run(request(single),'Source median price',((reference.high+reference.low)/2)*2+1)
        chain=SourceGraphConfiguration((ma(),custom(source=0)))
        first=run(request(chain),'Source SMA 3',reference.close.rolling(3).mean()*2+1)
        repeated=run(request(chain),'Source SMA 3 repeat',reference.close.rolling(3).mean()*2+1)
        np.testing.assert_array_equal(first.bars.buffer_0,repeated.bars.buffer_0)
        assert first.configuration_id==repeated.configuration_id
        custom_chain=SourceGraphConfiguration((custom(),custom(3.,2.,source=0)))
        run(request(custom_chain),'Source custom affine',reference.close*6+5)
        deep=SourceGraphConfiguration((ma(),ma(5,0),custom(source=1)))
        run(request(deep),'Source nested SMA',reference.close.rolling(3).mean().rolling(5).mean()*2+1)
        # A bad signature fails after an upstream handle was created. It must
        # consume the bounded retry budget without publishing partial output.
        wrong=SourceGraphConfiguration((ma(),replace(custom(source=0),
            parameters=(*custom(source=0).parameters[:-1],TypedParameter(7,1),TypedParameter(7,0)),bindings=(SourceBinding(3,0),))))
        run(request(wrong,max_attempts=2),'Source invalid signature',negative='failed')
        run(request(chain,indices=(0,3),max_attempts=2),'Source bad buffer',negative='failed')
        run(request(chain,indices=(0,3),max_attempts=30),'Source active cancellation',negative='cancelled',cancellation=True)
        # Prove the existing no-source configured protocol still works after
        # source failure/cancellation; this checks continuing worker operation.
        ordinary=IndicatorConfiguration(definition,custom(price=5).parameters)
        legacy_req=ConfiguredExtractionRequest(uuid.uuid4().hex,**base,configuration=ordinary,
                                               buffers=(BufferDefinition(ordinary.configuration_id,0),))
        folder=submit(root,legacy_req)
        while True:
            status=observe_request(root,legacy_req.job_id,25)
            if status['state']!='observation_timeout':break
        assert status['state']=='complete',status
        data=load_bundle(folder);np.testing.assert_allclose(data.bars.buffer_0,reference.high.iloc[-80:].to_numpy()+reference.low.iloc[-80:].to_numpy()+1,rtol=0,atol=1e-12)
        report['cases'].append({'name':'Protocol 2 after source cleanup','job_id':legacy_req.job_id,'status':status,'dataset_id':data.dataset_id})
        report['success']=True
    finally:persist()
    print(json.dumps({'success':report['success'],'cases':len(report['cases']),'report':str(args.output/'state.json')}))


if __name__=='__main__':main()
