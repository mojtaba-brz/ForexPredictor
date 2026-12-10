import json

import numpy as np
import pandas as pd
import pytest
from PySide6.QtWidgets import QApplication

from indicator_lab.alignment import AlignmentPolicy,AlignmentCancelled,write_alignment,ALIGNMENT_MEMBERS
from indicator_lab.cli import main
from indicator_lab.domain import canonical_json,digest
from indicator_lab.storage import load_bundle,import_bundle


def inputs(factory):
    price=factory('price',np.arange(12)*3600+100,np.arange(12.),configured=False)
    source=factory('source',[100,14500,28900],[0.,-999.,30.],timeframe='H4',sentinels=(-999.,))
    return price,source


def rehash(folder,name):
    marker=json.loads((folder/'COMPLETE').read_text())
    marker['members'][name]=digest((folder/name).read_bytes())
    (folder/'COMPLETE').write_bytes(canonical_json(marker))


def test_cli_alignment_reload_import_targets_and_signal_export(native_time_bundle,tmp_path,capsys):
    price,source=inputs(native_time_bundle);output=tmp_path/'aligned'
    assert main(['align','--price-bundle',str(price),'--indicator-bundle',str(source),'--output',str(output)])==0
    result=load_bundle(output)
    assert result.buffer_columns==['buffer_0'] and result.manifest['dataset_format']=='causal_alignment'
    assert result.bars.buffer_0.iloc[7:11].eq(-999).all() and result.analysis_bars('buffer_0').buffer_0.iloc[7:11].isna().all()
    for kind,original in [('price',price),('indicator',source)]:
        assert (output/f'inputs/{kind}/data.csv').read_bytes()==(original/'data.csv').read_bytes()
    imported,location=import_bundle(output,tmp_path/'store')
    assert imported.dataset_id==result.dataset_id
    assert load_bundle(location/'raw').dataset_id==result.dataset_id
    assert main(['analyze',str(output),'--horizons','1','2','--output',str(tmp_path/'analysis')])==0
    assert main(['signals',str(output),'--feature','buffer_0','--long','buffer_0>0','--short','buffer_0<0',
                 '--output',str(tmp_path/'signals')])==0
    trace=pd.read_parquet(tmp_path/'signals/traces.parquet')
    assert trace.signal_action.iloc[7:11].isna().all()
    assert trace.signal_action.iloc[3:7].eq(0).all()
    assert main(['align','--price-bundle',str(price),'--indicator-bundle',str(source),'--output',str(output)])==2
    assert load_bundle(output).dataset_id==result.dataset_id
    with pytest.raises(ValueError,match='native'):load_bundle(output,native_only=True)


@pytest.mark.parametrize('corruption',['parquet','recipe','missing_member','unsafe_member','native_input'])
def test_corrupt_or_rehashed_inconsistent_alignment_is_rejected(native_time_bundle,tmp_path,corruption):
    price,source=inputs(native_time_bundle);_,folder=write_alignment(price,source,tmp_path/'aligned',AlignmentPolicy())
    if corruption=='parquet':
        frame=pd.read_parquet(folder/'aligned.parquet');frame.loc[3,'buffer_0']=123456.
        frame.to_parquet(folder/'aligned.parquet',index=False);rehash(folder,'aligned.parquet')
    elif corruption=='recipe':
        value=json.loads((folder/'alignment.json').read_text());value['policy']['holding']='at_close_only'
        (folder/'alignment.json').write_bytes(canonical_json(value));rehash(folder,'alignment.json')
    elif corruption=='missing_member':(folder/'inputs/indicator/data.csv').unlink()
    elif corruption=='native_input':
        (folder/'inputs/indicator/data.csv').write_text('tampered');rehash(folder,'inputs/indicator/data.csv')
    else:
        value=json.loads((folder/'COMPLETE').read_text());value['members']['../outside']='a'*64
        (folder/'COMPLETE').write_bytes(canonical_json(value))
    with pytest.raises((ValueError,OSError)):load_bundle(folder)


def test_cancelled_alignment_does_not_commit_or_modify_inputs(native_time_bundle,tmp_path):
    price,source=inputs(native_time_bundle)
    before=(price/'data.csv').read_bytes(),(source/'data.csv').read_bytes()
    calls=[0]
    def cancelled():calls[0]+=1;return calls[0]>=5
    with pytest.raises(AlignmentCancelled):write_alignment(price,source,tmp_path/'cancelled',AlignmentPolicy(),cancelled=cancelled)
    assert not (tmp_path/'cancelled').exists() and not list(tmp_path.glob('.alignment-*.tmp'))
    assert before==((price/'data.csv').read_bytes(),(source/'data.csv').read_bytes())


def test_alignment_dialog_and_main_window_use_the_derived_dataset(native_time_bundle,tmp_path):
    from indicator_lab.alignment_gui import AlignmentDialog
    from indicator_lab.gui import MainWindow
    price,source=inputs(native_time_bundle)
    app=QApplication.instance() or QApplication([])
    dialog=AlignmentDialog(price);dialog.indicator.setText(str(source));dialog.output.setText(str(tmp_path/'aligned'))
    completed=[];dialog.dataset_ready.connect(completed.append);dialog.start()
    assert dialog.worker.wait(10000);app.processEvents()
    assert completed,[dialog.status.text(),dialog.report.toPlainText()]
    window=MainWindow(library_database=tmp_path/'library.sqlite3');window.load_path(tmp_path/'aligned')
    assert window.worker.wait(10000);app.processEvents()
    assert 'DERIVED closed-source alignment H4 to H1' in window.context.text()
    assert window.data_table.rowCount()==12 and window.return_table.item(0,1).text()=='N/A'
    assert window.signals.dataset.dataset_id==load_bundle(tmp_path/'aligned').dataset_id
    assert window.signals.definitions()[0].configuration_id==load_bundle(source).configuration_id
    window.close();dialog.close()
