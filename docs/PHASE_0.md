# Phase 0 inspection and first milestone boundary

Inspected on 2026-12-08, before implementation.

## Repository

- Root main tracked origin/main, at 311f389. No application existed.
- Root tracked .gitmodules and MT4-5-IndicatorCollection, commit
  00ded718235cfc26d39ea74522a1275ca744cbdc; both working trees were clean.
- Owner-supplied specification was untracked. Its contents are preserved.
- No applicable AGENTS.md was found in the repository or ancestor directories.
- Collection contains MT4/MT5 indicator sources, shared includes and an MQL5
  NormalizedCloseDifference test script; its documentation reports earlier
  compilation, which is not evidence of executing those tests in this project.
- Some collection sources depend on a parent project's MQLTradingLib; this
  checkout does not contain that dependency. Broad compilation is not assumed.

## Installed environment

- Windows, PowerShell, CPython 3.10.0 x64; another Python 3.9 installation exists.
- MetaEditor and terminal executable at C:\Program Files\MetaTrader 5,
  both file version 5.0.0.6230.
- Workspace is inside terminal data directory
  D0E8209F77C8CF37AD8BF550E51FF075/MQL5/Shared Projects/ForexPredictor.
- Global NumPy 1.26.4, pandas 2.3.3, pytest 9.1.1 and MetaTrader5 5.0.6090
  were available. PySide6, PyArrow, DuckDB and statsmodels were absent.
- A separate .venv is used. Its original pip 21.2.3 could not install a
  pyproject-only editable project; upgraded that environment's pip to 25.3.
- Installed EX5 files are accessible, including Examples and user indicators.
  Accessibility is not compatibility or runtime acceptance.
- Terminal discovery initially returned (-10005, IPC timeout). See the
  validation report for subsequent attempts. No account credentials are read
  or logged by the application.

## Owner decisions

Owner accepted the proposed defaults in this conversation: PySide6/Qt desktop,
atomic files under the selected terminal's MQL5/Files, synthetic EURUSD H1 pilot,
built-in MA live reference. These are provisional and recorded in ADRs.
This existing repository is the implementation location.

Still unresolved: real broker symbol mapping, requested live dates/timeframes,
the pilot custom indicator and buffer, its sentinel/shift/availability semantics,
UTC mapping, GUI chart library, final packaging/license choices, real cost and
execution policies. These do not prevent offline Phase 1 validation.

## Risks and explicit pilot limits

| Risk | Current handling / gate |
|---|---|
| Current candle or MTF leakage | Closed source bars only; decision at next actual open; shifted/delayed/MTF profiles unsupported in this pilot |
| Historical values differ from as-of values | Non-repainting assumption is labelled; no sequential validation claim |
| CopyBuffer position/order errors | Batch time-range copy, CopyTime timestamp equality and stable repeated CopyRates checks; runtime Data Window check still required |
| Loading/short history | Bounded retries and explicit errors; requested/actual ranges recorded; full requested-date coverage remains unverified |
| Warmup depends on loaded prehistory | Declared first-N-row exclusion; actual older terminal history may vary; no overlapping-range cache reuse yet |
| Missing/custom sentinel or colour-only buffer | EMPTY_VALUE/nonfinite become NA; zero remains valid; unknown role retained; custom sentinel adapters deferred |
| Default EX5 loading fails or needs DLL/licence | Explicit error; no security changes, decompilation or licence bypass |
| EX5 file changes during extraction | Python hashes before submit only; hash time-of-check risk remains; not accepted as a verified extraction-time binary hash |
| Clock ambiguity, DST/session calendars | Raw MQL datetime stored without UTC conversion or session classification |
| Local files can be modified by another process | Hashes detect accidental corruption, not authenticity; source and copied snapshot are verified |
| Windows file rename/share semantics | Same-directory temp/rename and final marker; crash/restart/error paths need terminal acceptance |
| Memory and GUI responsiveness | Max 100,000 worker rows; 256 MiB bundle member limit; background import and 500-row preview; large-job performance unbenchmarked |
| Old Python patch, dependency/toolkit distribution | Isolated pinned development environment; interpreter upgrade and packaging reviewed before Phase 7 |
| Inference inflation / misleading metrics | No p-values, models, significance, profitability or confidence score in this slice |

## Work boundary and phase gate

Phase 0 establishes architecture, contracts, GUI shell and offline fixture.
Small Phase 1 path: immutable CSV bundle → validation → Parquet/catalog →
exact h-bar targets → desktop tables. Add compilable real worker and clear
terminal-side acceptance steps.

Do not start Phase 2 until reporting this result and the unresolved Phase 1
runtime checks to the owner. Compilation, mocked discovery and synthetic data
do not close those runtime checks. No unimplemented requirement is removed.
