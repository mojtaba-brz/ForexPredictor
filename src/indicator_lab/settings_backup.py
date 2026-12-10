"""Mergeable indicator settings backups; never touches research exposure ledgers."""
from __future__ import annotations

from dataclasses import asdict
import json
import ntpath
import os
from pathlib import Path
import posixpath

from .domain import canonical_json,digest
from .library import IndicatorDefinition,LibraryStore


TABLES={
    'definitions':('id','document'),
    'locations':('id','scope_id','root','relative_path','definition_id','enabled','favourite','observed','details'),
    'configurations':('id','definition_id','document'),
    'configuration_aliases':('alias','configuration_id'),
    'research_definitions':('kind','id','configuration_id','document'),
    'research_aliases':('kind','alias','configuration_id','definition_id'),
    'input_metadata':('id','definition_id','document'),
    'input_metadata_aliases':('alias','definition_id','metadata_id'),
}
ORDER={'definitions':'id','locations':'id','configurations':'id','configuration_aliases':'alias',
       'research_definitions':'kind,id','research_aliases':'kind,alias,configuration_id',
       'input_metadata':'id','input_metadata_aliases':'alias,definition_id'}
MAX_BYTES=64*1024*1024
MAX_ROWS=200000


def export_settings(store,destination,*,cancelled=lambda:False):
    if not isinstance(store,LibraryStore):raise ValueError('Select an indicator library')
    destination=Path(destination)
    with store.connect() as db:
        db.execute('BEGIN')
        payload={}
        for table,columns in TABLES.items():
            payload[table]=[]
            for row in db.execute('SELECT '+','.join(columns)+' FROM '+table+' ORDER BY '+ORDER[table]):
                if cancelled():raise RuntimeError('Settings backup cancelled')
                payload[table].append(list(row))
    if sum(map(len,payload.values()))>MAX_ROWS:raise ValueError('Settings exceed the backup row budget')
    raw=canonical_json(payload)
    document=canonical_json({'format':'indicator-lab-settings','version':1,'sha256':digest(raw),'settings':payload})
    if len(document)>MAX_BYTES:raise ValueError('Settings exceed the 64 MiB backup budget')
    if cancelled():raise RuntimeError('Settings backup cancelled')
    owned=False
    try:
        with destination.open('xb') as stream:
            owned=True;stream.write(document);stream.flush();os.fsync(stream.fileno())
    except BaseException:
        if owned:destination.unlink(missing_ok=True)
        raise
    return {'path':str(destination),'rows':sum(map(len,payload.values())),'sha256':digest(raw)}


def _alias(value):
    if not isinstance(value,str) or not value.strip() or value!=value.strip() or len(value)>128 or any(ord(c)<32 for c in value):
        raise ValueError('Invalid saved settings name')


