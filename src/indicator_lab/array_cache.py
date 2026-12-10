"""Checksummed numerical caches for causal feature frames and price targets."""
from dataclasses import dataclass
from pathlib import Path
import json,os,uuid
from importlib.metadata import version
import pandas as pd
from .domain import canonical_json,digest
from .targets import research_targets


def engine_hash(names):return digest(b''.join((Path(__file__).parent/name).read_bytes() for name in names))


def price_signature(bars):
    columns=['bar_open_timestamp','decision_timestamp','open','high','low','close']
    return digest(bars[columns].to_csv(index=False,float_format='%.17g',na_rep='NA').encode())


@dataclass(frozen=True)
class PreparedTargets:
    frame:pd.DataFrame
    price_sha256:str
    horizons:tuple
    policy:dict
    def select(self,bars,horizons,policy):
        if self.price_sha256!=price_signature(bars) or self.policy!=policy.to_dict() or not set(horizons).issubset(self.horizons):raise ValueError('Prepared targets do not match this price grid, policy or horizon request')
        suffixes=tuple('_h'+str(h) for h in horizons)
        result=self.frame[[c for c in self.frame if c.endswith(suffixes)]].copy()
        if not result.index.equals(bars.index):raise ValueError('Prepared target index differs from the complete grid')
        result.attrs.update(self.frame.attrs);return result


class ArrayCache:
    def __init__(self,root):
        self.root=Path(root);self.last_event=None;self.dependencies={n:version(n) for n in ('pandas','numpy')}
    def materialize(self,key,definition,compute,*,cancelled=lambda:False):
        if len(key)!=64 or any(c not in '0123456789abcdef' for c in key):raise ValueError('Array keys must be SHA256 identities')
        from .file_locks import owned_lock
        with owned_lock(self.root/'.writers'/(key+'.lock'),timeout=300,cancelled=cancelled):return self._materialize(key,definition,compute)
    def _materialize(self,key,definition,compute):
        folder=self.root/key
        if folder.exists():
            try:
                marker=json.loads((folder/'COMPLETE').read_text());metadata=json.loads((folder/'metadata.json').read_text())
                if metadata['definition']!=definition or marker['key']!=key or set(marker['members'])!={'arrays.parquet','metadata.json'}:raise ValueError('Array cache identity mismatch')
                for name,sha in marker['members'].items():
                    path=folder/name
                    if path.is_symlink() or digest(path.read_bytes())!=sha:raise ValueError('Array cache checksum mismatch')
                frame=pd.read_parquet(folder/'arrays.parquet');frame.attrs=metadata['attrs'];self.last_event='hit';return frame
            except Exception:
                # Preserve corrupt evidence; never erase it or silently count reuse.
                os.replace(folder,self.root/(key+'.invalid-'+uuid.uuid4().hex));self.last_event='invalid_rebuilt'
        else:self.last_event='computed'
        frame=compute();self.root.mkdir(parents=True,exist_ok=True);staging=self.root/(key+'.'+uuid.uuid4().hex+'.tmp');staging.mkdir()
        frame.to_parquet(staging/'arrays.parquet',index=True);(staging/'metadata.json').write_bytes(canonical_json({'definition':definition,'attrs':frame.attrs}))
        (staging/'COMPLETE').write_bytes(canonical_json({'key':key,'members':{n:digest((staging/n).read_bytes()) for n in ('arrays.parquet','metadata.json')}}))
        if folder.exists():raise ValueError('Concurrent array writer; retry through the serialized batch runner')
        os.replace(staging,folder);return frame
    def features(self,dataset,*,cancelled=lambda:False):
        definition={'engine':'feature-frame-cache.v1','dataset_id':dataset.dataset_id,'manifest_sha256':digest(canonical_json(dataset.manifest)),
            'engine_sha256':engine_hash(['storage.py','timing.py','alignment.py','domain.py','array_cache.py']),**self.dependencies}
        key=digest(canonical_json(definition));return self.materialize(key,definition,dataset.feature_frame,cancelled=cancelled)
    def targets(self,bars,horizons,policy,manifest,*,cancelled=lambda:False):
        if len(bars)*(20*len(horizons)+16)>8000000:raise ValueError('Shared targets exceed explicit cell budget; reduce dates or horizons')
        horizons=tuple(sorted(horizons));signature=price_signature(bars)
        context={key:manifest[key] for key in ('source_id','symbol','timeframe','clock_semantics','synthetic')}
        definition={'engine':'target-array-cache.v1','price_sha256':signature,'context':context,'horizons':list(horizons),'policy':policy.to_dict(),
            'engine_sha256':engine_hash(['targets.py','domain.py','array_cache.py']),**self.dependencies}
        key=digest(canonical_json(definition));frame=self.materialize(key,definition,lambda:research_targets(bars,list(horizons),policy,cancelled=cancelled),cancelled=cancelled)
        return PreparedTargets(frame,signature,horizons,policy.to_dict())

    def signals(self,dataset,feature,signal,*,cancelled=lambda:False):
        from .signals import evaluate_signals
        definition={'engine':'signal-array-cache.v1','dataset_id':dataset.dataset_id,'manifest_sha256':digest(canonical_json(dataset.manifest)),
            'feature':feature.to_dict(),'signal':signal.to_dict(),'engine_sha256':engine_hash(['array_cache.py','signals.py','features.py','storage.py','timing.py','alignment.py','domain.py']),**self.dependencies}
        def compute():
            frame,summary=evaluate_signals(dataset,feature,signal,cancelled=cancelled);frame.attrs['signal_summary']=summary;return frame
        frame=self.materialize(digest(canonical_json(definition)),definition,compute,cancelled=cancelled)
        return frame,frame.attrs['signal_summary']
