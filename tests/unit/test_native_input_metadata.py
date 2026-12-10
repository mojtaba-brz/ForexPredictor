from dataclasses import replace

import pytest

from indicator_lab.configurations import TypedParameter
from indicator_lab.default_setup import observed_input_metadata
from indicator_lab.native_input_metadata import metadata_from_preset, discover_native_metadata
from indicator_lab.native_inputs_windows import validate_dialog_title


def configured(catalog, values):
    return replace(catalog[3], parameters=tuple(TypedParameter(kind, value, f"Input {i + 1}")
                   for i, (kind, value) in enumerate(values)))


@pytest.mark.parametrize('encoding', ['utf-16', 'utf-8-sig'])
def test_native_preset_names_preserve_exact_values_and_strings(indicator_catalog, encoding):
    config = configured(indicator_catalog, [(7, 20), (13, 2.), (1, False), (14, 'a=b||c')])
    raw = '; optional MT5 comment\r\nPeriod=20\r\nDeviation=2.0\r\nAlert=false\r\nText=a=b||c\r\n'.encode(encoding)
    metadata = metadata_from_preset(config, raw)
    assert [p.name for p in metadata.parameters] == ['Period', 'Deviation', 'Alert', 'Text']
    assert [p.default for p in metadata.parameters] == [20, 2., False, 'a=b||c']
    assert all(not p.choices and p.minimum is None and p.maximum is None for p in metadata.parameters)
    assert 'Preset SHA-256' in metadata.default_provenance
    assert config.parameters[0].name == 'Input 1'


@pytest.mark.parametrize('text', [
    'Period=21', 'Period=20\nOther=20', 'Period=20\nPeriod=20',
    'Period=20||1||1||100||N', '=20', 'Bad name=20', 'Period=nan',
    'Period=20\nnot an assignment',
])
def test_native_preset_refuses_partial_mismatched_or_ambiguous_values(indicator_catalog, text):
    config = configured(indicator_catalog, [(7, 20)])
    with pytest.raises(ValueError):
        metadata_from_preset(config, text.encode())


def test_cached_native_names_bound_to_exact_binary_and_defaults(indicator_catalog):
    data, store, _, _ = indicator_catalog
    config = configured(indicator_catalog, [(7, 20)])
    calls = []
    def exporter(*args, **kwargs):
        calls.append(args)
        return b'Period=20\n'
    metadata = discover_native_metadata(store, config, 'terminal.exe', data, None, exporter=exporter)
    assert metadata.parameters[0].name == 'Period'
    assert observed_input_metadata(store, config) == metadata
    assert discover_native_metadata(store, config, 'terminal.exe', data, None, exporter=exporter) == metadata
    assert len(calls) == 1
    changed = replace(config, definition=replace(config.definition, binary_sha256='e' * 64))
    assert observed_input_metadata(store, changed).parameters[0].name == 'Input 1'
    edited = replace(config, parameters=(TypedParameter(7, 21, 'Input 1'),))
    assert observed_input_metadata(store, edited).parameters[0].name == 'Input 1'


def test_native_discovery_cancellation_mismatch_and_changed_binary_do_not_cache(indicator_catalog):
    data, store, entry, _ = indicator_catalog
    config = configured(indicator_catalog, [(7, 20)])
    def forbidden(*args, **kwargs):
        raise AssertionError('No UI access after cancellation')
    with pytest.raises(InterruptedError):
        discover_native_metadata(store, config, 'terminal.exe', data, None,
                                 exporter=forbidden, cancelled=lambda: True)
    with pytest.raises(ValueError, match='differ'):
        discover_native_metadata(store, config, 'terminal.exe', data, None,
                                 exporter=lambda *a, **k: b'Period=21')
    def replaced(*args, **kwargs):
        (data / 'MQL5/Indicators' / entry['relative_path']).write_bytes(b'changed binary')
        return b'Period=20'
    with pytest.raises(ValueError):
        discover_native_metadata(store, config, 'terminal.exe', data, None, exporter=replaced)
    assert store.input_metadata_aliases(config.definition.definition_id) == []


def test_exact_native_dialog_identity_required():
    validate_dialog_title('waddah_attar_explosion 1.00 (EURUSD_o,H1)', 'waddah_attar_explosion', 'EURUSD_o,H1')
    for wrong in ('other 1.00 (EURUSD_o,H1)', 'waddah_attar_explosion 1.00 (XAUUSD_o,H1)',
                  'waddah_attar_explosion preview (EURUSD_o,H1)', 'Save As'):
        with pytest.raises(RuntimeError):
            validate_dialog_title(wrong, 'waddah_attar_explosion', 'EURUSD_o,H1')


def test_automatic_name_cache_does_not_remove_accepted_labels_or_enum_constraints(indicator_catalog):
    from indicator_lab.input_metadata import InputMetadata,ParameterSpec,EnumChoice
    from indicator_lab.input_names import saved_named_metadata
    _,store,_,_=indicator_catalog
    factory=configured(indicator_catalog,[(7,20)])
    native=metadata_from_preset(factory,b'Period=20')
    store.save_input_metadata(native,'native')
    rich=InputMetadata(factory.definition,(ParameterSpec('Period',7,20,label='Period length',
        choices=(EnumChoice('Short',20),EnumChoice('Long',30))),),'Accepted explicit input schema')
    store.save_input_metadata(rich,'accepted')
    assert observed_input_metadata(store,factory)==rich
    edited=replace(factory,parameters=(TypedParameter(7,30,'Input 1'),))
    assert saved_named_metadata(store,edited)==rich
    assert edited.parameters[0].value==30


def test_legacy_saved_names_recovered_from_factory_without_replacing_edited_values(indicator_catalog):
    from indicator_lab.native_input_metadata import recover_saved_input_names,needs_saved_input_names
    from indicator_lab.input_names import saved_named_metadata
    data,store,_,_=indicator_catalog
    factory=configured(indicator_catalog,[(7,14)])
    edited=replace(factory,parameters=(TypedParameter(7,25,'Input 1'),))
    store.save_configuration(edited,'edited legacy')
    assert needs_saved_input_names(store,edited)
    calls=[]
    def defaults(*args,**kwargs):
        calls.append(True)
        return {'status':{'state':'complete'},'configuration':factory}
    metadata=recover_saved_input_names(store,edited,'terminal.exe',data,'EURUSD','H1',
        defaults_reader=defaults,exporter=lambda *a,**k:b'Period=14')
    assert metadata.parameters[0].name=='Period' and metadata.parameters[0].default==14
    assert store.load_configuration('edited legacy')==edited
    assert saved_named_metadata(store,edited)==metadata
    assert not needs_saved_input_names(store,edited)
    assert recover_saved_input_names(store,edited,'terminal.exe',data,'EURUSD','H1',defaults_reader=defaults)==metadata
    assert calls==[True]


@pytest.mark.parametrize('state',['observation_timeout','cancelled','failed'])
def test_legacy_refresh_never_overwrites_settings_on_incomplete_factory_read(indicator_catalog,state):
    from indicator_lab.native_input_metadata import recover_saved_input_names
    data,store,_,_=indicator_catalog
    edited=configured(indicator_catalog,[(7,25)])
    store.save_configuration(edited,'legacy')
    error=InterruptedError if state=='cancelled' else RuntimeError
    with pytest.raises(error):
        recover_saved_input_names(store,edited,'terminal.exe',data,'EURUSD','H1',
            defaults_reader=lambda *a,**k:{'status':{'state':state},'configuration':None})
    assert store.load_configuration('legacy')==edited
    assert not store.input_metadata_aliases(edited.definition.definition_id)