def _validate(payload,cancelled=lambda:False):
    from .configurations import IndicatorConfiguration
    from .features import FeatureDefinition
    from .input_metadata import InputMetadata,ParameterPlan
    from .probing import BufferProfile
    from .signals import SignalDefinition
    if not isinstance(payload,dict) or set(payload)!=set(TABLES):raise ValueError('Invalid settings backup tables')
    if any(not isinstance(payload[t],list) for t in TABLES) or sum(map(len,payload.values()))>MAX_ROWS:
        raise ValueError('Settings backup exceeds the row budget')
    for table,columns in TABLES.items():
        if any(not isinstance(row,list) or len(row)!=len(columns) for row in payload[table]):raise ValueError('Invalid settings rows in '+table)
    definitions={}
    for key,raw in payload['definitions']:
        if cancelled():raise RuntimeError('Settings restore cancelled')
        try:
            value=IndicatorDefinition(**json.loads(raw));IndicatorConfiguration(value,())
        except (TypeError,ValueError,KeyError) as error:raise ValueError('Invalid indicator definition in backup') from error
        if value.definition_id!=key or canonical_json(asdict(value)).decode()!=raw or key in definitions:raise ValueError('Indicator definition identity mismatch')
        definitions[key]=value
    locations=set()
    for key,scope,root,path,definition,enabled,favourite,observed,details in payload['locations']:
        if cancelled():raise RuntimeError('Settings restore cancelled')
        value=definitions.get(definition)
        if (value is None or value.location_id!=key or value.scope_id!=scope or value.relative_path!=path
                or not isinstance(root,str) or not root or any(ord(c)<32 for c in root)
                or scope not in {digest(normalize(root).encode('utf-8')) for normalize in (os.path.normcase,ntpath.normcase,posixpath.normcase)}
                or any(type(v) is not int or v not in (0,1) for v in (enabled,favourite,observed)) or key in locations):
            raise ValueError('Invalid saved indicator location')
        try:detail=json.loads(details)
        except (TypeError,ValueError) as error:raise ValueError('Invalid saved indicator details') from error
        if (not isinstance(detail,dict) or detail.get('relative_path')!=path or detail.get('scope_id')!=scope
                or detail.get('definition_id')!=definition or detail.get('binary_sha256')!=value.binary_sha256):
            raise ValueError('Saved indicator details do not match its identity')
        locations.add(key)
    configs=set()
    for key,definition,raw in payload['configurations']:
        if cancelled():raise RuntimeError('Settings restore cancelled')
        try:value=IndicatorConfiguration.from_dict(json.loads(raw))
        except (TypeError,ValueError,KeyError) as error:raise ValueError('Invalid saved configuration') from error
        if value.configuration_id!=key or value.definition.definition_id!=definition or definition not in definitions or canonical_json(value.to_dict()).decode()!=raw or key in configs:
            raise ValueError('Saved configuration identity mismatch')
        if any(dependency.definition.definition_id not in definitions for dependency in getattr(value,'custom_configurations',())):
            raise ValueError('Saved configuration has an unknown custom source')
        configs.add(key)
    for alias,key in payload['configuration_aliases']:
        if cancelled():raise RuntimeError('Settings restore cancelled')
        _alias(alias)
        if key not in configs:raise ValueError('Configuration alias has no saved configuration')
    kinds={'feature':FeatureDefinition,'signal':SignalDefinition,'buffers':BufferProfile,'parameter_plan':ParameterPlan};research={}
    for kind,key,configuration,raw in payload['research_definitions']:
        if cancelled():raise RuntimeError('Settings restore cancelled')
        try:
            value=kinds[kind].from_dict(json.loads(raw));normalized=value.to_dict()
        except (KeyError,TypeError,ValueError) as error:raise ValueError('Invalid research settings') from error
        if digest(raw.encode())!=key or canonical_json(normalized).decode()!=raw or normalized['configuration_id']!=configuration or (kind,key) in research:
            raise ValueError('Research settings identity mismatch')
        research[(kind,key)]=configuration
    for kind,alias,configuration,key in payload['research_aliases']:
        if cancelled():raise RuntimeError('Settings restore cancelled')
        _alias(alias)
        if research.get((kind,key))!=configuration:raise ValueError('Research alias has no matching saved settings')
    metadata={}
    for key,definition,raw in payload['input_metadata']:
        if cancelled():raise RuntimeError('Settings restore cancelled')
        try:value=InputMetadata.from_dict(json.loads(raw))
        except (TypeError,ValueError,KeyError) as error:raise ValueError('Invalid indicator input metadata') from error
        if value.metadata_id!=key or value.definition.definition_id!=definition or definition not in definitions or canonical_json(value.to_dict()).decode()!=raw or key in metadata:
            raise ValueError('Input metadata identity mismatch')
        metadata[key]=definition
    for alias,definition,key in payload['input_metadata_aliases']:
        if cancelled():raise RuntimeError('Settings restore cancelled')
        _alias(alias)
        if definition not in definitions or metadata.get(key)!=definition:raise ValueError('Metadata alias has no matching saved metadata')


