"""Create a real closed-source alignment through Qt and inspect its signal traces."""
import argparse
import json
import os
from pathlib import Path
import time

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import numpy as np
from PySide6.QtWidgets import QApplication
from indicator_lab.alignment_gui import AlignmentDialog
from indicator_lab.domain import canonical_json,digest
from indicator_lab.gui import MainWindow
from indicator_lab.storage import load_bundle


def wait(worker,app):
    deadline=time.monotonic()+30
    while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert worker.wait(1000),'Worker still live; observe the same worker'
    app.processEvents()


parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--price-bundle',type=Path,required=True);parser.add_argument('--indicator-bundle',type=Path,required=True)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=False)
app=QApplication([]);window=MainWindow();window.resize(1450,950);window.show()
dialog=AlignmentDialog(args.price_bundle,window);dialog.indicator.setText(str(args.indicator_bundle))
dialog.output.setText(str(args.output/'alignment'));dialog.dataset_ready.connect(lambda path:window.load_path(Path(path)))
dialog.show();dialog.start();wait(dialog.worker,app)
assert (args.output/'alignment/COMPLETE').exists(),dialog.status.text()
assert dialog.grab().save(str(args.output/'alignment-dialog.png'))
assert window.worker is not None,dialog.status.text()
wait(window.worker,app);dialog.close()
dataset=load_bundle(args.output/'alignment')
assert dataset.manifest['source_timeframe']=='H4' and dataset.manifest['timeframe']=='H1'
assert len(dataset.bars)==240 and dataset.buffer_columns==['buffer_0','buffer_1']
assert 'DERIVED closed-source alignment H4 to H1' in window.context.text()
window.buffer.setCurrentIndex(window.buffer.findData('buffer_1'));wait(window.worker,app)
assert '2 actual source bars' in window.context.text()
page=window.signals;window.tabs.setCurrentIndex(2)
page.feature.setText('buffer_1-buffer_0')
for builder,text in [(page.long,'buffer_1>buffer_0'),(page.short,'buffer_1<buffer_0')]:
    builder.tabs.setCurrentIndex(1);builder.advanced.setPlainText(text)
page.mode.setCurrentText('state');page.alias.setText('MTF timing fixture demonstration')
page.compute();wait(page.worker,app)
assert page.result is not None,page.status.text()
frame,summary=page.result
np.testing.assert_array_equal(frame.feature_value,np.zeros(240))
assert summary['n_neutral']==summary['n_eligible']==240
assert summary['n_missing']==summary['n_long']==summary['n_short']==summary['n_ambiguous']==0
assert frame.buffer_1_availability_timestamp.le(frame.decision_timestamp).all()
page.save();page.export_to(args.output/'signals')
assert window.grab().save(str(args.output/'gui.png'))
report={'dataset_id':dataset.dataset_id,'diagnostics':dataset.diagnostics,
        'signals':{k:v for k,v in summary.items() if k!='node_traces'},
        'gui_sha256':digest((args.output/'gui.png').read_bytes()),'dialog_sha256':digest((args.output/'alignment-dialog.png').read_bytes()),
        'interactive_acceptance':False}
(args.output/'verification.json').write_bytes(canonical_json(report));print(json.dumps(report,indent=2))
window.close()
