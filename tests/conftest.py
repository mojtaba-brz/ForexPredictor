import os
from pathlib import Path

import pytest

from indicator_lab.fixtures import create_synthetic_bundle

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def isolated_research_exposure_store(tmp_path,monkeypatch):
    monkeypatch.setenv('INDICATOR_LAB_RESEARCH_LOCKS',str(tmp_path/'research_locks.sqlite3'))


@pytest.fixture
def bundle(tmp_path: Path) -> Path:
    return create_synthetic_bundle(tmp_path / "synthetic")


@pytest.fixture
def indicator_catalog(tmp_path):
    """Filesystem-only terminal fixture; never represents a compiled indicator."""
    from indicator_lab.configurations import IndicatorConfiguration
    from indicator_lab.library import IndicatorDefinition, LibraryStore
    data = tmp_path / 'terminal'
    root = data / 'MQL5/Indicators'
    root.mkdir(parents=True)
    (data / 'MQL5/Files').mkdir()
    (root / 'fixture.ex5').write_bytes(b'explicit uncompiled EX5 fixture')
    store = LibraryStore(tmp_path / 'library.sqlite3')
    row = store.refresh(root)['records'][0]
    definition = IndicatorDefinition(**{k: row[k] for k in ('schema_version','scope_id','relative_path','binary_sha256')})
    configuration = IndicatorConfiguration(definition, ())
    store.save_configuration(configuration, 'fixture')
    return data, store, store.entries()[0], configuration


@pytest.fixture
def native_time_bundle(tmp_path):
    """Explicit synthetic native-format fixtures; no compilation/MT5 claim."""
    import numpy as np
    import pandas as pd
    from dataclasses import asdict
    from indicator_lab.configurations import BufferDefinition,ConfiguredExtractionRequest,IndicatorConfiguration,TypedParameter
    from indicator_lab.domain import canonical_json,digest
    from indicator_lab.library import IndicatorDefinition
    from indicator_lab.timing import NATIVE_TIMING_CONTRACT
    def create(name,opens,values,*,timeframe='H1',configured=True,lag=0,warmup=0,
               sentinels=(),source_id='explicit-synthetic-MTF-feed',symbol='EURUSD',
               snapshot=200000,requested_stop=None,last_decision=None):
        opens=np.asarray(opens,dtype=np.int64);values=np.asarray(values,dtype=float)
        decision=np.r_[opens[1:],last_decision if last_decision is not None else opens[-1]+(opens[-1]-opens[-2])]
        close=np.arange(len(opens),dtype=float)+1
        bars=pd.DataFrame({'bar_open_timestamp':opens,'decision_timestamp':decision,'open':close,
            'high':close+.5,'low':close-.5,'close':close,'tick_volume':100,'real_volume':0,'spread_points':0,'buffer_0':values})
        raw=bars.to_csv(index=False,na_rep='NA',float_format='%.17g').encode()
        stop=int(opens[-1]) if requested_stop is None else requested_stop
        provenance={'terminal_id':'d'*16,'requested_start':int(opens[0]),'requested_stop':stop,
                    'utc_mapping_verified':False,'buffer_alignment':dict(NATIVE_TIMING_CONTRACT)}
        indicator={'kind':'builtin_ma','relative_path':'','buffer_index':0,'plot_shift':0,'availability_lag_bars':0}
        if configured:
            configuration=IndicatorConfiguration(IndicatorDefinition(1,'a'*64,'fixture.ex5','b'*64),(TypedParameter(7,1),))
            buffers=(BufferDefinition(configuration.configuration_id,0,sentinels=tuple(sentinels),availability_lag_bars=lag),)
            request=ConfiguredExtractionRequest('c'*32,'d'*16,symbol,timeframe,int(opens[0]),stop,configuration,buffers,warmup)
            indicator={'kind':'custom_configured','relative_path':'fixture','buffer_index':0,'plot_shift':0,'availability_lag_bars':0,
                'configuration_id':configuration.configuration_id,'configuration':configuration.to_dict(),'sha256':'b'*64,
                'buffers':[asdict(b) for b in buffers],'parameters_sha256':digest(configuration.parameters_csv()),
                'buffers_sha256':digest(request.buffers_csv()),'typed_parameters':[{'position':0,'mql_type':14,'value':'\\Indicators\\fixture'},
                    {'position':1,'mql_type':7,'value':1}]}
            provenance['missing_buffer_cells']=int(np.isnan(values).sum())
        manifest={'protocol_version':2 if configured else 1,'job_id':'c'*32,'source_id':source_id,'symbol':symbol,
            'timeframe':timeframe,'clock_semantics':'explicit synthetic shared source clock','snapshot_time':snapshot,
            'synthetic':True,'extracted_at':'synthetic fixture','row_count':len(bars),'warmup_rows':warmup,
            'indicator':indicator,'provenance':provenance,'data_sha256':digest(raw)}
        folder=tmp_path/name;folder.mkdir()
        document=canonical_json(manifest)
        (folder/'data.csv').write_bytes(raw);(folder/'manifest.json').write_bytes(document);(folder/'COMPLETE').write_text(digest(document))
        return folder
    return create
