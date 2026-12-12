# Requirements and milestone ledger

## Restricted acceptance integration ? current work

For delivery the user selected MT5's source clock and waived independent UTC
verification as a prerequisite. Sampled worker, Python and tick coordinates agree;
one directly read Data Window candle also matched the Python and worker output.
This is sample-level evidence. Native UTC alignment remains unverified and FX
protections remain in force. See `FINAL_ACCEPTANCE.md`.

A CPython 3.12.16 Windows candidate replaces the end-of-life 3.10.0 runtime in
the portable workflow; local strict 3.12 and 3.10 suites passed 734 tests each
before the final packaging-provenance test was added. The candidate passed a
standard-user isolated startup and synthetic analysis and a Windows Qt
startup/shutdown. The user waived independent clean-machine manual acceptance;
it was not performed. Fresh final-commit CI remains necessary.
The package build records the Git revision and tracked dirty state and copies only
Git-tracked application sources. Historical summary chart and table pages are
bounded at 1,000 rows, with hover inspection and no implied time axis. Retained
targets load and verify off the UI thread, preserve artifact identity, and use
unambiguous endpoint coordinates with UTC labels only for explicitly verified
UTC sources; the user waived real-workspace inspection and screenshots, which were
not performed. Synthetic
null reports add planned-trial conservative failure rates; market, fitted-model,
and general nominal coverage remain unsupported. An independent 200-trial IID
fitted/refit diagnostic now reports unconditional and conditional targets with
all trial and refit outcomes retained; its narrow synthetic result does not
validate market or selected-model uncertainty. UTC mapping and native FX
safety gates remain unverified pending independent broker evidence.


Numerical-reference follow-up (2026-12-10): reproduced the paired-t precision
warning with exact binary inputs; independent Decimal variance is zero. Exact
and precision-limited ordinary t references now remain N/A with explicit reasons
and a versioned policy. Independent moments and df=4 closed-form probability
checks pass across large/small scales. Primary dependent inference and the open
finite-sample undercoverage investigation remain unchanged.

Known-output increment (2026-12-10): exact-binary contracts automatically populate
Waddah and five reference-family output declarations; edited settings receive
their own identities. The actual Windows Waddah path retrieves twelve names,
saves Fast_MA=10, probes outputs, previews the declared histogram and extracts
three buffers over 500 closed EURUSD_o H1 bars without imports/manual definitions.
Readability, unknown buffer count, discovery exposure and failed attempts remain
explicit. Multiple simultaneous preview panels and broader native acceptance
remain open. See ADR 0013, TESTING.md and VALIDATION.md.

The full primary specification is retained verbatim; this is a progress index,
not a replacement requirements list. Deferred means still required at its
milestone, unless the primary specification explicitly calls it optional/future.

Current integration checkpoint (2026-12-10): PR #5 merged as 574cd3d after
488 local regressions and fresh passing CI, including tied-clock batch ordering.
Native Inputs accessibility exposes blank labels on build 6380; automatic
supported preset export now retrieves actual names/defaults for Waddah (12),
ReferenceProfiles (5) and ReferenceTyped (15), with verified cancellation and
exact observed-value checks. The visible Windows editor flow works without
schema imports. See ADR 0012 and VALIDATION.md. Broader native acceptance,
human labels/groups/enums, profitability and packaging remain open. Current rows
below reflect the implemented statistics, campaign and bounded CPU modules;
older phase-checkpoint narratives remain historical evidence.

Saved-settings follow-up: legacy numbered inputs refresh on Edit settings using
separately observed factory metadata. Saved edited values remain immutable;
native ReferenceTyped retained a true boolean and scale 2.5 while its metadata
kept false/1.0 defaults. PR #6 merged as 2290db7; the saved-settings follow-up merged as PR #7 / 6dc933b after 511 local tests and fresh CI.

