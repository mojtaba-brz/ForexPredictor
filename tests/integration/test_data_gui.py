import json
from dataclasses import replace
from pathlib import Path
import shutil
import time
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from indicator_lab import data_gui
from indicator_lab.bridge import terminal_identity
from indicator_lab.configurations import BufferDefinition
from indicator_lab.domain import canonical_json
from indicator_lab.gui import MainWindow
from indicator_lab.probing import BufferProfile
from indicator_lab.terminal_jobs import recent_closed_range,list_jobs,read_job


def wait(app,worker):
    deadline=time.monotonic()+10
    while worker.isRunning() and time.monotonic()<deadline:app.processEvents();time.sleep(.01)
    assert worker.wait(1000);app.processEvents()


def test_closed_range_rejects_partial_and_forming_history_and_always_shuts_down(tmp_path):
    calls=[];rates=np.array([(100,),(200,),(300,)],dtype=[('time','i8')])
    api=SimpleNamespace(initialize=lambda *a,**k:True,terminal_info=lambda:SimpleNamespace(data_path=str(tmp_path)),
        symbol_select=lambda *a:True,copy_rates_from_pos=lambda s,t,pos,count:rates if pos==1 else np.array([(400,)],dtype=rates.dtype),
        shutdown=lambda:calls.append('shutdown'))
    assert recent_closed_range('terminal',tmp_path,'EURUSD','H1',3,api)==(100,300)
    with pytest.raises(ValueError,match='returned 3'):recent_closed_range('terminal',tmp_path,'EURUSD','H1',4,api)
    api.copy_rates_from_pos=lambda *args:rates if args[2]==1 else np.array([(300,)],dtype=rates.dtype)
    with pytest.raises(ValueError,match='closed-bar'):recent_closed_range('terminal',tmp_path,'EURUSD','H1',3,api)
    assert calls==['shutdown']*3


def setup_window(monkeypatch,indicator_catalog,tmp_path):
    app=QApplication.instance() or QApplication([])
    data,store,_,config=indicator_catalog
    executable=tmp_path/'terminal64.exe';executable.write_bytes(b'fake, not executed')
    info={'terminal_build':1,'data_path':str(data),'terminal_id':terminal_identity(data),'connected':True,
          'symbols':[{'name':'EURUSD_test','description':'Synthetic API fixture'}]}
    monkeypatch.setattr(data_gui,'discover_terminal',lambda *a,**k:info)
    monkeypatch.setattr(data_gui,'recent_closed_range',lambda *a,**k:(100,10000))
    monkeypatch.setattr('indicator_lab.worker_status.worker_running',lambda _:True)
    profile=BufferProfile(config.configuration_id,(BufferDefinition(config.configuration_id,0,'Fixture'),))
    store.save_research_definition('buffers',profile.to_dict(),'fixture buffers')
    window=MainWindow(library_database=store.path);window.show();page=window.data_page
    page.executable.setText(str(executable));page.connect_terminal();wait(app,page.worker)
    page.warmup.setValue(0);page.count.setValue(36)
    return app,window,page,data


def deliver(root,key,bundle):
    folder=root/'jobs'/key
    for member in ('data.csv','manifest.json','COMPLETE'):shutil.copyfile(bundle/member,folder/member)
    status={'state':'complete','job_id':key,'detail':'Synthetic delivery fixture'}
    (folder/'status.json').write_bytes(canonical_json(status));(root/'request.csv').unlink(missing_ok=True)
    return status


@pytest.mark.parametrize('automatic',[False,True])
def test_external_package_prepares_only_selected_terminal(monkeypatch,indicator_catalog,tmp_path,automatic):
    app,window,page,data=setup_window(monkeypatch,indicator_catalog,tmp_path)
    relative=Path('Shared Projects')/'IndicatorLabPortable'/'0123456789abcdef'/'mt5'/'IndicatorLabWorker.mq5'
    compiled=[];commands=[]
    def compile_worker(project,terminal,editor,*,cancelled):
        compiled.append((project,terminal,editor));assert not cancelled();return relative
    def run(command,**kwargs):
        commands.append(command);return SimpleNamespace(returncode=0,stderr='',stdout='')
    monkeypatch.setattr('indicator_lab.portable_worker.compile_portable',compile_worker)
    monkeypatch.setattr('indicator_lab.chart_selection.resolve_active_chart',lambda executable,terminal:'EURUSD_test,M5')
    monkeypatch.setattr(data_gui.subprocess,'run',run)
    try:
        if not automatic:page.chart.setText('EURUSD_test,M5')
        page.prepare_worker();wait(app,page.worker)
        assert len(compiled)==1 and compiled[0][1]==data
        assert len(commands)==1 and commands[0][commands[0].index('-TerminalData')+1]==str(data)
        assert commands[0][commands[0].index('-SourceRelative')+1]==str(relative)
        assert (data/'MQL5'/'Files'/'IndicatorLab'/'v1').is_dir()
        assert page.chart.text()=='EURUSD_test,M5'
        assert 'verified on EURUSD_test,M5' in page.status.text()
    finally:window.close();app.processEvents()


