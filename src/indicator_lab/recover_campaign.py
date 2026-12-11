"""Re-register a declared archived coarse search as a new campaign.

Archived campaigns, lineage selections, attempts and holdouts are never
reactivated. Only definition-equivalent protocol-2/3 extraction families can
be rebound, within the same feed/symbol/timeframe/source-clock cohort.
"""
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import tempfile

from .batch import MAX_PLAN_BYTES
from .domain import canonical_json,digest
from .extraction_batches import ExtractionStore
from .protection_backup import MAX_BYTES,export_protection,import_protection
from .research_stages import ResearchStages,note
from .storage import load_bundle
from .workspace_backup import LEDGER,PROTECTION,_check_path,recovered_source_choices

OPTIONS={'horizons','budget','discovery_fraction','targets','neutral_modes','rules','execution','discovery_end'}


def _id(value):
    if not isinstance(value,str) or not re.fullmatch('[a-f0-9]{32}',value):
        raise ValueError('Choose an exact campaign, stage, reservation or extraction ID')
    return value


def _object(raw,limit=MAX_PLAN_BYTES):
    if not isinstance(raw,(str,bytes)) or len(raw)>limit:raise ValueError('Archived definition exceeds budget')
    result=json.loads(raw)
    if not isinstance(result,dict):raise ValueError('Expected an archived definition object')
    return result


def _registry(folder,name):
    path=folder/'data'/name;_check_path(path)
    return closing(sqlite3.connect(path.resolve(strict=True).as_uri()+'?mode=ro',uri=True))


def _version(db):
    db.row_factory=sqlite3.Row
    if db.execute('PRAGMA user_version').fetchone()[0]!=1:raise ValueError('Unsupported archived registry')
    db.execute('BEGIN')


def _archived_stage(folder,campaign_id,stage_id):
    with _registry(folder,'research_stages.sqlite3') as db:
        _version(db)
        campaign=db.execute('SELECT * FROM campaigns WHERE id=?',(campaign_id,)).fetchone()
        stage=db.execute('SELECT * FROM stages WHERE id=? AND campaign=?',(stage_id,campaign_id)).fetchone()
        if campaign is None or stage is None:raise ValueError('Unknown archived campaign or stage')
        if stage['kind']!='coarse' or stage['state'] not in ('ready','running','paused','waiting','needs_attention','completed','completed_with_failures','abandoned'):
            raise ValueError('Choose a registered archived coarse stage, not a refinement or rejected intent')
        campaign=dict(campaign);stage=dict(stage)
    request=_object(stage['request']);context=_object(campaign['request'])
    if request.get('selected_parents')!=[] or request.get('campaign_plan_sha256')!=context.get('plan_sha256'):
        raise ValueError('Archived coarse stage lineage differs from its campaign')
    with _registry(folder,'workflows.sqlite3') as db:
        _version(db)
        workflow=db.execute('SELECT request FROM workflows WHERE id=?',(stage['workflow_id'],)).fetchone()
        if workflow is None:raise ValueError('Archived workflow definition is missing')
        workflow=_object(workflow[0])
    options=workflow.get('options')
    if (workflow.get('schema_version')!=1 or workflow.get('owner_context')!={'campaign_id':campaign_id,'stage_id':stage_id}
            or workflow.get('extraction_id')!=request.get('extraction_id')
            or not isinstance(options,dict) or set(options)!=OPTIONS
            or options.get('discovery_fraction') is not None
            or not isinstance(request.get('options'),dict)
            or any(options.get(key)!=value for key,value in request['options'].items())
            or request.get('estimated_jobs')!=workflow.get('planned_discovery_jobs')):
        raise ValueError('Archived coarse workflow and stage settings differ')
    path=folder/PROTECTION;_check_path(path)
    with path.open('rb') as stream:raw=stream.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError('Archived protection exceeds budget')
    protection=_object(raw,MAX_BYTES)
    ledger=protection.get('ledger')
    if not isinstance(ledger,dict) or digest(canonical_json(ledger))!=protection.get('sha256'):
        raise ValueError('Archived protection checksum mismatch')
    plans=ledger.get('validation_plans',[])
    rows=[row for row in plans if isinstance(row,list) and len(row)>7 and row[0]==campaign['validation_id']]
    if len(rows)!=1:raise ValueError('Archived campaign reservation evidence is missing')
    plan=_object(rows[0][7])
    if digest(canonical_json(plan))!=context.get('plan_sha256') or plan.get('plan_id')!=campaign['validation_id']:
        raise ValueError('Archived campaign reservation identity changed')
    if options['discovery_end']!=plan['split']['discovery_end']:
        raise ValueError('Archived coarse stage discovery boundary differs')
    return campaign,context,request,workflow,plan