def _unique_alias(db,table,alias,scope,reference):
    where={'configuration_aliases':('alias=?',()),'research_aliases':('alias=? AND kind=? AND configuration_id=?',scope),
           'input_metadata_aliases':('alias=? AND definition_id=?',scope)}
    clause,rest=where[table];column={'configuration_aliases':'configuration_id','research_aliases':'definition_id','input_metadata_aliases':'metadata_id'}[table]
    for number in range(1,10001):
        suffix='' if number==1 else f' (restored {number})'
        candidate=alias[:128-len(suffix)]+suffix
        row=db.execute('SELECT '+column+' FROM '+table+' WHERE '+clause,(candidate,*rest)).fetchone()
        if row is None:return candidate,True
        if row[0]==reference:return candidate,False
    raise ValueError('Too many conflicting settings names')


def _rebind(db,payload,target_root,cancelled):
    """Rebind only unique, previously scanned exact-path and exact-binary matches."""
    from .configurations import IndicatorConfiguration
    from .input_metadata import InputMetadata,ParameterPlan
    from .library import confined_hash,is_link_or_reparse
    if target_root is None:return {},{}, {},{},0
    root_input=Path(target_root).absolute()
    try:root_stat=root_input.lstat()
    except FileNotFoundError:return {},{}, {},{},0
    if is_link_or_reparse(root_stat):raise ValueError('Selected indicator folder cannot be a link or reparse point')
    root_path=root_input.resolve(strict=True);root=os.path.normcase(str(root_path))
    candidates={}
    for location,location_root,scope,relative,key,raw in db.execute('SELECT l.id,l.root,l.scope_id,l.relative_path,l.definition_id,d.document FROM locations l JOIN definitions d ON d.id=l.definition_id WHERE l.observed=1'):
        if cancelled():raise RuntimeError('Settings restore cancelled')
        if os.path.normcase(str(Path(location_root).resolve()))!=root:continue
        definition=IndicatorDefinition(**json.loads(raw))
        if definition.definition_id!=key or definition.location_id!=location or definition.scope_id!=scope or definition.relative_path!=relative:
            raise ValueError('Selected library contains inconsistent indicator identities')
        candidates.setdefault((relative.casefold(),definition.binary_sha256),[]).append((location,definition))
    definitions={};verified={}
    for key,raw in payload['definitions']:
        if cancelled():raise RuntimeError('Settings restore cancelled')
        old=IndicatorDefinition(**json.loads(raw));matches=candidates.get((old.relative_path.casefold(),old.binary_sha256),[])
        valid=[]
        for location,definition in matches:
            if location not in verified:
                try:
                    relative=Path(definition.relative_path);parent=root_path
                    for part in relative.parts[:-1]:
                        parent=parent/part
                        if is_link_or_reparse(parent.lstat()):raise ValueError('Indicator parent is a link or reparse point')
                    verified[location]=confined_hash(root_path/relative,root_path,cancelled,256*1024*1024)[0]==definition.binary_sha256
                except (OSError,ValueError):verified[location]=False
            if verified[location]:valid.append((location,definition))
        if len(valid)==1:definitions[key]=valid[0]
    config_map={};new_configs={}
    for key,_,raw in payload['configurations']:
        if cancelled():raise RuntimeError('Settings restore cancelled')
        document=json.loads(raw)
        nodes=[node['definition'] for node in document['nodes'] if node['definition'] is not None] if document.get('schema_version')==2 else [document['definition']]
        old_ids=[IndicatorDefinition(**node).definition_id for node in nodes]
        if not old_ids or any(identifier not in definitions for identifier in old_ids):continue
        def replacement(node):return asdict(definitions[IndicatorDefinition(**node).definition_id][1])
        if document.get('schema_version')==2:
            for node in document['nodes']:
                if node['definition'] is not None:node['definition']=replacement(node['definition'])
        else:document['definition']=replacement(document['definition'])
        value=IndicatorConfiguration.from_dict(document);config_map[key]=value
        new_configs[value.configuration_id]=value
    metadata_map={};new_metadata={}
    for key,definition,raw in payload['input_metadata']:
        if cancelled():raise RuntimeError('Settings restore cancelled')
        if definition not in definitions:continue
        document=json.loads(raw);document['definition']=asdict(definitions[definition][1]);value=InputMetadata.from_dict(document)
        metadata_map[key]=value;new_metadata[value.metadata_id]=value
    research_map={};new_research={}
    for kind,key,configuration,raw in payload['research_definitions']:
        if cancelled():raise RuntimeError('Settings restore cancelled')
        if configuration not in config_map:continue
        value=config_map[configuration];document=json.loads(raw);document['configuration_id']=value.configuration_id
        if kind=='buffers':
            for buffer in document['buffers']:buffer['configuration_id']=value.configuration_id
        elif kind=='parameter_plan':
            old_meta=InputMetadata.from_dict(document['input_metadata'])
            old_definition=old_meta.definition.definition_id
            if old_definition not in definitions:continue
            document['base_configuration']=value.to_dict();document['input_metadata']['definition']=asdict(definitions[old_definition][1])
            ParameterPlan.from_dict(document)
        normalized=canonical_json(document).decode();new_key=digest(normalized.encode())
        research_map[(kind,key)]=(new_key,value.configuration_id)
        new_research[(kind,new_key)]=(value.configuration_id,normalized)
    for value in new_configs.values():
        if cancelled():raise RuntimeError('Settings restore cancelled')
        raw=canonical_json(value.to_dict()).decode()
        row=db.execute('SELECT document FROM configurations WHERE id=?',(value.configuration_id,)).fetchone()
        if row and row[0]!=raw:raise ValueError('Existing rebound configuration conflicts with backup')
        db.execute('INSERT OR IGNORE INTO configurations VALUES (?,?,?)',(value.configuration_id,value.definition.definition_id,raw))
    for value in new_metadata.values():
        if cancelled():raise RuntimeError('Settings restore cancelled')
        raw=canonical_json(value.to_dict()).decode();row=db.execute('SELECT document FROM input_metadata WHERE id=?',(value.metadata_id,)).fetchone()
        if row and row[0]!=raw:raise ValueError('Existing rebound metadata conflicts with backup')
        db.execute('INSERT OR IGNORE INTO input_metadata VALUES (?,?,?)',(value.metadata_id,value.definition.definition_id,raw))
    for (kind,key),(configuration,raw) in new_research.items():
        if cancelled():raise RuntimeError('Settings restore cancelled')
        row=db.execute('SELECT configuration_id,document FROM research_definitions WHERE kind=? AND id=?',(kind,key)).fetchone()
        if row and row!=(configuration,raw):raise ValueError('Existing rebound research settings conflict with backup')
        db.execute('INSERT OR IGNORE INTO research_definitions VALUES (?,?,?,?)',(kind,key,configuration,raw))
    rebound=sum(value.configuration_id!=key for key,value in config_map.items())
    return definitions,config_map,metadata_map,research_map,rebound


