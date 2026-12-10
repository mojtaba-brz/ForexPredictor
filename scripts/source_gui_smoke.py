"""Render graph editing and root-only rule traces from an actual MT5 chain."""
import argparse
import json
import os
from pathlib import Path
import time

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication
from indicator_lab.configuration_gui import ConfigurationDialog
from indicator_lab.source_graph_gui import SourceGraphDialog
from indicator_lab.gui import MainWindow,configure_application_font
from indicator_lab.library import LibraryStore
from indicator_lab.domain import canonical_json,digest
from indicator_lab.storage import load_bundle


parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--terminal-data',type=Path,required=True)
parser.add_argument('--native-report',type=Path,required=True)
parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=False)
jobs=args.terminal_data/'MQL5/Files/IndicatorLab/v1/jobs';before={p.name for p in jobs.iterdir()}
report=json.loads(args.native_report.read_text())
case=next(c for c in report['cases'] if c['name']=='Source SMA 3')
folder=jobs/case['job_id'];dataset=load_bundle(folder)
app=QApplication([]);configure_application_font();store=LibraryStore(Path('data/library.sqlite3'))
config=store.load_configuration(case['configuration_id'])
editor=SourceGraphDialog(store,config);editor.resize(1450,850);editor.show();app.processEvents()
editor.build_source();assert editor.parsed_graph()==config
assert editor.grab().save(str(args.output/'source-editor.png'))
editor.apply_graph();assert editor.result_configuration==config
row=store.active_location(config);settings=ConfigurationDialog(store,row);settings.resize(1400,850)
settings.set_configuration(config);settings.alias.setText('Source editor verified clone');settings.save()
assert store.load_configuration('Source editor verified clone')==config
settings.show();app.processEvents();assert settings.grab().save(str(args.output/'source-settings.png'))
window=MainWindow();window.resize(1450,950);window.show();window.tabs.setCurrentIndex(2);app.processEvents();window.load_path(folder)
def wait(worker):
    deadline=time.monotonic()+20
    while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert worker.wait(1000);app.processEvents()
wait(window.worker);page=window.signals;assert page.dataset is not None,window.statusBar().currentMessage()
assert page.dataset.configuration_id==config.configuration_id
assert page.dataset.buffer_columns==['buffer_0']
page.feature.setText('buffer_0 - close')
for builder,text in ((page.long,'buffer_0 > close'),(page.short,'buffer_0 < close')):
    builder.tabs.setCurrentIndex(1);builder.advanced.setPlainText(text)
page.mode.setCurrentText('state');page.alias.setText('Source root-only demonstration');page.compute();wait(page.worker)
assert page.result is not None,page.status.text()
assert page.result[1]['configuration_id']==config.configuration_id
frame=page.result[0]
assert len(frame)==80 and (frame.signal_action==1).all()
page.save();page.export_to(args.output/'traces')
window.tabs.setCurrentIndex(2);page.workspace.setCurrentIndex(1);app.processEvents()
assert window.grab().save(str(args.output/'source-signals.png'))
assert before=={p.name for p in jobs.iterdir()},'Editing unexpectedly submitted native jobs'
result={'configuration_id':config.configuration_id,'dataset_id':dataset.dataset_id,'rows':len(frame),
    'root_only_columns_verified':True,'graph_builder_and_clone_verified':True,'known_state_actions':{'long':80,'short':0},
    'no_native_jobs_submitted':True,'interactive_acceptance':False,
    'members':{name:digest((args.output/name).read_bytes()) for name in ('source-editor.png','source-settings.png','source-signals.png')}}
(args.output/'verification.json').write_bytes(canonical_json(result));print(json.dumps(result,indent=2))
window.close();settings.close();editor.close()
