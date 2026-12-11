"""Audited discovery/refinement lineage into the existing one-time final validator."""
from contextlib import contextmanager
from contextlib import closing
from pathlib import Path
import json,sqlite3,uuid
from .batch import BatchStore,now,MAX_PLAN_BYTES
from .domain import canonical_json,digest
from .storage import load_bundle
from .validation import market,open_research_bundle,freeze_family
from .comparison import ComparisonSelection
from .features import FeatureDefinition
from .signals import SignalDefinition
from .targets import TargetPolicy


def _root_definition(configuration):
    if configuration.get('schema_version')==2:return configuration['nodes'][-1]['definition']
    return configuration['definition']


def note(value):
    if not isinstance(value,str) or not 1<=len(value.strip())<=4096:raise ValueError('Record a nonempty selection/research declaration of at most 4096 characters')
    return value.strip()


class ResearchStages:
    def __init__(self,path,workflows,validation):self.path=Path(path);self.workflows=workflows;self.validation=validation
    @contextmanager
    def db(self):
        self.path.parent.mkdir(parents=True,exist_ok=True);db=sqlite3.connect(self.path,timeout=10);db.row_factory=sqlite3.Row
        try:
            version=db.execute('PRAGMA user_version').fetchone()[0]
            if version not in (0,1):raise ValueError('Unsupported research-stage schema')
            if version==0:db.executescript('''
                CREATE TABLE campaigns(id TEXT PRIMARY KEY,label TEXT,created TEXT,validation_id TEXT UNIQUE,request TEXT);
                CREATE TABLE stages(id TEXT PRIMARY KEY,campaign TEXT,ordinal INTEGER,kind TEXT,workflow_id TEXT,state TEXT,request TEXT,error TEXT,UNIQUE(campaign,ordinal));
                CREATE TABLE cases(campaign TEXT,ordinal INTEGER,stage_id TEXT,local_ordinal INTEGER,PRIMARY KEY(campaign,ordinal),UNIQUE(stage_id,local_ordinal));
                CREATE TABLE decisions(stage_id TEXT,case_ordinal INTEGER,selected INTEGER,reason TEXT,PRIMARY KEY(stage_id,case_ordinal));
                CREATE TABLE finals(campaign TEXT PRIMARY KEY,intent TEXT,sha256 TEXT);
                CREATE TABLE events(id INTEGER PRIMARY KEY,campaign TEXT,stage_id TEXT,event TEXT,detail TEXT,created TEXT);
                PRAGMA user_version=1;''')
            with db:yield db
        finally:db.close()
    def event(self,db,campaign,stage,event,detail=''):db.execute('INSERT INTO events(campaign,stage_id,event,detail,created) VALUES(?,?,?,?,?)',(campaign,stage,event,detail,now()))
    def recent(self):
        with self.db() as db:return [dict(r) for r in db.execute('SELECT * FROM campaigns ORDER BY created DESC LIMIT 100')]
    def get(self,campaign):
        with self.db() as db:row=db.execute('SELECT * FROM campaigns WHERE id=?',(campaign,)).fetchone()
        if row is None:raise ValueError('Unknown research campaign')
        return dict(row)
    def stages(self,campaign):
        with self.db() as db:return [dict(r) for r in db.execute('SELECT * FROM stages WHERE campaign=? ORDER BY ordinal',(campaign,))]
    def stage(self,stage):
        with self.db() as db:row=db.execute('SELECT * FROM stages WHERE id=?',(stage,)).fetchone()
        if row is None:raise ValueError('Unknown research stage')
        return dict(row)
    def _plan(self,campaign,*,reserved=True,_recovering=False):
        record=self.get(campaign);request=json.loads(record['request']);entry=self.validation.detail(record['validation_id'])
        if str(self.validation.path.resolve())!=request['ledger'] or str(self.workflows.path.resolve())!=request['workflows']:raise ValueError('Research registry or protection ledger changed')
        if digest(canonical_json(entry['plan']))!=request['plan_sha256']:raise ValueError('Reserved research plan changed')
        self.validation.link_research(record['validation_id'],campaign,self.path)
        if request.get('recovery_intent') is not None and not _recovering:
            with self.db() as db:
                complete=db.execute("SELECT 1 FROM events WHERE campaign=? AND event='recovery_family_registered' AND detail=?",
                    (campaign,digest(canonical_json(request['recovery_intent'])))).fetchone()
            if complete is None:raise ValueError('Recovered campaign registration is incomplete; execution and final freeze are blocked')
        if reserved and entry['status']!='reserved':raise ValueError('Research stages require the reserved final period; frozen/consumed families cannot be tuned')
        if reserved:
            with self.db() as db:
                if db.execute('SELECT 1 FROM finals WHERE campaign=?',(campaign,)).fetchone():raise ValueError('Finalist freeze intent already prevents further tuning')
        return record,entry['plan']
    def create(self,validation_id,label,declaration,*,budget=1000,_recovery_intent=None):
        label=note(label);declaration=note(declaration)
        if len(label)>160 or type(budget) is not int or not 1<=budget<=10000:raise ValueError('Use a bounded label and 1-10000 total research-job budget')
        if self.validation.path.resolve()!=self.workflows.batches.locks.resolve():raise ValueError('Use the same final-protection ledger throughout the campaign')
        entry=self.validation.detail(validation_id)
        if entry['status']!='reserved':raise ValueError('Reserve an unopened final period before creating research stages')
        request={'schema_version':1,'plan_sha256':digest(canonical_json(entry['plan'])),'ledger':str(self.validation.path.resolve()),'workflows':str(self.workflows.path.resolve()),'budget':budget,'declaration':declaration,
            'scope':'One native feed/symbol/timeframe/source-clock cohort. Discovery only until explicit freeze; selection does not eliminate multiplicity. No cross-campaign correction claim.'}
        if _recovery_intent is not None:
            request['recovery_intent']=json.loads(canonical_json(_recovery_intent))
        campaign=digest(canonical_json({'reservation':validation_id,'registry':str(self.path.resolve())}))[:32]
        with self.db() as db:
            old=db.execute('SELECT * FROM campaigns WHERE id=?',(campaign,)).fetchone()
            if old:
                if old['request']!=canonical_json(request).decode() or old['label']!=label:raise ValueError('This reservation already binds different campaign settings')
            else:db.execute('INSERT INTO campaigns VALUES(?,?,?,?,?)',(campaign,label,now(),validation_id,canonical_json(request).decode()));self.event(db,campaign,None,'created')
        self.validation.link_research(validation_id,campaign,self.path);return campaign
    def case(self,campaign,ordinal):
        with self.db() as db:row=db.execute('SELECT * FROM cases WHERE campaign=? AND ordinal=?',(campaign,ordinal)).fetchone()
        if row is None:raise ValueError('Unknown research case ordinal')
        stage=self.stage(row['stage_id']);workflow=self.workflows.get(stage['workflow_id'])
        with self.workflows.db() as db:trial=dict(db.execute('SELECT * FROM trials WHERE workflow=? AND ordinal=?',(workflow['id'],row['local_ordinal'])).fetchone())
        with self.workflows.batches.db() as db:job=db.execute('SELECT * FROM jobs WHERE batch=? AND ordinal=?',(workflow['discovery_id'],row['local_ordinal'])).fetchone()
        return {'index':dict(row),'stage':stage,'workflow':workflow,'trial':trial,'job':dict(job) if job else None}
    def page(self,campaign,query):
        from .registry_views import query_jobs
        with self.workflows.batches.db():pass
        with closing(sqlite3.connect(':memory:',uri=True,timeout=.1)) as db:
            for name,path in [('research',self.path),('flows',self.workflows.path),('analysis',self.workflows.batches.path)]:db.execute('ATTACH DATABASE ? AS '+name,(path.resolve().as_uri()+'?mode=ro',))
            source="""SELECT s.kind AS stage,s.ordinal AS stage_rank,c.ordinal,
                CASE WHEN s.state='abandoned' THEN 'abandoned' ELSE COALESCE(j.status,w.status,'planned') END AS status,
                j.task_id,j.path,COALESCE(j.error,s.error) AS error,j.elapsed,NULL AS job_id,
                json_extract(s.request,'$.indicators[0]') AS indicator,
                json_extract(t.spec,'$.buffer_column') AS buffer_column,json_extract(t.spec,'$.horizon') AS horizon,
                json_extract(t.spec,'$.target') AS target
                FROM research.cases c JOIN research.stages s ON s.id=c.stage_id
                JOIN flows.workflows w ON w.id=s.workflow_id
                JOIN flows.trials t ON t.workflow=w.id AND t.ordinal=c.local_ordinal
                LEFT JOIN analysis.jobs j ON j.batch=w.discovery_id AND j.ordinal=c.local_ordinal WHERE c.campaign=?"""
            db.execute('BEGIN');return query_jobs(db,source,(campaign,),query)
    def _grid(self,plan,path):
        source=load_bundle(Path(plan['source_path']));data=load_bundle(Path(path))
        if source.dataset_id!=plan['source_dataset_id']:raise ValueError('Reserved source bytes changed')
        if market(data)!=plan['market'] or data.manifest['timeframe']!=plan['timeframe'] or data.manifest['clock_semantics']!=plan['clock_semantics']:raise ValueError('Stage requires the same native reservation cohort')
        columns=['bar_open_timestamp','decision_timestamp','open','high','low','close'];grid=source.bars.loc[source.bars.decision_timestamp.le(plan['split']['research_end']),columns].reset_index(drop=True)
        actual=data.bars.loc[data.bars.decision_timestamp.between(int(grid.decision_timestamp.iloc[0]),plan['split']['research_end']),columns].reset_index(drop=True)
        if not actual.equals(grid):raise ValueError('Stage does not cover the reserved native OHLC grid exactly')
    def register_stage(self,campaign,extraction_id,kind,options,*,selected_parents=(),declaration,exclusion_reason='Not selected for this refinement',_recovering=False):
        with BatchStore(self.path,self.path).runner_lock():
            record,plan=self._plan(campaign,_recovering=_recovering);declaration=note(declaration);exclusion_reason=note(exclusion_reason)
            with self.db() as db:
                if db.execute('SELECT 1 FROM finals WHERE campaign=?',(campaign,)).fetchone():raise ValueError('Finalist freeze intent already prevents further tuning')
            prior=self.stages(campaign)
            if kind not in ('coarse','refinement'):raise ValueError('Choose coarse discovery or refinement')
            if kind=='coarse' and any(r['state'] not in ('ready','planning','rejected') for r in prior):raise ValueError('Register broad coarse stages before inspecting results; use an explicit refinement afterward')
            if kind=='coarse' and selected_parents:raise ValueError('Coarse stages have no selected parents')
            selected=list(selected_parents)
            if any(type(i) is not int or i<0 for i in selected) or len(set(selected))!=len(selected):raise ValueError('Select unique nonnegative parent case ordinals')
            parents=[self.case(campaign,i) for i in selected]
            if kind=='refinement' and not parents:raise ValueError('Refinement requires explicitly selected completed discovery cases')
            for parent in parents:
                if parent['stage']['state'] not in ('completed','completed_with_failures') or not parent['job'] or parent['job']['status'] not in ('completed','cached'):raise ValueError('Refine only completed/cached parent cases; retain failed cases as exclusions')
            _,native=self.workflows.extraction_identity(extraction_id)
            parent_definitions=set()
            for parent in parents:
                extraction=json.loads(parent['workflow']['request'])['extraction_id']
                with self.workflows.extractions.db() as db:native_parent=db.execute('SELECT spec FROM jobs WHERE plan=? AND ordinal=?',(extraction,parent['trial']['extraction_ordinal'])).fetchone()
                parent_definitions.add(digest(canonical_json(_root_definition(json.loads(native_parent[0])['request']['configuration']))))
            for job in native:
                s=json.loads(job['spec']);r=s['request']
                if s['feed_source_id']!=plan['market']['source_id'] or r['symbol']!=plan['market']['symbol'] or r['timeframe']!=plan['timeframe'] or s['synthetic_reference']!=plan['synthetic']:raise ValueError('Extraction plan belongs to another reservation cohort')
                if parents and digest(canonical_json(_root_definition(r['configuration']))) not in parent_definitions:raise ValueError('Refinement indicator definition must match a selected parent; declare broad indicator defaults before screening')
            # The campaign's declared chronological split supersedes fractional setup.
            options=json.loads(canonical_json(options));options['discovery_fraction']=None;options['discovery_end']=plan['split']['discovery_end']
            count=sum(len(json.loads(j['spec'])['request']['buffers']) for j in native)*len(options['horizons'])*len(options.get('targets',['close']))*len(options.get('neutral_modes',['three_way']))*max(1,len(options.get('rules',[])))
            total=sum(json.loads(s['request'])['estimated_jobs'] for s in prior)
            stage=uuid.uuid4().hex;workflow=uuid.uuid4().hex
            indicators=sorted({_root_definition(json.loads(j['spec'])['request']['configuration'])['relative_path'] for j in native})
            request={'extraction_id':extraction_id,'indicators':indicators,'options':options,'selected_parents':selected,'declaration':declaration,'exclusion_reason':exclusion_reason,'estimated_jobs':count,'campaign_plan_sha256':json.loads(record['request'])['plan_sha256']}
            parent_stages={p['stage']['id'] for p in parents}
            with self.db() as db:
                db.execute('INSERT INTO stages VALUES(?,?,?,?,?,?,?,NULL)',(stage,campaign,len(prior),kind,workflow,'planning',canonical_json(request).decode()))
                previous_edges=db.execute('SELECT COUNT(*) FROM decisions d JOIN stages s ON s.id=d.stage_id WHERE s.campaign=?',(campaign,)).fetchone()[0]
                new_edges=sum(db.execute('SELECT COUNT(*) FROM cases WHERE stage_id=?',(p,)).fetchone()[0] for p in parent_stages)
                if previous_edges+new_edges>100000:
                    db.execute("UPDATE stages SET state='rejected',error=? WHERE id=?",('Campaign exceeds 100000 lineage edges',stage));self.event(db,campaign,stage,'rejected','Campaign exceeds 100000 lineage edges')
                else:
                    for parent_stage in parent_stages:
                        for row in db.execute('SELECT ordinal FROM cases WHERE stage_id=?',(parent_stage,)).fetchall():
                            chosen=row['ordinal'] in selected;db.execute('INSERT INTO decisions VALUES(?,?,?,?)',(stage,row['ordinal'],int(chosen),'@stage.declaration' if chosen else '@stage.exclusion_reason'))
                self.event(db,campaign,stage,'stage_intent',str(count))
            if previous_edges+new_edges>100000:raise ValueError('Campaign exceeds the 100000 lineage-edge budget')
            if total+count>json.loads(record['request'])['budget']:
                self._state(stage,'rejected','Total campaign research-job budget exceeded; rejected intent retained');raise ValueError('Total campaign research-job budget exceeded')
            return self._prepare_stage(stage)
    def _state(self,stage,state,error=None):
        row=self.stage(stage)
        with self.db() as db:db.execute('UPDATE stages SET state=?,error=? WHERE id=?',(state,error,stage));self.event(db,row['campaign'],stage,state,error or '')
    def _prepare_stage(self,stage):
        row=self.stage(stage);request=json.loads(row['request']);campaign=row['campaign']
        try:
            self.workflows.plan(request['extraction_id'],workflow_id=row['workflow_id'],owner_context={'campaign_id':campaign,'stage_id':stage},**request['options'])
            trials=self.workflows.trials(row['workflow_id']);all_bytes=0
            with self.workflows.db() as db:
                for other in self.stages(campaign):
                    if other['state']=='rejected' or other['id']==stage:continue
                    old=db.execute('SELECT request FROM workflows WHERE id=?',(other['workflow_id'],)).fetchone()
                    if old:all_bytes+=json.loads(old[0]).get('registered_trial_bytes',0)
            all_bytes+=sum(len(t['spec'].encode()) for t in trials)
            if all_bytes>MAX_PLAN_BYTES:raise ValueError('Compiled campaign trials exceed the 32 MiB registration budget')
            with self.db() as db:
                first=db.execute('SELECT COALESCE(MAX(ordinal),-1)+1 FROM cases WHERE campaign=?',(campaign,)).fetchone()[0]
                db.executemany('INSERT INTO cases VALUES(?,?,?,?)',[(campaign,first+i,stage,t['ordinal']) for i,t in enumerate(trials)])
                db.execute("UPDATE stages SET state='ready',error=NULL WHERE id=?",(stage,));self.event(db,campaign,stage,'registered',str(len(trials)))
            return stage
        except Exception as error:self._state(stage,'rejected',str(error));raise
    def run_stage(self,stage,*,cancelled=lambda:False,progress=lambda done,total:None):
        with BatchStore(self.path,self.path).runner_lock():
            return self._run_stage(stage,cancelled=cancelled,progress=progress)
    def _run_stage(self,stage,*,cancelled,progress):
        row=self.stage(stage);_,plan=self._plan(row['campaign'])
        if row['state']=='planning':self._prepare_stage(stage);row=self.stage(stage)
        if row['state'] in ('rejected','abandoned'):raise ValueError('Rejected/abandoned stage cannot run; register a new explicit scope')
        self._state(stage,'running')
        try:
            self.workflows.run(row['workflow_id'],owner_context={'campaign_id':row['campaign'],'stage_id':stage},input_validator=lambda jobs:[self._grid(plan,j['path']) for j in jobs],cancelled=cancelled,progress=progress)
            current=self.workflows.get(row['workflow_id']);self._state(stage,current['status'],current['error'])
        except Exception as error:self._state(stage,'needs_attention',str(error));raise
    def run_pending(self,campaign,*,cancelled=lambda:False,progress=lambda done,total:None):
        with BatchStore(self.path,self.path).runner_lock():
            _,plan=self._plan(campaign)
            if load_bundle(Path(plan['source_path'])).dataset_id!=plan['source_dataset_id']:raise ValueError('Reserved source bytes changed; pending research cannot run')
            from .cpu_pool import guard_previous_workers
            guard_previous_workers(self.workflows.batches)
            stages=self.stages(campaign);done=0;progress(done,len(stages))
            for stage in stages:
                if cancelled():
                    with self.db() as db:self.event(db,campaign,stage['id'],'queue_paused')
                    return
                if stage['state'] not in ('completed','completed_with_failures','rejected','abandoned'):
                    self._run_stage(stage['id'],cancelled=cancelled,progress=lambda *_:None)
                    current=self.stage(stage['id'])
                    if current['state'] in ('waiting','paused'):return
                    if current['state']=='needs_attention':
                        extraction=json.loads(current['request'])['extraction_id'];native=self.workflows.extractions.jobs(extraction)
                        if any(j['status'] not in ('completed','cached','failed','cancelled') for j in native):return
                done+=1;progress(done,len(stages))
            with self.db() as db:self.event(db,campaign,None,'discovery_queue_finished','Review failed/abandoned cases explicitly before finalist freeze; final remains unopened')
    def abandon(self,stage,declaration):
        with BatchStore(self.path,self.path).runner_lock():
            row=self.stage(stage);self._plan(row['campaign']);note(declaration)
            from .cpu_pool import guard_previous_workers
            guard_previous_workers(self.workflows.batches)
            self._state(stage,'abandoned',declaration+'; native attempts retained, not cancelled')
    def freeze_final(self,campaign,selected_cases,horizons,spec,*,group='Long',primary_metrics=('lift_up_pp','mean_excess_return_pct'),target='close',target_policy=TargetPolicy(),declaration,exclusion_reason='Not shortlisted for frozen final family'):
        with BatchStore(self.path,self.path).runner_lock():
            record,plan=self._plan(campaign,reserved=False);selected=list(selected_cases);note(declaration);note(exclusion_reason)
            if not 1<=len(selected)<=16 or len(set(selected))!=len(selected) or any(type(i) is not int or i<0 for i in selected):raise ValueError('Select 1-16 unique finalist case ordinals')
            stages=self.stages(campaign)
            if not stages or any(s['state'] not in ('completed','completed_with_failures','rejected','abandoned') for s in stages):raise ValueError('Complete or explicitly abandon every registered stage before freezing')
            cases=[self.case(campaign,i) for i in selected]
            intent={'selected_cases':selected,'horizons':list(horizons),'specification':spec.to_dict(),'group':group,'primary_metrics':list(primary_metrics),'target':target,'target_policy':target_policy.to_dict(),'declaration':declaration,'exclusion_reason':exclusion_reason}
            encoded=canonical_json(intent).decode();sha=digest(encoded.encode())
            with self.db() as db:
                previous=db.execute('SELECT * FROM finals WHERE campaign=?',(campaign,)).fetchone()
                if previous and previous['sha256']!=sha:raise ValueError('Finalist freeze intent is immutable; cannot change selections/settings')
            entry=self.validation.detail(record['validation_id'])
            if entry['status']!='reserved':
                context=(entry['frozen'] or {}).get('research_context',{})
                if context.get('campaign_id')==campaign and context.get('freeze_intent_sha256')==sha:return entry['frozen']
                raise ValueError('Reservation already frozen/consumed by a different family')
            finalists=[]
            for ordinal,case in zip(selected,cases):
                job=case['job'];settings=json.loads(job['spec']) if job else {}
                if case['stage']['state'] not in ('completed','completed_with_failures') or not job or job['status'] not in ('completed','cached'):raise ValueError('A finalist must be a completed/cached case from a completed stage')
                if settings['target']!=target or settings['neutral_mode']!=target_policy.neutral_mode or target_policy.neutral_threshold_pct!=0:raise ValueError('Final target/neutral settings must match the selected discovery cases')
                path=Path(settings['path']);self._grid(plan,path);data=open_research_bundle(path,self.validation.path,reason='stage finalist preparation')
                rule=settings.get('rule');feature=FeatureDefinition.from_dict(rule['feature']) if rule and group=='Feature only' else None
                signal=SignalDefinition.from_dict(rule['signal']) if rule and group!='Feature only' else None
                finalists.append(ComparisonSelection(data,f'Case {ordinal}',settings['buffer_column'],feature,signal,'All eligible' if group=='Feature only' else group,str(path)))
            from .statistics import NULLS
            if not horizons or any(type(h) is not int or h<=0 for h in horizons) or len(set(horizons))!=len(horizons):raise ValueError('Freeze unique positive actual-bar horizons')
            if not primary_metrics or len(set(primary_metrics))!=len(primary_metrics) or set(primary_metrics)-set(NULLS):raise ValueError('Freeze supported unique primary HAC metrics')
            if len({s.selection_id for s in finalists})!=len(finalists):raise ValueError('Select one case per distinct finalist; declare its horizons in the frozen settings')
            with self.db() as db:
                if not previous:db.execute('INSERT INTO finals VALUES(?,?,?)',(campaign,encoded,sha));self.event(db,campaign,None,'final_freeze_intent',sha)
            lineage={'stages':stages,'decisions':[],'final_decisions':[]}
            with self.db() as db:
                for s in stages:lineage['decisions'].extend(dict(r) for r in db.execute('SELECT * FROM decisions WHERE stage_id=? ORDER BY case_ordinal',(s['id'],)))
                for r in db.execute('SELECT ordinal FROM cases WHERE campaign=? ORDER BY ordinal',(campaign,)):
                    chosen=r['ordinal'] in selected;lineage['final_decisions'].append({'case':r['ordinal'],'selected':chosen,'reason':'@final.declaration' if chosen else '@final.exclusion_reason'})
            context={'schema_version':1,'campaign_id':campaign,'registry':str(self.path.resolve()),'freeze_intent_sha256':sha,'lineage_sha256':digest(canonical_json(lineage)),
                'stage_count':len(stages),'planned_search_jobs':sum(json.loads(s['request'])['estimated_jobs'] for s in stages),'selected_cases':selected,'declaration':declaration,
                'limitations':'Correction covers the frozen final family, not repeated discovery searches or other campaigns. Single native cohort; no economic pass threshold inferred.'}
            family=freeze_family(self.validation,record['validation_id'],finalists,horizons,spec,primary_metrics=primary_metrics,target=target,target_policy=target_policy,research_context=context)
            with self.db() as db:self.event(db,campaign,None,'final_frozen',self.validation.detail(record['validation_id'])['frozen_sha256'])
            return self.validation.detail(record['validation_id'])['frozen']
