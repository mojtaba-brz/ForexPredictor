from dataclasses import asdict
import json
import time

import pandas as pd
import pytest
from PySide6.QtWidgets import QApplication

from indicator_lab.cli import main
from indicator_lab.domain import digest
from indicator_lab.features import FeatureDefinition,compile_expression
from indicator_lab.profitability import ContractAssumptions,CostAssumptions,ExecutionSpec
from indicator_lab.profitability_gui import ProfitabilityPage
from indicator_lab.research_audit import ResearchAudit
from indicator_lab.signals import SignalDefinition,evaluate_signals
from indicator_lab.storage import load_bundle


def test_visible_simulation_audit_export_and_cli_reproduction(bundle,tmp_path):
    app=QApplication.instance() or QApplication([]);dataset=load_bundle(bundle)
    feature=FeatureDefinition.from_expression(dataset.configuration_id,compile_expression('buffer_0'))
    signal=SignalDefinition.from_expressions(dataset.configuration_id,compile_expression('buffer_0>0'),compile_expression('buffer_0<0'))
    signals=evaluate_signals(dataset,feature,signal)
    audit=tmp_path/'research.sqlite3';page=ProfitabilityPage(audit)
    page.set_dataset(dataset);page.set_signals(signals)
    page.compute();assert page.worker is None and 'Review assumptions' in page.status.text()
    contract=ContractAssumptions('EURUSD',.00001,100000.,'USD','USD',.01,100.,.01,'Explicit synthetic contract scenario')
    page.apply_contract({'contract':asdict(contract),'note':'Synthetic scenario; no broker claim'})
    page.gross.setChecked(True);page.compute()
    deadline=time.monotonic()+15
    while page.busy() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert page.worker.wait(1000);app.processEvents()
    assert page.result is not None,page.status.text()
    result=page.result
    assert not page.settings.isExpanded()
    assert result['summary']['closed_trades']>0
    assert page.figure is not None and len(page.figure.axes)==2
    runs=ResearchAudit(audit).recent();assert len(runs)==1 and runs[0]['status']=='completed'
    destination=tmp_path/'export';page.export_to(destination)
    marker=json.loads((destination/'COMPLETE').read_text())
    assert all(digest((destination/name).read_bytes())==sha for name,sha in marker['members'].items())
    assert 'input_bars.parquet' in marker['members'] and 'input_signals.parquet' in marker['members']
    with pytest.raises(FileExistsError):page.export_to(destination)
    schema=tmp_path/'rules.json';schema.write_text(json.dumps({'schema_version':1,'feature':feature.to_dict(),'signal':signal.to_dict()}))
    spec=tmp_path/'execution.json';spec.write_text(json.dumps(asdict(ExecutionSpec(contract,CostAssumptions.gross_only()))))
    assert main(['simulate',str(bundle),'--schema',str(schema),'--execution',str(spec),'--output',str(tmp_path/'cli'),'--audit-database',str(audit)])==0
    pd.testing.assert_frame_equal(pd.read_parquet(tmp_path/'cli/equity.parquet'),result['equity'])
    assert len(ResearchAudit(audit).recent())==2
    previous=result['metadata']['simulation_id'];page.horizon.setValue(2)
    assert page.result['metadata']['simulation_id']==previous and 'original assumptions' in page.status.text()
    page.close();app.processEvents()