Desktop audit follow-up: compact visible context, readable header/output names,
reachable primary actions, boolean checkboxes and batch-first history are
implemented. 517 local tests pass; guarded native mouse workflows and 30 page
checks pass at normal/125% application scaling. This is automated acceptance,
not human sign-off or completion of profitability/packaging. See TESTING.md.

| Spec area | Milestone | Current evidence / outstanding work |
|---|---|---|
| 0 instructions, inspection, incremental delivery | 0 | Inspection, ADRs, offline foundation and incrementally tested Phase 1/2 slices |
| 1 product, research only, canonical markets, dates/horizons | 0â€“3 | No trading calls, horizons implemented; actual broker mapping and date choices open |
| 2 desktop and independent engine | 0â€“1 | Qt shell, background import, CLI, local storage; charts/packaging later |
| 2 official Python discovery | 1 | Real automatic/explicit-path access restored after owner closed frozen instance; 376 symbols and ten closed EURUSD_o H1 bars verified |
| 2 MQL extraction, versioned IPC, counts/alignment | 1â€“2 | Bridge 0.16 adds MN1 and bounded source graphs, effective/returned descriptors and release diagnostics; configured buffers/timing and external MTF joins verified; hidden adapters and clock mapping remain open |
| 2 discovery library, duplicate paths, typed parameter editor and buffer probes | 2 | Inventory, typed/enum metadata, presets, bounded wizard and source editor implemented; graph axes, probe shifts and causal source adapters still required; no count inferred |
| 2 optional sequential tester snapshots, wrappers | later optional | Deferred; dynamic pilot explicitly rejects tester mode |
| 3 provenance, clocks, raw data integrity, closed bars | 0â€“1 | Checksummed schema, immutable raw, Parquet/catalog; clock and coverage flags unverified |
| 3 declared shifts/availability and fully closed MTF alignment | 2 | Native shifts, source-bar publication delays and external fully closed joins implemented; 3 native H4/H1 inputs, 4 independent join cases, provenance and GUI verified; hidden/source dependencies remain required |
| 1 full MT5 timeframes and broker selection | 2 | Fixed timeframes and calendar-aware MN1 supported; GUI terminal/symbol/job controls and real monthly extraction verified; cross-terminal provisioning/acceptance remain |
| 3 raw/% primary targets, endpoint/flat/missing | 1 | Hand-calculated and synthetic tests; arbitrary positive fixed-timeframe horizons |
| 3 future body/extremes/range/volatility, neutral policy and baselines | 3 | Implemented separate body/extrema/range/volatility labels, declared neutral modes and matched baselines; hand and GUI references pass |
| 4 definitions/configurations/multiple buffers and saved profiles | 2 | Immutable entities/profiles and parameter lists/ranges/plans implemented; five source-backed families and factory defaults verified live; source dependencies and full batch grids remain required |
| 4 safe visual/AST rules, event/state, missing/conflicts, trace previews | 2 | Safe typed DAG/nested groups and exact chart/trace exports implemented; hand/future-mutation/Qt tests and Waddah array references pass; richer visual historical patterns and interactive acceptance remain |
| 4 all normalization and binning methods | 3 | Raw/fixed/discovery/rolling/price/ATR/discrete transforms and manual/width/quantile bins implemented; fit only discovery, retain ties/empty/overflow; mutation/GUI tests pass |
| 5 ten integrated tabs and global comparison UX | 0â€“7 | Data/library/rules/direction/relationships/horizons/comparison/reliability and locked native final-family paths work; full batch history/profitability and final unified context/desktop acceptance remain |
| 5 all plots/exports/relationship metrics, horizon/regime/comparison | 3â€“4 | Phase 3 core implemented: relationship diagnostics, purged logistic preview, regimes and multi-dataset own/common Comparison with references/coverage/pairs/ranks/distributions/heatmaps; Phase 4 previews add CI/p/q; integration across every result context remains |
| 6 Wilson, HAC, block bootstrap, robust flags, statistical interpretations | 4 | Single-dataset, matched-comparison and forecast-loss inference implemented; ordinary-reference precision guards independently verified; two 500-trial null studies and 36 direct Bartlett reference cases retain finite-sample undercoverage limitations; hypothetical HAC power/MDE implemented, not a sample-size guarantee; predeclared variance-break paired-null diagnostic added without changing production inference; separate conservative max-HAC synthetic calibration freezes a cutoff before independent evaluation, counts unavailable cells as failures and reports exact upper bounds (703 strict tests and independent synthetic study passed: stationary 2/200 and variance-break 5/200 composite failures, critical 3.177627354000856; no market or nominal-coverage certification). Optional exploratory comparison sensitivity applies that fixed cutoff to the existing HAC standard errors, retains original inference and adjusted p-values, reports out-of-study settings and unavailable rows, and binds the cutoff and study provenance into audit/export/replay (initial PR CI passed; integrated work requires fresh current-head CI). No frozen inference change. |
| 7 Holm/BH/BY, predeclared families, holdout and walk-forward/purging | 4 | Single-cohort fixed-rule and static frozen logistic families, common paired forecast-loss inference, exposure/prefix guards and one-time final opening implemented; expanding/rolling purged walk-forward and fold audits tested. A retained 2,000-trial IID global-null diagnostic compares adaptive selection with Holm correction and independent evaluation; see `docs/FINAL_ACCEPTANCE.md` for results and limitations. Broader cohorts/updating-model final plans and full-procedure selection uncertainty remain open |
| 7 SPA/Reality Check/Romano-Wolf, dependent validation | later validation | Deferred with reference-library/API feasibility review |
| 7 planned grids/budgets, trial registry, cache/cancel/resume/performance | 5 | Persistent parameter extraction/discovery workflows, coarse/refinement lineage, budgets, deterministic IDs, checked caches, searchable paginated history, cancel/checkpoint/resume and Windows CPU/memory bounds implemented/tested; actual 120-job/20000-bar workload: serial 52.273s, two workers 30.585s, exact frames/raw bytes preserved; broader production-scale acceptance remains |
| 8 simulation, complete costs/accounting/logs/sensitivity | 6 | Long/short next-open and horizon-close/SL/TP/gap exits, declared ambiguity, reversal/independent policies, fixed/notional/stop-risk sizing, explicit spread/slippage/commission/elapsed or calendar carry, current point-swap scenarios, pending/unresolved logs, equity/drawdown, MFE/MAE/exposure bounds, turnover and audit/export implemented. Native normal/150% policy workflows pass. Historical FX uses bounded, clock-checked point-in-time quotes, with deferred retrieval in frozen final evaluation. Historical UTC mapping now supports explicit bounded independent-anchor intervals in a separate assessment tool; no native verification flag is set. Existing worker clock alignment, fresh native holdout validation and uncertainty calibration remain open. |
| 9 end-user acceptance, install/packaging/export/backup | 7 | Local portable test build, integrity manifest, data-excluding ZIP and isolated synthetic startup/analysis checks added. Packaged GUI automatically selected EURUSD_o,M5, compiled and attached a versioned worker, and passed a live two-row probe. Indicator settings backup/merge and exact-binary rebinding are implemented; workspace ZIP archive and CLI/GUI recovery capture retained data, SQLite snapshots, known source bundles and ledger evidence, reconnect verified completed results and never reopen archived holdouts. Eligible discovery, completed extraction and standalone combined workflows can be re-registered using the current ledger and exact trial-family checks; extraction requires the same terminal/feed, and combined workflows require the same research engine and dependencies. Prepared-workspace settings and shared-ledger backup, dedicated activation pointer, and GUI ledger preflight passed strict CI (689 tests). Persistent desktop startup selection, explicit return to the original workspace, and CLI preparation/selection are implemented; strict CI passed (691 tests). Archived plans are not reactivated automatically. Read-only archived campaign/stage history and automated portable package workflow added; portable build and relocation checks passed. New coarse-campaign registration from archived definitions supports exact binary/input/buffer rebinding to a new terminal on the same feed/symbol/timeframe/source-clock cohort and a fresh reserved period (703 strict regression tests passed). Complete archived coarse-family registration with explicit stage-to-extraction mapping, preserved stage order and a durable fail-closed registration intent passed strict CI (706 tests). No old attempts, refinements, finalists or final reservations are restored. Adaptive refinement reuse requires new decisions from new results; explicit protocol-3 source-graph variants now register through the extraction and campaign planner, with GUI/CLI input and exact dependency-preserving terminal-scope normalization (713 strict regression tests passed); explicit transitive related-market protection declarations, GUI/CLI registration and monotonic version-2 protection archives passed strict CI (719 tests). Declared related feeds with incomparable clocks conservatively block freshness across all their periods. Verified cross-feed clock/feed equivalence and executable cross-feed rebinding, broader source coverage, native/large-workspace tests, other terminal cases and broader workspace validation remain unverified; the user waived the independent clean-machine manual test. |
| 10 cross-indicator analysis and models | future | Explicit future work; multiple buffers of one indicator remain Phase 2 |

