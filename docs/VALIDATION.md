# Actual validation — 2026-12-08

Follow-up connection investigation: see MT5_IPC_DIAGNOSTICS.md. The results
below remain the original Phase 0/1 snapshot.
First real worker extraction: see PHASE_1_LIVE_VALIDATION.md.

Scope: Phase 0 foundation and the smallest Phase 1 offline path. Phase 1 terminal
acceptance is incomplete. Phase 2 has not started.

## Environment and decisions

Windows x64, CPython 3.10.0, isolated .venv, pip 25.3. Tested dependency pins are
in requirements-tested.txt. MetaEditor and terminal executable file versions
are 5.0.0.6230. PySide6/Qt, per-terminal local file IPC and the synthetic EURUSD H1
pilot were explicitly accepted as provisional by the owner.

Root began at main 311f389, indicator submodule at
00ded718235cfc26d39ea74522a1275ca744cbdc. The submodule remains clean and unchanged.
The owner's specification is preserved, SHA-256:
2c252bc3d9d5588589490ceaa0b89245659e2d0d3a69e7c64db0103ee6c7af21.

## Commands actually executed and results

| Command / check | Actual result |
|---|---|
| python -m venv .venv; isolated pip install | Environment created; Qt, storage and application dependencies installed |
| Initial editable installation with pip 21.2.3 | Failed: pyproject-only editable unsupported by that pip; upgraded isolated pip to 25.3, installation then succeeded |
| .venv/Scripts/python -m pip install -e ".[test,mt5]" | Succeeded, editable application and pinned direct dependencies |
| .venv/Scripts/python -m pip check | No broken requirements found |
| .venv/Scripts/python -m pytest -q --junitxml=artifacts/pytest.xml | **57 passed in 1.32 seconds; no warnings reported** |
| powershell -NoProfile -ExecutionPolicy Bypass -File scripts/compile.ps1 | Worker: **0 errors, 0 warnings**, 1284 ms; ReferenceClose: **0 errors, 0 warnings**, 425 ms |
| indicator_lab demo examples/synthetic | Created deterministic 36-row explicit synthetic bundle |
| indicator_lab import examples/synthetic --store data | Raw preserved, validated Parquet and SQLite catalog created |
| indicator_lab analyze examples/synthetic --horizons 1 2 3 5 10 --output artifacts/pilot | Succeeded; full target Parquet and summary JSON written |
| python scripts/gui_smoke.py | Real Qt offscreen window: 36 rows, ten tabs; PNG saved and visually inspected |
| Read-only official MT5 initialize against explicit installed terminal | **Failed with (-10005, IPC timeout)** on two sandboxed attempts and one outside-sandbox diagnostic attempt |

Compiler history: initial worker build had a version-format warning and an
unsigned file-size conversion warning; corrected both. The installed compiler
requires nonzero MQL Market version metadata, so property 1.000 is used, separate
from application development version 0.1.0 and protocol version 1. Final clean
builds above are the acceptance evidence.

GUI history: initial offscreen render had missing font glyphs and excessive
context-row expansion. Actual image inspection found this despite passing
value tests. Explicit installed Segoe UI loading and layout stretch fixed the
render; final image is readable. This is not interactive Windows GUI acceptance.

Synthetic dataset ID:
97c67807b04505fb189aa254f026040a4da8e829f2bda97f1a55cda53a77f3b7.
Diagnostics: 36 rows, two warmup rows, two missing buffer values, one 48-hour
gap beyond ordinary spacing. Values of zero remain valid.

| Horizon (actual bars) | Eligible rows | Missing endpoint rows |
|---|---:|---:|
| 1 | 32 | 1 |
| 2 | 31 | 2 |
| 3 | 30 | 3 |
| 5 | 28 | 5 |
| 10 | 23 | 10 |

Warmup, missing-buffer and missing-endpoint reason counts are separately
reported and can overlap. No label filling, profitability or significance
analysis was performed.

Raw local evidence is in artifacts/pytest.xml, artifacts/compile-IndicatorLabWorker.log,
artifacts/compile-ReferenceClose.log, artifacts/gui-smoke.png and artifacts/pilot/.
These generated artifacts are Git-ignored. A small source/hash/result snapshot
is retained in docs/evidence/phase0-phase1.json.

## What these tests establish

Hand arithmetic and actual-bar indexing; exact specified raw/percentage target
units; missing tails/flats/zeros; overflow and invalid input handling; preserved
negative finite prices; synthetic causal driver relation; bounded future-label
mutation effects; semantic import rejection; integrity and raw preservation;
Parquet round-trip and DuckDB queries; catalog idempotency; IPC client locks,
timeout/cancel audit; mocked read-only terminal API; actual background Qt import,
error state and readable offscreen rendering. No failures were bypassed.

## Remaining acceptance blockers

1. Official Python/terminal IPC could not initialize; root cause remains
   undiagnosed. Do not equate this timeout with absent broker history or a
   specific security setting. No settings were changed.
2. The worker and reference were compiled in the workspace but were not deployed
   or attached to a chart. No actual CopyRates/CopyBuffer extraction was executed.
3. Built-in SMA, ReferenceClose and accessible user EX5 have not been compared
   manually against MT5 Data Window. Exact alignment, missing mapping, timer
   behaviour, cancellation/restart and broker compatibility remain unverified.
4. Real broker symbol, historical dates and pilot custom indicator are still
   owner choices. UTC/DST mapping, warmup convergence, requested-range coverage
   and extraction-time EX5 hash guarantees remain open.
5. No statistical reliability, holdout, multiple-testing, model, profitability,
   large-job benchmark, interactive user acceptance or installer validation
   is claimed.

Next gate: follow MT5_ACCEPTANCE.md, capture sanitized real-terminal evidence,
then report Phase 1 status before beginning Phase 2.

## Changed-file inventory

- Root: README.md, CHANGELOG.md, FUTURE_WORK.md, .gitignore, pyproject.toml and
  requirements-tested.txt. The supplied specification remains unchanged.
- Python: domain/contracts, bridge/client, raw/Parquet/catalog storage, primary
  targets, fixture generator, CLI, structured stderr logging and Qt shell.
- MQL5: IndicatorLabWorker.mq5 and ReferenceClose.mq5.
- Tests: unit target/storage/bridge checks and offline CLI/Qt integration.
- Examples: deterministic synthetic data.csv, manifest.json and COMPLETE marker.
- Scripts: actual MetaEditor compilation and offscreen Qt smoke.
- Docs: inspection/risks, architecture/entity contracts, three ADRs, protocol,
  methodology, requirements ledger, tests, terminal acceptance and this report.

No changes to existing indicator sources, tracked submodule pointer, or remote
branches. No commit/push or deployment was requested or performed.