def _normalized_jobs(rows,cancelled):
    """Compare exact indicator bytes, ordered parameters and buffer policy.

    Only the terminal scope and the explicitly new extraction date range may
    differ. Feed, broker symbol, timeframe and protocol remain identical.
    """
    result=[];size=0
    for row in rows:
        if cancelled():raise RuntimeError('Campaign recovery cancelled')
        if len(result)>=10000 or row['ordinal']!=len(result):raise ValueError('Invalid extraction family order or budget')
        raw=row['spec']
        if not isinstance(raw,str):raise ValueError('Invalid extraction trial definition')
        size+=len(raw.encode())
        if size>MAX_PLAN_BYTES:raise ValueError('Extraction family exceeds byte budget')
        spec=_object(raw)
        if digest(canonical_json(spec))!=row['task_id'] or spec.get('engine')!='parameter-extraction.v1':
            raise ValueError('Extraction trial identity mismatch')
        request=ExtractionStore.request(spec,'0'*32)
        payload=request.to_dict()
        del payload['terminal_id'];del payload['start'];del payload['stop']
        configuration=payload['configuration']
        if request.protocol_version==3:
            for node in configuration['nodes']:
                if node['definition'] is not None:del node['definition']['scope_id']
        else:del configuration['definition']['scope_id']
        for buffer in payload['buffers']:del buffer['configuration_id']
        result.append(canonical_json({'source_id':spec['feed_source_id'],'synthetic':spec['synthetic_reference'],'request':payload}))
    if not result:raise ValueError('Extraction family is empty')
    return result


def _preflight_extraction(folder,workflows,extraction_id,request,old_workflow,plan,cancelled):
    extractions=workflows.extractions
    with _registry(folder,'extractions.sqlite3') as db:
        _version(db)
        old_id=request['extraction_id']
        old_settings=db.execute('SELECT request FROM plans WHERE id=?',(old_id,)).fetchone()
        if old_settings is None:raise ValueError('Archived extraction definition missing')
        old_jobs=[];size=0
        for row in db.execute('SELECT ordinal,task_id,spec FROM jobs WHERE plan=? ORDER BY ordinal LIMIT 10001',(old_id,)):
            if cancelled():raise RuntimeError('Campaign recovery cancelled')
            raw=row['spec']
            if not isinstance(raw,str):raise ValueError('Invalid archived extraction trial')
            size+=len(raw.encode())
            if len(old_jobs)>=10000 or size>MAX_PLAN_BYTES:raise ValueError('Archived extraction family exceeds registry budget')
            old_jobs.append(dict(row))
        old_identity=digest(canonical_json({'request':_object(old_settings[0]),'jobs':[
            {'ordinal':r['ordinal'],'task_id':r['task_id'],'spec':_object(r['spec'])} for r in old_jobs]}))
        if old_identity!=old_workflow.get('extraction_identity') or len(old_jobs)!=old_workflow.get('planned_extractions'):
            raise ValueError('Archived extraction family no longer matches workflow identity')
    with extractions.db() as db:
        selected=db.execute('SELECT status,request FROM plans WHERE id=?',(extraction_id,)).fetchone()
        if selected is None or selected['status']!='ready' or _object(selected['request']).get('reuse_snapshots') is not False:
            raise ValueError('Register a fresh ready extraction without retained snapshot reuse')
    _,new_jobs=workflows.extraction_identity(extraction_id)
    if any(row['status']!='planned' or row['job_id'] is not None for row in new_jobs):
        raise ValueError('The selected extraction already has attempts; register a new family')
    old_family=_normalized_jobs(old_jobs,cancelled)
    if old_family!=_normalized_jobs(new_jobs,cancelled):
        raise ValueError('New extraction differs in binary, inputs, buffers, feed, symbol, timeframe or ordered family')
    data=load_bundle(Path(plan['source_path']))
    if data.dataset_id!=plan['source_dataset_id']:raise ValueError('Fresh reserved source changed')
    grid=data.bars.loc[data.bars.decision_timestamp.le(plan['split']['research_end'])]
    if grid.empty:raise ValueError('Fresh reservation has no eligible bar grid')
    first=int(grid.bar_open_timestamp.iloc[0]);last=int(grid.bar_open_timestamp.iloc[-1])
    for row in new_jobs:
        job=_object(row['spec'])
        r=job['request']
        if (job['feed_source_id']!=plan['market']['source_id'] or r['symbol']!=plan['market']['symbol']
                or r['timeframe']!=plan['timeframe'] or job['synthetic_reference']!=plan['synthetic']
                or r['start']>first or r['stop']<last):
            raise ValueError('Fresh extraction must cover the reserved native bar grid')
    return digest(canonical_json([row.decode() for row in old_family]))