def test_start_research_prepares_missing_worker_and_resumes_once(monkeypatch,indicator_catalog,tmp_path,bundle):
    app,window,page,data=setup_window(monkeypatch,indicator_catalog,tmp_path)
    state={'running':False,'preparations':0};relative=Path('Shared Projects')/'IndicatorLabPortable'/'0123456789abcdef'/'mt5'/'IndicatorLabWorker.mq5'
    monkeypatch.setattr('indicator_lab.worker_status.worker_running',lambda _:state['running'])
    monkeypatch.setattr('indicator_lab.chart_selection.resolve_active_chart',lambda *args:'EURUSD_test,M5')
    monkeypatch.setattr('indicator_lab.portable_worker.compile_portable',lambda *args,**kwargs:relative)
    def prepare(*args,**kwargs):
        state['preparations']+=1;state['running']=True;return SimpleNamespace(returncode=0,stderr='',stdout='')
    monkeypatch.setattr(data_gui.subprocess,'run',prepare)
    monkeypatch.setattr(data_gui,'observe_request',lambda root,key,*args,**kwargs:deliver(root,key,bundle))
    try:
        page.start_research();first=page.worker;wait(app,first)
        assert page.worker is not first;wait(app,page.worker);wait(app,window.worker)
        assert state['preparations']==1 and page.chart.text()=='EURUSD_test,M5'
        assert window.data_table.rowCount()==36 and 'SYNTHETIC' in window.context.text()
    finally:window.close();app.processEvents()


def test_stopped_worker_after_preparation_does_not_retry_or_submit(monkeypatch,indicator_catalog,tmp_path):
    app,window,page,data=setup_window(monkeypatch,indicator_catalog,tmp_path)
    attempts=[];relative=Path('Shared Projects')/'IndicatorLabPortable'/'0123456789abcdef'/'mt5'/'IndicatorLabWorker.mq5'
    monkeypatch.setattr('indicator_lab.worker_status.worker_running',lambda _:False)
    monkeypatch.setattr('indicator_lab.chart_selection.resolve_active_chart',lambda *args:'EURUSD_test,M5')
    monkeypatch.setattr('indicator_lab.portable_worker.compile_portable',lambda *args,**kwargs:relative)
    monkeypatch.setattr(data_gui.subprocess,'run',lambda *args,**kwargs:(attempts.append(True) or SimpleNamespace(returncode=0,stderr='',stdout='')))
    try:
        page.start_research();wait(app,page.worker)
        assert len(attempts)==1 and 'stopped after preparation' in page.status.text()
        assert not (data/'MQL5'/'Files'/'IndicatorLab'/'v1'/'request.csv').exists()
    finally:window.close();app.processEvents()


def test_cancelled_worker_preparation_does_not_resume_research(monkeypatch,indicator_catalog,tmp_path):
    app,window,page,data=setup_window(monkeypatch,indicator_catalog,tmp_path)
    relative=Path('Shared Projects')/'IndicatorLabPortable'/'0123456789abcdef'/'mt5'/'IndicatorLabWorker.mq5'
    monkeypatch.setattr('indicator_lab.worker_status.worker_running',lambda _:False)
    monkeypatch.setattr('indicator_lab.chart_selection.resolve_active_chart',lambda *args:'EURUSD_test,M5')
    monkeypatch.setattr('indicator_lab.portable_worker.compile_portable',lambda *args,**kwargs:relative)
    def cancel(*args,**kwargs):
        page.worker.requestInterruption();return SimpleNamespace(returncode=0,stderr='',stdout='')
    monkeypatch.setattr(data_gui.subprocess,'run',cancel)
    try:
        page.start_research();wait(app,page.worker)
        assert 'Worker preparation cancelled' in page.status.text()
        assert not (data/'MQL5'/'Files'/'IndicatorLab'/'v1'/'request.csv').exists()
    finally:window.close();app.processEvents()


