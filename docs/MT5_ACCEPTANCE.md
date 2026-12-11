# Exact terminal-side Phase 1 acceptance procedure

## Outstanding historical clock and FX acceptance

On 2026-12-11, terminal build 6380 and worker bridge 0.16 were tested on
EURUSD_o H1 near the March and October clock changes. Worker jobs
`945008d189dd46579210b015886a125c` and `29e666144ea24d809d0d8a09bd370dbc`
returned 13 and 14 bars; every timestamp, OHLC value, volume and spread matched
the official Python API. On one bar in each period, 3,124 and 2,502 bid ticks
reproduced the Python OHLC exactly. The historical FX subprocess returned those
same tick counts, and both FX conversion paths rejected the native bundles
because UTC alignment remains unverified. A live tick was approximately 7,200
seconds ahead of the system UTC clock; tick staleness and historical offsets
remain unproven. Retained metadata: `artifacts/native-clock-worker-comparison.json`.
These samples do not establish historical UTC/DST mapping or broker-wide coverage.

The historical FX collector now uses a shared five-year interval limit,
200000 distinct valuation times, a separate 366-day maximum lookback, and
bounded adaptive tick requests (100000 raw ticks per chunk, at most 20000
requests). These are implementation budgets, not evidence that a broker
provides five years of complete tick history. Execution's 100000-bar limit
is unchanged. Missing or stale quotes remain errors; do not insert zero
costs or use a future quote.

Before enabling native historical FX, compare the exact same broker,
symbol, timeframe and closed OHLC bars from the worker and official Python
API, across several historical dates and DST/session transitions. Check
actual terminal identity, bar coverage, source-coordinate offsets, independent
UTC evidence and tick timestamp semantics. Matching integer times by itself
does not establish UTC. Record the measured offsets and unresolved ranges;
do not change an existing immutable manifest or flip its UTC flag simply to
enable FX. If mapping differs or is ambiguous, keep native historical FX
disabled until a separately reviewed, evidence-backed mapping is available.

An exploratory alternative is **Profitability → Import declared-clock FX
scenario**, or `python -m indicator_lab map-fx BUNDLE EVIDENCE.json --output RECEIPT.json`.
The version-1 JSON evidence has these exact fields: `version` (1),
`traded_clock` and `quote_clock` (each with `source_id`, `clock_semantics`,
and `intervals`: ordered start/end-exclusive/offset_seconds/anchors/evidence
records; anchors are ordered [source, UTC] integer-second pairs bounding each
interval), `quote_source_id`, `quote_clock_semantics`, `base_currency`,
`quote_currency`, `max_age_seconds`, `declaration`, and `ticks` (ordered
time/bid/ask records). Supply only ticks within the visible research timeline.
UTC age is checked at each actual valuation; the retained source-clock quote
table is restricted to those exact timestamps. GUI imports retain the original
document and receipt in `mapped_fx_evidence`; CLI receipts include both.
This is explicitly an operator-declared scenario, not independently verified
MT5 history. It cannot provide a deferred frozen-final source and does not
change any immutable dataset or original protection coordinates.

After establishing mapping, verify deferred FX retrieval on genuinely fresh
reserved native data (only after the one-time final opening), and benchmark
the larger window on the local Windows terminal. Run
`python -m pytest -q tests/unit/test_fx_rates.py tests/unit/test_profitability_validation.py tests/integration/test_profitability_gui.py`
for the offline regressions. Existing frozen families retain their engine
fingerprint; a changed preparation implementation must not be used to
reinterpret or rerun those families.


Current live status is in PHASE_1_LIVE_VALIDATION.md. This checklist is work to perform, not evidence that
the terminal ran it. Never enable DLL imports or change terminal security to
make an incompatible indicator run. No order APIs exist in the worker.

## 1. Select the terminal and broker data

Use the intended MT5 terminal, then File → Open Data Folder. Confirm this matches
the Python discovery data_path. If the Python API returns IPC timeout, check
that terminal is responsive, is the intended instance, and has history available.
Record package/terminal versions and the exact error; do not silently select
another terminal or alter security settings.

~~~powershell
.\.venv\Scripts\python.exe -m indicator_lab discover --terminal "C:\Program Files\MetaTrader 5\terminal64.exe"
~~~

Choose the exact reported broker symbol and an H1 range with at least 21 closed
bars. EURUSD is only a canonical label; append/prepend nothing automatically.
Keep broker symbol, historical dates and UTC mapping in the acceptance record.

## 2. Compile and install the pilot

~~~powershell
powershell -ExecutionPolicy Bypass -File scripts/compile.ps1
~~~

Inspect all requested compiler logs in artifacts. A successful compiler process exit is
not enough: the script requires 0 errors and 0 warnings from the actual log.
MQL file properties use 1.x versions because the installed compiler rejects 0.x
Market version metadata. The current worker is 1.003 / bridge 0.13, distinct
from application development version 0.1.0 and raw protocol version 1.

