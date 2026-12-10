"""Actual H4 indicator/H1 price extraction and independent closed-source joins."""
import argparse
import json
from pathlib import Path
import uuid

import MetaTrader5 as mt5
import numpy as np
import pandas as pd

from diagnose_mt5 import desktop_name
from indicator_lab.alignment import AlignmentPolicy,write_alignment
from indicator_lab.bridge import submit,terminal_identity,terminal_mailbox
from indicator_lab.configurations import BufferDefinition,ConfiguredExtractionRequest,IndicatorConfiguration,TypedParameter
from indicator_lab.domain import ExtractionRequest,canonical_json,digest
from indicator_lab.library import IndicatorDefinition,LibraryStore
from indicator_lab.probing import observe_request
from indicator_lab.storage import load_bundle


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--terminal-data',type=Path,required=True);parser.add_argument('--symbol',required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if desktop_name()!='Default':raise RuntimeError('Native acceptance requires the normal Windows desktop')
    args.output.mkdir(parents=True,exist_ok=False)
    state={'schema_version':1,'success':False,'symbol':args.symbol,'jobs':[],'alignments':[]}
    def persist():(args.output/'state.json').write_bytes(canonical_json(state))
    persist()
    try:
        if not mt5.initialize(r'C:\Program Files\MetaTrader 5\terminal64.exe',timeout=60000):raise RuntimeError(str(mt5.last_error()))
        info=mt5.terminal_info();assert Path(info.data_path).resolve()==args.terminal_data.resolve()
        h1=mt5.copy_rates_from_pos(args.symbol,mt5.TIMEFRAME_H1,1,240)
        h4=mt5.copy_rates_from_pos(args.symbol,mt5.TIMEFRAME_H4,1,100)
        assert h1 is not None and len(h1)==240 and h4 is not None and len(h4)==100
    finally:mt5.shutdown()
    pd.DataFrame(h1).to_parquet(args.output/'reference-h1.parquet',index=False)
    pd.DataFrame(h4).to_parquet(args.output/'reference-h4.parquet',index=False)
    root=terminal_mailbox(args.terminal_data);identity=terminal_identity(args.terminal_data)
    store=LibraryStore(Path('data/library.sqlite3'));store.refresh(args.terminal_data/'MQL5/Indicators')
    row=next(r for r in store.entries() if r['relative_path']=='Shared Projects/ForexPredictor/mt5/ReferenceTiming.ex5')
    definition=IndicatorDefinition(**{key:row[key] for key in ('schema_version','scope_id','relative_path','binary_sha256')})
    def run(request,name):
        entry={'job_id':request.job_id,'name':name,'state':'prepared'};state['jobs'].append(entry);persist()
        path=submit(root,request)
        # A client observation expiry is not a worker failure or permission to
        # replace its UUID. Continue watching this same live research request.
        while True:
            status=observe_request(root,request.job_id,35)
            entry['status']=status;entry['state']=status['state'];persist()
            if status['state']!='observation_timeout':break
            print(json.dumps({'observing_same_job':request.job_id,'status':status}),flush=True)
        assert status['state']=='complete',status
        dataset=load_bundle(path);assert dataset.manifest['provenance']['bridge_version']=='0.14'
        entry.update(rows=len(dataset.bars),dataset_id=dataset.dataset_id,raw_sha256=dataset.manifest['data_sha256']);persist()
        return path,dataset
    try:
        price_request=ExtractionRequest(uuid.uuid4().hex,identity,args.symbol,'H1',int(h1[0]['time']),int(h1[-1]['time']),ma_period=1,warmup_rows=0,max_attempts=10)
        price_path,price=run(price_request,'H1 target prices; built-in buffer discarded by alignment')
        np.testing.assert_array_equal(price.bars.bar_open_timestamp,h1['time'])
        np.testing.assert_array_equal(price.bars.close,h1['close'])
        stop=int(price.bars.decision_timestamp.iloc[-1])
        timing=IndicatorConfiguration(definition,(TypedParameter(7,3,'InpPlotShift'),TypedParameter(7,2,'InpConfirmationBars')))
        buffers=(BufferDefinition(timing.configuration_id,0,'Computational H4 close','numeric_line',plot_shift=3),
                 BufferDefinition(timing.configuration_id,1,'Delayed H4 confirmation','numeric_line',plot_shift=-3,availability_lag_bars=2))
        request=ConfiguredExtractionRequest(uuid.uuid4().hex,identity,args.symbol,'H4',int(h4[0]['time']),stop,timing,buffers,0,10)
        timing_path,source=run(request,'H4 opposite-shift and two-source-bar delay')
        np.testing.assert_array_equal(source.bars.bar_open_timestamp,h4['time'])
        np.testing.assert_array_equal(source.bars.close,h4['close'])
        np.testing.assert_array_equal(source.bars.buffer_0,h4['close'])
        native_waddah=store.load_configuration('Waddah fast 10')
        source_buffers=tuple(BufferDefinition(native_waddah.configuration_id,i,role=role,sentinels=(0.,) if i<2 else ())
                             for i,role in [(0,'numeric_line'),(1,'numeric_histogram'),(2,'color_index')])
        request=ConfiguredExtractionRequest(uuid.uuid4().hex,identity,args.symbol,'H4',int(h4[0]['time']),stop,native_waddah,source_buffers,20,10)
        waddah_path,waddah=run(request,'Waddah fast 10 H4, explicit plot/sentinel policy')
        np.testing.assert_array_equal(waddah.bars.bar_open_timestamp,h4['time'])
        for name,source_path,raw_source,policy in [
            ('timing-hold',timing_path,source,AlignmentPolicy()),
            ('timing-exact',timing_path,source,AlignmentPolicy('at_close_only')),
            ('timing-age3600',timing_path,source,AlignmentPolicy(max_age_seconds=3600)),
            ('waddah-hold',waddah_path,waddah,AlignmentPolicy()),
        ]:
            result,path=write_alignment(price_path,source_path,args.output/name,policy)
            expected={column:[] for column in raw_source.buffer_columns}
            selected=[]
            for decision in price.bars.decision_timestamp:
                # Deliberately independent scalar reference; never floor clock
                # time or look up a source candle merely containing this time.
                candidates=[j for j,t in enumerate(raw_source.bars.decision_timestamp) if t<=decision]
                j=candidates[-1] if candidates else None
                selected.append(j)
                for column,definition in zip(raw_source.buffer_columns,raw_source.buffer_definitions):
                    value=np.nan
                    if j is not None and j>=definition.availability_lag_bars:
                        age=decision-raw_source.bars.decision_timestamp.iloc[j]
                        if (policy.holding!='at_close_only' or age==0) and (policy.max_age_seconds is None or age<=policy.max_age_seconds):
                            value=raw_source.bars[column].iloc[j-definition.availability_lag_bars]
                    expected[column].append(value)
            for column,values in expected.items():np.testing.assert_array_equal(result.bars[column],values)
            if name=='timing-hold':
                closes=[raw_source.bars.close.iloc[j] if j is not None else np.nan for j in selected]
                np.testing.assert_array_equal(result.bars.buffer_0,closes)
                np.testing.assert_array_equal(result.bars.buffer_1,closes)
            state['alignments'].append({'name':name,'path':str(path),'dataset_id':result.dataset_id,
                'rows':len(result.bars),'independent_reference_exact':True,'diagnostics':result.diagnostics});persist()
        state.update(success=True,terminal_build=info.build,bridge_version='0.14',
            reference_hashes={p.name:digest(p.read_bytes()) for p in args.output.glob('reference-*.parquet')})
    except Exception as error:state['error']=str(error) or repr(error);raise
    finally:persist();print(json.dumps(state,indent=2))


if __name__=='__main__':main()
