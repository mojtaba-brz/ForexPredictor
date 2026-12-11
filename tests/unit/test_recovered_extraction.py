import json

import numpy as np
import pytest

from indicator_lab.bridge import terminal_identity
from indicator_lab.configurations import BufferDefinition
from indicator_lab.domain import canonical_json,digest
from indicator_lab.extraction_batches import ExtractionStore
from indicator_lab.input_metadata import InputMetadata,ParameterDimension,ParameterPlan,ParameterSpec
from indicator_lab.recovered_extraction import register_recovered_extraction
from indicator_lab.storage import load_bundle
from indicator_lab.validation import ValidationStore
from indicator_lab.workspace_backup import LEDGER,export_workspace,restore_workspace

DECLARATION='Synthetic completed family; register a new extraction without old attempts.'


def setup(indicator_catalog,native_time_bundle,tmp_path,*,completed=True):
    terminal,library,_,base=indicator_catalog
    metadata=InputMetadata(base.definition,(ParameterSpec('Period',7,1),),'Synthetic defaults')
    configuration=metadata.factory_configuration();plan=ParameterPlan(configuration,metadata,(ParameterDimension.values(0,[1,2]),),10)
    bundle=native_time_bundle('reference',10000+np.arange(36)*3600,np.arange(36),warmup=0)
    manifest=json.loads((bundle/'manifest.json').read_text());manifest['provenance']['terminal_id']=terminal_identity(terminal)
    raw=canonical_json(manifest);(bundle/'manifest.json').write_bytes(raw);(bundle/'COMPLETE').write_text(digest(raw))
    data=load_bundle(bundle);original=tmp_path/'original';original.mkdir();ledger=ValidationStore(original/LEDGER)
    with ledger.transaction():pass
    old=ExtractionStore(original/'extractions.sqlite3',library.path)
    identity=old.plan(plan,terminal,data.manifest,(BufferDefinition(configuration.configuration_id,0),),['EURUSD'],['H1'],10000,136000,warmup_rows=0,buffer_declaration='Synthetic fixed outputs')
    if completed:
        with old.db() as db:
            db.execute("UPDATE plans SET status='completed' WHERE id=?",(identity,))
            db.execute("UPDATE jobs SET status='failed' WHERE plan=?",(identity,))
    archive=tmp_path/'archive.zip';export_workspace(original,archive,declaration=DECLARATION,additional_bundles=(bundle,))
    active=tmp_path/'active';active.mkdir();live=ValidationStore(active/LEDGER)
    with live.transaction():pass
    recovered=tmp_path/'recovered';report=restore_workspace(archive,recovered,active_ledger=live.path,declaration=DECLARATION)
    return old,identity,ExtractionStore(active/'extractions.sqlite3',library.path),recovered,report['recovered_sources'][0]['path']


def test_completed_extraction_registers_exact_new_family(indicator_catalog,native_time_bundle,tmp_path):
    old,identity,active,recovered,reference=setup(indicator_catalog,native_time_bundle,tmp_path)
    original=(recovered/'data'/'extractions.sqlite3').read_bytes()
    new=register_recovered_extraction(recovered,identity,active,reference,active_ledger=active.path.parent/LEDGER,declaration=DECLARATION)
    assert new!=identity and (recovered/'data'/'extractions.sqlite3').read_bytes()==original
    assert [row['spec'] for row in old.jobs(identity)]==[row['spec'] for row in active.jobs(new)]
    assert all(row['status']=='planned' and row['job_id'] is None for row in active.jobs(new))


def test_recovered_extraction_dialog_selects_without_running(indicator_catalog,native_time_bundle,tmp_path):
    from PySide6.QtWidgets import QApplication
    from indicator_lab.workspace_backup_gui import RecoveredExtractionDialog
    app=QApplication.instance() or QApplication([])
    _,identity,active,recovered,_=setup(indicator_catalog,native_time_bundle,tmp_path)
    dialog=RecoveredExtractionDialog(recovered)
    try:
        assert dialog.choices.currentData()==identity and dialog.references.currentData()
        assert not dialog.register.isEnabled();dialog.confirm.setChecked(True);assert dialog.register.isEnabled()
        dialog.choose();assert dialog.plan_id==identity and active.recent()==[]
    finally:dialog.close();app.processEvents()


def test_unfinished_extraction_is_never_restarted(indicator_catalog,native_time_bundle,tmp_path):
    _,identity,active,recovered,reference=setup(indicator_catalog,native_time_bundle,tmp_path,completed=False)
    with pytest.raises(ValueError,match='Only completed'):register_recovered_extraction(recovered,identity,active,reference,active_ledger=active.path.parent/LEDGER,declaration=DECLARATION)
    assert active.recent()==[]


def test_tampered_trial_is_rejected(indicator_catalog,native_time_bundle,tmp_path):
    import sqlite3
    _,identity,active,recovered,reference=setup(indicator_catalog,native_time_bundle,tmp_path)
    with sqlite3.connect(recovered/'data'/'extractions.sqlite3') as db:
        db.execute("UPDATE jobs SET spec='{}' WHERE plan=? AND ordinal=0",(identity,))
    with pytest.raises(ValueError,match='trial identity mismatch'):
        register_recovered_extraction(recovered,identity,active,reference,active_ledger=active.path.parent/LEDGER,declaration=DECLARATION)
    assert active.recent()==[]


def test_registry_cannot_be_used_as_ledger(indicator_catalog,native_time_bundle,tmp_path):
    _,identity,active,recovered,reference=setup(indicator_catalog,native_time_bundle,tmp_path)
    active.recent()
    with pytest.raises(ValueError,match='active exposure ledger'):
        register_recovered_extraction(recovered,identity,active,reference,active_ledger=active.path,declaration=DECLARATION)


def test_interrupted_verification_cannot_run(indicator_catalog,native_time_bundle,tmp_path):
    _,identity,active,recovered,reference=setup(indicator_catalog,native_time_bundle,tmp_path)
    new=register_recovered_extraction(recovered,identity,active,reference,active_ledger=active.path.parent/LEDGER,declaration=DECLARATION)
    with active.db() as db:db.execute("UPDATE plans SET status='recovering' WHERE id=?",(new,))
    with pytest.raises(ValueError,match='accepted extraction plan'):active.run(new)


def test_recovery_cli_lists_and_registers(indicator_catalog,native_time_bundle,tmp_path,capsys):
    from indicator_lab.cli import main
    _,identity,active,recovered,reference=setup(indicator_catalog,native_time_bundle,tmp_path)
    assert main(['workspace-backup','list-extractions',str(recovered)])==0
    assert json.loads(capsys.readouterr().out)['rows'][0]['id']==identity
    assert main(['workspace-backup','reuse-extraction',str(recovered),identity,'--reference',str(reference),
        '--database',str(active.path),'--library',str(active.library),'--active-ledger',str(active.path.parent/LEDGER),
        '--declaration',DECLARATION])==0
    result=json.loads(capsys.readouterr().out)
    assert result['old_attempts_reused'] is False
    assert all(row['status']=='planned' for row in active.jobs(result['plan_id']))
