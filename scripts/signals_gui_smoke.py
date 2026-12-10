"""Render/export actual causal feature and rule traces; no inference/trading."""
import argparse
import json
import os
from pathlib import Path
import time

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication
from indicator_lab.gui import MainWindow
from indicator_lab.storage import load_bundle

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--bundle',type=Path,required=True)
parser.add_argument('--output',type=Path,required=True)
parser.add_argument('--mode',choices=('event','state'),default='event')
args=parser.parse_args()
dataset=load_bundle(args.bundle)
if not {'buffer_0','buffer_1','buffer_2'}.issubset(dataset.bars.columns):raise ValueError('This explicit Waddah demonstration requires its three verified buffers')
app=QApplication([]);window=MainWindow();window.resize(1450,950);window.show();page=window.signals
window.tabs.setCurrentIndex(2);app.processEvents()
window.load_path(args.bundle);deadline=time.monotonic()+15
while window.worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
assert window.worker.wait(1000);app.processEvents()
assert page.dataset is not None,window.statusBar().currentMessage()
page.feature.setText('abs(buffer_1) / abs(buffer_0)')
for builder,text in [(page.long,'buffer_2 == 1 and buffer_1 < buffer_0'),(page.short,'buffer_2 == 2 and buffer_1 < buffer_0')]:
    builder.tabs.setCurrentIndex(1);builder.advanced.setPlainText(text)
page.mode.setCurrentText(args.mode);page.alias.setText('Waddah explicit demonstration '+args.mode)
page.compute();deadline=time.monotonic()+20
while page.worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
assert page.worker.wait(1000);app.processEvents()
assert page.result is not None,page.status.text()
assert page.result[1]['configuration_id']==dataset.configuration_id
page.save();page.export_to(args.output)
window.tabs.setCurrentIndex(2);page.workspace.setCurrentIndex(1);app.processEvents()
assert window.grab().save(str(args.output/'gui.png'))
print(json.dumps({'summary':{key:value for key,value in page.result[1].items() if key!='node_traces'},
                  'trace_nodes':len(page.result[1]['node_traces']),'screenshot':str(args.output/'gui.png'),'interactive_acceptance':False},indent=2))
window.close()