def register_fresh_campaign(folder,campaign_id,stage_id,store,reservation_id,extraction_id,*,label,declaration,cancelled=lambda:False):
    """Register one new coarse stage without starting it (legacy API)."""
    return _register_family(folder,campaign_id,[(stage_id,extraction_id)],store,reservation_id,
        label=label,declaration=declaration,cancelled=cancelled,require_all=False)


def load_stage_map(path):
    """Bounded JSON mapping with no silently overwritten duplicate keys."""
    with Path(path).open('rb') as stream:raw=stream.read(2*1024**2+1)
    if len(raw)>2*1024**2:raise ValueError('Stage map exceeds input budget')
    def unique_object(pairs):
        result=dict(pairs)
        if len(result)!=len(pairs):raise ValueError('Duplicate stage-map keys')
        return result
    mapping=json.loads(raw,object_pairs_hook=unique_object)
    if not isinstance(mapping,dict) or not 1<=len(mapping)<=10000:
        raise ValueError('Supply one fresh extraction ID per archived coarse stage')
    for stage,extraction in mapping.items():_id(stage);_id(extraction)
    return mapping


def register_fresh_campaign_family(folder,campaign_id,stage_extractions,store,reservation_id,*,label,declaration,cancelled=lambda:False):
    """Register every archived coarse stage, in original order, as a new family."""
    if not isinstance(stage_extractions,dict) or not 1<=len(stage_extractions)<=10000:
        raise ValueError('Supply one fresh extraction ID per archived coarse stage')
    return _register_family(folder,campaign_id,list(stage_extractions.items()),store,reservation_id,
        label=label,declaration=declaration,cancelled=cancelled,require_all=True)


