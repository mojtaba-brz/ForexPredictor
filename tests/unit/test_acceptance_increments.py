import json
from pathlib import Path
import sqlite3

import pytest

from indicator_lab.domain import canonical_json
from indicator_lab.historical_clock import ClockInterval,HistoricalClockMap
from indicator_lab.recovered_campaigns import archived_campaigns
from indicator_lab.workspace_backup import MARKER


def interval(start,end,offset):
    return ClockInterval(start,end,offset,((start,start-offset),(end-1,end-1-offset)),
                         "Synthetic independent UTC anchor fixture")


def test_clock_assessment_preserves_coordinates_and_rejects_gaps():
    mapping=HistoricalClockMap("feed","broker-clock",(
        interval(10000,11000,3600),interval(15000,16000,7200)))
    rebuilt=HistoricalClockMap.from_dict(mapping.as_dict())
    report=rebuilt.assess("feed","broker-clock",[10000,10999,15000,15999])
    assert [row["utc_timestamp"] for row in report["rows"]]==[6400,7399,7800,8799]
    assert report["native_utc_verified"] is False
    assert report["mapping_coverage_complete"] is True
    assert rebuilt.assess("feed","broker-clock",[10000])["mapping_id"]==report["mapping_id"]
    for timestamp in (9999,11000,14000,16000):
        with pytest.raises(ValueError,match="outside"):rebuilt.to_utc(timestamp)
    with pytest.raises(ValueError,match="different source"):rebuilt.assess("other","broker-clock",[10000])
    with pytest.raises(ValueError,match="strictly increasing"):rebuilt.assess("feed","broker-clock",[10001,10000])


def test_clock_rejects_ambiguous_intervals_and_contradictory_evidence():
    with pytest.raises(ValueError,match="Overlapping source"):
        HistoricalClockMap("feed","broker-clock",[interval(10000,12000,3600),interval(11000,13000,3600)])
    with pytest.raises(ValueError,match="Mapped UTC intervals"):
        HistoricalClockMap("feed","broker-clock",[interval(10000,12000,3600),interval(12000,14000,7200)])
    with pytest.raises(ValueError,match="contradicts"):
        ClockInterval(10000,11000,3600,((10000,6400),(10999,3799)),"Synthetic")
    with pytest.raises(ValueError,match="bound"):
        ClockInterval(10000,11000,3600,((10001,6401),(10999,7399)),"Synthetic")


def archive_fixture(tmp_path):
    folder=tmp_path/'recovered';data=folder/'data';data.mkdir(parents=True)
    (folder/MARKER).write_bytes(canonical_json({"format":"indicator-lab-restored-workspace","version":1,
        "runnable_plans_restored":False,"source_references":{},"source_identities":{}}))
    file=data/'research_stages.sqlite3'
    with sqlite3.connect(file) as db:
        db.executescript("""
        CREATE TABLE campaigns(id TEXT PRIMARY KEY,label TEXT,created TEXT,validation_id TEXT,request TEXT);
        CREATE TABLE stages(id TEXT PRIMARY KEY,campaign TEXT,ordinal INTEGER,kind TEXT,workflow_id TEXT,state TEXT,request TEXT,error TEXT);
        CREATE TABLE cases(campaign TEXT,ordinal INTEGER,stage_id TEXT,local_ordinal INTEGER);
        PRAGMA user_version=1;
        """)
        db.executemany("INSERT INTO campaigns VALUES(?,?,?,?,?)",[
            (f"{i:032x}","label%_" if i==0 else f"campaign {i}","2026-12-10",f"old-{i}","{}") for i in range(205)])
        db.execute("INSERT INTO stages VALUES(?,?,?,?,?,?,?,?)",("stage","0"*32,0,"coarse","flow","completed","{}",None))
        db.execute("INSERT INTO cases VALUES(?,?,?,?)",("0"*32,0,"stage",0))
    return folder,file


def test_archived_campaign_history_is_read_only_and_bounded(tmp_path):
    folder,file=archive_fixture(tmp_path);original=file.read_bytes()
    assert [len(archived_campaigns(folder,page=i)["rows"]) for i in range(3)]==[100,100,5]
    packet=archived_campaigns(folder,search="%_")
    assert packet["runnable"] is False and packet["total"]==1 and packet["rows"][0]["id"]=="0"*32
    stages=archived_campaigns(folder,campaign="0"*32)
    assert stages["rows"][0]["cases"]==1 and stages["runnable"] is False
    with pytest.raises(ValueError,match="Unknown archived"):archived_campaigns(folder,campaign="absent")
    assert file.read_bytes()==original


def test_archive_browser_never_offers_run(tmp_path):
    from PySide6.QtWidgets import QApplication
    from indicator_lab.recovered_campaigns_gui import ArchivedCampaignDialog
    folder,file=archive_fixture(tmp_path);before=file.read_bytes()
    app=QApplication.instance() or QApplication([])
    dialog=ArchivedCampaignDialog(folder)
    try:
        assert dialog.items.count()==100
        dialog.search.setText("%_");dialog.find()
        assert dialog.items.count()==1
        dialog.open_campaign(dialog.items.item(0))
        assert dialog.items.count()==1 and "1 cases" in dialog.items.item(0).text()
        dialog.back_to_campaigns()
        assert dialog.items.count()==1
    finally:dialog.close();app.processEvents()
    assert file.read_bytes()==before


def test_nonstationary_calibration_reports_only_declared_nulls(tmp_path):
    import importlib.util
    path=Path(__file__).parents[2]/"scripts"/"validate_comparison_null.py"
    spec=importlib.util.spec_from_file_location("comparison_null_design",path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    report=module.run(tmp_path/"study",trials=2,rows=200,replicates=99,seed=5719,design="variance_break")
    assert report["execution_complete"] is True and report["nominal_coverage_validated"] is False
    assert report["plan"]["design"]=="variance_break"
    assert {row["metric"] for row in report["rates"]}=={"paired_accuracy_gap_pp","paired_signed_event_gap_pct"}
    assert all(row["planned_trials"]==2 for row in report["rates"])
    import pandas as pd
    family=pd.read_parquet(tmp_path/"study"/"trial-families.parquet")
    assert family.planned_tests.eq(4).all()
