"""Read-only terminal discovery and real compiler probe in a scratch MQL5 tree.

Run with the extracted package's runtime, passing PACKAGE ARCHIVE TERMINAL
SCRATCH. The scratch directory must not already exist. Worker compilation writes
only inside SCRATCH and package-local build/data/artifacts; it does not attach
the worker or modify the running terminal's MQL5 directory.
"""
import hashlib
import json
from pathlib import Path
import sys

package, archive, terminal, scratch = map(Path, sys.argv[1:])
package = package.resolve(strict=True)
if Path(sys.prefix).resolve() != (package / 'runtime').resolve():
    raise RuntimeError('Use the selected package runtime')
sys.path.insert(0, str(package / 'src'))
from indicator_lab.bridge import discover_terminal
from indicator_lab.portable_worker import SOURCES, compile_portable
import MetaTrader5

if scratch.exists():
    raise RuntimeError('Scratch directory must not already exist')
(scratch / 'MQL5').mkdir(parents=True)
info = discover_terminal(terminal, timeout_ms=10000)
logs = package / 'artifacts' / 'worker-compile'
before = set(logs.glob('*.log')) if logs.exists() else set()
relative = compile_portable(package, scratch, terminal.parent / 'metaeditor64.exe')
new_logs = set(logs.glob('*.log')) - before
if len(new_logs) != 1:
    raise RuntimeError('Cannot identify the compiler log')
log = new_logs.pop().read_text(encoding='utf-16')
results = [line.strip() for line in log.splitlines() if line.startswith('Result:')]
if len(results) != 1 or not results[0].startswith('Result: 0 errors, 0 warnings,'):
    raise RuntimeError('Compilation result is not clean')
binary = scratch / 'MQL5' / 'Experts' / relative.with_suffix('.ex5')
sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
record = {'scope': 'Read-only terminal discovery; worker compilation in isolated scratch MQL5 tree; no chart attachment or trading calls.',
    'package_commit': json.loads((package / 'BUILD-INFO.json').read_text())['source_commit'],
    'archive_sha256': sha(archive), 'python': sys.version, 'metatrader5_binding': MetaTrader5.__version__,
    'connected': info['connected'], 'terminal_build': info['terminal_build'],
    'symbol_count': len(info['symbols']), 'eurusd_o_available': any(s['name'] == 'EURUSD_o' for s in info['symbols']),
    'worker_sources_sha256': {name: sha(package / 'mt5' / name) for name in SOURCES},
    'compiler_result': results[0], 'compiled_binary_sha256': sha(binary),
    'limitations': 'Scratch compilation does not verify installed-terminal worker attachment, chart selection, or clean-machine acceptance.'}
print(json.dumps(record, indent=2))
