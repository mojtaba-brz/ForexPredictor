# MT5 Indicator Research Laboratory

Local desktop research application specified by
[MT5_Indicator_Research_Lab_Codex_Spec.md](MT5_Indicator_Research_Lab_Codex_Spec.md).
That document is the primary requirements source. This application never submits
orders. The existing indicator Git submodule is preserved.

Current scope: Phase 0 foundation and the smallest Phase 1 pilot. The offline
path is implemented. MT5 runtime acceptance is a separate gate; see
[validation evidence](docs/VALIDATION.md) before interpreting integration status.
Later analysis tabs are labelled as unimplemented; they contain no fabricated results.

For independent operation, start with the [current pilot user guide](docs/USER_GUIDE.md):
open a real dataset, change horizons, submit an extraction and save outputs.

## Run on Windows

Test environment: CPython 3.10 x64. Dependencies are pinned in
pyproject.toml; the complete tested environment is in requirements-tested.txt.
This is a development setup, not an installer or packaged release.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install pip==25.3
.\.venv\Scripts\python.exe -m pip install -r requirements-tested.txt
.\.venv\Scripts\python.exe -m pip install --no-deps -e .
.\.venv\Scripts\python.exe -m indicator_lab gui --bundle examples/synthetic
~~~

The GUI loads bundles on a background thread. MT5 & Data shows OHLC, volumes,
spread and one declared buffer; Returns & Relationships shows exact raw/percentage
returns and endpoints. Experiments & History shows provenance and exclusion counts.
Tables show the first 500 rows; CLI output includes the entire dataset. Timestamps
remain explicitly in source clock. No statistical inference is implemented yet.

~~~powershell
.\.venv\Scripts\python.exe -m indicator_lab import examples/synthetic --store data
.\.venv\Scripts\python.exe -m indicator_lab analyze examples/synthetic --horizons 1 2 3 5 10 --output artifacts/pilot
.\.venv\Scripts\python.exe -m pytest -q
powershell -ExecutionPolicy Bypass -File scripts/compile.ps1
~~~

Outputs must use a new analysis directory; existing research results are never
silently replaced. To generate another deterministic **synthetic** bundle:

~~~powershell
.\.venv\Scripts\python.exe -m indicator_lab demo artifacts/another-synthetic
~~~

## MT5 pilot

Start with [the exact installation and acceptance checklist](docs/MT5_ACCEPTANCE.md).
The [first live validation](docs/PHASE_1_LIVE_VALIDATION.md) verifies 320 H1 SMA
rows; the ReferenceClose iCustom test now also passes. Build outputs are staged under build/mt5.
Worker attachment/reload is [automated and tested](docs/WORKER_AUTOMATION.md):

~~~powershell
.\scripts\reload-worker.ps1 -Chart 'EURUSD_o,M1'
~~~
The worker supports one built-in SMA or one default-input custom EX5 buffer on
the same timeframe, with declared zero shift/lag. EX5 parameter editing, probing,
MTF/shift adapters and visual signal construction belong to Phase 2 and later
milestones. Custom compatibility remains best effort.

Use the explicit terminal executable to discover actual broker symbols:

~~~powershell
.\.venv\Scripts\python.exe -m indicator_lab discover --terminal "C:\Program Files\MetaTrader 5\terminal64.exe"
~~~

Discovery defaults to a 60000-ms initialization timeout; --timeout-ms can override it.
For a reproducible connection report, run scripts/diagnose_mt5.py. See
[IPC diagnostics](docs/MT5_IPC_DIAGNOSTICS.md) for the resolved timeout and verified
terminal/history access. Custom-buffer acceptance remains a separate gate.

The IPC root is derived from the selected terminal data directory:
MQL5/Files/IndicatorLab/v1. It is not the repository working directory.
The installed worker must be attached to an ordinary chart. No DLL or security
settings are changed by the application.

## Project records

- [Environment, risks and phase gate](docs/PHASE_0.md)
- [Architecture and entity contracts](docs/ARCHITECTURE.md)
- [Architecture decisions](docs/adr/0001-desktop-and-engine.md)
- [IPC protocol](docs/IPC_PROTOCOL.md)
- [Research definitions](docs/RESEARCH_METHODOLOGY.md)
- [Requirements and milestone tracking](docs/REQUIREMENTS_TRACEABILITY.md)
- [Test instructions](docs/TESTING.md)
- [Actual validation results](docs/VALIDATION.md)
- [Changelog](CHANGELOG.md) and [future work](FUTURE_WORK.md)
