"""Actual declared plot-shift/availability-lag fixture and Waddah regression.

Uses one research worker, no order calls. Retains submitted UUIDs and failures.
Run on the normal Windows desktop after compiling/reloading bridge 0.14.
"""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import uuid

import MetaTrader5 as mt5
import numpy as np
import pandas as pd

from diagnose_mt5 import desktop_name
from indicator_lab.bridge import submit,cancel,terminal_identity,terminal_mailbox
from indicator_lab.configurations import BufferDefinition,ConfiguredExtractionRequest,IndicatorConfiguration,TypedParameter
from indicator_lab.domain import canonical_json,digest
from indicator_lab.library import IndicatorDefinition,LibraryStore
from indicator_lab.probing import observe_request
from indicator_lab.storage import load_bundle,import_bundle
from indicator_lab.timing import NATIVE_TIMING_CONTRACT


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--terminal-data',type=Path,required=True)
    parser.add_argument('--symbol',required=True)
    parser.add_argument('--waddah-reference',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    if desktop_name()!='Default':raise RuntimeError('Native validation requires the normal Windows Default desktop')
    root=terminal_mailbox(args.terminal_data);store=LibraryStore(Path('data/library.sqlite3'))
    store.refresh(args.terminal_data/'MQL5/Indicators')
    row=next(r for r in store.entries() if r['relative_path']=='Shared Projects/ForexPredictor/mt5/ReferenceTiming.ex5')
    definition=IndicatorDefinition(**{key:row[key] for key in ('schema_version','scope_id','relative_path','binary_sha256')})
    try:
        if not mt5.initialize(r'C:\Program Files\MetaTrader 5\terminal64.exe',timeout=60000):raise RuntimeError(str(mt5.last_error()))
        info=mt5.terminal_info()
        assert Path(info.data_path).resolve()==args.terminal_data.resolve()
        rates=mt5.copy_rates_from_pos(args.symbol,mt5.TIMEFRAME_H1,1,80)
        assert rates is not None and len(rates)==80
    finally:mt5.shutdown()
    report={'schema_version':1,'bridge_version':'0.14','terminal_build':info.build,
            'symbol':args.symbol,'timeframe':'H1','fixture_sha256':definition.binary_sha256,
            'timing_contract':NATIVE_TIMING_CONTRACT,'cases':[],'success':False}
    active=None
    def persist():
        args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_bytes(canonical_json(report))
    def run(configuration,buffers,start,stop,name):
        nonlocal active
        request=ConfiguredExtractionRequest(uuid.uuid4().hex,terminal_identity(args.terminal_data),args.symbol,'H1',int(start),int(stop),configuration,buffers,0,5)
        entry={'name':name,'job_id':request.job_id,'configuration_id':configuration.configuration_id,
               'buffers':[asdict(b) for b in buffers],'state':'prepared'}
        report['cases'].append(entry);persist()
        active=submit(root,request)
        status=observe_request(root,request.job_id,20)
        entry['worker_status']=status;persist()
        assert status['state']=='complete',status
        dataset=load_bundle(active)
        assert dataset.manifest['provenance']['bridge_version']=='0.14'
        assert dataset.manifest['provenance']['buffer_alignment']==NATIVE_TIMING_CONTRACT
        entry.update(state='complete',rows=len(dataset.bars),dataset_id=dataset.dataset_id,
                     data_sha256=dataset.manifest['data_sha256'])
        return dataset,entry
    try:
        for shift in (-3,0,3):
            configuration=IndicatorConfiguration(definition,(TypedParameter(7,shift,'InpPlotShift'),TypedParameter(7,2,'InpConfirmationBars')))
            store.save_configuration(configuration,f'Timing fixture shift {shift}')
            buffers=(BufferDefinition(configuration.configuration_id,0,'Computational close','numeric_line',plot_shift=shift),
                     BufferDefinition(configuration.configuration_id,1,'Delayed confirmation close','numeric_line',plot_shift=-shift,availability_lag_bars=2))
            dataset,entry=run(configuration,buffers,rates[0]['time'],rates[-1]['time'],f'per-buffer opposite shifts {shift}, {-shift}; lag 2')
            np.testing.assert_array_equal(dataset.bars.bar_open_timestamp,rates['time'])
            np.testing.assert_array_equal(dataset.bars.buffer_0,rates['close'])
            np.testing.assert_array_equal(dataset.bars.buffer_1.iloc[:-2],rates['close'][2:])
            assert dataset.bars.buffer_1.iloc[-2:].isna().all()
            derived=dataset.feature_frame()
            assert derived.buffer_1.iloc[:2].isna().all()
            np.testing.assert_array_equal(derived.buffer_1.iloc[2:],rates['close'][2:])
            np.testing.assert_array_equal(derived.buffer_1_source_timestamp.iloc[2:],rates['time'][:-2])
            np.testing.assert_array_equal(derived.buffer_1_availability_timestamp.iloc[2:],dataset.bars.decision_timestamp.iloc[2:])
            imported,location=import_bundle(active,Path('data'))
            assert imported.dataset_id==dataset.dataset_id
            assert (location/'raw/data.csv').read_bytes()==(active/'data.csv').read_bytes()
            entry.update(raw_close_exact=True,raw_delayed_confirmation_exact=True,derived_asof_close_exact=True,
                         source_timestamps_exact=True,raw_preserved_on_import=True,
                         raw_buffer_missing=[int(dataset.bars[c].isna().sum()) for c in dataset.buffer_columns],
                         derived_buffer_missing=[int(derived[c].isna().sum()) for c in dataset.buffer_columns])
            persist()
        # A previously accepted real indicator still has exactly the same raw
        # aligned values after changing from date-based to positional copying.
        baseline=load_bundle(args.waddah_reference)
        configuration=IndicatorConfiguration.from_dict(baseline.manifest['indicator']['configuration'])
        store.active_location(configuration)
        buffers=tuple(BufferDefinition(**{**b,'sentinels':tuple(b['sentinels'])}) for b in baseline.manifest['indicator']['buffers'])
        dataset,entry=run(configuration,buffers,baseline.bars.bar_open_timestamp.iloc[0],baseline.bars.bar_open_timestamp.iloc[-1],'Waddah positional-copy regression')
        pd.testing.assert_frame_equal(dataset.bars,baseline.bars.assign(is_warmup=False))
        entry['raw_vectors_exact']=True
        report['success']=True;report['worker_ex5_sha256']=digest(Path('build/mt5/IndicatorLabWorker.ex5').read_bytes())
    except Exception as error:
        report['error']=str(error) or repr(error)
        if active is not None and (root/'request.csv').exists():
            status_path=active/'status.json'
            status=json.loads(status_path.read_text()) if status_path.exists() else {}
            if status.get('state') not in ('complete','failed','cancelled'):cancel(root,active.name)
        raise
    finally:persist();print(json.dumps(report,indent=2))


if __name__=='__main__':main()
