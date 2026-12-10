"""Exercise actual metadata/default editors and a Waddah 12-setting Qt plan."""
import argparse
import json
import os
from pathlib import Path
import time

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from indicator_lab.configuration_gui import ConfigurationDialog
from indicator_lab.parameter_plan_gui import ParameterPlanDialog
from indicator_lab.gui import configure_application_font
from indicator_lab.library import LibraryStore
from indicator_lab.domain import canonical_json,digest

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--terminal-data',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=False)
jobs=args.terminal_data/'MQL5/Files/IndicatorLab/v1/jobs';before={p.name for p in jobs.iterdir()}
app=QApplication([]);configure_application_font();store=LibraryStore(Path('data/library.sqlite3'))
row=next(r for r in store.entries() if r['relative_path']=='Shared Projects/ForexPredictor/mt5/ReferenceProfiles.ex5')
editor=ConfigurationDialog(store,row);editor.resize(1200,780);editor.load_profile(Path('examples/profiles/families/multi_buffer_bands.json'))
assert editor.table.cellWidget(0,3).currentData()==4 and editor.table.cellWidget(4,3).count()==7
editor.table.cellWidget(4,3).setCurrentIndex(editor.table.cellWidget(4,3).findData(5))
assert editor.current_configuration().parameters[4].value==5
editor.reset_defaults();assert [p.value for p in editor.current_configuration().parameters]==[0,5,10,2.,1]
editor.load_profile(Path('examples/profiles/families/multi_buffer_bands.json'));editor.save();editor.show();app.processEvents()
assert editor.grab().save(str(args.output/'profile-editor.png'))
row=store.active_location(store.load_configuration('Waddah fast 10'))
waddah=ConfigurationDialog(store,row);waddah.load_profile(Path('examples/profiles/waddah_attar_explosion.default.json'))
factory=waddah.metadata.factory_configuration();assert factory==store.load_configuration('Waddah defaults')
for i,value in [(0,'10'),(1,'2.5'),(2,'100')]:waddah.table.item(i,3).setText(value)
config=waddah.current_configuration();assert config==store.load_configuration('Waddah fast 10')
assert all(type(config.parameters[i].value) is bool for i in [6,8,9,10,11])
waddah.alias.setText('Waddah metadata demonstration');waddah.save()
planner=ParameterPlanDialog(store,config,waddah.metadata);planner.resize(1300,900)
for i in [0,1,2]:planner.table.item(i,0).setCheckState(Qt.Checked)
planner.table.item(0,2).setText('[10,20]');planner.table.item(2,2).setText('[100,150]')
planner.table.cellWidget(1,1).setCurrentText('range')
for column,value in [(3,'2.0'),(4,'3.0'),(5,'0.5')]:planner.table.item(1,column).setText(value)
planner.budget.setValue(12);planner.alias.setText('Waddah explicit 12-setting plan');planner.show();planner.estimate()
deadline=time.monotonic()+20
while planner.worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
assert planner.worker.wait(1000);app.processEvents();assert planner.result,planner.status.text()
plan=planner.current_plan();assert plan.estimate()['planned_configurations']==12 and len(list(plan.configurations()))==12
planner.save();assert planner.grab().save(str(args.output/'parameter-plan.png'))
(args.output/'plan.json').write_bytes(canonical_json(plan.to_dict()))
(args.output/'metadata.json').write_bytes(canonical_json(waddah.metadata.to_dict()))
assert before=={p.name for p in jobs.iterdir()},'Parameter planning unexpectedly changed terminal job inventory'
report={'plan_id':plan.plan_id,'configuration_id':config.configuration_id,'metadata_id':waddah.metadata.metadata_id,
        'estimate':plan.estimate(),'declared_waddah_defaults_match_accepted_native_config':True,
        'friendly_price_choice_and_reset_verified':True,'boolean_values_remain_typed':True,'no_mt5_jobs_submitted':True,
        'members':{name:digest((args.output/name).read_bytes()) for name in ('profile-editor.png','parameter-plan.png','plan.json','metadata.json')},
        'interactive_acceptance':False}
(args.output/'verification.json').write_bytes(canonical_json(report));print(json.dumps(report,indent=2))
planner.close();waddah.close();editor.close()
