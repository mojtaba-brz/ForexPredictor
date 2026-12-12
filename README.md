# MT5 Indicator Research Laboratory

For individual research, connect on **Data & MT5**, select an indicator under
**Indicators** and click **Start research**. Supported indicators load named
settings automatically; review values, save and continue to output discovery.
For the verified Waddah binary, output names and timing populate automatically;
click a row to preview it, then **Save outputs and continue**. The app extracts
the selected outputs together and opens the research results.
Configuration imports are optional advanced tools. Compiled-only native input
names are verified for the documented cases on English MT5 build 6380; arbitrary
EX5 compatibility, profitability and packaged release acceptance remain open.

Launch `Open_Indicator_Lab.pyw` from the repository root. For one saved extraction
and discovery run, use **Batches & history > Automated workflows**. Prepare an
extraction plan and discovery settings, save the combined plan, then Run. Pause
and resume preserve native request IDs and completed research jobs. This is
discovery screening; final validation remains a separate explicit operation.
Saved plans use searchable 100-row job pages; expand **New ...** to prepare another
plan. Sorting a table keeps each result bound to its saved job identity.
Optional bounded Windows CPU workers are under **New discovery batch > CPU
execution and worker memory**. Serial remains the default; extraction stays serial.

## First execution-simulation slice

After previewing signals, open **Profitability** and load contract details from
the connected MT5 terminal. Enter explicit costs or select the clearly labelled
zero-cost gross scenario, choose lots/holding bars and click **Simulate trades**.
The tab shows trade logs, skipped signals, liquidation equity and drawdown;
exports retain assumptions, inputs and checksums. Current broker contract
snapshots and user cost scenarios do not establish historical broker fills.
Expand **Exits, position sizing and rollover policies** for bar-close exits,
SL/TP, explicit intrabar ambiguity, reversals, independent events, notional/risk
sizing and declared calendar financing. Current point-swap rates can populate
a scenario; verify its source-clock hour and weekday weights. Independent events
show an event-PnL sum and distribution, not compounded portfolio equity.
Cost sensitivity, historical FX adapters, robust profitability inference and final
out-of-sample acceptance are still being implemented.

## Walk-forward model evaluation

Open **Reliability > Walk-forward**. Choose expanding or
rolling training, initial history, test chunk length, embargo, normalization and
model settings, then run. Each fold fits only its past training data; labels
crossing that training cutoff are purged. The test-origin chunks are contiguous
and do not overlap. Forecasts whose outcomes are not yet available remain visible
and unscored. Existing final-period protection also applies here.

Results include matched model/baseline scores, fold support/failures, stability,
nine plots and exportable coefficients, matrices and per-row forecast losses.
These are exploratory repeated evaluations, not a new final holdout. Robust
broader forecast-loss calibration and updating-model plans remain Phase 4 work. Static
discovery-fitted model families now support the locked final GUI lifecycle.

## Locked final validation

Under **Reliability > Locked final validation**, choose
an unopened native bundle, set discovery/validation/final boundaries and reserve
before displaying its final values. Normal research opens then expose only the
safe prefix. Pin finalists in Comparison, add them to the plan, freeze horizons,
primary metrics and dependence settings, then explicitly open the final period once.
Saved results reopen without another evaluation; exported samples reproduce the
numeric estimates and draws. Failures/cancellation consume an opened period too.

This increment supports native fixed features/rules in one feed/symbol/timeframe/
clock cohort, with correction across all frozen finalists/horizons/primary metrics.
The ledger checks overlapping market time ranges across dataset/config/timeframe
IDs and conservatively imports retained project/native history. External inspection,
source aliases and related markets cannot be certified by the software. Previously
inspected Waddah data is correctly rejected as fresh. Independent market validation
has not been claimed; the full GUI lifecycle demonstration is explicitly synthetic.

## Recovered historical results

Use **Backups > Browse archived campaigns...** to choose a recovered research
folder, then open a campaign, stage and case. The verified numerical summary is
read-only. Select **Load retained target series** to inspect saved target values
without rerunning analysis. The target chart labels endpoint bar-open coordinates
as UTC only when the retained source explicitly records verified UTC semantics;
otherwise it labels source-clock coordinates or saved row positions. The table
follows the displayed page. Actual recovered-workspace and high-DPI acceptance
remain separate from the synthetic interface tests.

