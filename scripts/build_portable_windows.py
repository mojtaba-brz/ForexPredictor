"""Build and check a local Windows portable folder from the pinned environment.

This does not download dependencies or claim clean-machine/release acceptance.
The destination must be new; existing research data is never overwritten.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

from packaging.requirements import Requirement


ROOT=Path(__file__).resolve().parents[1]
LAUNCHER='''@echo off\r\nsetlocal\r\nset "PYTHONHOME="\r\nset "PYTHONPATH="\r\nstart "" /D "%~dp0" "%~dp0runtime\\pythonw.exe" -I "%~dp0Open_Indicator_Lab.pyw"\r\n'''
MANIFEST='PORTABLE-MANIFEST.json'
PACKAGE_ROOTS={'runtime','src','scripts','mt5','examples'}
PACKAGE_FILES={'Open_Indicator_Lab.pyw','Open Indicator Lab.cmd','START_HERE.txt','BUILD-INFO.json','README.md','CHANGELOG.md','FUTURE_WORK.md','requirements-tested.txt'}


def file_hash(path):
    result=hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):result.update(block)
    return result.hexdigest()


def package_members(folder):
    """Use only distribution files, never data or runtime logs created by users."""
    roots=('runtime','src','scripts','mt5','examples')
    files=tuple(sorted(PACKAGE_FILES))
    for name in roots:
        root=folder/name
        if root.is_symlink() or not root.is_dir():raise ValueError('Portable package directory is missing or unsafe: '+name)
        for path in sorted(root.rglob('*')):
            if path.is_symlink():raise ValueError('Portable packages cannot contain symlinks')
            if path.is_file():yield path
    for name in files:
        path=folder/name
        if path.is_symlink() or not path.is_file():raise ValueError('Portable package file is missing or unsafe: '+name)
        yield path


def seal(folder):
    files={path.relative_to(folder).as_posix():{'size':path.stat().st_size,'sha256':file_hash(path)}
           for path in package_members(folder)}
    (folder/MANIFEST).write_text(json.dumps({'version':1,'files':files},sort_keys=True,separators=(',',':')),encoding='utf-8')


def validate_manifest(folder):
    marker=folder/MANIFEST
    if marker.is_symlink() or not marker.is_file():raise ValueError('Portable package manifest is missing or unsafe')
    manifest=json.loads(marker.read_text(encoding='utf-8'))
    if set(manifest)!={'version','files'} or manifest['version']!=1 or not isinstance(manifest['files'],dict):
        raise ValueError('Invalid portable package manifest')
    for name,expected in manifest['files'].items():
        relative=Path(name)
        if relative.is_absolute() or '..' in relative.parts or not relative.parts:raise ValueError('Invalid package member path')
        if not (relative.parts[0] in PACKAGE_ROOTS or len(relative.parts)==1 and name in PACKAGE_FILES):
            raise ValueError('Package manifest includes a non-distribution file')
        path=folder/relative
        resolved=path.resolve()
        if (not resolved.is_relative_to(folder) or os.path.normcase(str(resolved))!=os.path.normcase(str(path))
                or any(parent.is_symlink() for parent in (path,*list(path.parents)[:len(relative.parts)-1])) or not path.is_file()):
            raise ValueError('Missing or unsafe package member: '+name)
        if set(expected)!={'size','sha256'} or path.stat().st_size!=expected['size'] or file_hash(path)!=expected['sha256']:
            raise ValueError('Modified package member: '+name)
    required=PACKAGE_FILES|{'runtime/python.exe','runtime/pythonw.exe','src/indicator_lab/gui.py'}
    if not required.issubset(manifest['files']):raise ValueError('Portable package manifest is incomplete')
    return manifest


def copy_tree(source,destination):
    shutil.copytree(source,destination,ignore=shutil.ignore_patterns('__pycache__','*.pyc','*.pyo','*.ex5','*.egg-info'))


def source_provenance(root):
    """Record the checkout identity and fail closed when Git is unavailable."""
    def git(*args):
        return subprocess.check_output(['git', *args], cwd=root, text=True).strip()
    commit=git('rev-parse','--verify','HEAD')
    if len(commit)!=40 or any(c not in '0123456789abcdef' for c in commit):
        raise ValueError('Invalid source commit')
    return {'version':1,'source_commit':commit,
            'tracked_changes':bool(git('status','--porcelain','--untracked-files=no'))}


def copy_tracked_source(root, destination):
    """Copy only Git-indexed distribution sources, never local untracked files."""
    names=subprocess.check_output(['git','ls-files','-z','--','src','mt5','examples'],cwd=root)
    files=names.decode('utf-8').split('\0')
    copied=0
    for name in filter(None,files):
        relative=Path(name)
        if relative.is_absolute() or '..' in relative.parts or relative.parts[0] not in ('src','mt5','examples'):
            raise ValueError('Invalid tracked source path')
        source=root/relative
        if (not source.resolve().is_relative_to(root.resolve()) or
                any(part.is_symlink() for part in (source,*list(source.parents)[:len(relative.parts)-1]))
                or not source.is_file()):raise ValueError('Missing or unsafe tracked source: '+name)
        target=destination/relative;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(source,target);copied+=1
    if not copied:raise ValueError('No tracked source files found')


def pinned_distributions(requirements):
    names=set()
    for line in requirements.read_text(encoding='utf-8').splitlines():
        line=line.strip()
        if not line or line.startswith('#'):continue
        requirement=Requirement(line)
        if requirement.marker and not requirement.marker.evaluate():continue
        specs=list(requirement.specifier)
        if len(specs)!=1 or specs[0].operator!='==' or '*' in specs[0].version:
            raise ValueError(f'Portable dependencies must be pinned exactly: {requirement.name}')
        distribution=metadata.distribution(requirement.name)
        if distribution.version not in requirement.specifier:
            raise ValueError(f'{requirement.name} {distribution.version} does not match {requirement.specifier}')
        if not distribution.files:raise ValueError(f'No installed file manifest for {requirement.name}')
        key=requirement.name.lower().replace('_','-')
        if key in names:raise ValueError(f'Duplicate dependency {requirement.name}')
        names.add(key)
        yield distribution


def build(destination):
    if sys.platform!='win32' or sys.version_info[:3] not in ((3,10,0),(3,12,16)) or sys.maxsize<2**32:
        raise ValueError('Build with a tested 64-bit Windows Python 3.10.0 or 3.12.16 environment')
    runtime_files=('python.exe','pythonw.exe',f'python{sys.version_info.major}{sys.version_info.minor}.dll',
                   'python3.dll','vcruntime140.dll','vcruntime140_1.dll','LICENSE.txt')
    destination=Path(destination).resolve()
    if destination.exists():raise FileExistsError('Choose a new package destination')
    if any(destination.is_relative_to((ROOT/name).resolve()) for name in ('src','scripts','mt5','examples')):
        raise ValueError('Package destination cannot be inside a copied source directory')
    provenance=source_provenance(ROOT)
    distributions=list(pinned_distributions(ROOT/'requirements-tested.txt'))
    base=Path(sys.base_prefix).resolve();site=Path(sys.prefix,'Lib','site-packages').resolve()
    if base==Path(sys.prefix).resolve() or not site.is_dir():raise ValueError('Build from the pinned project virtual environment')
    for name in runtime_files:
        if not (base/name).is_file():raise ValueError('Missing Python runtime file: '+name)
    destination.mkdir(parents=True)
    runtime=destination/'runtime';runtime.mkdir()
    for name in runtime_files:
        shutil.copy2(base/name,runtime/name)
    shutil.copytree(base/'Lib',runtime/'Lib',ignore=shutil.ignore_patterns('site-packages','__pycache__','*.pyc','test','tests'))
    copy_tree(base/'DLLs',runtime/'DLLs')
    if (base/'tcl').is_dir():copy_tree(base/'tcl',runtime/'tcl')
    package_site=runtime/'Lib'/'site-packages';package_site.mkdir(exist_ok=True)
    copied=set()
    for distribution in distributions:
        for item in distribution.files:
            source=Path(distribution.locate_file(item)).resolve()
            if not source.is_relative_to(site):continue
            relative=source.relative_to(site)
            if '__pycache__' in relative.parts or relative.suffix.lower() in ('.pyc','.pyo') or relative.name=='direct_url.json':continue
            if not source.is_file():raise ValueError(f'Missing installed dependency file: {relative}')
            if relative in copied:continue
            target=package_site/relative;target.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(source,target);copied.add(relative)
    (package_site/'indicator_lab_source.pth').write_text('../../../src\n',encoding='utf-8')
    copy_tracked_source(ROOT,destination)
    (destination/'scripts').mkdir()
    for name in ('compile.ps1','reload-worker.ps1','attach_mt5_worker.py','refresh_mt5_navigator.py','diagnose_mt5.py'):
        shutil.copy2(ROOT/'scripts'/name,destination/'scripts'/name)
    for name in ('Open_Indicator_Lab.pyw','README.md','CHANGELOG.md','FUTURE_WORK.md','requirements-tested.txt'):
        shutil.copy2(ROOT/name,destination/name)
    (destination/'BUILD-INFO.json').write_text(json.dumps(provenance,sort_keys=True),encoding='utf-8')
    (destination/'Open Indicator Lab.cmd').write_bytes(LAUNCHER.encode('utf-8'))
    (destination/'START_HERE.txt').write_text(
        'Extract the whole folder to a writable standard-user location, then double-click Open Indicator Lab.cmd. '
        'No separately installed Python is required. This test package is unsigned.\n'
        'Choose MT5 & Data to connect, or open the synthetic example to explore.\n'
        'Make the desired MT5 chart active and use Prepare worker to set up the research worker. '
        'Portable worker preparation was tested on EURUSD_o,M5; other terminal cases and clean-machine installation remain unverified.\n'
        'If startup fails, extract every file again, verify the supplied SHA-256 checksum, '
        'ensure the folder and workspace are writable, and choose a short installation path; very deep paths can prevent Windows from loading DLLs. For MT5 setup, start the intended '
        'terminal and select it in MT5 & Data; check that MetaEditor is installed and the active chart matches.\n',encoding='utf-8')
    seal(destination)
    return destination


def verify(destination):
    destination=Path(destination).resolve();runtime=destination/'runtime'/'python.exe'
    if not runtime.is_file():raise ValueError('Portable Python runtime is missing')
    validate_manifest(destination)
    env=dict(os.environ)
    for key in ('PYTHONHOME','PYTHONPATH','VIRTUAL_ENV'):env.pop(key,None)
    env.update(QT_QPA_PLATFORM='offscreen',MPLBACKEND='Agg')
    code='''import pathlib,sys\nimport importlib.metadata as metadata\nfrom packaging.requirements import Requirement\nimport numpy,pandas,pyarrow,duckdb,scipy,sklearn,statsmodels,arch,MetaTrader5,pywinauto\nfrom PySide6.QtCore import QTimer\nfrom PySide6.QtWidgets import QApplication\nimport indicator_lab\nfrom indicator_lab.gui import MainWindow,configure_application_font\nroot=pathlib.Path(sys.argv[1]).resolve()\nassert pathlib.Path(sys.prefix).resolve()==root/'runtime'\nassert pathlib.Path(indicator_lab.__file__).resolve().is_relative_to(root/'src')\nfor line in (root/'requirements-tested.txt').read_text(encoding='utf-8').splitlines():\n line=line.strip()\n if line and not line.startswith('#'):\n  requirement=Requirement(line)\n  if not requirement.marker or requirement.marker.evaluate():assert metadata.version(requirement.name) in requirement.specifier\napp=QApplication([]);configure_application_font();window=MainWindow(library_database=pathlib.Path.cwd()/'library.sqlite3');window.show();QTimer.singleShot(100,app.quit);assert app.exec()==0\nprint('PORTABLE_SMOKE_OK')\n'''
    with tempfile.TemporaryDirectory(prefix='indicator-lab-portable-check-') as temporary:
        result=subprocess.run([str(runtime),'-I','-c',code,str(destination)],cwd=temporary,env=env,
            capture_output=True,text=True,timeout=120,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode or 'PORTABLE_SMOKE_OK' not in result.stdout:
            raise RuntimeError('Portable smoke check failed: '+(result.stderr or result.stdout)[-4000:])
        env['INDICATOR_LAB_RESEARCH_LOCKS']=str(Path(temporary)/'locks.sqlite3')
        analysis=subprocess.run([str(runtime),'-I','-m','indicator_lab','analyze',str(destination/'examples'/'synthetic'),
            '--horizons','1','3','--output',str(Path(temporary)/'analysis')],cwd=temporary,env=env,
            capture_output=True,text=True,timeout=120,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if analysis.returncode or not (Path(temporary)/'analysis'/'targets.parquet').is_file():
            raise RuntimeError('Portable analysis check failed: '+(analysis.stderr or analysis.stdout)[-4000:])
    return result.stdout.strip()+'; synthetic CLI analysis passed'


def archive(destination,output):
    destination=Path(destination).resolve();output=Path(output).resolve()
    if output.exists():raise FileExistsError('Choose a new archive destination')
    if output.is_relative_to(destination):raise ValueError('Archive cannot be inside the package')
    manifest=validate_manifest(destination)
    with zipfile.ZipFile(output,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=3,allowZip64=True) as result:
        for name in sorted(manifest['files']):result.write(destination/name,'IndicatorLab/'+name)
        result.write(destination/MANIFEST,'IndicatorLab/'+MANIFEST)
    return output


def main():
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=('build','verify','archive'));parser.add_argument('destination',type=Path);parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if args.action=='archive':
        if args.output is None:parser.error('archive requires --output')
        print(archive(args.destination,args.output))
    else:print(build(args.destination) if args.action=='build' else verify(args.destination))


if __name__=='__main__':main()
