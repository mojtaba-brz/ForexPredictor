"""Monotonic related-market declarations; no claim of UTC or feed equivalence."""
import json
from .domain import canonical_json,digest

PREFIX='market_alias.v1:'
MAX_ALIASES=10000


def market_key(value):
    if (not isinstance(value,dict) or set(value)!= {'source_id','symbol','synthetic'}
            or type(value['synthetic']) is not bool
            or any(not isinstance(value[k],str) or not value[k].strip() or len(value[k])>512
                   or any(ord(c)<32 for c in value[k]) for k in ('source_id','symbol'))):
        raise ValueError('Declare exact source ID, broker symbol and synthetic flag for each related market')
    return digest(canonical_json(value))


def alias_record(left,right,declaration):
    a,b=market_key(left),market_key(right)
    if a==b:raise ValueError('Choose two different market identities')
    if left['synthetic']!=right['synthetic']:raise ValueError('Do not alias synthetic and native market evidence')
    if not isinstance(declaration,str) or not declaration.strip() or len(declaration)>4096:
        raise ValueError('Explicit bounded related-market declaration required')
    markets=[left,right] if a<b else [right,left]
    document={'version':1,'markets':markets,'declaration':declaration.strip(),
              'policy':'incomparable_clock_conservative_all_periods'}
    raw=canonical_json(document).decode()
    return PREFIX+digest(raw.encode()),raw


def validate_alias(name,raw):
    if not isinstance(name,str) or not name.startswith(PREFIX) or not isinstance(raw,str) or len(raw)>16384:
        raise ValueError('Invalid related-market protection record')
    try:
        value=json.loads(raw)
        if set(value)!= {'version','markets','declaration','policy'} or type(value['version']) is not int or value['version']!=1:
            raise ValueError('Unsupported related-market declaration')
        expected=alias_record(*value['markets'],value['declaration'])
        if expected!=(name,raw):raise ValueError('Related-market declaration identity mismatch')
        return tuple(market_key(m) for m in value['markets'])
    except (TypeError,KeyError,AttributeError,ValueError) as error:
        raise ValueError('Invalid related-market protection record') from error


def records(db):
    result=db.execute("SELECT name,value FROM validation_meta WHERE name GLOB ? ORDER BY name LIMIT ?",
                      (PREFIX+'*',MAX_ALIASES+1)).fetchall()
    if len(result)>MAX_ALIASES:raise ValueError('Related-market protection exceeds ledger budget')
    for row in result:validate_alias(*row)
    return result


def add_aliases(db,entries,*,cancelled=lambda:False):
    existing=dict(records(db));added=0
    for name,raw in entries:
        if cancelled():raise RuntimeError('Protection import cancelled')
        validate_alias(name,raw)
        if name in existing:
            if existing[name]!=raw:raise ValueError('Conflicting related-market protection record')
            continue
        if len(existing)>=MAX_ALIASES:raise ValueError('Related-market protection exceeds ledger budget')
        db.execute('INSERT INTO validation_meta VALUES(?,?)',(name,raw))
        existing[name]=raw;added+=1
    if existing:
        # Older readers must reject this ledger rather than ignore protection.
        db.execute('PRAGMA user_version=2')
    return added


def add_alias(db,name,raw):
    return bool(add_aliases(db,((name,raw),)))


def related_markets(db,identity):
    links={}
    for name,raw in records(db):
        left,right=validate_alias(name,raw)
        links.setdefault(left,set()).add(right)
        links.setdefault(right,set()).add(left)
    reached={identity};todo=[identity]
    while todo:
        for other in links.get(todo.pop(),()):
            if other not in reached:reached.add(other);todo.append(other)
    reached.remove(identity)
    return reached


def guard_related(db,identity,*,include_exposure):
    # We cannot compare numeric dates across merely declared related feeds.
    # A relationship therefore blocks freshness across all their periods.
    related=sorted(related_markets(db,identity))
    for first in range(0,len(related),500):
        group=related[first:first+500];placeholders=','.join('?' for _ in group)
        if db.execute("SELECT 1 FROM validation_plans WHERE market_id IN ("+placeholders+") AND status IN ('reserved','frozen','opened','completed','failed') LIMIT 1",group).fetchone():
            raise ValueError('Related market has a protected final reservation; clock equivalence is not established')
        if include_exposure and db.execute("SELECT 1 FROM exposure WHERE market_id IN ("+placeholders+") LIMIT 1",group).fetchone():
            raise ValueError('Related market has prior exposure; clock equivalence is not established, so freshness cannot be claimed')
