from dataclasses import replace
import json
from pathlib import PureWindowsPath

from indicator_lab.configurations import TypedParameter
from indicator_lab.default_setup import observed_input_metadata
from indicator_lab.input_names import source_parameters, bundled_metadata
from indicator_lab.input_metadata import ParameterSpec


def test_source_labels_require_complete_matching_native_types_and_values():
    source = '''
    // input int Fake=9;
    enum Mode { FAST=0, SLOW=3 };
    input group "Settings"
    input(name="Averaging period") int Length = 14;
    sinput bool Filter=true;
    input ENUM_MA_METHOD Method=MODE_EMA;
    input Mode CustomMode=SLOW;
    input string Text="a; // b";
    '''
    values = tuple(TypedParameter(kind, value) for kind,value in
                   [(7,14),(1,True),(7,1),(7,3),(14,"a; // b")])
    result = source_parameters(source, values)
    assert [p.name for p in result] == ["Length","Filter","Method","CustomMode","Text"]
    assert result[0].label == "Averaging period"
    assert source_parameters(source, values[:-1]) is None
    assert source_parameters(source, (TypedParameter(7,15), *values[1:])) is None
    assert source_parameters(source.replace("Length = 14","Length = 7+7"), values) is None
    assert source_parameters("#ifdef OTHER\n"+source+"\n#endif", values) is None


def test_adjacent_source_names_are_automatic_and_provenance_is_explicit(indicator_catalog):
    data,store,entry,config=indicator_catalog
    observed=replace(config, parameters=(TypedParameter(7,20,"Input 1"),))
    path=data/"MQL5/Indicators"/PureWindowsPath(entry["relative_path"]).with_suffix(".mq5").name
    path.write_text('input(name="Moving average period") int Period=20;\n', encoding="utf-8")
    metadata=observed_input_metadata(store,observed)
    assert metadata.parameters[0].name=="Period"
    assert metadata.parameters[0].label=="Moving average period"
    assert "build provenance unverified" in metadata.default_provenance
    path.write_text("input int DifferentPeriod=21;", encoding="utf-8")
    assert observed_input_metadata(store,observed).parameters[0].name=="Input 1"


def test_exact_bundled_profile_names_do_not_require_import(indicator_catalog,tmp_path):
    _,_,_,config=indicator_catalog
    observed=replace(config,parameters=(TypedParameter(7,20,"Input 1"),))
    directory=tmp_path/"profiles";(directory/"families").mkdir(parents=True)
    file=directory/"families"/"fixture.json"
    document={"schema":"indicator_lab.example_profile",
        "binary_relative_path":config.definition.relative_path,
        "binary_sha256":config.definition.binary_sha256,
        "source_sha256":"a"*64,
        "inputs":[ParameterSpec("Period",7,20,label="Period length").to_dict()]}
    file.write_text(json.dumps(document))
    assert bundled_metadata(observed,directory).parameters[0].name=="Period"
    document["binary_sha256"]="b"*64
    file.write_text(json.dumps(document))
    assert bundled_metadata(observed,directory) is None
