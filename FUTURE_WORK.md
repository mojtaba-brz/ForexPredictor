# Future work and retained milestones

## Final acceptance priorities (2026-12-10)

- Indicator settings can be backed up and merged with exact-binary rebinding.
  Workspace archives now capture retained data, consistent SQLite snapshots,
  exact referenced/selected dataset bundles, exposure history and completed
  result files; CLI and GUI recover into a new inactive directory with
  monotonic exposure merging. Retained completed results are reconnected by
  verified family hash. Archived unfinished reservations are consumed, never
  made runnable. Eligible standalone discovery families can be re-registered
  from verified recovered sources in the current ledger without changing
  the original registry or trial semantics. Completed extraction families can
  also be re-registered against a matching recovered feed and terminal, without
  resuming old attempts. Interrupted recovery verification leaves both kinds
  of new plan unrunnable, including through combined workflows. Standalone
  combined workflows can be re-registered with exact extraction and
  trial families when the original research engine and dependencies match;
  campaign-owned workflows and old attempts are never resumed. A synthetic
  Windows Qt interaction verified this GUI registration without starting jobs.
  Remaining:
  full workspace activation (GUI comparison, walk-forward and probing now
  accept one explicit protection ledger and refuse to bypass a different
  existing local ledger), cross-terminal
  and campaign workflow relocation and broader historical
  result navigation; full native/large-workspace acceptance.
  Unregistered external artifacts and unfinished native jobs are not captured
  automatically. Settings-only backups still exclude results and exposure.

- Windows portable test builds start and run synthetic analysis from their own
  runtime after relocation. Packaged GUI worker preparation and automatic chart
  selection passed a live EURUSD_o,M5 readiness probe; verify other terminal
  cases and installation on a clean machine.
  PR #30 source: `artifacts/portable-workflows-check.zip` passed isolated startup
  and synthetic analysis both before and after ZIP extraction on this machine.

- Historical FX scenarios use point-in-time quotes and bounded MT5 retrieval.
  Verify native source-clock alignment before enabling MT5 ticks for existing
  worker datasets; the current five-year/200000-valuation budget still needs
  native large-window performance and coverage verification.
  Two native EURUSD_o H1 samples near March/October clock transitions matched
  worker bars, Python bars and tick-derived OHLC exactly; FX correctly refused
  their unverified UTC mapping. One live tick was roughly UTC+2, insufficient
  to establish historical offsets (`artifacts/native-clock-worker-comparison.json`).
  Verify deferred, predeclared final-period quote retrieval on a genuinely
  fresh native holdout once source-clock alignment is established.

- Frozen profitability now has a synthetic-tested one-opening workflow and GUI.
  Verify it on an actually fresh native holdout when available; the retained
  Waddah data has already been exposed and cannot be relabelled as fresh.
  Native historical currency conversion and interval calibration remain unverified.

- PR #13 merged as a9398d7. Profitability comparisons now include declared cost
  grids, benchmarks and uncertainty; the synthetic null experiment shows excess
  rejection in some cases and requires further investigation. Frozen OOS,
  historical FX conversion, persistent results and packaging remain outstanding.
  An independent 300-trial comparison-null run reproduced h5 mean-gap block
  interval exclusions of 25/300 for each tested block length; calibration remains open.

- PR #12 merged as bc6b7a9 after fresh strict CI. The next policy slice implements
  horizon-close/SL/TP/gap/ambiguity, reversal/independent policies, notional/risk
  sizing, declared calendar financing, supported point-swap scenarios and
  MFE/MAE/exposure bounds. Complete historical conversion, risk/uncertainty,
  benchmark/cost sensitivity and frozen OOS profitability next.

- PR #11 merged as c31d661 after fresh strict CI. Phase 6 now has its first
  fixed-lot, one-position next-open engine, dedicated GUI/CLI, explicit costs,
  current-contract lookup, audit and export path. Complete bar-close/SL/TP exits,
  reversals/independent overlap/sizing, broker rollover swaps, dynamic FX and
  complete risk/MFE/MAE/benchmark/sensitivity/OOS/bootstrap results next.

