"""Prepare a versioned research-worker source tree for an external package."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import uuid


SOURCES=('IndicatorLabWorker.mq5','ConfiguredProtocol.mqh','SourceProtocol.mqh')


def terminal_mql(terminal_data):
    root=Path(terminal_data).resolve(strict=True);directory=root/'MQL5';resolved=directory.resolve(strict=True)
    if not resolved.is_dir() or os.path.normcase(str(resolved))!=os.path.normcase(str(directory)):
        raise ValueError('Selected terminal has no safe MQL5 directory')
    return resolved


def stage_sources(project,terminal_data):
    project=Path(project).resolve();mql=terminal_mql(terminal_data)
    state=project/'data';resolved=state.resolve()
    if not resolved.is_relative_to(project) or os.path.normcase(str(resolved))!=os.path.normcase(str(state)):
        raise ValueError('Portable worker state directory is not safely inside the application')
    state.mkdir(parents=True,exist_ok=True);identity=state/'portable-worker-instance'
    if identity.is_symlink():raise ValueError('Portable worker identity cannot be a symbolic link')
    try:
        with identity.open('x',encoding='ascii') as stream:stream.write(uuid.uuid4().hex)
    except FileExistsError:pass
    instance=identity.read_text(encoding='ascii')
    if not re.fullmatch('[0-9a-f]{32}',instance):raise ValueError('Invalid portable worker identity')
    source_files={name:(project/'mt5'/name).read_bytes() for name in SOURCES}
    digest=hashlib.sha256(instance.encode('ascii')+b'\0')
    for name in SOURCES:digest.update(name.encode('utf-8')+b'\0'+source_files[name])
    relative=Path('Shared Projects')/'IndicatorLabPortable'/digest.hexdigest()[:16]/'mt5'/'IndicatorLabWorker.mq5'
    directory=mql/relative.parent
    resolved=directory.resolve()
    if not resolved.is_relative_to(mql) or os.path.normcase(str(resolved))!=os.path.normcase(str(directory)):
        raise ValueError('Portable worker source directory is not safely inside the selected terminal')
    directory.mkdir(parents=True,exist_ok=True)
    for name,content in source_files.items():
        target=directory/name
        if target.is_symlink():raise ValueError('Portable worker source cannot be a symbolic link')
        try:
            with target.open('xb') as stream:stream.write(content)
        except FileExistsError:
            if not target.is_file() or target.read_bytes()!=content:
                raise ValueError('Existing portable worker source differs; refusing to overwrite it')
    return relative


def compile_portable(project,terminal_data,metaeditor,*,cancelled=lambda:False):
    project=Path(project).resolve();mql=terminal_mql(terminal_data)
    editor=Path(metaeditor).resolve(strict=True)
    if not editor.is_file():raise ValueError('MetaEditor is unavailable')
    if cancelled():raise RuntimeError('Worker preparation cancelled')
    relative=stage_sources(project,terminal_data);source=mql/relative
    installed=mql/'Experts'/relative.with_suffix('.ex5');staged=project/'build'/'mt5'/'IndicatorLabWorker.ex5'
    parent=installed.parent.resolve()
    if not parent.is_relative_to(mql) or os.path.normcase(str(parent))!=os.path.normcase(str(installed.parent)):
        raise ValueError('Portable worker installation path is not safely inside the selected terminal')
    for existing in (installed,source.with_suffix('.ex5')):
        if existing.is_symlink():raise ValueError('Portable worker binary cannot be a symbolic link')
        if existing.exists() and (not existing.is_file() or not staged.is_file() or existing.read_bytes()!=staged.read_bytes()):
            raise ValueError('Existing portable worker binary differs; refusing to overwrite it')
    candidates=(installed,source.with_suffix('.ex5'))
    before={path:(path.stat().st_mtime_ns,path.read_bytes()) for path in candidates if path.is_file()}
    logs=project/'artifacts'/'worker-compile';logs.mkdir(parents=True,exist_ok=True)
    log=logs/(uuid.uuid4().hex+'.log');started=time.time_ns()
    startup=None
    if os.name=='nt':
        startup=subprocess.STARTUPINFO();startup.dwFlags|=subprocess.STARTF_USESHOWWINDOW;startup.wShowWindow=0
    command='"'+str(editor)+'" /compile:"'+str(source)+'" /log:"'+str(log)+'"'
    subprocess.run(command,timeout=30,
                   capture_output=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),startupinfo=startup)
    if cancelled():raise RuntimeError('Worker preparation cancelled')
    if not log.is_file():raise RuntimeError('MetaEditor did not produce a compilation log')
    text=log.read_text(encoding='utf-16')
    if not re.search(r'^Result: 0 errors, 0 warnings,',text,re.MULTILINE):
        raise RuntimeError('Worker compilation was not clean; inspect '+str(log))
    fresh=[path for path in candidates if path.is_file() and path.stat().st_mtime_ns>=started-2_000_000_000]
    if not fresh:raise RuntimeError('MetaEditor did not produce a fresh worker binary')
    staged.parent.mkdir(parents=True,exist_ok=True)
    changed=[path for path in fresh if before.get(path)!=(path.stat().st_mtime_ns,path.read_bytes())]
    if not changed:raise RuntimeError('MetaEditor did not update a worker binary')
    if len({path.read_bytes() for path in changed})!=1:raise RuntimeError('MetaEditor produced conflicting worker binaries')
    produced=changed[0]
    if produced.resolve()!=installed.resolve():
        parent=installed.parent.resolve()
        if not parent.is_relative_to(mql) or os.path.normcase(str(parent))!=os.path.normcase(str(installed.parent)):
            raise ValueError('Portable worker installation path is not safely inside the selected terminal')
        installed.parent.mkdir(parents=True,exist_ok=True)
        if installed.is_symlink():raise ValueError('Portable worker binary cannot be a symbolic link')
        if installed.exists() and installed.read_bytes()!=produced.read_bytes():
            if not staged.is_file() or staged.read_bytes()!=installed.read_bytes():
                raise ValueError('Existing portable worker binary differs; refusing to overwrite it')
        temporary=installed.with_name(installed.name+'.'+uuid.uuid4().hex+'.tmp')
        try:
            shutil.copyfile(produced,temporary);os.replace(temporary,installed)
        finally:
            if temporary.exists():temporary.unlink()
    temporary=staged.with_name(staged.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        shutil.copyfile(installed,temporary);os.replace(temporary,staged)
    finally:
        if temporary.exists():temporary.unlink()
    return relative
