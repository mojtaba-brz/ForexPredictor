from datetime import datetime,timezone
import json

import numpy as np
import pandas as pd
from PySide6.QtWidgets import QApplication,QTableWidget

from indicator_lab.data_gui import DataPage
from indicator_lab.domain import ExtractionRequest,TIMEFRAMES,canonical_json,digest,next_month_open
from indicator_lab.storage import load_bundle
from indicator_lab.targets import close_targets


def stamp(text):return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())


def test_monthly_wire_and_gui_and_calendar_boundaries(tmp_path):
    request=ExtractionRequest('a'*32,'b'*16,'EURUSD','MN1',stamp('2024-01-01'),stamp('2024-05-01'))
    assert request.wire_values()['timeframe_code']==49153 and TIMEFRAMES['MN1'][1] is None
    for left,right in [('2024-02-01','2024-03-01'),('2023-02-01','2023-03-01'),('2024-12-01','2025-01-01')]:
        assert next_month_open(stamp(left))==stamp(right)
    app=QApplication.instance() or QApplication([])
    page=DataPage(tmp_path/'library.sqlite3',QTableWidget())
    assert page.timeframe.findText('MN1')>=0;page.close()


def test_monthly_gap_detection_and_actual_bar_horizons(bundle):
    frame=pd.read_csv(bundle/'data.csv')
    dates=pd.date_range('2023-01-01',periods=len(frame)+2,freq='MS',tz='UTC').delete(7)
    opens=np.asarray(dates.astype('int64')//10**9)
    frame.bar_open_timestamp=opens[:-1];frame.decision_timestamp=opens[1:]
    raw=frame.to_csv(index=False,na_rep='NA',float_format='%.17g').encode();(bundle/'data.csv').write_bytes(raw)
    manifest=json.loads((bundle/'manifest.json').read_text());manifest.update(timeframe='MN1',data_sha256=digest(raw),snapshot_time=int(opens[-1]))
    content=canonical_json(manifest);(bundle/'manifest.json').write_bytes(content);(bundle/'COMPLETE').write_text(digest(content))
    data=load_bundle(bundle)
    assert data.diagnostics['gap_count']==1 and data.diagnostics['irregular_spacing_count']==1
    targets=close_targets(data.bars,[1,2])
    assert targets.endpoint_time_h1.iloc[6]==opens[7] # Skip the unavailable month, count actual bars.
    assert targets.return_pct_h2.tail(2).isna().all()