- PR #9 merged as faa74b2; automatic exact-binary output setup and histogram
  previews pass the edited Waddah native GUI workflow. PR #10 merged as 718c41b;
  the ordinary t precision defect is fixed, with 532 strict regressions passing.
- Current native compilation/recovery, larger scientific workload and independent
  coverage arithmetic checks pass. Finite-sample undercoverage remains an explicit
  limitation, not repaired by tuning. Broader Data Window/compatibility/human
  acceptance remains open. Next implementation priority is Phase 6 profitability,
  followed by packaging and final acceptance.

- PR #5 merged as 574cd3d after fresh passing CI; its tied-clock history defect
  is fixed. Native preset export now retrieves real names/defaults automatically
  for three documented cases, preserving source/profile fallbacks.
- PR #6 merged as 2290db7 after fresh passing CI and 506 local tests. Legacy
  numbered saved settings now refresh names on Edit settings while retaining
  edited values; the native edited boolean/numeric case and 511 local tests pass.
  PR #7 merged as 6dc933b after fresh passing CI on that follow-up.
- Broaden native names to more indicator families/builds/locales; native human
  labels, groups and enum choices remain unavailable through preset export.
  Partial/conflicting manual metadata and calculation graphs require separate
  explicit handling; do not flatten graphs or replace accepted constraints.
- Complete guided workflow interactive acceptance and application-wide Windows
  screen/scaling checks, followed by native extraction/recovery acceptance.
- Native Windows Qt Waddah guidance passed with the active protection ledger:
  500 EURUSD_o H1 bars, three outputs and recorded exposure; human acceptance
  and broader terminal cases remain open.
- Reconcile older ledger entries with current implementations, investigate
  statistical warnings/undercoverage, then finish profitability and packaging.
- The paired-t warning is independently reproduced: identical loss differences
  produced a fictitious positive NumPy variance. Explicit exact/near-constant
  guards now retain N/A reasons and versioned reference identities. Coverage
  simulations and independent broader inference checks remain separate work.
- Cross-indicator combinations remain explicitly deferred.

## Desktop usability follow-up

- Known Waddah/reference-family names, roles, sentinels and timing now populate
  automatically from exact-binary layout contracts. Live edited-input Waddah
  preview and multi-buffer extraction pass without imports/manual definitions.
  Add multiple simultaneous output panels, more source-backed contracts, and
  broader unknown-indicator usability acceptance; do not infer roles from values.

- The first audit's hidden primary actions, tall shared context, raw header IDs,
  initial raw-JSON history, empty saved-selector and premature manual buffer field
  are corrected. Real Windows mouse research workflows and 30 page/size checks
  pass at normal/125% application scale; 517 local tests pass. See TESTING.md.
- Continue improving raw result-table column labels, secondary captions and
  complex comparison/final-plan setup. Broader output previews/known mappings,
  keyboard/accessibility, higher scaling and human final acceptance remain open.

- Broaden keyboard/accessibility and display-scaling checks beyond the verified
  1280x820 Windows workflow. Continue simplifying complex comparison/final-plan
  screens as their remaining research capabilities are implemented.

## Current crash investigation

- Identify the action and native component behind the reported Python memory-write
  error. Full tests and an isolated Windows desktop load/render/close check exited
  cleanly; the original failure remains unconfirmed. Launcher diagnostics now
  persist runtime details and available Python/native fault traces.

This file preserves required later work. It does not remove any method or
architectural constraint from the primary specification.

## Immediate Phase 1 acceptance

- Verified: first live EURUSD_o H1 SMA extraction, 320 exact rate rows and 300
  independent SMA comparisons; raw import, target output and Qt render pass.
- Completed: bridge 0.11 activated, ReferenceClose iCustom verified on 320 bars,
  and guarded automatic reload tested. Both earlier failed jobs are preserved.
- Maintain Windows helper compatibility explicitly when terminal UI/build/language
  changes; unsupported or ambiguous UI must stop without replacing another advisor.

- Python terminal IPC timeout resolved after owner closed the frozen instance;
  automatic/explicit discovery and a ten-closed-bar EURUSD_o H1 probe verified.