The compiler script stages verified fresh binaries in build/mt5, including when
MetaEditor publishes Shared Project outputs into native terminal folders.
Copy build/mt5/IndicatorLabWorker.ex5 into the selected terminal's
MQL5/Experts/IndicatorLab/IndicatorLabWorker.ex5. Copy build/mt5/ReferenceClose.ex5 into
MQL5/Indicators/IndicatorLab/ReferenceClose.ex5. These terminal-directory writes
may require workspace approval when performed by an agent. The repository build
does not deploy them automatically.

Refresh Navigator and attach ONE IndicatorLabWorker to an ordinary chart.
If it is already attached, remove and reattach it after rebuilding: the running
instance may keep the old code. Bridge 0.11 readiness includes that version.
An existing Shared Projects Navigator installation may be used directly instead
of copying another worker; never attach both copies at once.
The attachment/reload step can now be performed by the guarded helper described
in WORKER_AUTOMATION.md; a live probe verifies the running bridge automatically.
The default build also includes the separate ReferenceMissing fixture. It is
not a replacement for ReferenceClose. Native Shared Projects installations are
used by the verified development setup; extra copied aliases are optional.
Read its Experts readiness message and sandbox path. This worker does not need
permission to trade; it must never change existing global trading/security state.
The terminal UI must actually permit this research worker's timer to execute.
Strategy Tester is explicitly unsupported by this dynamic-path pilot.

## 3. Enqueue and inspect a built-in SMA

Set the real data path and actual symbol. The integers below are only the source
clock representation of 2024-01-01 00:00 and 2024-01-10 00:00, not an asserted UTC
conversion or assurance that the broker has this range. Replace them if needed.

~~~powershell
$labDataPath = 'C:\Users\mojta\AppData\Roaming\MetaQuotes\Terminal\D0E8209F77C8CF37AD8BF550E51FF075'
.\.venv\Scripts\python.exe -m indicator_lab enqueue --terminal-data "$labDataPath" --symbol EURUSD --timeframe H1 --start 1704067200 --stop 1704844800 --period 14 --warmup 20
~~~

Use the returned job ID:

~~~powershell
.\.venv\Scripts\python.exe -m indicator_lab wait --terminal-data "$labDataPath" --job <32-hex-job-id> --timeout 65
~~~

Angle-bracket placeholders must be replaced with actual values before running.
Open the job's COMPLETE, manifest, status and CSV. Compare indicator parameters
with a chart Moving Average: period 14, Simple, Close, shift 0.
For oldest eligible, middle, newest closed, and bars around a gap:

- Match every bar-open timestamp to the chart/Data Window, with the same symbol/timeframe.
- Compare OHLC exactly at broker price precision, volume and spread when available.
- Compare SMA buffer values within floating point tolerance; record selected
  values and tolerance (for example 1e-10 absolute for FX, adjusted with justification).
- Verify no current forming bar and that last decision equals next actual open.
- Confirm CopyRates and CopyBuffer counts/timeline agree, and inspect every NA.
- Check requested versus actual bounds. Do not mark full range verified merely
  because COMPLETE exists. Document missing broker history explicitly.

## 4. Reference and accessible custom EX5

After the previous active request is cleared:

~~~powershell
.\.venv\Scripts\python.exe -m indicator_lab enqueue --terminal-data "$labDataPath" --symbol EURUSD --timeframe H1 --start 1704067200 --stop 1704844800 --custom 'IndicatorLab\ReferenceClose' --buffer 0 --warmup 0
~~~

ReferenceClose buffer must equal the corresponding closed OHLC close exactly
within serialization precision. This exercises the iCustom path without
guessing proprietary semantics. Its forming value is EMPTY_VALUE.

Then select an accessible user EX5 with confirmed default inputs, buffer index,
same-timeframe operation and zero shift/lag. Record its relative path and SHA-256,
required dependencies, returned typed inputs, missing-sentinel policy and Data
Window comparisons. Do not assume the reference proves compatibility with it.
Unsupported indicator → explicit failure/status, never a zero-valued replacement.

## 5. Failure and causality checks

- Request unavailable symbol/history and a known invalid buffer index; observe
  bounded retries and final failure, with original request audit retained.
- Make a separate reference indicator emitting declared EMPTY_VALUE/zero patterns
  if necessary; verify NA/zero mapping. Do not alter the accepted reference silently.
- While a loading job runs, request cancellation and verify no usable partial bundle.
- Try attaching a second worker: exclusive file lock must reject it.
- Test worker detach/reattach with an active job and a completed job; inspect
  interrupted status and committed-result retention.
- Import a copied deliberately truncated bundle and a corrupted checksum;
  Python must reject them.
- Change a current forming candle: it must never appear in exported completed rows.
- Verify source-clock values against terminal bars and official Python bars,
  including a known DST/session boundary, before any UTC/session analysis.

Import a successful job and inspect the GUI:

~~~powershell
.\.venv\Scripts\python.exe -m indicator_lab import "$labDataPath\MQL5\Files\IndicatorLab\v1\jobs\<job-id>" --store data
.\.venv\Scripts\python.exe -m indicator_lab gui --bundle "$labDataPath\MQL5\Files\IndicatorLab\v1\jobs\<job-id>"
~~~

Attach actual run IDs, sanitized manifests, timestamps, terminal build/compiler
logs and Data Window evidence to the next validation record. Avoid screenshots
containing account credentials or identifiers. Only then assess Phase 1 acceptance.
