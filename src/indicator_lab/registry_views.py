"""Bounded metadata queries for experiment views. Never loads research arrays."""
from dataclasses import dataclass
from contextlib import closing
from pathlib import Path
import sqlite3


@dataclass(frozen=True)
class JobQuery:
    offset:int=0
    limit:int=100
    status:str='all'
    search:str=''
    order_by:str='ordinal'
    descending:bool=False

    def __post_init__(self):
        if type(self.offset) is not int or self.offset<0 or type(self.limit) is not int or not 1<=self.limit<=200:raise ValueError('Use nonnegative offsets and 1-200 rows per page')
        if self.order_by not in ('ordinal','status','elapsed','job_id','task_id','path','error','stage','stage_rank','indicator','buffer_column','horizon','target'):raise ValueError('Unsupported registry sort column')
        if not isinstance(self.status,str) or len(self.status)>64 or not isinstance(self.search,str) or len(self.search)>256 or type(self.descending) is not bool:raise ValueError('Invalid registry filter')


def query_jobs(db,source,parameters,query):
    """source is application-owned SQL, never user text; values are bound."""
    db.row_factory=sqlite3.Row
    prefix='WITH records AS ('+source+') '
    counts={};stage_counts={}
    for r in db.execute(prefix+'SELECT stage,status,COUNT(*) AS n FROM records GROUP BY stage,status',parameters):
        counts[r['status']]=counts.get(r['status'],0)+r['n'];stage_counts[r['stage']]=stage_counts.get(r['stage'],0)+r['n']
    where=[];values=list(parameters)
    if query.status!='all':where.append('status=?');values.append(query.status)
    if query.search:
        where.append("instr(lower(COALESCE(error,'')||' '||COALESCE(path,'')||' '||COALESCE(job_id,'')||' '||COALESCE(task_id,'')||' '||stage||' '||ordinal),lower(?))>0");values.append(query.search)
    predicate=' WHERE '+' AND '.join(where) if where else ''
    matched=db.execute(prefix+'SELECT COUNT(*) FROM records'+predicate,values).fetchone()[0]
    # Query construction revalidates the object before interpolating its whitelist.
    JobQuery(**vars(query));direction='DESC' if query.descending else 'ASC'
    rows=[dict(r) for r in db.execute(prefix+'SELECT * FROM records'+predicate+f' ORDER BY {query.order_by} {direction},stage_rank,ordinal LIMIT ? OFFSET ?',values+[query.limit,query.offset])]
    return {'rows':rows,'total':sum(counts.values()),'matched':matched,'counts':counts,'stage_counts':stage_counts}


def source_sql(kind,alias=''):
    if kind=='Discovery':return f"SELECT 'Discovery' AS stage,1 AS stage_rank,ordinal,status,task_id,path,error,elapsed,NULL AS job_id FROM {alias}jobs WHERE batch=?"
    if kind=='Extraction':return f"SELECT 'Extraction' AS stage,0 AS stage_rank,ordinal,status,task_id,path,error,NULL AS elapsed,job_id FROM {alias}jobs WHERE plan=?"
    raise ValueError('Unsupported registry kind')


def job_page(store,kind,identity,query):
    with closing(sqlite3.connect(Path(store.path).resolve().as_uri()+'?mode=ro',uri=True,timeout=.1)) as db:
        db.execute('BEGIN')
        return query_jobs(db,source_sql(kind),(identity,),query)


def workflow_job_page(extractions,extraction_id,batches,discovery_id,query):
    # Attached read-only databases avoid materializing both full registries for
    # cross-stage filtering/sorting. Scientific data and spec blobs are excluded.
    with closing(sqlite3.connect(':memory:',uri=True,timeout=.1)) as db:
        db.execute('ATTACH DATABASE ? AS extracts',(Path(extractions.path).resolve().as_uri()+'?mode=ro',))
        db.execute('ATTACH DATABASE ? AS analysis',(Path(batches.path).resolve().as_uri()+'?mode=ro',))
        db.execute('BEGIN')
        return query_jobs(db,source_sql('Extraction','extracts.')+' UNION ALL '+source_sql('Discovery','analysis.'),(extraction_id,discovery_id),query)


def workflow_trial_page(store,workflow,query):
    with closing(sqlite3.connect(Path(store.path).resolve().as_uri()+'?mode=ro',uri=True,timeout=.1)) as db:
        db.execute('BEGIN')
        source="SELECT 'Predeclared' AS stage,2 AS stage_rank,ordinal,'predeclared' AS status,NULL AS task_id,NULL AS path,NULL AS error,NULL AS elapsed,NULL AS job_id FROM trials WHERE workflow=?"
        return query_jobs(db,source,(workflow,),query)