- Keep live checks on the normal desktop and investigate if the freeze recurs;
  the underlying cause of the frozen process is not established.
- Selected and verified: Waddah Attar Explosion source-default buffers 0/1/2,
  EURUSD_o H1, 500 closed bars, exact rates/timestamps and independent formulas.
  Buffer 3 is source-unwritten and failed a bounded live probe. See
  docs/WADDAH_PILOT_VALIDATION.md; manual source-backed profile is not Phase 2.
- Install/attach the research worker, execute built-in SMA and reference/custom
  jobs, compare exact timestamps/OHLC/buffers against MT5 Data Window.
- Completed: real ReferenceMissing extraction (80 rows, 16 per missing/zero/
  sentinel/signed-close case), invalid-buffer and unavailable-symbol bounded
  failures, retained client timeout and active cancellation. Eight stable MT5
  Data Window samples agree; five fixture-case captures visually reviewed.
  See docs/PHASE_1_LIFECYCLE_VALIDATION.md.
- Completed on bridge 0.12: active-job EA detach/reattach, persisted retry budget,
  completed-result replay with immutable hashes and actual second-worker rejection.
  See docs/PHASE_1_RECOVERY_VALIDATION.md. A cold MT5 process restart/reconnect
  remains untested. Existing offline tests reject partial/corrupt bundles.
- Keep explicit zero-sentinel policy and zero-change color ambiguity when adding
  Waddah rules; negative numeric plots do not define a bearish signal.
- Verify broker/UTC clock and date coverage; capture safe provenance.
- Strengthen extraction-time EX5 hash guarantees and warmup convergence/coverage
  before cache reuse or reproducibility claims.

## Phase 2 progress and required remaining application milestones

- Completed library slice: confined recursive EX5 inventory, immutable definition
  IDs, exact duplicate paths/hashes, search, persisted favourites/enablement,
  transactional refresh/cancellation, audit records, CLI and integrated Qt page.
  Actual selected-root scan: 184 files/29 directories; four Waddah paths with
  two hashes. Library entries remain unprobed; legacy enqueue is not catalog-driven.

- Completed configured slice: immutable typed settings/aliases and schema-2
  migration, matching-profile/bundle loading, Qt input editor, JSON presets,
  enabled/current-hash CLI selection, same-handle multi-buffer protocol 2 and
  explicit derived sentinel policy. Bridge 0.13 and edited/default Waddah tested;
  110 regression tests passed. See docs/PHASE_2_CONFIGURATIONS.md.

- Completed probe/rule slice: bounded explicit-index probes, retained timeout
  observation/resume/cancel, manual buffer profiles and wizard extraction,
  safe typed causal DAGs and nested visual rules, state/event/conflicts, exact
  intermediate traces and candle/feature previews, schemas/Parquet/PNG export.
  Library schema 3 preserves earlier definitions. 181 regression tests pass;
  actual Waddah probe/wizard and independent state/event references verified.
  See docs/PHASE_2_SIGNALS_AND_PROBES.md; that checkpoint preceded inference previews.

- Completed same-source timing slice: bridge 0.14 compensates declared per-buffer
  plot shifts, stamps the raw calculation-bar contract, and applies explicit
  publication delays only in derived analysis/rules with source timestamps.
  Three actual opposite-shift/delay cases, exact Waddah repeat and eight native
  configured regressions pass; Python suite 204 passed. See docs/PHASE_2_TIMING.md.

- Completed external source-grid slice: fully closed actual-timestamp joins,
  source-bar delays, explicit holding/expiry/coverage/missing policies, raw input
  preservation, independently recomputed immutable artifacts, GUI/CLI and import.
  Delayed warm-up remains excluded. Three real H1/H4 jobs, four alignment policies
  and Qt/Waddah traces verified; 236 tests pass. See docs/PHASE_2_MTF.md.

- Completed metadata/profile slice: immutable explicit input names/choices/bounds/
  defaults, factory-value evidence, reset and import/export, schema-4 migration,
  ordered parameter lists/ranges and bounded plans. Five source-available family
  templates are installed and independently tested against real MT5 values.
  Fifteen native completions, a retained unsupported-buffer negative and actual
  Waddah 12-setting plan/editor flows verified; 268 tests pass. See
  docs/PHASE_2_PARAMETER_PROFILES.md. Plans do not execute MT5 jobs.