## Phase gates

2026-12-09 selected-indicator checkpoint: Waddah Attar Explosion source-default
buffers 0/1/2 passed 500-row live independent checks; source-unwritten buffer 3
failed a bounded probe and is explicitly unusable. Build-6380 reload and exact
post-reload repeat passed. This remains a manual Phase 1 profile, with Data
Window/UTC and remaining lifecycle acceptance gates open. See
[Waddah validation](WADDAH_PILOT_VALIDATION.md).

Subsequent Phase 1 acceptance: [lifecycle and Data Window checks](PHASE_1_LIFECYCLE_VALIDATION.md)
verify missing/zero/sentinel cases on 80 rows, bounded invalid-buffer/symbol
failures, retained timeout and active cancellation. Eight native displayed bars
match; five fixture-case captures were visually inspected. Worker restart,
second-instance rejection and historical clock mapping remain open.

- Phase 0: baseline inspection, owner toolkit/IPC/pilot choices, ADRs, schemas,
  offline fixture and shell. Implemented; final evidence recorded in VALIDATION.md.
- Smallest Phase 1 offline path: import â†’ validate â†’ store â†’ exact targets â†’ Qt.
  Actual test evidence required and recorded.
- Phase 1 live: real terminal discovery, worker extraction, default built-in MA,
  accessible custom EX5, manual Data Window agreement/missingness, source-clock
  verification. Discovery/history probe verified; remaining checks stay open
  where evidence is absent. See MT5_IPC_DIAGNOSTICS.md.
