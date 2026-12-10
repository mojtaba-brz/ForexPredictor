from dataclasses import replace
import json

import pytest

from indicator_lab.configurations import TypedParameter, IndicatorConfiguration, BufferDefinition, ConfiguredExtractionRequest
from indicator_lab.library import IndicatorDefinition, LibraryStore
from indicator_lab.domain import canonical_json
from indicator_lab.bridge import submit


def config(parameters=()):
    return IndicatorConfiguration(IndicatorDefinition(1, "a"*64, "nested/test.ex5", "b"*64), parameters)


@pytest.mark.parametrize("kind,value", [(1, 1), (7, True), (7, 2**31), (11, -1), (11, 2**64),
                                       (2, -129), (9, -1), (12, 1e100), (13, float('nan')),
                                       (14, "nul\0text"), (22, 1)])
def test_invalid_typed_inputs_fail_explicitly(kind, value):
    with pytest.raises(ValueError):
        TypedParameter(kind, value)


def test_extreme_unsigned_and_unicode_wire_round_trip():
    parameters = (TypedParameter(11, 2**64-1), TypedParameter(14, 'quote",\n\tΩ'), TypedParameter(14, ""))
    value = config(parameters)
    assert IndicatorConfiguration.from_dict(json.loads(canonical_json(value.to_dict()))) == value
    lines = value.parameters_csv().decode().splitlines()
    assert bytes.fromhex(lines[1].split(',')[2]).decode() == str(2**64-1)
    assert bytes.fromhex(lines[2].split(',')[2]).decode() == parameters[1].value
    assert lines[3].endswith(',-')


def test_measured_native_type_aliases_do_not_accept_changed_values():
    assert TypedParameter(6, -1).matches_returned({'mql_type': 8, 'value': 2**32-1})
    assert TypedParameter(9, 100).matches_returned({'mql_type': 10, 'value': 100})
    f = TypedParameter(12, 1.1)
    assert f.value != 1.1 and f.matches_returned({'mql_type': 13, 'value': f.value})
    assert not f.matches_returned({'mql_type': 13, 'value': 1.1})
    assert not TypedParameter(7, 1).matches_returned({'mql_type': 8, 'value': 1})


def test_sidecars_are_committed_before_mailbox_publication(tmp_path):
    value = config((TypedParameter(7, 10),))
    request = ConfiguredExtractionRequest("c"*32, "d"*16, "EURUSD", "H1", 1, 2, value,
                                         (BufferDefinition(value.configuration_id, 2), BufferDefinition(value.configuration_id, 0)))
    job = submit(tmp_path, request)
    assert (job/'configuration.json').read_bytes() == canonical_json(value.to_dict())
    assert all((job/name).read_bytes() == content for name, content in request.sidecars().items())
    assert (tmp_path/'request.csv').read_bytes() == (job/'request.csv').read_bytes()
    assert '2;0' in (tmp_path/'request.csv').read_text()


def test_cross_configuration_duplicate_and_missing_selections_rejected():
    value = config()
    base = dict(job_id="c"*32, terminal_id="d"*16, symbol="EURUSD", timeframe="H1", start=1, stop=2, configuration=value)
    for buffers in [(), (BufferDefinition("e"*64, 0),),
                    (BufferDefinition(value.configuration_id, 0),)*2]:
        with pytest.raises(ValueError):
            ConfiguredExtractionRequest(**base, buffers=buffers)


def test_schema_one_migration_configuration_clone_and_active_enablement(tmp_path):
    root = tmp_path/'Indicators'
    root.mkdir()
    (root/'x.ex5').write_bytes(b"not a compiled fixture")
    store = LibraryStore(tmp_path/'library.sqlite3')
    row = store.refresh(root)['records'][0]
    definition = IndicatorDefinition(**{k: row[k] for k in ('schema_version','scope_id','relative_path','binary_sha256')})
    first = IndicatorConfiguration(definition, (TypedParameter(7, 10),))
    old_id = store.save_configuration(first, 'first')
    second = replace(first, parameters=(TypedParameter(7, 20),))
    assert store.save_configuration(second, 'second') != old_id
    assert store.load_configuration('first') == first
    assert store.load_configuration('second') == second
    store.set_preferences(row['location_id'], enabled=False)
    with pytest.raises(ValueError, match='disabled'):
        store.active_location(first)
    with store.connect() as db:
        db.execute('DROP TABLE configuration_aliases')
        db.execute('DROP TABLE configurations')
        db.execute('DROP TABLE research_aliases')
        db.execute('DROP TABLE research_definitions')
        db.execute('DROP TABLE input_metadata_aliases')
        db.execute('DROP TABLE input_metadata')
        db.execute('PRAGMA user_version=1')
    migrated = LibraryStore(store.path)
    assert not migrated.entries()[0]['enabled']
    with migrated.connect() as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 4