- Completed native source slice: stable graphs and payload 3, effective/returned
  descriptors, same-grid buffer-0 chaining, Qt graph editing and root-only rules.
  Nine actual native cases, six rejection cases, release diagnostics and 289
  Python tests pass, plus primitive-type and exact 500-row Waddah regressions.
  See docs/PHASE_2_SOURCES.md. Generic type dispatch does not
  verify every built-in/EX5 signature.

- GUI extraction now connects to the selected terminal, prepares the existing lab
  worker, selects presets/profiles and calendar/recent ranges, opens results and
  observes/cancels/retries retained jobs. Real 500-row and recent-80-row Waddah
  paths pass. Cross-terminal worker provisioning beyond this project layout and
  broader interactive acceptance remain required.
- Phase 2's named library/input/buffer/rule/preview milestone and listed core
  test gates are implemented and tested. Retained broader parameter/source/UX
  requirements still include graph parameter axes,
  nonzero-buffer and shifted/delayed upstream adapters, adapters for hidden internal
  multi-symbol/MTF behavior, richer historical-pattern editing,
  interactive usability checks. Nonzero shifts/lags require explicitly declared
  metadata and bridge 0.14's timing contract; general EX5 timing is not inferred.
- Completed MN1 support: calendar-month diagnostics (including leap/year-boundary
  tests), actual-bar horizons, GUI selection and 24 real monthly source-chain rows.
  Bridge 0.16 is active; month lengths are never approximated by a fixed duration.
- Permit known plot-shift metadata in bounded candidate probe plans. Current
  probes explicitly assume zero shift; a different declared selection must be
  extracted before displaying its compensated preview.
- Improve bounded probe resume UX across application restarts (CLI report-path
  resume is implemented); retain explicit handling of prepared-but-unpublished
  jobs and all failed attempts in the later general job registry.
- Add explicit preset rebinding/import between different terminal directory scopes;
  current IDs deliberately prevent silently applying a preset to another definition.
- Phase 3 core: future body/extrema/range/volatility and neutral policies,
  matched-sample direction probabilities and descriptive return summaries, rule
  groups and chart/export are implemented. Actual Waddah counts/means and synthetic
  references pass. Causal raw/fixed/fitted/rolling/price/ATR/discrete transforms and
  discovery-only manual/width/quantile bins are now implemented, with ties/empty/
  overflow cases. Returns & Relationships has ten interactive plots, binned
  summaries and descriptive correlations/MI; real Waddah references pass.
  Logistic forecast validation now includes purged discovery labels, later-only
  model/baseline metrics, ROC/calibration/confusion plots and coefficient exports.
  Horizons & Regimes now includes discovery-fitted price regimes, declared sessions,
  hour slices, heatmaps/curves and rolling effects available as of each plotted time.
  All requested slices and failed/cancelled attempts are retained in preview history.
  The Phase 3 core workflow now includes multi-dataset Comparison: own/common
  samples, source-clock scopes, per-cohort references, paired forecasts, coverage,
  realized-time ranks, conditional distributions and selection/horizon heatmaps.
  Waddah/SMA checks and export-only replay pass. Exploratory uncertainty is now
  available; frozen multi-run families and locked final holdouts remain Phase 4. Full comparative batch
  execution/saved project loading remain Phase 5, final usability Phase 7.
- Phase 4 completed increments: Wilson, ordinary t, full-grid ratio/delta HAC,
  joint moving-block percentile CIs (including median/rank correlations), and
  pooled preview Holm/BH/BY. Comparison now includes conditional-mask differences,
  simultaneous forecast contrasts, paired t references, sensitivity plots and
  export-only numeric replay. Preview audit schema 2 retains inference exclusions.
- Phase 4 locked increment: reserve unseen native final periods before display;
  safe research prefix, immutable finalists/definitions/horizons/primary metrics,
  pooled final correction, one atomic opening, permanently consumed failures,
  checksummed persistence, saved-result reopening and explicit consumed release.
  Exposure matches declared source/symbol time intervals across dataset/config/TF
  IDs; 177 retained exports/native jobs were seeded and old Waddah data rejected.