def test_gui_connect_extract_load_and_observe_retained_job_without_duplicates(monkeypatch,indicator_catalog,tmp_path,bundle):
    app,window,page,data=setup_window(monkeypatch,indicator_catalog,tmp_path)
    assert page.run_button.isEnabled() and page.symbol.currentText()=='EURUSD_test'
    assert page.profile.currentText()=='fixture buffers'
    calls=[]
    def observe(root,key,*args,**kwargs):
        calls.append(key)
        if len(calls)==1:return {'state':'observation_timeout','job_id':key}
        return deliver(root,key,bundle)
    monkeypatch.setattr(data_gui,'observe_request',observe)
    page.run_extraction();wait(app,page.worker)
    root=data/'MQL5/Files/IndicatorLab/v1';key=page.last_job
    assert len(list((root/'jobs').iterdir()))==1
    request,folder=read_job(data,key)
    assert (request.start,request.stop)==(100,10000)
    assert 'retained' in page.status.text()
    page.open_job();wait(app,page.worker);wait(app,window.worker)
    assert calls==[key,key] and len(list((root/'jobs').iterdir()))==1
    assert window.data_table.rowCount()==36 and 'SYNTHETIC' in window.context.text()
    assert list_jobs(data)['rows'][0]['state']=='complete'
    window.close();app.processEvents()


def test_gui_cancellation_and_explicit_retry_keep_failed_trials(monkeypatch,indicator_catalog,tmp_path):
    app,window,page,data=setup_window(monkeypatch,indicator_catalog,tmp_path)
    original=[]
    def observe(root,key,*args,**kwargs):
        original.append(key)
        deadline=time.monotonic()+3
        while not kwargs['cancelled']() and time.monotonic()<deadline:time.sleep(.01)
        state='cancelled' if kwargs['cancelled']() else 'failed'
        status={'state':state,'job_id':key,'detail':'Synthetic cancellation boundary'}
        (root/'jobs'/key/'status.json').write_bytes(canonical_json(status));(root/'request.csv').unlink(missing_ok=True)
        return status
    monkeypatch.setattr(data_gui,'observe_request',observe)
    page.run_extraction();app.processEvents();page.cancel_work();wait(app,page.worker)
    first=page.last_job;assert len(original)==1
    assert list_jobs(data)['rows'][0]['state']=='cancelled'
    page.retry_job();app.processEvents();page.cancel_work();wait(app,page.worker)
    # Cancellation before publication is also safe. If published, it has a new
    # UUID and leaves the first cancelled request unchanged.
    assert read_job(data,first)[0].job_id==first
    assert json.loads((read_job(data,first)[1]/'status.json').read_text())['state']=='cancelled'
    if len(original)==2:assert original[0]!=original[1]
    window.close();app.processEvents()


def test_refresh_keeps_the_edited_alias_instead_of_switching_to_old_values(monkeypatch,indicator_catalog,tmp_path):
    from indicator_lab.configurations import TypedParameter
    app,window,page,data=setup_window(monkeypatch,indicator_catalog,tmp_path)
    _,store,_,config=indicator_catalog
    store.save_configuration(config,'other old alias')
    edited=replace(config,parameters=(TypedParameter(7,20),))
    store.save_configuration(edited,'fixture');page.refresh_presets()
    assert page.configuration.currentText()=='fixture' and page.configuration.currentData()==edited.configuration_id
    window.close();app.processEvents()