def import_settings(store,source,*,target_root=None,cancelled=lambda:False):
    if not isinstance(store,LibraryStore):raise ValueError('Select an indicator library')
    source=Path(source)
    with source.open('rb') as stream:raw=stream.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError('Settings backup exceeds 64 MiB')
    try:document=json.loads(raw.decode('utf-8'))
    except (ValueError,UnicodeError) as error:raise ValueError('Invalid settings backup file') from error
    if (not isinstance(document,dict) or set(document)!={'format','version','sha256','settings'}
            or document['format']!='indicator-lab-settings' or type(document['version']) is not int or document['version']!=1
            or digest(canonical_json(document['settings']))!=document['sha256']):raise ValueError('Settings backup checksum or format mismatch')
    payload=document['settings'];_validate(payload,cancelled);added=renamed=0
    if cancelled():raise RuntimeError('Settings restore cancelled')
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        for table in ('definitions','configurations','research_definitions','input_metadata'):
            columns=TABLES[table];sql='INSERT OR IGNORE INTO '+table+' ('+','.join(columns)+') VALUES ('+','.join('?' for _ in columns)+')'
            primary=('kind','id') if table=='research_definitions' else ('id',)
            for row in payload[table]:
                if cancelled():raise RuntimeError('Settings restore cancelled')
                existing=db.execute('SELECT '+','.join(columns)+' FROM '+table+' WHERE '+' AND '.join(key+'=?' for key in primary),tuple(row[columns.index(key)] for key in primary)).fetchone()
                if existing is not None and tuple(row)!=existing:raise ValueError('Existing immutable settings conflict with backup')
                db.execute(sql,row)
        definitions,configs,metadata,research,rebound=_rebind(db,payload,target_root,cancelled)
        for row in payload['locations']:
            if cancelled():raise RuntimeError('Settings restore cancelled')
            key,scope,root,path,definition,enabled,favourite,observed,details=row
            old=db.execute('SELECT enabled,favourite,scope_id,root,relative_path FROM locations WHERE id=?',(key,)).fetchone()
            if old:
                if old[2:]!=(scope,root,path):raise ValueError('Existing indicator location conflicts with backup')
                db.execute('UPDATE locations SET enabled=?,favourite=? WHERE id=?',(min(old[0],enabled),max(old[1],favourite),key))
            else:db.execute('INSERT INTO locations VALUES (?,?,?,?,?,?,?,?,?)',(key,scope,root,path,definition,enabled,favourite,0,details))
            if definition in definitions and definitions[definition][0]!=key:
                db.execute('UPDATE locations SET enabled=MIN(enabled,?),favourite=MAX(favourite,?) WHERE id=?',(enabled,favourite,definitions[definition][0]))
        for alias,key in payload['configuration_aliases']:
            if cancelled():raise RuntimeError('Settings restore cancelled')
            if key in configs:key=configs[key].configuration_id
            chosen,insert=_unique_alias(db,'configuration_aliases',alias,(),key)
            if insert:db.execute('INSERT INTO configuration_aliases VALUES (?,?)',(chosen,key));added+=1;renamed+=chosen!=alias
        for kind,alias,configuration,key in payload['research_aliases']:
            if cancelled():raise RuntimeError('Settings restore cancelled')
            if (kind,key) in research:key,configuration=research[(kind,key)]
            chosen,insert=_unique_alias(db,'research_aliases',alias,(kind,configuration),key)
            if insert:db.execute('INSERT INTO research_aliases VALUES (?,?,?,?)',(kind,chosen,configuration,key));added+=1;renamed+=chosen!=alias
        for alias,definition,key in payload['input_metadata_aliases']:
            if cancelled():raise RuntimeError('Settings restore cancelled')
            if key in metadata:
                value=metadata[key];key=value.metadata_id;definition=value.definition.definition_id
            chosen,insert=_unique_alias(db,'input_metadata_aliases',alias,(definition,),key)
            if insert:db.execute('INSERT INTO input_metadata_aliases VALUES (?,?,?)',(chosen,definition,key));added+=1;renamed+=chosen!=alias
    unmatched=len(payload['configurations'])-len(configs)
    unmatched_items=unmatched+len(payload['input_metadata'])-len(metadata)+len(payload['research_definitions'])-len(research)
    return {'added_names':added,'renamed_conflicts':renamed,'rebound_configurations':rebound,
            'unmatched_configurations':unmatched,'unmatched_items':unmatched_items,'locations_need_refresh':unmatched_items>0}