- Phase 4 walk-forward increment: expanding/rolling logistic windows, explicit
  embargo, purged training labels, past-window scaler/category fits, fixed decision
  thresholds and exactly one test-origin forecast per timestamp/horizon. Pending
  labels remain unscored. Matched model/frequency-baseline scores, fold exclusions,
  stability, nine plot views, replay matrices and numeric coefficients are retained.
  Waddah rolling references checked 20 fits/990 forecasts across five horizons.
- Phase 4 forecast-loss increment: conditional HAC/joint-block contrasts now exist
  for walk-forward Brier/log losses with audit/export. Independent reference and
  GUI checks pass. A predeclared 100-trial stationary equal-risk null diagnostic
  now retains full loss grids/draws and Monte Carlo uncertainty: h5 log-loss
  block intervals rejected 8-11/100 true nulls, HAC 4-5/100, paired t 19/100.
  Fitted-model/refit and nonstationary calibration remain unverified.
- Phase 4 static-model backend: discovery-only logistic coefficients, normalization
  and frequency baseline now freeze into the existing one-opening ledger; no final
  refit, full-grid loss families, numeric replay and checksummed reload are tested.
  Model-plan GUI integration now covers reserve/freeze/open/saved-result/export
  and actual Windows synthetic lifecycle tests. Custom feature inputs, multiple
  native cohorts and predeclared updating/refitting schedules remain outstanding.
- Phase 4 remaining: broader fitted-model/refit and nonstationary loss validation,
  broader predeclared model families and updating-model final evaluation;
  empirical calibration of prospective effect/power designs. Approximate HAC-SE
  effect planning and user practical magnitudes now exist in result tabs, preserving
  full timeline/family size and separating planning from frozen tests. Do not treat dependent fold scores as
  independent observations for a t-test. Extend locked evaluation to multiple cohorts,
  nonmatching source coverages, supported aligned-source exposure and frozen model
  families. Verify cross-terminal/feed/symbol aliases; do not infer independence
  from a new source ID or related market. The current lock uses the workspace
  ledger plus an explicit outside-inspection declaration, not a security boundary.
  Fresh market final validation remains unverified; already viewed history cannot
  supply it. Preserve exposure/plan databases with result backups.
  Interrupted opened evaluations remain consumed; safe exact-plan checkpoint
  recovery belongs to the Phase 5 resume work, never clear a lock to call it fresh.
  Integrate uncertainty into direction/bin/regime result contexts and remaining
  class-specific metrics; allow independent-group references only where justified.
  Expand null/coverage/multiplicity designs and resampling calibration. Current
  stationary AR experiments demonstrate material finite-sample undercoverage;
  preserve the original plans/results and Monte Carlo uncertainty, never tune
  settings retrospectively and call the same experiment independent validation.
- Later validation: assess available arch APIs and suitable implementations for
  Hansen SPA, White Reality Check and Romano-Wolf with declared benchmark,
  aligned loss arrays, costs and dependence. Do not silently substitute tests.
- Phase 5 now reopens complete walk-forward exports through the GUI with checksum,
  fold/origin coverage, replay and protected-period checks. Settings/views restore
  read-only without refitting. Full project/library import, active-plan restoration
  and automated continuation remain outstanding.
- Phase 5 pilot now provides budgeted saved-data discovery Cartesian jobs,
  recorded planning rejections and all duplicate/status rows, content/engine-keyed
  checked derived reuse, serial background GUI execution, pause/resume and actual
  process-death lock recovery. Waddah 60-job/runtime/resource evidence is retained.
- Phase 5 rule increment now registers arbitrary approved causal feature/signal
  variants, state/event and conflict semantics, with budgeted jobs and checked
  trace reuse/export. Same-configuration saved dataset variants are supported;
  typed-parameter extraction plans now have a separate registered workflow.
