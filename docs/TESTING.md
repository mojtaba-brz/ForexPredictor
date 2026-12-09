# Test and reproduction instructions

Use the isolated Windows CPython 3.10 environment from README. No test logs in
this repository constitute statistical validation of real indicators.

## Python suite

~~~powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q --junitxml=artifacts/pytest.xml
~~~

Unit tests cover hand-calculated percentage/raw targets, actual bar-count
endpoints across gaps, missing tails, invalid horizons/prices, finite negative
prices, overflow, zero buffers, flats, warmup/sample counts, known causal
synthetic relation, future-mutation effects, tampered/incomplete bundles,
duplicate/invalid/forming/shifted input, raw preservation, Parquet/SQLite
idempotency and actual DuckDB queries.

Bridge tests cover schema/unsafe paths, Unicode wire paths, exclusive submit,
busy mailbox, timeout, cancellation marker, injected read-only MT5 API success
and failure/shutdown. Mock tests do not establish terminal integration.

Integration tests run CLI generation/import/analysis and the actual Qt shell
using an offscreen platform, background loading and error state. A source scan
checks new code for known order-submission calls; this is a bounded regression
check, not a general security proof.

## Offline demonstration

~~~powershell
.\.venv\Scripts\python.exe -m indicator_lab import examples/synthetic --store data
.\.venv\Scripts\python.exe -m indicator_lab analyze examples/synthetic --horizons 1 2 3 5 10 --output artifacts/pilot
.\.venv\Scripts\python.exe scripts/gui_smoke.py --bundle examples/synthetic --output artifacts/gui-smoke.png
~~~

Analysis output directory must be new. For repeat runs choose another name.
The fixture is deterministic with a known relation, a gap and missing values.
It is a plumbing test, not significance, model or trading evidence.

Qt smoke saves the real rendered window for inspection and checks 36 rows and
ten tabs. It uses installed Segoe UI explicitly when needed because the Windows
offscreen plugin may not discover system fonts. A readable rendered image does
not prove interactive desktop or packaging acceptance.

## MQL5

~~~powershell
powershell -ExecutionPolicy Bypass -File scripts/compile.ps1
~~~

The script runs the installed MetaEditor, requires new logs, and rejects any
errors or warnings. Generated binaries and raw logs are ignored by Git.
Fresh binaries are staged under build/mt5 from the compiler's actual output
location. An attached worker may require removal and reattachment after a rebuild.
See MT5_ACCEPTANCE.md for real runtime and Data Window checks, including a
custom EX5. Compile and Python tests are insufficient substitutes.

## Later validation

Statistical reference-library tests, dependent-null Monte Carlo experiments,
full leakage-safe feature tests, holdout/purging, execution accounting and clean
Windows installer tests are retained in REQUIREMENTS_TRACEABILITY.md and
FUTURE_WORK.md. They have not been executed by the Phase 0/1 pilot.

Live pilot evidence is recorded separately in PHASE_1_LIVE_VALIDATION.md.
Windows UI attachment/reload and fail-closed guard tests are documented in
WORKER_AUTOMATION.md. The optional helper is tested separately from headless Qt.
