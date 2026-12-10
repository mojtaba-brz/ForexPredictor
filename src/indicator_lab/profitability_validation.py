"""Frozen profitability families on the one-opening validation ledger."""
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
import os
import uuid
import json

import pandas as pd

from .domain import canonical_json, digest
from .features import FeatureDefinition
from .signals import SignalDefinition, evaluate_signals
from .profitability import ExecutionSpec, EXECUTION_SOURCE_SHA256
from .profitability_research import ProfitResearchSpec, RESEARCH_SOURCE_SHA256, PRIMARY, research_execution, export_profit_research
from .statistics import adjust_family
from .storage import load_bundle, Dataset


def preparation_source_sha256():
    root = Path(__file__).parent
    return digest(b''.join((root / name).read_bytes() for name in
                           ('profitability_validation.py', 'signals.py', 'features.py')))


def freeze_profitability(store, plan_id, candidates, research):
    """Freeze the complete candidate and primary-test family before opening."""
    entry = store.detail(plan_id)
    if entry['status'] != 'reserved':
        raise ValueError('Profitability requires a reserved unopened plan')
    if not isinstance(research, ProfitResearchSpec) or not 1 <= len(candidates) <= 16:
        raise ValueError('Declare research settings and 1-16 profitability finalists')
    plan = entry['plan']
    source = load_bundle(Path(plan['source_path']))
    if source.dataset_id != plan['source_dataset_id']:
        raise ValueError('Reserved source changed')
    frozen = []
    for candidate in candidates:
        if set(candidate) != {'feature', 'signal', 'execution'}:
            raise ValueError('Each finalist requires feature, signal and execution settings')
        feature, signal, execution = candidate['feature'], candidate['signal'], candidate['execution']
        if not isinstance(feature, FeatureDefinition) or not isinstance(signal, SignalDefinition) or not isinstance(execution, ExecutionSpec):
            raise ValueError('Invalid profitability finalist definitions')
        if feature.configuration_id != source.configuration_id or signal.configuration_id != source.configuration_id:
            raise ValueError('Finalist definitions must match the reserved configuration')
        if execution.contract.symbol != source.manifest['symbol']:
            raise ValueError('Execution symbol must match the reserved source')
        if execution.fx_quotes is not None:
            raise ValueError('Frozen final evaluation with historical FX is unavailable until quotes can be loaded after opening the final period')
        item = {'feature': feature.to_dict(), 'signal': signal.to_dict(), 'execution': asdict(execution)}
        item['candidate_id'] = digest(canonical_json(item))
        frozen.append(item)
    if len({item['candidate_id'] for item in frozen}) != len(frozen):
        raise ValueError('Duplicate profitability finalists are not allowed')
    tests = [{'candidate_id': item['candidate_id'], 'metric': metric, 'null': 0.}
             for item in frozen for metric in PRIMARY]
    family = {'schema_version': 1, 'engine': 'frozen-profitability.v1',
              'plan_sha256': digest(canonical_json(plan)), 'candidates': frozen,
              'research': asdict(research), 'tests': tests,
              'execution_source_sha256': EXECUTION_SOURCE_SHA256,
              'research_source_sha256': RESEARCH_SOURCE_SHA256,
              'preparation_source_sha256': preparation_source_sha256(),
              'libraries': {name: version(name) for name in ('numpy', 'pandas', 'scipy', 'statsmodels', 'arch')},
              'input_exposure_start': plan['source_first_open']}
    store.freeze(plan_id, family)
    return family


def prepare_final_candidate(plan, candidate, *, cancelled=lambda: False):
    """Evaluate causal rules on history, then start a flat final-period simulation."""
    raw = load_bundle(Path(plan['source_path']))
    if raw.dataset_id != plan['source_dataset_id']:
        raise ValueError('Frozen source changed; final remains consumed')
    split = plan['split']
    history_bars = raw.bars.loc[raw.bars.decision_timestamp.le(split['research_end'])].reset_index(drop=True)
    history = Dataset(history_bars, raw.manifest, raw.diagnostics, raw.dataset_id)
    feature = FeatureDefinition.from_dict(candidate['feature'])
    signal = SignalDefinition.from_dict(candidate['signal'])
    trace, summary = evaluate_signals(history, feature, signal, cancelled=cancelled)
    inside = history_bars.decision_timestamp.ge(split['holdout_first_decision'])
    bars = history_bars.loc[inside].reset_index(drop=True)
    trace = trace.loc[inside].reset_index(drop=True)
    if bars.empty:
        raise ValueError('Frozen final period has no bars')
    scope_id = digest(canonical_json({'source_dataset_id': raw.dataset_id, 'plan_id': plan['plan_id'],
                                      'first': int(bars.bar_open_timestamp.iloc[0]),
                                      'last': int(bars.decision_timestamp.iloc[-1])}))
    final = Dataset(bars, raw.manifest, raw.diagnostics, scope_id)
    summary = {**summary, 'dataset_id': scope_id, 'scope': 'frozen final period; flat starting position'}
    return final, (trace, summary), ExecutionSpec.from_dict(candidate['execution'])