def _register_family(folder,campaign_id,pairs,store,reservation_id,*,label,declaration,cancelled,require_all):
    """Validate all definitions before publishing a fail-closed registration intent."""
    for identity in (campaign_id,reservation_id):_id(identity)
    for stage_id,extraction_id in pairs:_id(stage_id);_id(extraction_id)
    if not isinstance(store,ResearchStages):raise ValueError('Use an active research campaign registry')
    label=note(label);declaration=note(declaration)
    if len(label)>160:raise ValueError('Use a bounded new campaign label')
    folder=Path(folder).resolve(strict=True);recovered_source_choices(folder,include_aliases=True)
    workflows=store.workflows;extractions=workflows.extractions
    paths=(store.path,workflows.path,extractions.path,extractions.library,workflows.batches.path,store.validation.path)
    resolved=[Path(p).resolve() for p in paths]
    if len(set(resolved))!=len(resolved) or any(p.is_relative_to(folder) for p in resolved):
        raise ValueError('Use separate active registries and the original protection ledger, outside the recovered archive')
    if store.validation.path.resolve(strict=True)!=workflows.batches.locks.resolve(strict=True):
        raise ValueError('Use the same active protection ledger throughout')
    if require_all:
        with _registry(folder,'research_stages.sqlite3') as db:
            _version(db)
            archived_ids=[row['id'] for row in db.execute(
                "SELECT id FROM stages WHERE campaign=? AND kind='coarse' ORDER BY ordinal LIMIT 10001",(campaign_id,))]
        if not archived_ids or len(archived_ids)>10000 or set(archived_ids)!=set(stage for stage,_ in pairs):
            raise ValueError('Map every archived coarse stage exactly once; rejected or incomplete definitions require explicit new research')
        mapping=dict(pairs);pairs=[(stage,mapping[stage]) for stage in archived_ids]
    archived,context,request,old_workflow,old_plan=_archived_stage(folder,campaign_id,pairs[0][0])
    if reservation_id==archived['validation_id']:
        raise ValueError('An archived final reservation cannot be reopened')
    entry=store.validation.detail(reservation_id);plan=entry['plan']
    if entry['status']!='reserved':
        raise ValueError('Choose a newly reserved unopened final period')
    for key in ('market','timeframe','clock_semantics','synthetic'):
        if plan.get(key)!=old_plan.get(key):raise ValueError('Fresh reservation must retain the archived feed/symbol/timeframe/source-clock cohort')
    with store.db() as db:
        if db.execute('SELECT 1 FROM campaigns WHERE validation_id=?',(reservation_id,)).fetchone():
            raise ValueError('Choose a reservation not already assigned to a campaign')
    prepared=[]
    total_jobs=0;total_bytes=0
    for archived_stage,extraction in pairs:
        _,stage_context,request,old_workflow,stage_plan=_archived_stage(folder,campaign_id,archived_stage)
        if stage_context!=context or stage_plan!=old_plan:raise ValueError('Archived stages do not belong to one reservation')
        family_sha=_preflight_extraction(folder,workflows,extraction,request,old_workflow,plan,cancelled)
        count=request['estimated_jobs']
        if type(count) is not int or count<1:raise ValueError('Invalid archived stage job count')
        total_jobs+=count
        item={'archived_stage_id':archived_stage,'extraction_id':extraction,
              'family_sha256':family_sha,'options':old_workflow['options'],'estimated_jobs':count}
        total_bytes+=len(canonical_json(item))
        if total_bytes>MAX_PLAN_BYTES or total_jobs>10000:raise ValueError('Recovered family exceeds registration budget')
        prepared.append(item)
    budget=context['budget']
    if type(budget) is not int or not 1<=budget<=10000 or not 1<=total_jobs<=budget:
        raise ValueError('Archived campaign budget is invalid')
    if cancelled():raise RuntimeError('Campaign recovery cancelled')
    # Both original archive evidence and subsequent restore exposure are
    # merged monotonically before checking that the new final remains fresh.
    import_protection(store.validation.path,folder/PROTECTION,declaration=declaration,cancelled=cancelled)
    archived_ledger=folder/'data'/LEDGER;_check_path(archived_ledger)
    with tempfile.TemporaryDirectory() as work:
        snapshot=Path(work)/'protection.json'
        export_protection(archived_ledger,snapshot,cancelled=cancelled)
        import_protection(store.validation.path,snapshot,declaration=declaration,cancelled=cancelled)
    with store.validation.transaction() as db:
        current=db.execute('SELECT * FROM validation_plans WHERE plan_id=?',(reservation_id,)).fetchone()
        if current is None or current['status']!='reserved' or current['plan_json']!=entry['plan_json']:
            raise ValueError('Fresh reservation changed during recovery')
        store.validation._guard_market_clock(db,current['market_id'],current['clock'],include_exposure=True)
        if db.execute("SELECT 1 FROM validation_events WHERE plan_id=? AND event='research_campaign' LIMIT 1",(reservation_id,)).fetchone():
            raise ValueError('Choose a reservation not already assigned to a campaign')
        if db.execute('SELECT 1 FROM exposure WHERE market_id=? AND start<? AND stop>? LIMIT 1',
                      (current['market_id'],current['protected_stop'],current['protected_start'])).fetchone():
            raise ValueError('New final overlaps already exposed archived data; reserve genuinely fresh data')
    if cancelled():raise RuntimeError('Campaign recovery cancelled')
    intent={'version':1,'archived_campaign_id':campaign_id,'archived_plan_sha256':context['plan_sha256'],
            'stages':prepared,'total_jobs':total_jobs,'complete_coarse_family':require_all,
            'old_attempts_reused':False,'old_final_restored':False,'declaration':declaration}
    new=store.create(reservation_id,label,declaration,budget=budget,_recovery_intent=intent)
    stages=[]
    for item in prepared:
        if cancelled():raise RuntimeError('Campaign recovery cancelled; incomplete family remains blocked')
        audit={'archived_campaign_id':campaign_id,'archived_stage_id':item['archived_stage_id'],
               'archived_plan_sha256':context['plan_sha256'],'archived_family_sha256':item['family_sha256'],
               'old_attempts_reused':False,'old_final_restored':False,'declaration':declaration}
        with store.db() as db:store.event(db,new,None,'archived_coarse_template_selected',canonical_json(audit).decode())
        stage=store.register_stage(new,item['extraction_id'],'coarse',item['options'],declaration=declaration,_recovering=True)
        stages.append(stage)
        with store.db() as db:store.event(db,new,stage,'fresh_campaign_registered',canonical_json(audit).decode())
    with store.db() as db:
        actual=db.execute('SELECT s.id,s.state,(SELECT COUNT(*) FROM cases c WHERE c.stage_id=s.id) AS cases FROM stages s WHERE s.campaign=? ORDER BY s.ordinal',(new,)).fetchall()
        if ([row['id'] for row in actual]!=stages or any(row['state']!='ready' for row in actual)
                or [row['cases'] for row in actual]!=[item['estimated_jobs'] for item in prepared]):
            raise ValueError('Recovered family registration differs from the declared stage set')
        store.event(db,new,None,'recovery_family_registered',digest(canonical_json(intent)))
    return {'campaign_id':new,'stage_id':stages[0],'stage_ids':stages,'complete_coarse_family':require_all,
            'old_attempts_reused':False,'old_final_restored':False,
            'scope':'New coarse search only; no archived refinements, selected finalists or validation results restored'}
