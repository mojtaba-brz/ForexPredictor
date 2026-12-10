from pathlib import Path
import pytest

from indicator_lab.portable_worker import SOURCES,compile_portable,stage_sources


def workspace(tmp_path):
    project=tmp_path/'app';(project/'mt5').mkdir(parents=True)
    for name in SOURCES:(project/'mt5'/name).write_text('known '+name)
    terminal=tmp_path/'terminal';(terminal/'MQL5').mkdir(parents=True)
    editor=tmp_path/'metaeditor64.exe';editor.write_bytes(b'fake compiler')
    return project,terminal,editor


def test_source_staging_is_content_addressed_and_never_overwrites(tmp_path):
    project,terminal,_=workspace(tmp_path)
    relative=stage_sources(project,terminal)
    assert relative.parts[:2]==('Shared Projects','IndicatorLabPortable')
    assert stage_sources(project,terminal)==relative
    copied=terminal/'MQL5'/relative.parent/SOURCES[1];copied.write_text('unrelated content')
    with pytest.raises(ValueError,match='refusing to overwrite'):stage_sources(project,terminal)
    assert copied.read_text()=='unrelated content'


def test_distinct_portable_installs_use_distinct_worker_locations(tmp_path):
    project,terminal,_=workspace(tmp_path);other=tmp_path/'other';(other/'mt5').mkdir(parents=True)
    for name in SOURCES:(other/'mt5'/name).write_bytes((project/'mt5'/name).read_bytes())
    assert stage_sources(project,terminal)!=stage_sources(other,terminal)


def test_compile_requires_clean_log_and_exact_terminal_binary(tmp_path,monkeypatch):
    project,terminal,editor=workspace(tmp_path);mql=terminal/'MQL5'
    def compiler(command,**kwargs):
        import re
        source=Path(re.search(r'/compile:"([^"]+)"',command).group(1));log=Path(re.search(r'/log:"([^"]+)"',command).group(1))
        relative=source.relative_to(mql);binary=mql/'Experts'/relative.with_suffix('.ex5')
        binary.parent.mkdir(parents=True,exist_ok=True);binary.write_bytes(b'fresh synthetic worker')
        log.write_text('Result: 0 errors, 0 warnings, 10 msec',encoding='utf-16')
    monkeypatch.setattr('indicator_lab.portable_worker.subprocess.run',compiler)
    relative=compile_portable(project,terminal,editor)
    assert (project/'build'/'mt5'/'IndicatorLabWorker.ex5').read_bytes()==(mql/'Experts'/relative.with_suffix('.ex5')).read_bytes()
    def failed(command,**kwargs):
        import re
        Path(re.search(r'/log:"([^"]+)"',command).group(1)).write_text('Result: 1 errors, 0 warnings,',encoding='utf-16')
    monkeypatch.setattr('indicator_lab.portable_worker.subprocess.run',failed)
    with pytest.raises(RuntimeError,match='not clean'):compile_portable(project,terminal,editor)
    assert (project/'build'/'mt5'/'IndicatorLabWorker.ex5').read_bytes()==b'fresh synthetic worker'


def test_portable_compiler_honours_cancellation_before_writing(tmp_path):
    project,terminal,editor=workspace(tmp_path)
    with pytest.raises(RuntimeError,match='cancelled'):compile_portable(project,terminal,editor,cancelled=lambda:True)
    assert list((terminal/'MQL5').iterdir())==[]


def test_unowned_existing_binary_is_never_passed_to_compiler(tmp_path,monkeypatch):
    project,terminal,editor=workspace(tmp_path);relative=stage_sources(project,terminal)
    installed=terminal/'MQL5'/'Experts'/relative.with_suffix('.ex5');installed.parent.mkdir(parents=True)
    installed.write_bytes(b'unrelated binary');calls=[]
    monkeypatch.setattr('indicator_lab.portable_worker.subprocess.run',lambda *args,**kwargs:calls.append(args))
    with pytest.raises(ValueError,match='refusing to overwrite'):compile_portable(project,terminal,editor)
    assert not calls and installed.read_bytes()==b'unrelated binary'
