"""Read actual MT5 defaults, export native Inputs, cancel and compare names.

No indicator is attached or its settings confirmed. Output folders retain the
native preset, cancellation record and values. No research or trading inference.
"""
import argparse
import json
from pathlib import Path, PureWindowsPath

from indicator_lab.default_setup import definition_for, discover_defaults_automatically
from indicator_lab.library import LibraryStore
from indicator_lab.native_input_metadata import metadata_from_preset
from indicator_lab.native_inputs_windows import export_inputs
from indicator_lab.windows_controls import wait_condition
from indicator_lab.bridge import terminal_mailbox


EXPECTED = {
    'waddah_attar_explosion': ['Fast_MA','BBDeviation','Sensetive','DeadZonePip',
        'ExplosionPower','TrendPower','AlertWindow','AlertCount','AlertLong',
        'AlertShort','AlertExitLong','AlertExitShort'],
    'ReferenceProfiles': ['InpFamily','InpFastPeriod','InpSlowPeriod','InpBandWidth','InpPrice'],
    'ReferenceTyped': ['InpFlag','InpChar','InpUChar','InpShort','InpUShort','InpColor',
        'InpOffset','InpUInt','InpDate','InpLong','InpULong','InpFloat','InpScale','InpText','InpEnum'],
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--terminal', type=Path, default=Path(r'C:\Program Files\MetaTrader 5\terminal64.exe'))
    parser.add_argument('--terminal-data', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--indicator', nargs='+', choices=list(EXPECTED), default=list(EXPECTED))
    parser.add_argument('--symbol', default='EURUSD_o')
    parser.add_argument('--timeframe', default='H1')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    store = LibraryStore(args.output / 'library.sqlite3')
    root = args.terminal_data / 'MQL5/Indicators'
    store.refresh(root)
    records = []
    for stem in args.indicator:
        # This repository's exact installed path, never a same-named copy.
        suffix = ('MT4-5-IndicatorCollection/MT5-Indicators/' if stem == 'waddah_attar_explosion' else 'mt5/') + stem + '.ex5'
        expected = PureWindowsPath('Shared Projects/ForexPredictor') / PureWindowsPath(suffix)
        rows = [r for r in store.entries() if PureWindowsPath(r['relative_path']) == expected]
        if len(rows) != 1:
            raise RuntimeError('Acceptance indicator is absent or ambiguous: ' + stem)
        entry = rows[0]
        record = {'indicator': stem, 'definition_id': definition_for(entry).definition_id,
                  'adjacent_source': root.joinpath(*PureWindowsPath(entry['relative_path']).with_suffix('.mq5').parts).exists()}
        records.append(record)
        try:
            result = discover_defaults_automatically(store, entry, args.terminal, args.terminal_data,
                args.symbol, args.timeframe)
            record['attempts'] = result['attempts']
            if result['configuration'] is None:
                raise RuntimeError(str(result['status']))
            config = result['configuration']
            record['observed_configuration'] = config.to_dict()
            wait_condition(lambda: not (terminal_mailbox(args.terminal_data) / 'request.csv').exists(),
                           'Worker has not finalized its completed defaults request')
            raw = export_inputs(config, args.terminal, args.terminal_data, None,
                                output_directory=args.output / stem)
            metadata = metadata_from_preset(config, raw)
            record['metadata'] = metadata.to_dict()
            assert [p.name for p in metadata.parameters] == EXPECTED[stem]
            assert [(p.mql_type, p.default) for p in metadata.parameters] == [(p.mql_type, p.value) for p in config.parameters]
            record['passed'] = True
        except Exception as error:
            record.update(passed=False, error=str(error))
        finally:
            (args.output / 'results.json').write_text(json.dumps(records, indent=2), encoding='utf-8')
        print(json.dumps({'indicator':stem,'passed':record['passed'],'error':record.get('error')}), flush=True)
    return 0 if all(r['passed'] for r in records) else 1


if __name__ == '__main__':
    raise SystemExit(main())
