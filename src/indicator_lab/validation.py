"""Persistent exposure ledger and frozen, one-opening research holdouts."""
from contextlib import contextmanager
from datetime import datetime,timezone
import json
from pathlib import Path
import sqlite3
import uuid

import numpy as np
import pandas as pd

from .domain import canonical_json,digest


DEFAULT_LOCKS=Path('data/research_locks.sqlite3')
ACTIVE=('reserved','frozen','opened','completed','failed')


def now():return datetime.now(timezone.utc).isoformat()


def default_locks():
    import os
    return Path(os.environ.get('INDICATOR_LAB_RESEARCH_LOCKS',str(DEFAULT_LOCKS)))


def workspace_locks(root,selected=None):
    """Never bypass an existing workspace ledger when selecting another one."""
    local=Path(root)/'research_locks.sqlite3'
    target=Path(selected) if selected is not None else local
    if local.exists() and local.resolve()!=target.resolve():
        raise ValueError('Workspace has a different protection ledger; merge its exposure history before switching')
    return target


def market(dataset):
    # Timeframe/configuration/dataset IDs cannot make the same market period fresh.
    return {key:dataset.manifest[key] for key in ('source_id','symbol','synthetic')}


def market_id(dataset):return digest(canonical_json(market(dataset)))


def span(dataset):
    if not len(dataset.bars):raise ValueError('Research exposure requires a nonempty dataset')
    return int(dataset.bars.bar_open_timestamp.iloc[0]),int(dataset.bars.decision_timestamp.iloc[-1])