## Current reliability workflow

**Reliability > Exploratory reliability** estimates probability/lift, mean/median,
correlation and matched-baseline uncertainty. After comparing selections, open
**Compare > Uncertainty** for conditional gaps and simultaneous forecast
contrasts. Choose 90/95/99% confidence separately from alpha, HAC lags, block sizes,
replicates and seed. Tables retain unavailable estimates and reasons; exports
include full samples, draws, inputs and family definitions.

These are approximate exploratory intervals. Dependent-null studies found material
finite-sample undercoverage, including 12/100 exclusions of a true zero effect for
one nominal 95% block interval (Monte Carlo 95% interval 7.0 to 19.8%). Adjustments cover
only each declared preview, not repeated searches. A single-cohort frozen final
holdout workflow is now available below. Expanding/rolling walk-forward previews
are implemented. Forecast-loss inference, hypothetical HAC-based power/MDE and
static frozen logistic finalists are implemented with their stated assumptions.
Wider calibration, broader locked model/search integration and profitability
remain open. New 500-trial dependence studies and independent numerical references
are recorded in [current validation](docs/NATIVE_STATISTICAL_ACCEPTANCE.md).

Local desktop research application specified by
[MT5_Indicator_Research_Lab_Codex_Spec.md](MT5_Indicator_Research_Lab_Codex_Spec.md).
That document is the primary requirements source. This application never submits
orders. The existing indicator Git submodule is preserved.

Current scope: Phase 5 batch/workflow validation, following the foundation,
live pilot, library, typed settings, multi-buffer extraction and core reliability.
The actual 120-job/20,000-bar workload passes serial/parallel identity checks;
broader Phase 4 acceptance, profitability and packaging remain open.
See [validation evidence](docs/VALIDATION.md) for actual
runtime results and remaining acceptance checks.
Later analysis tabs are labelled as unimplemented; they contain no fabricated results.

For independent operation, start with the [current pilot user guide](docs/USER_GUIDE.md):
open a real dataset, change horizons, submit an extraction and save outputs.

Selected test indicator: **waddah_attar_explosion**, source defaults, EURUSD_o H1.
Three buffers passed 500-bar independent checks on MT5 build 6380; its unwritten
fourth buffer is excluded. See [Waddah results and remaining gates](docs/WADDAH_PILOT_VALIDATION.md).

The integrated [Indicator Library](docs/PHASE_2_LIBRARY.md) now supports folder
discovery, search, favourites and enabled preferences. The selected terminal scan
found 184 EX5 files; inventory does not imply indicator compatibility.

[Typed configurations](docs/PHASE_2_CONFIGURATIONS.md) now support input editing,
saved settings/presets and one-handle multi-buffer extraction. Waddah defaults
and edited inputs were verified live; the rest of Phase 2 remains in progress.

[Buffer wizard and signal builder](docs/PHASE_2_SIGNALS_AND_PROBES.md) now support
bounded probing, manual buffer profiles, nested safe rules, state/event semantics
and exact chart/trace exports. A wizard extraction matched all 500 Waddah rows;
rule counts matched independent array references. Source dependencies and other
Phase 2 requirements remain open. Extraction checks alone do not establish
predictive information or trading performance.

[Declared timing](docs/PHASE_2_TIMING.md) now supports per-buffer positive/negative
plot shifts and separate availability delays through bridge 0.14. Native fixture
checks, an exact Waddah repeat and all eight configured regressions passed;
204 tests passed at that checkpoint.

[Closed-source timeframe alignment](docs/PHASE_2_MTF.md) now supports explicit
H4-to-H1 and other source/target sampling policies in GUI and CLI, retaining
both raw inputs. Three native jobs and four independent join references pass;
the actual Qt/Waddah workflow is verified. Current suite: **236 tests passed**.
Source-handle dependencies were implemented in the subsequent increment below;
other Phase 2 work remains open.

[Input metadata and parameter plans](docs/PHASE_2_PARAMETER_PROFILES.md) now
provide named choices, declared defaults/reset, bounded lists/ranges and saved
plans. Five source-available example families pass real MT5 comparisons; planning
does not submit jobs. Current suite: **268 passed**, zero skipped. Library schema
4 preserves earlier settings; configuration schema 1 remains unchanged.

