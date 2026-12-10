# Validation evidence

## Execution-policy follow-up — 2026-12-10

Full strict suite: 562 passed in 179.58s, exit 0, no warnings. Focused policy
checks cover both directions and all three same-bar ordering policies, first-
quote gap stops, bar-close exits, known-path excursions, reversal fees, independent
event accounting, sizing/future mutation, source-calendar triple/boundary charges,
adverse unknown-time carry and excluded unresolved scenarios.

Actual guarded Windows workflows passed in 9.328s normally and 9.156s at 150%.
The retained 500-bar Waddah sample with slope signals exercised 33 reversals and
20 ambiguous SL/TP bars under the declared stop-first rule. Risk-sized/calendar
scenario: 330 completed trades; independent scenario: 396 completed events,
with portfolio equity/drawdown correctly unavailable. Current point-swap metadata
(mode 1, long -10.84 / short 0.254, triple-day enum 3) was converted into a
declared scenario. This does not verify historical rates or rollover hour.

The first policy-driver attempt stopped before data load on a thread/UI-state
race; it now waits for completed visible states. All failed/intermediate records
are retained. Final chart views were inspected; source bytes and export hashes
remain verified. See docs/evidence/execution-policies.json. Human final acceptance,
tick fills, actual historical broker charges and market profitability are not
claimed. Calendar mode and current-swap units were checked against the
[official swap definitions](https://www.mql5.com/en/book/automation/symbols/symbols_swaps).

## First profitability execution slice — 2026-12-10

Hand calculations verify long ask/short bid fills, spread once, adverse slippage
on both sides, commissions, signed elapsed-day carry, gap opens, volume/currency
constraints, pending positions, liquidation equity and unchanged prior entries
under future-price mutation. Unknown costs/contract/conversion assumptions fail;
gross zero costs require explicit selection. GUI/CLI calculations match exactly,
all exported members verify and attempts/cancellation remain registered.
Scenario identities additionally bind the loaded execution source, numerical
library versions and exact input/trace fingerprints. Open-position entry fees
are explicitly logged and reconcile with realized balance.

Native Windows mouse workflows passed in 6.187s at normal scale and 6.313s at
150% scaling, using the retained 500-bar Waddah data and existing workspace
exposure ledger. Current EURUSD_o contract metadata was read without inspecting
the account. Both explicit gross and artificial declared-cost scenarios ran and
exported. Actual costs, profitability and broker/tick fills are not claimed.
The first driver missed the checkbox indicator and stopped; the second run
exposed collapsed-canvas warnings. Corrected final runs have visible/reachable
charts and no such warnings; screenshots were visually inspected.

Evidence: docs/evidence/profitability-fixed-horizon.json and
artifacts/profitability-gui-release/, profitability-gui-release-scale150/.
At 150%, vertical scrolling is required to see the entire chart; explicit bounds
checks confirm it becomes fully visible. This is automated native acceptance,
not human final sign-off. See ADR 0014 for first-slice assumptions and remaining
mandatory Phase 6 requirements. The linear contract formula was checked against
the [official MQL5 symbol calculation modes](https://www.mql5.com/en/docs/constants/environment_state/marketinfoconstants).
Final strict regression: 547 passed in 177.42s, exit 0, no warnings.

## Native/statistical/batch acceptance checkpoint — 2026-12-10

Seven isolated native compilations and exact-chart recovery pass. Two 500-trial
null studies retain finite-sample coverage limitations despite independent
arithmetic checks. A 120-job actual 20,000-bar workload completes in 52.273s
serially / 30.585s with two bounded workers, with exactly equal frames and raw
bytes preserved. Full strict regression: 532 passed in 185.27s, no warnings.
See [detailed evidence and limitations](NATIVE_STATISTICAL_ACCEPTANCE.md).

## Ordinary-reference numerical investigation — 2026-12-10

The frozen-logistic raw/conditional-binary case has six exactly equal baseline
log losses (0.6931471805599453) and six exactly equal model losses
(0.20480473784362876). Decimal arithmetic on the exact binary floats confirms
zero variance of differences. The old scaled NumPy standard deviation was
1.2161883888976234e-16 solely from mean-rounding; SciPy warned but returned
p=3.299399839948325e-80 and a nearly zero-width reference interval.

Exact-constancy detection now precedes variance estimation. The existing SciPy
1.15 ten-epsilon relative-deviation diagnostic for near constancy becomes an
explicit N/A reason, without suppressing warnings. Nonconstant cases at scales
1 and 2**(+/-500) agree with independent 100-digit Decimal moments and the
closed-form two-sided Student t tail at four degrees of freedom within 1e-14
relative tolerance. Five standalone cases passed with RuntimeWarning treated as
error; 24 focused tests passed in 6.47s under that same strict warning policy.

This changes ancillary ordinary t references, not primary HAC/bootstrap methods,
family corrections, observed effect sizes or coverage claims. New results record
ordinary-t.v2-explicit-precision-guard; preview identities include that policy.
Completed historical artifacts are retained and are not rewritten. Their old
degenerate reference entries should not be interpreted as valid significance.
See docs/evidence/reference-precision.json and scripts/validate_reference_precision.py.
The installed implementation and [SciPy's paired-test definition](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.ttest_rel.html)
were inspected; this is a numerical diagnostic, not validation of nominal
finite-sample coverage under dependence.
Final full strict regression: 532 passed in 192.68s, exit 0, no warnings,
with RuntimeWarning treated as error. The original warning now has an explicit
unavailable-reference result rather than a suppressed warning.

## Guided Waddah workflow — 2026-12-10

Actual native Windows Qt automation passed in 28.687 seconds against the installed
Waddah EX5 hash eb8f5374790222245508c8a480939c687e1a024fa73eaec1c5e1143aab1a0e46.
The isolated library had no saved configuration/schema. It retrieved all twelve
real names, edited Fast_MA from 20 to 10, saved settings, probed indices 0–3,
populated explicit names/roles/missing codes/timing, previewed the declared
histogram, saved outputs and automatically extracted all three selected buffers.
The raw extraction contains 500 closed EURUSD_o H1 bars. Index 3 failed after
three attempts with CopyBuffer error 4806; total buffer count remains unknown.

The screenshot was visually inspected: readable named outputs and histogram
under candlesticks, with continuation visible. Raw values remain unchanged;
preview is discovery exposure, not an untouched holdout. This verifies this
binary/settings/market path, not universal compatibility, human final acceptance,
new MQL compilation, statistical coverage or profitability. Evidence:
docs/evidence/waddah-guided-gui.json and artifacts/waddah-guided-gui-002/.
Full regression gate: 527 passed in 169.76 seconds, exit 0; one retained paired-t
precision warning, independently under investigation.

## Responsive desktop — 2026-12-10

Guarded real Windows mouse input completed the explicitly synthetic research
workflow and all ten pages at three sizes, at normal and 125% application scaling.
Every recorded frame fits the available screen; primary signal/reliability/
comparison actions are reachable. The initial denied foreground activation sent
no click; the subsequent verified retries passed. See TESTING.md and
docs/evidence/desktop-usability.json for results and remaining acceptance limits.
Full local suite: 517 passed in 165.49 seconds, exit 0, one retained paired-t warning.

150% mouse checks also passed; requested sizes clamp to one actual 1256x640
logical area. Initial input/output dialogs exceeded that screen; their bodies
now scroll while main actions remain outside the scroll area. Remeasured frames
fit, and the actual compiled-only legacy input flow passed at 150% in 9.391s.

## Legacy saved-name recovery — 2026-12-10

Compiled-only ReferenceTyped's fifteen names were retrieved through the actual
Windows Edit settings flow in 9.344 seconds. Its saved true boolean and scale
2.5 stayed unchanged; factory metadata retained false/1.0. Cancelling the editor
left the original configuration bytes/identity unchanged. Evidence:
artifacts/native-inputs-legacy-gui-001/results.json and edited-values.png.
Full local suite: 511 passed in 159.77 seconds, exit 0, one retained paired-t
precision warning. See TESTING.md for reproduction and remaining limits.

## Native input metadata checkpoint — 2026-12-10

The production native exporter passed fresh worker-default comparisons for the
exact repository-installed Waddah (12 inputs), ReferenceProfiles (5) and
ReferenceTyped (15) binaries on MT5 build 6380. Their installed directories
contain EX5 files without adjacent MQ5 source. No source parser or imported
metadata was used for these native-name checks. The research fixture sources
remain available in this repository; this is not commercial EX5 compatibility.

Every exported ordered value matched IndicatorParameters, and each properties
dialog was cancelled without confirming attachment or applying settings.
The first validator run refused four same-named Waddah copies; selecting the
explicit repository path resolved that ambiguity without substituting a binary.

A visible native Windows Qt workflow connected to MT5, selected ReferenceTyped
from an empty isolated library and opened fifteen actual named inputs in
5.219 seconds, without schema imports. It retained retrieved metadata and
cancelled the editor without saving a configuration. This automated desktop
check is not human final acceptance. Preset export does not expose human labels,
groups or enum choices; owner-drawn accessibility returned blank text.

Evidence: artifacts/native-inputs-acceptance-002/results.json,
per-indicator observation.json/preset files, and
artifacts/native-inputs-gui-final/results.json/named-editor.png.
Use scripts/validate_native_inputs.py and scripts/validate_native_inputs_gui.py
with fresh output directories to reproduce. No fresh MQL compilation or broad
broker/timeframe/shift acceptance is claimed by this increment.

Final full regression: 506 passed in 161.71 seconds, exit 0; one retained paired-t
precision warning. Dependency checks and Python compilation pass. See TESTING.md.

## Walk-forward increment, 2026-12-09

Expanding/rolling model windows, cutoff purging, embargo, past-window fitting,
unique test origins and pending-label forecasts are implemented. The full suite
passed 387 tests in 79.09 seconds. Retained Waddah data matched 20 independent
scikit-learn fits and 990 forecasts across four folds/five horizons; nine plots,
export hashes and numeric replay passed. Actual Windows rendering/close of the
saved preview passed without refitting. See TESTING.md for scope and artifacts.
These are exploratory previews, not fresh final validation or profitability.
Robust forecast-loss inference and locked fitted-model plans remain Phase 4 work.

## Locked final-family increment, 2026-12-09

Implemented and reference-tested one-cohort native fixed-feature/rule reservation,
safe research prefixes, frozen finalists/settings/primary metrics, atomic single
opening, permanent consumption on failure/cancel and saved-result reopening.
376 tests passed; the synthetic 1,200-row GUI lifecycle and Windows saved-result
check are detailed in TESTING.md. Real retained Waddah data was rejected as fresh
after seeding 177 legacy exposures. Fresh independent market validation remains
unverified. Locked fitted-model integration, broader cohort/alignment support, power/MDE
and safe interrupted-run recovery remain outstanding; Phase 4 is not complete.

Earlier native extraction checkpoint: [Phase 2 calculation sources](PHASE_2_SOURCES.md), 2026-12-09.
289 tests pass with no skips. Final worker and fixture compile cleanly. Nine
native cases, six rejection cases, actual handle-release calls, immutable reload
and Qt graph/root-only traces are verified. Initial descriptor-alias failures and
the inactive-tab smoke failure remain retained. Build-6380 evidence does not
establish arbitrary EX5/broker, statistical, cold-restart or package acceptance.
See [source evidence](evidence/phase2-sources.json). Phase 2 remains in progress.

Previous increment: [Phase 2 parameter metadata and profiles](PHASE_2_PARAMETER_PROFILES.md),
2026-12-09. 268 tests pass without skips. ReferenceProfiles compiles cleanly;
15 native completions plus a retained unsupported auxiliary negative are checked,
along with actual metadata/default editors and a Waddah 12-setting plan that
submits no jobs. Initial 4802/4806 reports are retained and distinguished from
accepted missing-value evidence. See [evidence](evidence/phase2-parameters.json).
Phase 2 source handles/jobs/MN1 and Phases 3–7 remain required.

Previous increment: [Phase 2 closed-source alignment](PHASE_2_MTF.md), 2026-12-09.
236 Python tests pass without skips. Three live H1/H4 inputs and four independent
join cases pass on existing bridge 0.14; actual Qt alignment/Waddah event traces
and immutable import are verified. No MQL build or permission change was needed.
See [retained evidence](evidence/phase2-mtf.json). Source dependencies, remaining
Phase 2 metadata/profiles/jobs UI and Phases 3–7 remain required.

Previous increment: [Phase 2 declared timing](PHASE_2_TIMING.md), 2026-12-09.
204 Python tests pass without skips. The updated worker and timing fixture
compile cleanly; live opposite-shift/delay cases, exact Waddah repeat and eight
configured acceptance regressions pass on bridge 0.14. GUI causal traces and
raw preservation are verified. See [retained evidence](evidence/phase2-timing.json).
MTF/source dependencies, other Phase 2 requirements and later phases remain open.

Previous increment: [Phase 2 probes and causal signal previews](PHASE_2_SIGNALS_AND_PROBES.md),
2026-12-09. 181 Python tests pass with no skips; four real bounded Waddah probe
observations, same-job timeout/resume/cancel and a three-buffer wizard extraction
are retained. All 500 raw rows match the reference, and state/event exports match
separate array calculations. [Evidence hashes and counts](evidence/phase2-signals-probes.json)
record the scope. Nonzero offsets/MTF and other Phase 2 requirements remain open;
no predictive, statistical, profitability or release claim is made.

Follow-up connection investigation: see MT5_IPC_DIAGNOSTICS.md. The results
below remain the original Phase 0/1 snapshot.
First real worker extraction: see PHASE_1_LIVE_VALIDATION.md.
Selected-indicator follow-up on 2026-12-09: see
[Waddah validation](WADDAH_PILOT_VALIDATION.md), including 500-bar independent
checks, build-6380 live reload and the 72-test regression suite.
Further Phase 1 checks: [missing values, Data Window and lifecycle](PHASE_1_LIFECYCLE_VALIDATION.md).
Recovery follow-up: [bridge 0.12 retry/exclusivity/replay](PHASE_1_RECOVERY_VALIDATION.md).
Phase 2 begins incrementally with [the implemented indicator library](PHASE_2_LIBRARY.md).
Phase 2 now also includes [typed configurations and simultaneous multi-buffer extraction](PHASE_2_CONFIGURATIONS.md),
with actual bridge-0.13 and edited/default Waddah tests. The overall phase remains open.

Historical snapshot below: Phase 0 foundation and the smallest Phase 1 offline
path. Later linked reports supersede the corresponding historical blockers;
Phase 2 library work has now started. No later phase completion is implied.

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
