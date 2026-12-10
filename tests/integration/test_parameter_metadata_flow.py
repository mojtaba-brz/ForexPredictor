from dataclasses import replace
import json

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from indicator_lab.cli import main
from indicator_lab.configuration_gui import ConfigurationDialog
from indicator_lab.domain import canonical_json
from indicator_lab.input_metadata import InputMetadata,ParameterSpec,EnumChoice,ParameterDimension,ParameterPlan
from indicator_lab.library import LibraryStore


def test_editor_friendly_choices_defaults_immutability_and_plan_ui(indicator_catalog,tmp_path):
    from indicator_lab.parameter_plan_gui import ParameterPlanDialog
    _,store,row,config=indicator_catalog
    meta=InputMetadata(config.definition,(ParameterSpec('Price',7,1,choices=(EnumChoice('Close',1),EnumChoice('Median',5))),ParameterSpec('Period',7,5,minimum=1,maximum=100)),'Declared fixture factory defaults')
    app=QApplication.instance() or QApplication([])
    dialog=ConfigurationDialog(store,row);dialog.apply_metadata(meta)
    combo=dialog.table.cellWidget(0,3)
    assert 'Median' in combo.itemText(1);combo.setCurrentIndex(1)
    dialog.table.item(1,3).setText('10');dialog.alias.setText('edited');dialog.save()
    edited=store.load_configuration('edited');assert [p.value for p in edited.parameters]==[5,10]
    metadata_file=tmp_path/'inputs.json';metadata_file.write_bytes(canonical_json(meta.to_dict()))
    dialog.load_profile(metadata_file);assert dialog.current_configuration()==edited
    dialog.reset_defaults();assert [p.value for p in dialog.current_configuration().parameters]==[1,5]
    dialog.alias.setText('factory');dialog.save()
    assert store.load_configuration('edited')==edited and store.load_input_metadata(meta.metadata_id)==meta
    planner=ParameterPlanDialog(store,edited,meta)
    planner.table.item(0,0).setCheckState(Qt.Checked);planner.table.item(0,2).setText('[1,5]')
    planner.table.item(1,0).setCheckState(Qt.Checked);planner.table.cellWidget(1,1).setCurrentText('range')
    for column,value in [(3,'5'),(4,'15'),(5,'5')]:planner.table.item(1,column).setText(value)
    planner.estimate();assert planner.worker.wait(10000);app.processEvents()
    assert planner.result and planner.result[1]['planned_configurations']==6,planner.status.text()
    planner.alias.setText('six');planner.save()
    saved=store.research_definitions('parameter_plan',edited.configuration_id)
    assert len(saved)==1 and ParameterPlan.from_dict(saved[0]['document']).plan_id==planner.current_plan().plan_id
    planner.budget.setValue(2)
    with pytest.raises(ValueError,match='Estimate'):planner.current_plan()
    planner.close();dialog.close()


def test_schema_three_migration_preserves_configurations_and_metadata_versions(indicator_catalog):
    _,store,row,config=indicator_catalog
    with store.connect() as database:
        database.execute('DROP TABLE input_metadata_aliases');database.execute('DROP TABLE input_metadata');database.execute('PRAGMA user_version=3')
    migrated=LibraryStore(store.path);assert migrated.load_configuration('fixture')==config
    first=InputMetadata(config.definition,(),'Explicit empty fixture defaults')
    key=migrated.save_input_metadata(first,'defaults');second=replace(first,default_provenance='New explicit provenance')
    migrated.save_input_metadata(second,'defaults')
    assert migrated.load_input_metadata(key)==first and migrated.input_metadata_aliases(config.definition.definition_id)[0]['id']==second.metadata_id
    with migrated.connect() as database:assert database.execute('PRAGMA user_version').fetchone()[0]==4


def test_parameter_plan_cli_exports_budget_without_publishing_a_job(indicator_catalog,tmp_path):
    data,store,_,config=indicator_catalog
    meta=InputMetadata(config.definition,(ParameterSpec('Period',7,5),),'Explicit test defaults')
    plan=ParameterPlan(meta.factory_configuration(),meta,(ParameterDimension.range(0,1,20,1),),5)
    path=tmp_path/'plan.json';path.write_bytes(canonical_json(plan.to_dict()))
    assert main(['plan-parameters',str(path),'--output',str(tmp_path/'result'),'--save-alias','over-budget','--library',str(store.path)])==0
    report=json.loads((tmp_path/'result/estimate.json').read_text())
    assert report['planned_configurations']==20 and not report['within_budget']
    assert json.loads((tmp_path/'result/preview.json').read_text())==[]
    assert not list((data/'MQL5/Files').rglob('request.csv'))