[Calculation sources](docs/PHASE_2_SOURCES.md) now support stable same-grid
source graphs, native handle lifecycle and guided/advanced editing. Nine native
cases, six malformed-request checks and root-only Qt traces pass on build 6380.
Current suite: **289 passed**, zero skipped. Graph axes, hidden timing and
nonzero-buffer adapters, MN1 and terminal/job integration remain Phase 2 work.

## Run on Windows

**Returns & Relationships** now provides normalization, discovery-fitted bins,
scatter/hexbin, distributions, binned effects and paired time-series plots with
pan/zoom and PNG/SVG export. Pearson/Spearman/Kendall/MI are descriptive diagnostics;
they do not establish significance. The **Forecast validation** subtab now fits
logistic models on purged discovery rows and scores later validation rows against
a training-frequency baseline, with ROC/calibration/confusion plots and export.
**Horizons & Regimes** adds discovery-fitted price regimes, declared source-clock
sessions, heatmaps/forward curves and rolling effects using only realized labels.
**Comparison** pins independent buffers/features/rules across datasets and provides
own/common-date results, references, coverage, paired forecasts, rank stability,
conditional distributions and heatmaps. Native Waddah/SMA and export-only replay
checks pass. Planned horizon/comparison slices and started attempts are retained
in preview history; the full batch registry and locked holdouts remain open.

The Phase 3 analytical workflow is implemented. **Direction & Probability** calculates descriptive
probabilities and returns for the last computed rules, with matched-date baselines,
neutral policies, a direction chart and export. MN1 is supported and tested live.
Exploratory Wilson, ordinary t, HAC and block-bootstrap previews are implemented.
Single-cohort fixed-rule/feature final families can now be frozen before one
protected opening. Walk-forward previews are implemented; robust forecast-loss
inference and locked model/search integration remain pending.

Double-click **Open_Indicator_Lab.pyw** in the repository root. **MT5 & Data** now
connects, prepares the lab worker, extracts selected settings and opens results
without commands. Select recent closed bars or calendar dates; retained jobs can
be observed, cancelled or explicitly retried. Actual Waddah GUI checks pass.

In **Indicator Library**, open the advanced tools to back up or restore saved
indicator settings. Connect and refresh the target library first to match exact
indicator binaries automatically. This settings backup does not include research
results or holdout records.

Test environment: CPython 3.10 x64. Dependencies are pinned in
pyproject.toml; the complete tested environment is in requirements-tested.txt.
This is a development setup, not an installer or packaged release.

The Windows portable workflow uses the checksum-pinned standalone CPython
3.12.16 runtime from python-build-standalone. The older CPython 3.10.0 environment
is retained for regression comparisons, but Python 3.10 reached end of life on
2026-10-01 and should not be used for a security-maintained release. To prepare
the newer runtime without a system-wide Python installation and build a test ZIP:

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/get_test_python.ps1 -Destination build/python312
.\build\python312\python\python.exe -m venv .venv312
.\.venv312\Scripts\python.exe -m pip install -r requirements-tested.txt
.\.venv312\Scripts\python.exe scripts\build_portable_windows.py build artifacts\portable-test
.\.venv312\Scripts\python.exe scripts\build_portable_windows.py verify artifacts\portable-test
.\.venv312\Scripts\python.exe scripts\build_portable_windows.py archive artifacts\portable-test --output artifacts\portable-test.zip
~~~

The unsigned ZIP excludes research data and logs. Verify its SHA-256, extract
it to a short writable folder, and open `Open Indicator Lab.cmd` without elevation.
Very deep installation paths can prevent Windows from loading bundled DLLs.
The package supplies Python; see `START_HERE.txt` if startup or MT5 setup fails.
Portable worker preparation stages and compiles a versioned worker for the
selected terminal. The packaged GUI passed a live EURUSD_o,M5 readiness probe;
leaving the chart field blank selects the active MT5 chart automatically.
Other terminal cases and clean-machine installation remain unverified.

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
remain explicitly in source clock. Inference previews are exploratory; no locked final validation is claimed.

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