- Phase 5 extraction backend now registers typed parameter/symbol/timeframe jobs,
  exact retained-snapshot reuse and same-native-attempt timeout observation under
  explicit buffer-invariance declarations. GUI handoff, matching partial-file
  recovery and two live Waddah parameter variants now pass. Snapshot reuse creates
  no new native attempts. Stale producer locks still require explicit diagnosis;
  they are never stolen. Wider feeds/periods/indicators remain unverified.
- Phase 5 now links extraction and predeclared discovery in one saved GUI workflow,
  with immutable settings, all trial rows, same-native-attempt observation and
  idempotent discovery registration after process death. Failed extractions do
  not silently narrow the family. The 144-job retained Waddah pilot took 18.110s
  initially / 6.139s checked reuse, peak working set 104,267,776 bytes.
  A separate live workflow completed two new native requests and 24 downstream
  jobs in 10.417s with unchanged native IDs/output paths on resume.
- Phase 5 remaining: full experiment registry coverage, coordinated discovery
  refinement and frozen-validation stages,
  fitted-normalization caches and broader shared calculations;
  causal frame/price-target caches now share vectorized horizon families, but
  profiling identified repeated DDL/version reads and their removal reduced the
  measured small-case run to 5.979s cold/2.386s checked reuse. Larger and controlled
  repeated resource benchmarks remain outstanding;
  complete project import and larger scientific workloads/benchmarks.
- Phase 5 now caps serialized discovery/workflow definitions at 32 MiB with
  atomic rejection, and pages job/trial metadata without full-family spec loads.
  A native Windows 10,000-job synthetic metadata view measured 43-73ms operations
  and 100 visible rows. Global filtering preserves all status/duplicate counts;
  sorted clicks open stable saved identities. History-selector paging, large
  scientific CPU/memory workloads and broader engine scheduling remain open.
- Phase 5 now supports optional Windows CPU subprocesses with committed-memory
  caps, private interpreter gating, parent-exit cleanup, OS lease recovery and
  concurrent per-key array-cache writer protection. Serial/process output equality,
  actual memory denial, windowless startup and parent/worker death are tested.
  The final retained 120-job Waddah case took 14.433s serial / 11.018s two workers;
  checked reuse was 4.566s / 4.845s, so serial remains the default. Frozen helper
  packaging, broader inference pools, orphan result reconciliation, cross-platform
  resource adapters, incremental live cache/failure counters and larger controlled
  scientific benchmarks remain open.
- Continue experiment audit coverage, Cartesian estimates, budgets,
  stages, deterministic task IDs/caches, bounded workers/memory, safe checkpoint
  pause/cancel/resume and representative-machine benchmarks. Cover planning
  rejections and remaining analysis engines as well as current started previews.
- Expand bounded parameter planning into the full experiment product, including
  symbols/timeframes/horizons/rules/families and registered failed/excluded trials;
  keep memory-bounded iteration/chunking. Current parameter axes have 1000-value
  limits and a configuration budget; they are not batch execution or trial audits.
- Phase 6: executable research simulation, first feasible entry, explicit costs,
  contract/currency/sizing/overlap policies, holding and SL/TP exits, ambiguity,
  trade logs, gross/net/equity/drawdown/sensitivity and correct risk metrics.
- Phase 7: actual desktop acceptance, chart library/license selection,
  signed/packaged distribution decisions, clean-machine install, troubleshooting,
  local backup/export/reproducibility and interpreter maintenance.
- Optional sequential as-of tester/snapshot extraction with explicit dynamic
  indicator declarations or generated verified wrappers, when feasible.

## Explicitly future cross-indicator research

Do not implement these in the initial milestones. Multiple buffers of a single
indicator are included in Phase 2 and are not part of this deferral.

- Indicator-to-indicator Pearson/Spearman and nonlinear dependence.
- Lagged correlations, clustering and redundancy analysis.
- Conditional predictive power controlling for baseline features.
- Incremental information: conditional mutual information, nested out-of-sample
  models, incremental ROC-AUC/Brier/log loss and ablation.
- Combination rules, ensembles and machine learning.
- Dimensionality reduction and cross-market stability.
- More realistic tick execution and portfolio simulation.

All future models require leakage-safe temporal validation, declared selection
families, dependence-aware inference and multiplicity controls.
