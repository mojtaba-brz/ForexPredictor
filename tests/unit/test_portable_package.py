import importlib.util
import json
from pathlib import Path
import zipfile

import pytest


def load_builder():
    script=Path(__file__).resolve().parents[2]/'scripts'/'build_portable_windows.py'
    spec=importlib.util.spec_from_file_location('portable_builder',script)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def small_package(path,builder):
    for name in builder.PACKAGE_ROOTS:(path/name).mkdir(parents=True)
    for name in builder.PACKAGE_FILES:(path/name).write_text(name)
    for name in ('runtime/python.exe','runtime/pythonw.exe','src/indicator_lab/gui.py'):
        target=path/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(name)
    builder.seal(path)


def test_archive_excludes_user_data_and_rejects_modified_members(tmp_path):
    builder=load_builder();package=tmp_path/'package';small_package(package,builder)
    (package/'data').mkdir();(package/'data'/'private.sqlite3').write_text('private')
    destination=tmp_path/'portable.zip';builder.archive(package,destination)
    with zipfile.ZipFile(destination) as result:
        assert 'IndicatorLab/PORTABLE-MANIFEST.json' in result.namelist()
        assert all('private.sqlite3' not in name for name in result.namelist())
    (package/'src'/'indicator_lab'/'gui.py').write_text('modified')
    with pytest.raises(ValueError,match='Modified package member'):
        builder.archive(package,tmp_path/'modified.zip')
    assert not (tmp_path/'modified.zip').exists()


def test_package_rejects_manifest_paths_outside_distribution(tmp_path):
    builder=load_builder();package=tmp_path/'package';small_package(package,builder)
    manifest_path=package/builder.MANIFEST;manifest=json.loads(manifest_path.read_text())
    manifest['files']['../private.txt']={'size':0,'sha256':'x'}
    manifest_path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError,match='Invalid package member path'):
        builder.validate_manifest(package)


def test_existing_package_destination_is_never_overwritten(tmp_path):
    import sys
    if sys.platform!='win32' or sys.version_info[:3]!=(3,10,0):pytest.skip('Windows 3.10.0 build only')
    builder=load_builder();existing=tmp_path/'existing';existing.mkdir();marker=existing/'research.txt';marker.write_text('keep')
    with pytest.raises(FileExistsError):builder.build(existing)
    assert marker.read_text()=='keep'