def evaluate_profitability(store, plan_id, *, cancelled=lambda: False):
    entry = store.detail(plan_id)
    family = entry['frozen'] or {}
    if family.get('engine') != 'frozen-profitability.v1':
        raise ValueError('This evaluator requires a frozen profitability family')
    current = {name: version(name) for name in ('numpy', 'pandas', 'scipy', 'statsmodels', 'arch')}
    if (family['execution_source_sha256'] != EXECUTION_SOURCE_SHA256 or
            family['research_source_sha256'] != RESEARCH_SOURCE_SHA256 or
            family['preparation_source_sha256'] != preparation_source_sha256() or family['libraries'] != current):
        raise ValueError('Frozen engine or libraries changed; final was not opened')
    plan, family = store.open_final(plan_id)
    try:
        options = ProfitResearchSpec.from_dict(family['research'])
        destination = store.path.parent / 'validation_results' / plan_id
        destination.parent.mkdir(parents=True, exist_ok=True)
        staging = destination.parent / (plan_id + '.' + uuid.uuid4().hex + '.tmp')
        staging.mkdir()
        rows = []
        for candidate in family['candidates']:
            if cancelled():
                raise RuntimeError('Frozen profitability evaluation cancelled; final remains consumed')
            data, signals, execution = prepare_final_candidate(plan, candidate, cancelled=cancelled)
            try:
                result = research_execution(data, signals, execution, options, staging / 'research_audit.sqlite3', cancelled=cancelled)
                export_profit_research(result, staging / candidate['candidate_id'])
                for metric in PRIMARY:
                    record = result['summary'].loc[result['summary'].metric.eq(metric)].iloc[0]
                    rows.append({'candidate_id': candidate['candidate_id'], 'metric': metric,
                                 'estimate': record['estimate'], 'raw_p': record['raw_p'], 'error': None})
            except Exception as error:
                if cancelled():
                    raise
                for metric in PRIMARY:
                    rows.append({'candidate_id': candidate['candidate_id'], 'metric': metric,
                                 'estimate': None, 'raw_p': None, 'error': str(error)})
        table = pd.DataFrame(rows)
        if len(table) != len(family['tests']):
            raise ValueError('Incomplete frozen profitability family')
        table['adjusted_p'], correction = adjust_family(table.raw_p.tolist(), options.reliability.correction, options.reliability.alpha)
        table.to_parquet(staging / 'family.parquet', index=False)
        metadata = {'plan': plan, 'frozen_family': family, 'correction': correction}
        (staging / 'result.json').write_bytes(canonical_json(metadata))
        members = {str(path.relative_to(staging)).replace('\\', '/'): digest(path.read_bytes())
                   for path in staging.rglob('*') if path.is_file()}
        (staging / 'COMPLETE').write_bytes(canonical_json({'family_id': entry['frozen_sha256'], 'members': members}))
        if cancelled():
            raise RuntimeError('Frozen profitability evaluation cancelled; final remains consumed')
        if destination.exists():
            raise ValueError('Never overwrite a final result')
        os.replace(staging, destination)
        store.finish(plan_id, result_path=destination)
        return {'summary': table, 'metadata': metadata}
    except Exception as error:
        store.finish(plan_id, error=str(error))
        raise


def load_profitability_result(store, plan_id):
    entry = store.detail(plan_id)
    if entry['status'] != 'completed' or entry['frozen']['engine'] != 'frozen-profitability.v1':
        raise ValueError('No completed frozen profitability result')
    folder = Path(entry['result_path'])
    marker = json.loads((folder / 'COMPLETE').read_text(encoding='utf-8'))
    if marker['family_id'] != entry['frozen_sha256']:
        raise ValueError('Frozen profitability family mismatch')
    required = {'family.parquet', 'result.json'}
    if not required.issubset(marker['members']):
        raise ValueError('Frozen profitability result manifest incomplete')
    actual = {str(path.relative_to(folder)).replace('\\', '/') for path in folder.rglob('*')
              if path.is_file() and path != folder / 'COMPLETE'}
    if actual != set(marker['members']):
        raise ValueError('Frozen profitability result manifest mismatch')
    for name, sha in marker['members'].items():
        path = folder / name
        if Path(name).is_absolute() or '..' in Path(name).parts or path.is_symlink() or digest(path.read_bytes()) != sha:
            raise ValueError('Frozen profitability result checksum mismatch')
    summary = pd.read_parquet(folder / 'family.parquet')
    required.update(candidate['candidate_id'] + '/COMPLETE' for candidate in entry['frozen']['candidates']
                    if summary.loc[summary.candidate_id.eq(candidate['candidate_id']), 'error'].isna().all())
    if not required.issubset(marker['members']):
        raise ValueError('Frozen profitability result manifest incomplete')
    return {'summary': summary,
            'metadata': json.loads((folder / 'result.json').read_text(encoding='utf-8'))}