def test_indicator_defaults_editor_and_exact_research_handoff_without_import(monkeypatch,indicator_catalog,tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QTreeWidgetItemIterator,QInputDialog,QDialog,QFileDialog
    from indicator_lab.configuration_gui import ConfigurationDialog
    from indicator_lab.configurations import TypedParameter
    app,window,page,data=setup_window(monkeypatch,indicator_catalog,tmp_path)
    _,store,entry,config=indicator_catalog
    observed=replace(config,parameters=(TypedParameter(7,14,'Input 1'),))
    calls=[]
    def discover(store_arg,selected,executable,data_arg,symbol,timeframe,**kwargs):
        calls.append((selected['location_id'],symbol,timeframe))
        return {'status':{'state':'complete'},'configuration':observed}
    monkeypatch.setattr(data_gui,'discover_defaults_automatically',discover)
    def no_index(*args,**kwargs):raise AssertionError('No user buffer index should be needed to read settings')
    monkeypatch.setattr(QInputDialog,'getInt',no_index)
    def forbidden(*args,**kwargs):raise AssertionError('No user file import should be needed')
    monkeypatch.setattr(QFileDialog,'getOpenFileName',forbidden)
    monkeypatch.setattr(QFileDialog,'getExistingDirectory',forbidden)
    def editor(dialog):
        assert dialog.current_configuration()==observed
        dialog.table.item(0,3).setText('25')
        dialog.alias.setText('in-app edited defaults')
        dialog.save_and_use()
        return QDialog.Accepted
    monkeypatch.setattr(ConfigurationDialog,'exec',editor)
    try:
        library=window.library;window.tabs.setCurrentIndex(1)
        iterator=QTreeWidgetItemIterator(library.tree)
        while iterator.value() and iterator.value().data(0,Qt.UserRole)!=entry['location_id']:iterator+=1
        assert iterator.value() is not None
        library.tree.setCurrentItem(iterator.value())
        assert library.defaults.isEnabled()
        assert library.tree.isColumnHidden(4) and library.tree.isColumnHidden(5)
        library.defaults.click();wait(app,page.worker)
        assert calls==[(entry['location_id'],'EURUSD_test','H1')]
        saved=store.load_configuration('in-app edited defaults')
        assert saved.parameters[0].value==25
        assert store.input_metadata_aliases(saved.definition.definition_id)
        assert window.tabs.currentIndex()==0 and page.configuration.currentData()==saved.configuration_id
        assert page.last_job is None and not page.busy()
        assert page.run_button.isEnabled()  # explicitly choose extraction; no automatic research run
    finally:window.close();app.processEvents()


def test_guided_output_setup_inherits_market_and_selects_exact_saved_profile(monkeypatch,indicator_catalog,tmp_path):
    from PySide6.QtWidgets import QDialog,QFileDialog,QMessageBox
    from indicator_lab.buffer_wizard import BufferWizard
    app,window,page,data=setup_window(monkeypatch,indicator_catalog,tmp_path)
    _,store,entry,config=indicator_catalog
    calls=[]
    def forbidden(*args,**kwargs):raise AssertionError('No user file import or manual input should be required')
    monkeypatch.setattr(QFileDialog,'getOpenFileName',forbidden)
    monkeypatch.setattr(QFileDialog,'getExistingDirectory',forbidden)
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.Yes)
    def editor(wizard):
        assert wizard.guided and not wizard.advanced.isExpanded()
        assert wizard.configuration.currentData()==config.configuration_id
        assert wizard.symbol.text()=='EURUSD_test' and wizard.timeframe.currentText()=='H1'
        assert (wizard.start.text(),wizard.stop.text())==('100','10000')
        assert wizard.indices.text()=='0,1,2,3'
        calls.append(wizard.context_summary.text())
        # Synthetic readable report, no actual MT5 terminal used.
        wizard.show_report({'entries':[{'index':1,'state':'submitted','job_id':'a'*32}],
                            'plan':{'indices':[1]},'state':'running'})
        wizard.show_report({'entries':[{'index':1,'state':'readable','job_id':'a'*32,
                            'rows':36,'missing_rows':0,'constant':False,'integer_valued':False}],
                            'plan':{'indices':[1]},'state':'complete'})
        wizard.save_and_continue()
        return QDialog.Accepted
    monkeypatch.setattr(BufferWizard,'exec',editor)
    try:
        index=page.profile.findText('Find outputs automatically (recommended)')
        assert index>=0;page.profile.setCurrentIndex(index)
        assert page.indices.isHidden()
        extraction=[]
        monkeypatch.setattr(page,'run_extraction',lambda **kwargs:extraction.append(kwargs))
        page.run_button.click();wait(app,page.worker)
        assert extraction==[{'resolved_range':(100,10000)}]
        assert len(calls)==1
        assert page.configuration.currentData()==config.configuration_id
        profile=BufferProfile.from_dict(page.profile.currentData())
        assert [b.index for b in profile.buffers]==[1]
        assert page.run_button.isEnabled() and page.last_job is None
        assert 'Outputs saved' in page.status.text()
    finally:window.close();app.processEvents()