- Phase 2 onward: report this milestone to owner before proceeding.

## Later acceptance tests explicitly retained

Phase 2: duplicate paths, unsupported indicators, missing data, cancellation,
buffer index/shift, warmup, default inputs, multi-buffer semantics, event/state.

Phase 3: hand-calculated every target, candle-body versus close-return, exact
endpoints, crossover/compound rules, eligible samples, null and causal synthetic
datasets, injected leakage detection and future-mutation invariance of features.
Current mutation tests cover primary targets, causal feature operators and
forecast training/prediction invariance to later labels; model tests also cover
purging, numeric replay and unseen validation classes. Full locked holdout and
walk-forward leakage checks remain Phase 4 work.

Phase 4: reference-library values, fixed seeds, empty/small/one-class samples,
correction examples, split purging/holdout immutability, dependent-null Monte
Carlo experiments with uncertainty on empirical rates.

Phase 5: parameter/feed/hash invalidation, no duplicate jobs/hidden trials,
determinism, safe resume and measured resources/runtime.

Phase 6: hand long/short/cost examples, gaps/overlap/SL-TP ambiguity/swaps,
missing contract data, no look-ahead fills, complete gross/net accounting,
equity/drawdown and no trade submission.

Phase 7: actual supported Windows GUI acceptance and package installation,
documentation, backup/export and reproducibility on a clean environment.
