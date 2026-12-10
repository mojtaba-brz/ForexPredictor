import json
import pytest
from indicator_lab.batch import BatchStore
from indicator_lab.extraction_batches import ExtractionStore
from indicator_lab.workflows import WorkflowStore
from indicator_lab.registry_views import JobQuery,job_page,workflow_job_page,workflow_trial_page


def populate(tmp_path):
    batches=BatchStore(tmp_path/'batches.sqlite3',tmp_path/'locks.sqlite3')
    extractions=ExtractionStore(tmp_path/'extractions.sqlite3',tmp_path/'library.sqlite3')
    workflows=WorkflowStore(tmp_path/'workflows.sqlite3',extractions,batches)
    batch='a'*32;extraction='b'*32;workflow='c'*32;blob=json.dumps({'explicit_metadata_fixture':'x'*4096})
    with batches.db() as db:
        db.execute('INSERT INTO batches VALUES(?,?,?,?,NULL)',(batch,'2026-12-10','ready','{}'))
        db.executemany('INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?)',[(batch,i,'same-duplicate-task',blob,'failed' if i%37==0 else 'completed','literal%_ needle' if i==205 else 'fixture failure' if i%37==0 else None,str(i),float(i)) for i in range(230)])
    with extractions.db() as db:
        db.execute('INSERT INTO plans VALUES(?,?,?,?,NULL)',(extraction,'2026-12-10','ready','{}'))
        db.executemany('INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?)',[(extraction,i,'duplicate-extraction',blob,'completed',str(i),str(i),None) for i in range(200)])
    with workflows.db() as db:
        db.execute('INSERT INTO workflows VALUES(?,?,?,?,?,NULL)',(workflow,'2026-12-10','ready',json.dumps({'extraction_id':extraction,'planned_extractions':200,'planned_discovery_jobs':300}),batch))
        db.executemany('INSERT INTO trials VALUES(?,?,?,?)',[(workflow,i,i%200,blob) for i in range(300)])
    return batches,extractions,workflows,batch,extraction,workflow


def test_metadata_pages_filter_literal_search_global_sort_and_duplicate_counts(tmp_path):
    batches,_,_,batch,_,_=populate(tmp_path)
    first=job_page(batches,'Discovery',batch,JobQuery())
    assert first['total']==first['matched']==230 and len(first['rows'])==100
    assert [r['ordinal'] for r in first['rows']]==list(range(100)) and 'spec' not in first['rows'][0]
    assert first['counts']=={'completed':223,'failed':7}
    assert job_page(batches,'Discovery',batch,JobQuery(offset=200))['rows'][-1]['ordinal']==229
    failed=job_page(batches,'Discovery',batch,JobQuery(status='failed'))
    assert failed['total']==230 and failed['matched']==7 and len(failed['rows'])==7
    assert job_page(batches,'Discovery',batch,JobQuery(search='literal%_'))['rows'][0]['ordinal']==205
    assert job_page(batches,'Discovery',batch,JobQuery(status="failed' OR 1=1 --"))['matched']==0
    assert job_page(batches,'Discovery',batch,JobQuery(order_by='elapsed',descending=True))['rows'][0]['ordinal']==229
    with batches.db() as db:db.execute('BEGIN EXCLUSIVE')  # readers have released their handles


def test_cross_stage_and_predeclared_pages_never_need_full_spec_lists(tmp_path,monkeypatch):
    batches,extractions,workflows,batch,extraction,workflow=populate(tmp_path)
    def forbidden(*args,**kwargs):raise AssertionError('Do not materialize complete job/spec lists for a page')
    for store in [batches,extractions]:monkeypatch.setattr(store,'jobs',forbidden)
    monkeypatch.setattr(workflows,'trials',forbidden)
    page=workflow_job_page(extractions,extraction,batches,batch,JobQuery(order_by='stage_rank',offset=190,limit=25))
    assert page['total']==430 and page['stage_counts']=={'Discovery':230,'Extraction':200}
    assert [r['stage'] for r in page['rows']]==['Extraction']*10+['Discovery']*15
    failed=workflow_job_page(extractions,extraction,batches,batch,JobQuery(status='failed'))
    assert failed['matched']==7 and all(r['stage']=='Discovery' for r in failed['rows'])
    trials=workflow_trial_page(workflows,workflow,JobQuery(offset=200))
    assert trials['total']==trials['matched']==300 and len(trials['rows'])==100
    assert trials['rows'][0]['ordinal']==200 and 'spec' not in trials['rows'][0]


@pytest.mark.parametrize('options',[{'offset':-1},{'limit':201},{'order_by':'ordinal;DROP TABLE jobs'},{'search':'x'*257},{'descending':1}])
def test_registry_query_rejects_unbounded_or_unsupported_options(options):
    with pytest.raises(ValueError):JobQuery(**options)