def test_primary_library_action_discovers_unconfigured_indicator(monkeypatch,indicator_catalog,tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QTreeWidgetItemIterator
    app,window,page,data=setup_window(monkeypatch,indicator_catalog,tmp_path)
    _,store,_,_=indicator_catalog
    try:
        # A newly installed EX5 has no saved schema, configuration or profile.
        root=data/'MQL5/Indicators';(root/'new.ex5').write_bytes(b'new offline fixture')
        store.refresh(root);library=window.library;library.populate()
        entry=next(r for r in store.entries() if r['relative_path']=='new.ex5')
        assert not store.configuration_aliases(entry['definition_id'])
        iterator=QTreeWidgetItemIterator(library.tree)
        while iterator.value() and iterator.value().data(0,Qt.UserRole)!=entry['location_id']:iterator+=1
        assert iterator.value() is not None
        window.tabs.setCurrentIndex(1);library.tree.setCurrentItem(iterator.value())
        captured=[]
        monkeypatch.setattr(page,'read_default_inputs',lambda selected:captured.append(selected['location_id']))
        assert library.start.isEnabled()
        library.start.click()
        assert captured==[entry['location_id']]
        assert window.tabs.currentIndex()==0
    finally:window.close();app.processEvents()


@pytest.mark.parametrize('failure,opens_editor', [('cleanup',False),('cancelled',False),('unsupported',True)])
def test_native_name_failure_stops_unsafe_setup_or_shows_explicit_fallback(monkeypatch,indicator_catalog,tmp_path,failure,opens_editor):
    from indicator_lab.configuration_gui import ConfigurationDialog
    from indicator_lab.configurations import TypedParameter
    from indicator_lab.native_input_metadata import NativeDialogCleanupError
    from PySide6.QtWidgets import QDialog
    app,window,page,data=setup_window(monkeypatch,indicator_catalog,tmp_path)
    _,store,entry,config=indicator_catalog
    observed=replace(config,parameters=(TypedParameter(7,14,'Input 1'),))
    monkeypatch.setattr(data_gui,'discover_defaults_automatically',lambda *a,**k:{'status':{'state':'complete'},'configuration':observed})
    errors={'cleanup':NativeDialogCleanupError('Cancellation not verified'),
            'cancelled':InterruptedError('Cancelled'),
            'unsupported':ValueError('Native Inputs export unavailable')}
    def failed(*args,**kwargs):raise errors[failure]
    monkeypatch.setattr('indicator_lab.native_input_metadata.discover_native_metadata',failed)
    shown=[]
    def editor(dialog):shown.append(dialog.status.text());return QDialog.Rejected
    monkeypatch.setattr(ConfigurationDialog,'exec',editor)
    try:
        page.read_default_inputs(entry);wait(app,page.worker)
        assert bool(shown)==opens_editor
        if opens_editor:assert 'Native Inputs export unavailable' in shown[0] and 'not real names' in shown[0]
        elif failure=='cleanup':assert 'Cancellation not verified' in page.status.text()
        else:assert 'cancelled' in page.status.text()
        assert not store.input_metadata_aliases(config.definition.definition_id)
        assert store.load_configuration('fixture')==config
    finally:window.close();app.processEvents()


def test_edit_legacy_settings_refreshes_names_then_opens_the_original_edited_values(monkeypatch,indicator_catalog,tmp_path):
    from indicator_lab.configuration_gui import ConfigurationDialog
    from indicator_lab.configurations import TypedParameter
    from indicator_lab.native_input_metadata import metadata_from_preset
    from PySide6.QtWidgets import QDialog
    app,window,page,data=setup_window(monkeypatch,indicator_catalog,tmp_path)
    _,store,_,config=indicator_catalog
    factory=replace(config,parameters=(TypedParameter(7,14,'Input 1'),))
    edited=replace(config,parameters=(TypedParameter(7,25,'Input 1'),))
    store.save_configuration(edited,'fixture');page.refresh_presets()
    called=[]
    def recover(store_arg,saved,*args,**kwargs):
        assert saved==edited
        store_arg.save_input_metadata(metadata_from_preset(factory,b'Period=14'),'native defaults')
        called.append(True)
    monkeypatch.setattr('indicator_lab.native_input_metadata.recover_saved_input_names',recover)
    shown=[]
    def editor(dialog):
        shown.append(dialog.current_configuration())
        assert dialog.table.item(0,1).text()=='Period'
        assert dialog.current_configuration().parameters[0]==TypedParameter(7,25,'Period')
        assert dialog.metadata.parameters[0].default==14
        return QDialog.Rejected
    monkeypatch.setattr(ConfigurationDialog,'exec',editor)
    try:
        page.edit_settings();wait(app,page.worker)
        assert called==[True] and len(shown)==1
        assert store.load_configuration('fixture')==edited
        # Cached names make subsequent openings immediate, without another job.
        page.edit_settings()
        assert called==[True] and len(shown)==2
    finally:window.close();app.processEvents()
