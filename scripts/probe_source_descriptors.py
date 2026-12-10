"""Measure short-OnCalculate descriptors on the selected live terminal."""
import argparse
import json
from pathlib import Path
import uuid

import MetaTrader5 as mt5
import numpy as np
import pandas as pd

from diagnose_mt5 import desktop_name
from indicator_lab.bridge import submit, terminal_identity, terminal_mailbox
from indicator_lab.configurations import BufferDefinition, ConfiguredExtractionRequest, IndicatorConfiguration, TypedParameter
from indicator_lab.domain import ExtractionRequest, canonical_json
from indicator_lab.library import IndicatorDefinition, LibraryStore
from indicator_lab.probing import observe_request
from indicator_lab.storage import load_bundle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--terminal-data', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if desktop_name() != 'Default':
        raise RuntimeError('Live checks require the normal Windows desktop')
    args.output.mkdir(parents=True, exist_ok=False)
    report = {'success': False, 'cases': []}
    def persist():
        (args.output / 'state.json').write_bytes(canonical_json(report))
    persist()
    try:
        try:
            if not mt5.initialize(r'C:\Program Files\MetaTrader 5\terminal64.exe', timeout=60000):
                raise RuntimeError(str(mt5.last_error()))
            assert Path(mt5.terminal_info().data_path).resolve() == args.terminal_data.resolve()
            rates = mt5.copy_rates_from_pos('EURUSD_o', mt5.TIMEFRAME_H1, 1, 200)
            assert rates is not None and len(rates) == 200
        finally:
            mt5.shutdown()
        frame = pd.DataFrame(rates)
        frame.to_parquet(args.output / 'reference.parquet', index=False)
        store = LibraryStore(Path('data/library.sqlite3'))
        store.refresh(args.terminal_data / 'MQL5/Indicators')
        row = next(r for r in store.entries() if r['relative_path'] == 'Shared Projects/ForexPredictor/mt5/ReferenceSource.ex5')
        definition = IndicatorDefinition(**{k: row[k] for k in ('schema_version', 'scope_id', 'relative_path', 'binary_sha256')})
        base = dict(terminal_id=terminal_identity(args.terminal_data), symbol='EURUSD_o', timeframe='H1',
                    start=int(frame.time.iloc[-80]), stop=int(frame.time.iloc[-1]), warmup_rows=0, max_attempts=3)
        config = IndicatorConfiguration(definition, (TypedParameter(13, 2.), TypedParameter(13, 1.), TypedParameter(7, 5)))
        requests = [ExtractionRequest(uuid.uuid4().hex, **base, kind='custom_default',
                         indicator_path=definition.relative_path[:-4], indicator_sha256=definition.binary_sha256),
                    ConfiguredExtractionRequest(uuid.uuid4().hex, **base, configuration=config,
                         buffers=(BufferDefinition(config.configuration_id, 0),))]
        root = terminal_mailbox(args.terminal_data)
        for request in requests:
            case = {'job_id': request.job_id, 'protocol': request.protocol_version, 'state': 'prepared'}
            report['cases'].append(case)
            persist()
            folder = submit(root, request)
            while True:
                status = observe_request(root, request.job_id, 25)
                case['status'] = status
                persist()
                if status['state'] != 'observation_timeout':
                    break
            if status['state'] == 'complete':
                result = load_bundle(folder)
                expected = frame.close if request.protocol_version == 1 else (frame.high + frame.low) / 2
                np.testing.assert_array_equal(result.bars.bar_open_timestamp, frame.time.iloc[-80:])
                np.testing.assert_allclose(result.bars.buffer_0, (expected * 2 + 1).iloc[-80:], rtol=0, atol=1e-12)
                case.update(descriptors=result.manifest['indicator']['typed_parameters'], independent_values_verified=True,
                            dataset_id=result.dataset_id)
            else:
                assert status['state'] == 'failed' and not (folder / 'COMPLETE').exists(), status
            persist()
        report['success'] = True
    finally:
        persist()
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
