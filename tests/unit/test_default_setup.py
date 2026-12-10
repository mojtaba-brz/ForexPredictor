"""Mocked native request/response tests: no live indicator execution claim."""
from copy import deepcopy
from types import SimpleNamespace
import pytest

from indicator_lab import default_setup as setup
from indicator_lab.domain import ExtractionRequest
from indicator_lab.terminal_jobs import read_job


def response(request):
    return {"protocol_version": 1, "synthetic": False, "job_id": request.job_id,
            "symbol": request.symbol, "timeframe": request.timeframe,
            "provenance": {"terminal_id": request.terminal_id,
                           "requested_start": request.start, "requested_stop": request.stop},
            "indicator": {"kind": "custom_default", "relative_path": request.indicator_path,
                          "sha256": request.indicator_sha256, "buffer_index": request.buffer_index,
                          "typed_parameters": [
                              {"position": 0, "mql_type": 14,
                               "value": "\\Indicators\\" + request.indicator_path},
                              {"position": 1, "mql_type": 7, "value": 20},
                              {"position": 2, "mql_type": 1, "value": 0},
                              {"position": 3, "mql_type": 14, "value": "label"},
                          ]}}


def test_default_request_reads_typed_settings_without_user_files_or_saving(indicator_catalog, monkeypatch):
    data, store, entry, _ = indicator_catalog
    monkeypatch.setattr(setup, "recent_closed_range", lambda *args: (100, 200))
    requests = []
    def observe(root, key, timeout, **kwargs):
        request, folder = read_job(data, key)
        requests.append(request)
        return {"state": "complete", "job_id": key}
    monkeypatch.setattr(setup, "observe_request", observe)
    monkeypatch.setattr(setup, "load_bundle", lambda folder: SimpleNamespace(manifest=response(requests[-1])))
    before = store.configuration_aliases()
    result = setup.discover_defaults(store, entry, "terminal", data, "EURUSD", "H1", 2)
    assert len(requests) == 1
    request = requests[0]
    assert request.kind == "custom_default" and request.buffer_index == 2 and request.max_attempts == 3
    assert (request.start, request.stop, request.warmup_rows) == (100, 200, 0)
    config = result["configuration"]
    assert [p.value for p in config.parameters] == [20, False, "label"]
    assert [p.mql_type for p in config.parameters] == [7, 1, 14]
    assert store.configuration_aliases() == before


def test_default_response_fails_closed_for_wrong_identity_or_descriptors(indicator_catalog):
    _, _, entry, _ = indicator_catalog
    definition = setup.definition_for(entry)
    request = ExtractionRequest("a"*32, "b"*16, "EURUSD", "H1", 100, 200,
        kind="custom_default", indicator_path="fixture", indicator_sha256=definition.binary_sha256)
    value = response(request)
    mutations = [
        lambda m: m.update(synthetic=True),
        lambda m: m["indicator"].update(sha256="c"*64),
        lambda m: m["provenance"].update(requested_stop=300),
        lambda m: m["indicator"]["typed_parameters"][0].update(value="another"),
        lambda m: m["indicator"]["typed_parameters"][1].update(position=2),
        lambda m: m["indicator"]["typed_parameters"][2].update(value=3),
    ]
    for mutate in mutations:
        bad = deepcopy(value)
        mutate(bad)
        with pytest.raises(ValueError):
            setup.read_default_configuration(definition, request, SimpleNamespace(manifest=bad))


def test_default_probe_timeout_retains_original_job_and_does_not_save(indicator_catalog, monkeypatch):
    data, store, entry, _ = indicator_catalog
    monkeypatch.setattr(setup, "recent_closed_range", lambda *args: (100, 200))
    monkeypatch.setattr(setup, "observe_request",
        lambda root, key, *args, **kwargs: {"state": "observation_timeout", "job_id": key})
    before = store.configuration_aliases()
    result = setup.discover_defaults(store, entry, "terminal", data, "EURUSD", "H1", 0)
    assert result["configuration"] is None
    request, folder = read_job(data, result["status"]["job_id"])
    assert request.kind == "custom_default"
    assert len(list(folder.parent.iterdir())) == 1
    assert store.configuration_aliases() == before


def test_default_probe_blocks_disabled_or_changed_indicator_before_terminal(indicator_catalog, monkeypatch):
    data, store, entry, _ = indicator_catalog
    def forbidden(*args, **kwargs):
        raise AssertionError("Terminal must not be contacted")
    monkeypatch.setattr(setup, "recent_closed_range", forbidden)
    store.set_preferences(entry["location_id"], enabled=False)
    with pytest.raises(ValueError):
        setup.discover_defaults(store, entry, "terminal", data, "EURUSD", "H1", 0)
    store.set_preferences(entry["location_id"], enabled=True)
    (data / "MQL5/Indicators/fixture.ex5").write_bytes(b"changed")
    with pytest.raises(ValueError):
        setup.discover_defaults(store, entry, "terminal", data, "EURUSD", "H1", 0)


def test_automatic_defaults_tries_next_readable_output_without_manual_index(indicator_catalog,monkeypatch):
    data,store,entry,config=indicator_catalog
    calls=[]
    def discover(*args,**kwargs):
        index=args[-1];calls.append(index)
        if index==0:return {'status':{'state':'failed','detail':'CopyBuffer incomplete'},'configuration':None}
        return {'status':{'state':'complete'},'configuration':config}
    monkeypatch.setattr(setup,'discover_defaults',discover)
    result=setup.discover_defaults_automatically(store,entry,'terminal',data,'EURUSD','H1')
    assert calls==[0,1] and result['configuration']==config


@pytest.mark.parametrize('status',[
    {'state':'observation_timeout'},
    {'state':'cancelled'},
    {'state':'failed','detail':'indicator handle unavailable'},
])
def test_automatic_defaults_never_retries_unresolved_or_nonbuffer_failure(indicator_catalog,monkeypatch,status):
    data,store,entry,_=indicator_catalog
    calls=[]
    def discover(*args,**kwargs):
        calls.append(args[-1])
        return {'status':status,'configuration':None}
    monkeypatch.setattr(setup,'discover_defaults',discover)
    result=setup.discover_defaults_automatically(store,entry,'terminal',data,'EURUSD','H1')
    assert calls==[0] and result['status']==status


def test_observed_schema_is_generated_and_known_exact_names_are_reused(indicator_catalog):
    from dataclasses import replace
    from indicator_lab.configurations import TypedParameter
    from indicator_lab.input_metadata import InputMetadata,ParameterSpec
    _,store,_,config=indicator_catalog
    observed=replace(config,parameters=(TypedParameter(7,20,'Input 1'),))
    metadata=setup.observed_input_metadata(store,observed)
    assert metadata.factory_configuration()==observed
    assert metadata.parameters[0].name=='Input 1'
    assert metadata.parameters[0].choices==() and metadata.parameters[0].minimum is None
    known=InputMetadata(config.definition,(ParameterSpec('Period',7,20,minimum=1),),'Explicit matching definition')
    store.save_input_metadata(known,'known')
    assert setup.observed_input_metadata(store,observed)==known
    conflict=InputMetadata(config.definition,(ParameterSpec('Length',7,20),),'Other declared interpretation')
    store.save_input_metadata(conflict,'conflict')
    assert setup.observed_input_metadata(store,observed).parameters[0].name=='Input 1'