class ValidationStore:
    def __init__(self,path=DEFAULT_LOCKS):self.path=Path(path)

    @contextmanager
    def transaction(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        db=sqlite3.connect(self.path,timeout=10);db.row_factory=sqlite3.Row
        try:
            version=db.execute('PRAGMA user_version').fetchone()[0]
            if version not in (0,1,2):raise ValueError('Unsupported validation-store schema')
            if version==0:
                db.executescript('''
                    CREATE TABLE IF NOT EXISTS exposure (
                        exposure_id INTEGER PRIMARY KEY, market_id TEXT NOT NULL, clock TEXT NOT NULL,
                        start INTEGER NOT NULL, stop INTEGER NOT NULL, dataset_id TEXT NOT NULL,
                        reason TEXT NOT NULL, created_at TEXT NOT NULL);
                    CREATE INDEX IF NOT EXISTS exposure_market ON exposure(market_id,start,stop);
                    CREATE TABLE IF NOT EXISTS validation_plans (
                        plan_id TEXT PRIMARY KEY, market_id TEXT NOT NULL, clock TEXT NOT NULL,
                        protected_start INTEGER NOT NULL, protected_stop INTEGER NOT NULL,
                        status TEXT NOT NULL, created_at TEXT NOT NULL, plan_json TEXT NOT NULL,
                        frozen_json TEXT, frozen_sha256 TEXT, opened_at TEXT, completed_at TEXT,
                        result_path TEXT, error TEXT);
                    CREATE TABLE IF NOT EXISTS validation_events (
                        event_id INTEGER PRIMARY KEY, plan_id TEXT, created_at TEXT NOT NULL,
                        event TEXT NOT NULL, details_json TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS validation_meta (name TEXT PRIMARY KEY,value TEXT NOT NULL);
                    PRAGMA user_version=1;
                ''')
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback();raise
        finally:db.close()

    @staticmethod
    def _event(db,plan_id,event,details):
        db.execute('INSERT INTO validation_events(plan_id,created_at,event,details_json) VALUES(?,?,?,?)',
            (plan_id,now(),event,canonical_json(details).decode()))

    @staticmethod
    def _clock_guard(rows,clock):
        if any(row['clock']!=clock for row in rows):
            raise ValueError('This market has exposure/reservations under another clock declaration; verify a common mapping before claiming fresh data')

    def declare_related_market(self,left,right,*,declaration):
        from .market_aliases import alias_record,add_alias
        name,raw=alias_record(left,right,declaration)
        with self.transaction() as db:
            added=add_alias(db,name,raw)
            if added:self._event(db,None,'related_market_declared',json.loads(raw))
        return {'record':name,'added':added,'policy':'incomparable_clock_conservative_all_periods'}

    def related_market_declarations(self):
        from .market_aliases import records
        with self.transaction() as db:
            return [{'record':name,**json.loads(raw)} for name,raw in records(db)]

    def _guard_market_clock(self,db,identity,clock,*,include_exposure):
        from .market_aliases import guard_related
        guard_related(db,identity,include_exposure=include_exposure)
        # Numeric intervals under different clock coordinates cannot be
        # compared safely, even when their raw ranges look disjoint.
        other=db.execute("SELECT clock FROM validation_plans WHERE market_id=? AND clock<>? AND status IN ('reserved','frozen','opened','completed','failed') LIMIT 1",(identity,clock)).fetchall()
        self._clock_guard(other,clock)
        if include_exposure:
            other=db.execute('SELECT clock FROM exposure WHERE market_id=? AND clock<>? LIMIT 1',(identity,clock)).fetchall()
            self._clock_guard(other,clock)

    def _protected(self,db,dataset):
        self._guard_market_clock(db,market_id(dataset),dataset.manifest['clock_semantics'],include_exposure=False)
        start,stop=span(dataset)
        rows=db.execute("SELECT * FROM validation_plans WHERE market_id=? AND status IN ('reserved','frozen','opened','completed','failed') AND protected_start<? AND protected_stop>?",
            (market_id(dataset),stop,start)).fetchall()
        self._clock_guard(rows,dataset.manifest['clock_semantics']);return rows

    @staticmethod
    def _expose(db,dataset,reason):
        start,stop=span(dataset)
        db.execute('INSERT INTO exposure(market_id,clock,start,stop,dataset_id,reason,created_at) VALUES(?,?,?,?,?,?,?)',
            (market_id(dataset),dataset.manifest['clock_semantics'],start,stop,dataset.dataset_id,reason,now()))

    def observe(self,dataset,reason='research display'):
        with self.transaction() as db:
            if self._protected(db,dataset):raise ValueError('Protected final period cannot be displayed. Open the safe research prefix or complete/release its frozen plan first.')
            self._expose(db,dataset,reason)

    def research_view(self,dataset,path=None,reason='research display'):
        """Commit observation before returning any visible values; trim a prefix only."""
        from .storage import Dataset
        with self.transaction() as db:
            protected=self._protected(db,dataset)
            if not protected:
                self._expose(db,dataset,reason);return dataset
            cutoff=min(row['protected_start'] for row in protected)
            frame=dataset.bars.loc[dataset.bars.decision_timestamp.le(cutoff)].copy().reset_index(drop=True)
            if not len(frame):raise ValueError('Every row is protected by a final holdout; no exploratory values are available')
            if dataset.manifest.get('dataset_format')=='causal_alignment':
                raise ValueError('Protected aligned datasets need a validated source-exposure adapter; use native datasets for this locked-validation increment')
            access={'raw_dataset_id':dataset.dataset_id,'raw_path':str(Path(path).resolve()) if path else None,
                'raw_data_sha256':dataset.manifest['data_sha256'],'protected_plan_ids':[row['plan_id'] for row in protected],
                'cutoff_source_timestamp':cutoff,'hidden_rows':len(dataset.bars)-len(frame)}
            manifest={**dataset.manifest,'dataset_format':'research_prefix_view','research_access':access,
                'row_count':len(frame),'warmup_rows':min(dataset.manifest['warmup_rows'],len(frame))}
            manifest['provenance']={key:value for key,value in dataset.manifest['provenance'].items() if key in
                ('terminal_id','terminal_build','bridge_version','buffer_alignment','utc_mapping_verified','requested_start','requested_stop')}
            manifest['provenance']['research_scope']='Protected prefix only; full-period derived diagnostics withheld'
            manifest['data_sha256']=digest(frame.to_csv(index=False,float_format='%.17g',na_rep='NA').encode())
            diagnostics={'rows':len(frame),'warmup_rows':int(frame.is_warmup.sum()),'buffer_columns':dataset.buffer_columns,
                'synthetic':manifest['synthetic'],'clock_semantics':manifest['clock_semantics'],
                'utc_mapping_verified':False,'protected_holdout_hidden_rows':access['hidden_rows'],
                'missing_buffer_rows':int(frame[dataset.buffer_columns[0]].isna().sum()),
                'constant_buffer':bool(frame[dataset.buffer_columns[0]].nunique(dropna=True)<=1),
                'per_buffer':{key:{'missing_rows':int(frame[key].isna().sum()),'constant':bool(frame[key].nunique(dropna=True)<=1)} for key in dataset.buffer_columns},
                'range_coverage':'Restricted research prefix; final-period values and full-period diagnostics withheld'}
            view=Dataset(frame,manifest,diagnostics,digest(canonical_json({'raw':dataset.dataset_id,'access':access})))
            self._expose(db,view,reason+' (protected prefix)');return view

    def reserve(self,dataset,path,discovery_end,validation_end,research_end,*,declaration):
        project=Path(__file__).resolve().parents[2]
        if self.path.resolve().parent==project/'data':self.seed_legacy(project)
        if not isinstance(declaration,str) or not declaration.strip():raise ValueError('An explicit freshness declaration is required; tracking cannot know outside inspection')
        if dataset.manifest.get('dataset_format') in ('causal_alignment','research_prefix_view'):
            raise ValueError('Reserve a complete native source bundle before displaying it')
        dates=dataset.bars.decision_timestamp.to_numpy();ends=[]
        for value in (discovery_end,validation_end,research_end):
            if type(value) is not int or value<=0:raise ValueError('Split bounds require integer source-clock timestamps')
            if value>int(dates[-1]):raise ValueError('Split exceeds the verified source coverage; choose an available source-clock boundary')
            index=int(np.searchsorted(dates,value,side='right')-1)
            if index<0:raise ValueError('Split precedes source coverage')
            ends.append(index)
        discovery,validation,stop=ends
        if not 0<=discovery<validation<stop<len(dates):raise ValueError('Require nonempty chronological discovery, validation and final periods')
        first=int(dataset.bars.bar_open_timestamp.iloc[validation+1]);last=int(dates[stop]);plan_id=uuid.uuid4().hex
        plan={'schema_version':1,'plan_id':plan_id,'source_path':str(Path(path).resolve()),'source_dataset_id':dataset.dataset_id,
            'source_first_open':int(dataset.bars.bar_open_timestamp.iloc[0]),
            'requested_split':{'discovery_end':discovery_end,'validation_end':validation_end,'research_end':research_end},
            'market':market(dataset),'clock_semantics':dataset.manifest['clock_semantics'],'timeframe':dataset.manifest['timeframe'],
            'source_manifest':dataset.manifest,'split':{'discovery_end':int(dates[discovery]),'validation_end':int(dates[validation]),
                'research_end':last,'holdout_first_decision':int(dates[validation+1]),'protected_start':first,'protected_stop':last,
                'discovery_rows':discovery+1,'validation_rows':validation-discovery,'holdout_rows':stop-validation},
            'freshness_declaration':declaration.strip(),'synthetic':dataset.manifest['synthetic'],
            'protection':'Half-open source-clock bar-data intervals; same feed/symbol across dataset/config/timeframe IDs. External inspection and correlated other markets cannot be attested by software.'}
        with self.transaction() as db:
            self._guard_market_clock(db,market_id(dataset),plan['clock_semantics'],include_exposure=True)
            rows=db.execute('SELECT * FROM exposure WHERE market_id=? AND start<? AND stop>?',(market_id(dataset),last,first)).fetchall()
            self._clock_guard(rows,plan['clock_semantics'])
            if rows:raise ValueError('Final period was already exposed in this workspace; choose fresh independent data instead of relabelling it a holdout')
            if self._protected(db,dataset):raise ValueError('This source overlaps another protected plan; resolve it before reserving another family')
            db.execute('INSERT INTO validation_plans(plan_id,market_id,clock,protected_start,protected_stop,status,created_at,plan_json) VALUES(?,?,?,?,?,?,?,?)',
                (plan_id,market_id(dataset),plan['clock_semantics'],first,last,'reserved',now(),canonical_json(plan).decode()))
            self._event(db,plan_id,'reserved',plan['split'])
        return plan_id

    def seed_legacy(self,project):
        """Conservatively mark retained project exports/native jobs as previously used."""
        from .storage import Dataset
        project=Path(project).resolve()
        with self.transaction() as db:
            if db.execute("SELECT 1 FROM validation_meta WHERE name='legacy_seed'").fetchone():return
        roots=[project/'artifacts',project/'data'];terminal=None
        for parent in project.parents:
            if parent.name=='MQL5':terminal=parent;break
        if terminal:roots.append(terminal/'Files/IndicatorLab/v1/jobs')
        files=[]
        for root in roots:
            if root.is_dir():
                files.extend(root.rglob('source.json'));files.extend(root.rglob('manifest.json'))
        if len(files)>5000:raise ValueError('Legacy archive exceeds the bounded migration budget; review its exposure history before reserving a final period')
        observed=[];issues=[]
        for file in files:
            try:
                if file.is_symlink() or file.stat().st_size>8*1024*1024:continue
                document=json.loads(file.read_text(encoding='utf-8'));manifest=document.get('manifest',document)
                if not isinstance(manifest,dict) or not {'source_id','symbol','synthetic','clock_semantics'}.issubset(manifest):continue
                if (file.parent/'bars.parquet').is_file():frame=pd.read_parquet(file.parent/'bars.parquet',columns=['bar_open_timestamp','decision_timestamp'])
                elif (file.parent/'data.csv').is_file() and (file.parent/'COMPLETE').is_file():frame=pd.read_csv(file.parent/'data.csv',usecols=['bar_open_timestamp','decision_timestamp'])
                else:continue
                if frame.empty or not np.isfinite(frame.to_numpy()).all():continue
                observed.append(Dataset(frame,manifest,{},document.get('dataset_id',digest(str(file).encode()))))
            except (ValueError,OSError,KeyError) as error:issues.append({'path':str(file),'error':str(error)})
        with self.transaction() as db:
            if db.execute("SELECT 1 FROM validation_meta WHERE name='legacy_seed'").fetchone():return
            for data in observed:self._expose(db,data,'legacy retained project export/native job; conservatively treated as inspected')
            report={'created_at':now(),'sources_marked':len(observed),'unreadable_entries':issues,
                'scope':'Conservative retained project/terminal evidence only; outside inspection still requires an explicit declaration'}
            db.execute('INSERT INTO validation_meta VALUES(?,?)',('legacy_seed',canonical_json(report).decode()))

    def detail(self,plan_id):
        with self.transaction() as db:
            row=db.execute('SELECT * FROM validation_plans WHERE plan_id=?',(plan_id,)).fetchone()
            if row is None:raise ValueError('Unknown validation plan')
            return {**dict(row),'plan':json.loads(row['plan_json']),'frozen':json.loads(row['frozen_json']) if row['frozen_json'] else None}

    def recent(self):
        with self.transaction() as db:return [dict(row) for row in db.execute('SELECT plan_id,status,created_at,opened_at,error FROM validation_plans ORDER BY created_at DESC')]

    def freeze(self,plan_id,family):
        document=canonical_json(family)
        with self.transaction() as db:
            row=db.execute('SELECT status FROM validation_plans WHERE plan_id=?',(plan_id,)).fetchone()
            if row is None or row['status']!='reserved':raise ValueError('Only a reserved plan can freeze its family; frozen settings are immutable')
            linked=db.execute("SELECT details_json FROM validation_events WHERE plan_id=? AND event='research_campaign' ORDER BY event_id DESC LIMIT 1",(plan_id,)).fetchone()
            if linked and (family.get('research_context') or {}).get('campaign_id')!=json.loads(linked[0])['campaign_id']:raise ValueError('Freeze this linked family through Research stages so selection lineage is retained')
            db.execute('UPDATE validation_plans SET status=?,frozen_json=?,frozen_sha256=? WHERE plan_id=?',('frozen',document.decode(),digest(document),plan_id))
            self._event(db,plan_id,'frozen',{'sha256':digest(document),'planned_tests':len(family['tests'])})

    def link_research(self,plan_id,campaign_id,registry):
        value={'campaign_id':campaign_id,'registry':str(Path(registry).resolve())}
        with self.transaction() as db:
            linked=db.execute("SELECT details_json FROM validation_events WHERE plan_id=? AND event='research_campaign' ORDER BY event_id DESC LIMIT 1",(plan_id,)).fetchone()
            if linked:
                if json.loads(linked[0])!=value:raise ValueError('Reservation already belongs to another research campaign')
                return
            row=db.execute('SELECT status FROM validation_plans WHERE plan_id=?',(plan_id,)).fetchone()
            if row is None or row['status']!='reserved':raise ValueError('Link a reserved unopened final period before research')
            self._event(db,plan_id,'research_campaign',value)

    def open_final(self,plan_id):
        with self.transaction() as db:
            row=db.execute('SELECT * FROM validation_plans WHERE plan_id=?',(plan_id,)).fetchone()
            if row is None or row['status']!='frozen':raise ValueError('Final holdout can open once, only for its frozen family')
            if digest(row['frozen_json'].encode())!=row['frozen_sha256']:raise ValueError('Frozen family integrity check failed')
            plan=json.loads(row['plan_json']);family=json.loads(row['frozen_json'])
            if digest(canonical_json(plan))!=family['plan_sha256']:raise ValueError('Reserved split/plan integrity check failed')
            self._guard_market_clock(db,row['market_id'],row['clock'],include_exposure=True)
            exposed=db.execute('SELECT * FROM exposure WHERE market_id=? AND start<? AND stop>?',
                (row['market_id'],row['protected_stop'],row['protected_start'])).fetchall()
            if exposed:raise ValueError('Final period was exposed after reservation; it cannot be opened as fresh validation')
            # Opening consumes the period before any outcome preparation, including failure/cancel/crash.
            db.execute('UPDATE validation_plans SET status=?,opened_at=? WHERE plan_id=?',('opened',now(),plan_id))
            db.execute('INSERT INTO exposure(market_id,clock,start,stop,dataset_id,reason,created_at) VALUES(?,?,?,?,?,?,?)',
                (row['market_id'],row['clock'],family.get('input_exposure_start',plan['source_first_open']),
                    row['protected_stop'],plan['source_dataset_id'],'one-time frozen final opening',now()))
            self._event(db,plan_id,'opened',{'frozen_sha256':row['frozen_sha256']})
            return plan,family

    def finish(self,plan_id,*,result_path=None,error=None):
        with self.transaction() as db:
            row=db.execute('SELECT status FROM validation_plans WHERE plan_id=?',(plan_id,)).fetchone()
            if row is None or row['status']!='opened':raise ValueError('Only the one opened evaluation can finish')
            status='failed' if error else 'completed'
            db.execute('UPDATE validation_plans SET status=?,completed_at=?,result_path=?,error=? WHERE plan_id=?',
                (status,now(),str(result_path) if result_path else None,error,plan_id))
            self._event(db,plan_id,status,{'result_path':str(result_path) if result_path else None,'error':error})

    def release(self,plan_id,*,declaration):
        if not isinstance(declaration,str) or not declaration.strip():raise ValueError('Declare this period consumed before exploratory release')
        with self.transaction() as db:
            row=db.execute('SELECT * FROM validation_plans WHERE plan_id=?',(plan_id,)).fetchone()
            if row is None or row['status']=='released':raise ValueError('Plan is missing or already released')
            if row['status']=='opened':raise ValueError('Do not release while the one-time evaluation may still be running')
            plan=json.loads(row['plan_json'])
            db.execute('INSERT INTO exposure(market_id,clock,start,stop,dataset_id,reason,created_at) VALUES(?,?,?,?,?,?,?)',
                (row['market_id'],row['clock'],row['protected_start'],row['protected_stop'],plan['source_dataset_id'],'explicitly consumed: '+declaration,now()))
            db.execute('UPDATE validation_plans SET status=? WHERE plan_id=?',('released',plan_id))
            self._event(db,plan_id,'released',{'declaration':declaration})


def open_research_bundle(path,locks=None,*,reason='research display',loader=None):
    from .storage import load_bundle
    return ValidationStore(locks if locks is not None else default_locks()).research_view((loader or load_bundle)(Path(path)),path,reason)


def freeze_family(store,plan_id,selections,horizons,spec,*,primary_metrics=('lift_up_pp','mean_excess_return_pct'),target='close',target_policy=None,research_context=None):
    from .storage import load_bundle
    from .statistics import ReliabilitySpec,NULLS
    from .targets import TargetPolicy
    plan=store.detail(plan_id)['plan'];source=load_bundle(Path(plan['source_path']))
    if source.dataset_id!=plan['source_dataset_id']:raise ValueError('Reserved source changed; cannot freeze a different dataset')
    if not isinstance(spec,ReliabilitySpec):raise ValueError('Declare immutable reliability settings')
    target_policy=target_policy or TargetPolicy()
    if target not in ('close','body') or not isinstance(target_policy,TargetPolicy):raise ValueError('Declare the target and neutral policy')
    if (not horizons or len(set(horizons))!=len(horizons) or any(type(h) is not int or h<=0 for h in horizons)):
        raise ValueError('Freeze unique positive actual-bar horizons')
    if not primary_metrics or len(set(primary_metrics))!=len(primary_metrics) or set(primary_metrics)-set(NULLS):raise ValueError('Freeze supported unique primary HAC metrics')
    if not 1<=len(selections)<=16:raise ValueError('Freeze 1-16 individual finalists')
    stop=plan['split']['research_end'];source_grid=source.bars.loc[source.bars.decision_timestamp.le(stop),['bar_open_timestamp','decision_timestamp','open','high','low','close']].reset_index(drop=True)
    candidates=[];exposure_start=plan['source_first_open']
    for selection in selections:
        if not selection.source_path:raise ValueError('Finalist needs its retained complete native bundle path')
        path=Path(selection.source_path).resolve();data=load_bundle(path)
        exposure_start=min(exposure_start,int(data.bars.bar_open_timestamp.iloc[0]))
        expected=selection.dataset.manifest.get('research_access',{}).get('raw_dataset_id',selection.dataset.dataset_id)
        if data.dataset_id!=expected or data.configuration_id!=selection.dataset.configuration_id:raise ValueError('Finalist source no longer matches its pinned snapshot')
        if market(data)!=plan['market'] or data.manifest['clock_semantics']!=plan['clock_semantics'] or data.manifest['timeframe']!=plan['timeframe']:
            raise ValueError('This locked-validation increment requires one feed/symbol/timeframe/source-clock cohort')
        if data.manifest.get('dataset_format')=='causal_alignment':raise ValueError('Locked alignment requires the source-exposure adapter')
        grid=data.bars.loc[data.bars.decision_timestamp.between(int(source_grid.decision_timestamp.iloc[0]),stop),source_grid.columns].reset_index(drop=True)
        if not grid.equals(source_grid):raise ValueError('Finalists must cover the reserved native bar grid with identical OHLC; re-extract matching coverage')
        definition={'source_path':str(path),'dataset_id':data.dataset_id,'configuration_id':data.configuration_id,
            'label':selection.label,'buffer_column':selection.buffer_column,'group':selection.group,
            'feature':selection.feature.to_dict() if selection.feature else None,'signal':selection.signal.to_dict() if selection.signal else None}
        definition['candidate_id']=digest(canonical_json({key:value for key,value in definition.items() if key not in ('label','source_path')}))
        candidates.append(definition)
    if len({c['candidate_id'] for c in candidates})!=len(candidates):raise ValueError('Freeze distinct finalists, not duplicate aliases')
    tests=[{'candidate_id':candidate['candidate_id'],'horizon':h,'metric':metric,'null':NULLS[metric]}
        for candidate in candidates for h in horizons for metric in primary_metrics]
    family={'schema_version':1,'engine':'frozen-validation.v1','plan_id':plan_id,'candidates':candidates,'horizons':list(horizons),
        'plan_sha256':digest(canonical_json(plan)),'split':dict(plan['split']),
        'target':target,'target_policy':target_policy.to_dict(),'specification':spec.to_dict(),'primary_metrics':list(primary_metrics),'tests':tests,
        'input_exposure_start':exposure_start,
        'sample_policy':'Common matched native availability across every finalist, before applying each declared condition',
        'selection_policy':'Discovery/validation may be explored before freezing; all declared finalist/horizon/primary-metric tests are pooled for the single final opening',
        'practical_effect_policy':'No economic acceptance threshold or universal pass score inferred; power/MDE and execution costs remain separate requirements'}
    if research_context is not None:
        if not isinstance(research_context,dict) or len(canonical_json(research_context))>1024**2:raise ValueError('Research lineage must be a bounded JSON object')
        family['research_context']=research_context
    store.freeze(plan_id,family);return family


def prepare_frozen_samples(plan,family,*,cancelled=lambda:False):
    from .storage import load_bundle,Dataset
    from .features import FeatureDefinition,ExpressionEngine
    from .signals import SignalDefinition,evaluate_signals
    from .statistics import InferenceSample
    from .targets import TargetPolicy,research_targets
    raw=[];frames=[];definitions=[];split=plan['split'];cohort={**plan['market'],'timeframe':plan['timeframe'],'clock_semantics':plan['clock_semantics']}
    if load_bundle(Path(plan['source_path'])).dataset_id!=plan['source_dataset_id']:raise ValueError('Reserved source changed after freezing')
    grid=None
    for candidate in family['candidates']:
        if cancelled():raise RuntimeError('Frozen evaluation cancelled; final period remains consumed')
        data=load_bundle(Path(candidate['source_path']))
        if data.dataset_id!=candidate['dataset_id'] or data.configuration_id!=candidate['configuration_id']:
            raise ValueError('Frozen finalist source changed; final period remains consumed')
        capped=Dataset(data.bars.loc[data.bars.decision_timestamp.le(split['research_end'])].copy().reset_index(drop=True),
            data.manifest,data.diagnostics,data.dataset_id)
        bars=capped.feature_frame();condition=pd.Series(True,index=bars.index);feature=pd.Series(np.nan,index=bars.index)
        if candidate['signal'] is not None:
            signal=SignalDefinition.from_dict(candidate['signal']);dummy=FeatureDefinition.from_expression(data.configuration_id,{'op':'column','name':candidate['buffer_column']})
            trace,_=evaluate_signals(capped,dummy,signal,cancelled=cancelled);known=trace.signal_eligible&~bars.is_warmup
            condition={'All eligible':condition,'Long':trace.signal_action.eq(1),'Short':trace.signal_action.eq(-1),
                'Neutral':trace.signal_action.eq(0)&~trace.signal_ambiguous,'Ambiguous':trace.signal_ambiguous}[candidate['group']]
        else:
            feature=ExpressionEngine(bars,cancelled=cancelled).evaluate(json.loads(FeatureDefinition.from_dict(candidate['feature']).expression_json)) if candidate['feature'] else bars[candidate['buffer_column']]
            known=np.isfinite(feature)&~bars.is_warmup
        targets=research_targets(bars,family['horizons'],TargetPolicy(**family['target_policy']),cancelled=cancelled)
        inside=bars.decision_timestamp.between(split['holdout_first_decision'],split['research_end'])
        current=bars.loc[inside,'decision_timestamp'].to_numpy(dtype=np.int64)
        if grid is None:grid=current
        elif not np.array_equal(grid,current):raise ValueError('Frozen finalist timelines changed; cannot silently change the matched sample')
        for h in family['horizons']:
            outcome=targets[f'return_pct_h{h}' if family['target']=='close' else f'future_body_pct_h{h}'];direction=targets[f"{family['target']}_direction_h{h}"]
            endpoint=bars.decision_timestamp.shift(-min(h,len(bars)))
            eligible=known&outcome.notna()&direction.notna()&endpoint.le(split['research_end'])
            frames.append(pd.DataFrame({'decision_timestamp':bars.decision_timestamp,'outcome':outcome,'direction':direction,'feature':feature,
                'eligible':eligible.astype(bool),'condition':condition.fillna(False).astype(bool)}).loc[inside].reset_index(drop=True))
            definitions.append({'candidate_id':candidate['candidate_id'],'dataset_id':data.dataset_id,'configuration_id':data.configuration_id,
                'cohort_id':digest(canonical_json(cohort)),'horizon':h,'condition_group':candidate['group'],
                'group':f"{candidate['label']} [{candidate['candidate_id'][:8]}] | {candidate['group']}",'plan_id':plan['plan_id'],
                'target':family['target'],'target_policy':family['target_policy']})
        raw.append(data)
    for h in family['horizons']:
        members=[i for i,definition in enumerate(definitions) if definition['horizon']==h]
        common=np.logical_and.reduce([frames[i].eligible.to_numpy() for i in members])
        for i in members:frames[i]['eligible']=common
    return [InferenceSample.from_frame(frame,definition) for frame,definition in zip(frames,definitions)],raw,cohort


def evaluate_frozen(store,plan_id,*,cancelled=lambda:False,progress=lambda done,total:None):
    """The opening is permanent even when loading, estimation or persistence fails."""
    from .statistics import ReliabilitySpec,analyse_samples,adjust_family
    if (store.detail(plan_id)['frozen'] or {}).get('engine')!='frozen-validation.v1':raise ValueError('Use the evaluator matching the frozen family engine; final has not opened')
    plan,family=store.open_final(plan_id)
    try:
        samples,raw,cohort=prepare_frozen_samples(plan,family,cancelled=cancelled)
        settings=dict(family['specification']);settings['block_lengths']=tuple(settings['block_lengths']);spec=ReliabilitySpec(**settings)
        result=analyse_samples(samples,spec,cancelled=cancelled,progress=progress);table=result['summary'];ci=result['intervals']
        candidates={sample.sample_id:sample.definition['candidate_id'] for sample in samples};table['candidate_id']=table.sample_id.map(candidates)
        wanted={(test['candidate_id'],test['horizon'],test['metric']) for test in family['tests']}
        primary=table.apply(lambda row:(row.candidate_id,row.horizon,row.metric) in wanted,axis=1)
        if int(primary.sum())!=len(family['tests']):raise ValueError('Final results do not cover every frozen primary hypothesis')
        table['adjusted_p']=np.nan;table['inference_role']=np.where(primary,'frozen primary family','exploratory diagnostic')
        adjusted,counts=adjust_family(table.loc[primary,'raw_p'].tolist(),spec.correction,spec.alpha);table.loc[primary,'adjusted_p']=adjusted
        ci['adjusted_p']=np.nan
        for row in table.loc[primary].itertuples():ci.loc[ci.trial_id.eq(row.trial_id)&ci.method.str.startswith('HAC'),'adjusted_p']=row.adjusted_p
        result['metadata']['family']={**counts,'family_id':store.detail(plan_id)['frozen_sha256'],'tests':family['tests'],
            'scope':'One previously frozen finalist family on its single opened final period; diagnostic metrics are not retrospectively added to this family'}
        result['metadata']['definitions']['multiplicity']='Correction across every previously frozen finalist/horizon/primary metric; other computed metrics retain exploratory roles and no adjusted p-value'
        result['metadata']['definitions']['validation']='Protected final period opened once after family freeze; fixed causal features/rules, common availability and targets ending within the frozen research end'
        result['metadata'].update(engine='frozen-validation.v1',plan=plan,frozen_family=family,
            source={'cohort':cohort,'horizons':family['horizons'],'target':family['target'],'signals':{'frozen_candidates':list(candidates.values())}},
            preview_id=digest(canonical_json({'plan':plan_id,'family':result['metadata']['family']['family_id']})),
            limitations=['Freshness is limited to this workspace ledger plus the explicit outside-inspection declaration; correlated markets are not independent replications',
                'Single-cohort native fixed-feature/rule evaluation; no fitted-model walk-forward, power/MDE or economic acceptance claim',
                'Pointwise approximate HAC/bootstrap intervals retain the documented finite-sample coverage limitations'])
        result['input_bars']=pd.concat([data.bars.loc[data.bars.decision_timestamp.le(plan['split']['research_end'])].assign(source_dataset_id=data.dataset_id)
            for data in {data.dataset_id:data for data in raw}.values()],ignore_index=True)
        result['metadata']['input_sources']={data.dataset_id:{'manifest':data.manifest,
            'export_scope':'Numeric input rows stop at the frozen research end; later rows and full-period diagnostics withheld'} for data in raw}
        if cancelled():raise RuntimeError('Frozen evaluation cancelled; final period remains consumed')
        destination=store.path.parent/'validation_results'/plan_id
        persist_frozen(result,destination)
        store.finish(plan_id,result_path=destination);return result
    except Exception as error:
        store.finish(plan_id,error=str(error));raise


def persist_frozen(result,destination):
    import os
    destination=Path(destination);destination.parent.mkdir(parents=True,exist_ok=True)
    staging=destination.parent/(destination.name+'.'+uuid.uuid4().hex+'.tmp');staging.mkdir();names=[]
    for name in ('input_bars','samples','influences','draws','summary','intervals'):
        result[name].to_parquet(staging/(name+'.parquet'),index=False);names.append(name+'.parquet')
    (staging/'result.json').write_bytes(canonical_json(result['metadata']));names.append('result.json')
    (staging/'COMPLETE').write_bytes(canonical_json({'members':{name:digest((staging/name).read_bytes()) for name in names},
        'preview_id':result['metadata']['preview_id'],'family_id':result['metadata']['family']['family_id']}))
    if destination.exists():raise ValueError('A final result already exists; never overwrite it')
    os.replace(staging,destination)


def load_frozen_result(store,plan_id):
    entry=store.detail(plan_id)
    if entry['status']!='completed' or not entry['result_path']:raise ValueError('No completed one-time result; an interrupted opening is still consumed')
    folder=Path(entry['result_path']);marker=json.loads((folder/'COMPLETE').read_text(encoding='utf-8'))
    expected={name+'.parquet' for name in ('input_bars','samples','influences','draws','summary','intervals')}|{'result.json'}
    if set(marker['members'])!=expected or marker['family_id']!=entry['frozen_sha256']:raise ValueError('Final result manifest/frozen-family mismatch')
    for name,sha in marker['members'].items():
        file=folder/name
        if file.is_symlink() or digest(file.read_bytes())!=sha:raise ValueError('Final result checksum mismatch')
    return {**{name:pd.read_parquet(folder/(name+'.parquet')) for name in ('input_bars','samples','influences','draws','summary','intervals')},
        'metadata':json.loads((folder/'result.json').read_text(encoding='utf-8'))}
