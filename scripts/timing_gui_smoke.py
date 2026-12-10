"""Render/export the actual timing fixture through the ordinary Qt workflow."""
import argparse
import json
import os
from pathlib import Path
import time

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import numpy as np
from PySide6.QtWidgets import QApplication
from indicator_lab.gui import MainWindow
from indicator_lab.storage import load_bundle


def wait(worker,app):
    deadline=time.monotonic()+15
    while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert worker.wait(1000);app.processEvents()


parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--bundle',type=Path,required=True)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args()
dataset=load_bundle(args.bundle)
assert len(dataset.bars)==80
assert dataset.manifest['indicator']['buffers'][1]['availability_lag_bars']==2
app=QApplication([]);window=MainWindow();window.resize(1450,950);window.show()
window.load_path(args.bundle);wait(window.worker,app)
window.buffer.setCurrentIndex(window.buffer.findData('buffer_1'));wait(window.worker,app)
assert window.return_table.item(0,1).text()==window.return_table.item(1,1).text()=='N/A'
page=window.signals;window.tabs.setCurrentIndex(2)
page.feature.setText('buffer_1-buffer_0')
for builder,text in [(page.long,'buffer_1>buffer_0'),(page.short,'buffer_1<buffer_0')]:
    builder.tabs.setCurrentIndex(1);builder.advanced.setPlainText(text)
page.mode.setCurrentText('state');page.alias.setText('Timing fixture causal demonstration')
page.compute();wait(page.worker,app)
assert page.result is not None,page.status.text()
frame,summary=page.result
assert summary['n_eligible']==summary['n_neutral']==78
assert summary['n_missing']==2 and summary['n_long']==summary['n_short']==summary['n_ambiguous']==0
assert frame.feature_value.iloc[:2].isna().all()
np.testing.assert_array_equal(frame.feature_value.iloc[2:],np.zeros(78))
np.testing.assert_array_equal(frame.buffer_1_source_timestamp.iloc[2:],dataset.bars.bar_open_timestamp.iloc[:-2])
page.save();page.export_to(args.output)
assert window.grab().save(str(args.output/'gui.png'))
print(json.dumps({key:value for key,value in summary.items() if key!='node_traces'},indent=2))
window.close()
