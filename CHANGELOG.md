# Changelog

## Unreleased - comparison interval calibration (2026-12-11)

- Record an independent synthetic null check and show its coverage limitation
  beside comparison uncertainty results.

## Unreleased - shared workspace protection (2026-12-11)

- Route GUI comparison, walk-forward and buffer probing through the selected
  protection ledger; CLI probing uses the same configured ledger as analysis.

## Unreleased - recovered standalone workflows (2026-12-11)

- Re-register a standalone extraction/discovery workflow from recovered data
  after verifying its extraction, full trial family, engine and dependencies.
  Archived attempts and campaign workflows remain closed.

## Unreleased - recovery interruption safety (2026-12-11)

- Keep recovered discovery plans unrunnable until their original trial family
  has been verified; exclude unverified extractions from combined workflows.

## Unreleased - recovered extraction plans (2026-12-10)

- Re-register completed extraction families against a verified recovered dataset
  and matching terminal, preserving trial identities and exposure protections.
  Archived attempts are never resumed automatically.

## Unreleased - automatic worker startup (2026-12-10)

- Prepare the research worker when needed, then resume the requested action.
- Stop safely on cancellation or if the worker exits after preparation; never
  retry automatically in a loop.

## Unreleased - indicator settings backup (2026-12-10)

- Back up and merge indicator settings, input metadata, output profiles and
  preferences from the library page. Existing names are preserved on conflicts.
- Rebind to a different selected library only after exact path and fresh EX5
  hash checks. Research results and holdout records are not included.
- A Windows Qt test restored the saved Waddah settings and input names into an
  isolated library containing a matching copy of the user's compiled binary.

## Unreleased - portable worker preparation (2026-12-10)

- Stage versioned worker sources for the selected terminal, compile with its
  MetaEditor and refuse to overwrite unrelated source or binary files.
- When the chart field is blank, identify the active chart in the verified MT5
  terminal automatically; ambiguous windows or chart captions fail safely.
- With the chart field blank, the packaged GUI selected EURUSD_o,M5, compiled
  and attached the worker, and passed a live two-row readiness probe without
  changing trading permissions.

## Unreleased - Windows portable test build (2026-12-10)

- Build a relocatable test folder from the pinned local Python environment,
  verify its manifest and synthetic GUI/CLI smoke tests, and archive only
  distribution files without user research data or logs.
- Portable worker preparation was not included in that initial test build;
  clean-machine installation remains open and no release is claimed.

## Unreleased - deferred final-period FX (2026-12-10)

- Freeze the declared FX source and exploratory quote identity, without final
  quotes; retrieve and share final valuation quotes only after the locked final
  period is opened. Reject exploratory quotes extending into that period.
- Existing MT5 worker datasets still require verified clock alignment before
  historical FX can be used; frozen evaluation consumes its single opening.

## Unreleased - bounded historical FX retrieval (2026-12-10)

- Stream bounded tick chunks and retain only as-of quotes at required valuation
  times; automatically shorten intervals that exceed the MT5 tick limit.
- Reject missing or stale valuation coverage; source-clock verification and
  final-period deferred retrieval remain required.
- A two-bar read-only EURUSD_o MT5 trial covered all valuation times with three
  retained quotes; its UTC verification flag was forced only within the test.

## Unreleased - historical FX scenarios (2026-12-10)

- Add point-in-time bid/ask conversion, quote-age and clock checks, historical
  FX identity, and a bounded MT5 discovery and tick-loading workflow.
- Intrabar exits use the last quote available at bar open; financing remains an
  explicit account-currency scenario. Native source-clock alignment is unverified.
- At this stage frozen final-period evaluation rejected historical FX; deferred
  post-opening retrieval is added in the later entry above.

## Unreleased - frozen profitability validation (2026-12-10)

- Freeze selected signal finalists and execution assumptions before the one-time
  final period, start simulations flat, and correct the full primary family.
- Save checksum-verified results and expose the synthetic-tested workflow in the
  validation GUI. Statistical coverage and fresh market validation remain open.

## Unreleased - profitability comparisons (2026-12-10)

- Add declared cost scenarios, matched opportunity benchmarks, chronological
  block uncertainty, multiplicity correction and conditional annualized risk.
- Preserve unavailable cases and export the comparison with its inputs and audit.
- Validate with 570 strict tests, a native Windows workflow and a 200-trial
  synthetic null experiment; some intervals show excess rejection in that
  experiment, so nominal coverage is not established.

## Unreleased - execution policies and calendar financing (2026-12-10)

- Add horizon close/SL/TP exits, first-quote gap fills and explicit conservative,
  optimistic-sensitivity or unresolved intrabar ordering policies.
- Add reversals, independent events without portfolio equity, equity-notional and
  nominal stop-risk sizing, volume limits and source-calendar rollover schedules.
- Retain unknown exit-time/excursion bounds, open trades, long/short metrics,
  notional returns, turnover and exposure bounds. Unresolved scenarios remain
  excluded rather than counted as successful trials.
- Populate supported current point-swap scenarios without inventing historical
  schedules or reading accounts. Validate hand cases and actual Windows policy
  workflows, including reversals and ambiguous bars, at normal/150% scale.

## Unreleased - first profitability execution slice (2026-12-10)

- Replace the Profitability placeholder with research-only long/short,
  fixed-lot, one-position next-open horizon simulation, explicit costs, pending
  positions, skipped-signal logs and liquidation equity/drawdown.
- Read supported current Forex/CFD contract details in an isolated process,
  without account inspection or orders. Missing costs remain explicit; gross
  zero-cost mode requires selection and remains labelled a scenario.
- Register GUI/CLI attempts and export assumptions, inputs, logs and equity with
  checksums. Preserve canonical predictive targets and raw data.
- Validate hand accounting, gaps, future mutation, cancellation, CLI/GUI replay
  and actual Windows workflows at normal/150% scale. Broader Phase 6 remains open.

## Unreleased - native and scientific acceptance checks (2026-12-10)

- Add isolated MetaEditor validation without replacing installed binaries; verify
  all seven research programs compile with zero errors and warnings on build 6380.
- Guard recovery by exact executable and worker/chart pairing; verify duplicate
  refusal, interrupted retries, cancellation and immutable committed replay.
- Retain two 500-trial dependent-null studies plus independent Bartlett/Wilson/
  block-index checks, including undercoverage and Monte Carlo uncertainty.
- Benchmark 120 actual jobs on 20,000 MT5 bars, with exact serial/parallel equality,
  checked caches, unchanged raw bytes and recorded bounded-worker memory.
- Treat runtime warnings as CI errors and reconcile outdated Phase 4/5 status rows.

## Unreleased - ordinary-reference precision guard (2026-12-10)

- Withhold ordinary t-reference intervals/p-values for exactly constant or
  precision-limited differences, with an explicit reason and versioned policy.
  A reproduced frozen-loss case previously emitted a warning and spurious tiny
  p-value solely from rounded variance of six identical differences.
- Preserve primary HAC/bootstrap methods, multiplicity and descriptive effects.
  Verify moments and a closed-form Student t tail independently using Decimal.

## Unreleased - automatic known output setup (2026-12-10)

- Apply exact-binary output layout contracts for Waddah and five reference
  families, including edited period settings without transferring signal rules.
- Populate names, roles, missing codes and timing; keep bounded readiness probes,
  valid zero colour codes, failed attempts and existing profile versions.
- Show declared histograms with readable legends in the embedded preview.
- Validate the actual Windows Waddah workflow through edited inputs, preview and
  simultaneous extraction of three outputs over 500 closed EURUSD_o H1 bars.

## Unreleased - responsive research workspace (2026-12-10)

- Compact the shared context and fit startup to the available screen. Keep primary
  signal, reliability and comparison actions above their scrollable settings.
- Display readable indicator/output names in analysis headers; retain internal
  identities in tooltips/provenance and preserve exact selected buffer keys.
- Use boolean checkboxes, readable neutral-policy labels and clearer empty states.
  Optional signal imports/saving remain in the rule options; history opens batches.
- Validate actual Windows mouse workflows and all ten pages at three sizes,
  including 125% application scaling, using the explicitly synthetic fixture.
- Fit input/output dialogs and keep their main actions outside scrollable bodies,
  correcting observed clipping at 150% scaling. Additional native mouse and
  compiled-only edited-settings checks pass at that scale.

## Unreleased - recover names for saved settings (2026-12-10)

- Opening legacy numbered settings retrieves factory metadata in the background,
  then displays real names without replacing the saved edited values or defaults.
- Reuse recovered names on subsequent openings; cancelled/failed factory reads
  retain the original configuration. An unverified native cancellation stops setup.

## Unreleased - automatic native input names (2026-12-10)

- Retrieve real compiled-only parameter identifiers through MT5's supported
  input-preset export when richer metadata is unavailable. Verify exact terminal,
  indicator path/hash, complete ordered defaults and dialog cancellation.
- Cache against immutable indicator identity; retain source/profile provenance
  and edited saved values. Stop setup if native dialog cleanup is unverified.
- Move optional imports and technical provenance into the parameter editor's
  advanced section; use readable default-setting names and a default-reset action.
- Verify native names/defaults for Waddah, ReferenceProfiles and ReferenceTyped,
  plus the visible Windows indicator-to-editor flow without schema imports.

## Unreleased - guided indicator research (2026-12-10)

- Start from an installed indicator, discover default types/values automatically,
  edit settings and find readable outputs without mandatory profile imports.
- Recover parameter names from exact binary-bound profiles, compatible saved
  metadata or adjacent source matched against every observed default. Adjacent
  source is explicitly not proof of EX5 build provenance.
- Reuse saved named settings without replacing edited values; continue output
  discovery and extraction with the same resolved market and historical range.
- Fix recent batch ordering when consecutive registrations share a Windows clock
  reading. Recent registrations now break timestamp ties by insertion order.
  Because existing batch fingerprints include batch.py, outstanding older plans
  require explicit replanning; completed artifacts remain unchanged.

## Unreleased - bounded Windows discovery workers (2026-12-10)

- Add optional 1-8 CPU workers with per-worker committed-memory caps and a total
  worker budget. Keep in-app serial as the default; MT5 extraction stays serial.
- Gate each actual Python interpreter before numerical imports, including venv
  redirectors and windowless GUI parents. Independent nested Job Objects enforce
  limits and parent-exit cleanup; OS-held worker leases protect recovery.
- Serialize cache writers per numerical key, retain failed/duplicate requests and
  compare serial/process summaries, targets and traces exactly.
- Final retained 120-job Waddah benchmark: 14.433s serial / 11.018s with two
  workers; checked reuse 4.566s / 4.845s. No native requests were submitted.

## Unreleased - bounded experiment views (2026-12-10)

- Page discovery, extraction and workflow jobs in 100-row views; search/filter
  and sort across the full family while retaining registered/failure/cache counts.
  Inspect every predeclared workflow trial without loading all definition blobs.
- Bind clicked results to saved job identity, fixing wrong-result selection after
  sorting. Verify/open saved result artifacts off the GUI thread.
- Collapse new-plan settings when selecting saved plans to leave readable table
  space. Sending completed snapshots includes all completed jobs, across pages.
- Reject compiled job/trial families exceeding a 32 MiB serialized budget,
  retaining the rejection without partially registering a smaller family.
  Compile compatible rules once per buffer/variant across horizon/target axes.
- Native Windows metadata benchmark: 10,000 registered synthetic jobs, 100 visible
  rows, 43-73ms page/filter/sort operations. This is not a compute/RAM-limit claim.

## Unreleased - combined extraction/discovery workflows (2026-12-10)

- Register the full discovery family and budget before extraction. Save settings,
  engine/dependency identities and a discovery batch ID for checkpoint recovery.
- Add Automated workflows in Batches & history. Run extraction and discovery,
  pause/resume, show all statuses and open the exact linked discovery batch.
- Retain failed/cancelled extractions without silently analysing a smaller family.
  Final validation is never opened by this workflow.
- Prove process-death recovery at the registration boundary. A retained-data
  144-job Waddah run took 18.110s; checked reuse took 6.139s, peak working set
  104,267,776 bytes. No native attempts were created by that benchmark.
- A separate real-terminal workflow completed two new native Waddah requests
  followed automatically by 24 discovery jobs in 10.417s. Resume retained the
  same requests and output paths; historical data matched prior checked exports.

## Unreleased - extraction workflow and recovery (2026-12-10)

- Add Batches & history > MT5 parameter extractions: saved/imported parameter
  plans, explicit buffer declarations, budgeted requests, retained observations,
  and completed-snapshot handoff to discovery batches.
- Recover missing publication members only when existing request bytes agree;
  observed native work is never republished and stale producer locks are retained.
- Two real Waddah Fast_MA variants completed; explicit retained reuse created no
  further native attempts. Independent last-200-bar formula checks passed.

## Unreleased - parameter extraction backend (2026-12-10)

- Register bounded typed ParameterPlan x symbol x timeframe requests before any
  terminal submission, with an explicit cross-parameter buffer-timing declaration.
- Bind exact-request snapshot reuse to terminal/feed, typed configuration,
  buffers, dates and warmup. Reuse is opt-in retained data, not a fresh broker read.
- Persist native attempt IDs before publication and observe the same attempt
  across timeouts. Automatic observation is bounded; stopping observation does
  not cancel/restart MT5. Terminal failures and all waiting/error states remain.
- Synthetic protocol/file tests passed at this checkpoint; the following
  extraction-workflow increment adds GUI, bounded recovery and a live pilot.

## Unreleased - causal rule variants in discovery batches (2026-12-10)

- Add a predeclared feature/long/short/state-or-event/conflict rule axis to saved-
  data batches. BUFFER expands to each selected native buffer; same-configuration
  expressions remain restricted to the existing causal AST engine.
- Include every rule request in the Cartesian budget and task identity before
  execution. Rejected expressions and duplicate requests remain registered.
- Cache complete causal traces per feature/signal/source prefix and retain them
  in checksummed job artifacts. Standalone and batched summaries/traces match;
  future lags are rejected without creating executable jobs.

## Unreleased - reopen saved walk-forward runs (2026-12-10)

- Add Open saved run to the walk-forward GUI. Verify archive members/checksums,
  bounded Parquet dimensions/decompression, declared folds, complete origins and
  numeric probability replay before recording exposure and displaying results.
- Preserve final-period protection on archive input bars; do not refit or create
  another model attempt. Restore read-only model/window settings and saved views,
  keeping active global dataset/horizon controls unchanged.
- Preserve the previous successful view on import failure and re-export the full
  loaded arrays. This is saved-run inspection, not complete project/library import.

## Unreleased - profiled batch overhead reduction (2026-12-10)

- Profile the retained Waddah pipeline, then skip repeated version-1 schema
  initialization and reuse dependency metadata within each batch operation.
- Keep per-job producer-source checks, full source loading/validation, holdout
  ledger transactions and artifact checksums. No durability setting was weakened.
- Current small-workload observation: 60-job cold run 5.979s, verified reuse 2.386s,
  peak working set 99,540,992 bytes. Earlier 8.776s/4.043s evidence is retained;
  these single-run timings are not controlled general scalability estimates.

## Unreleased - shared causal frames and target arrays (2026-12-10)

- Cache causal feature frames separately from price-target arrays. Target identity
  binds full OHLC/time grid, source context, horizon family, neutral policy,
  numerical dependencies and engine code; it excludes irrelevant buffer values.
- Calculate all requested horizons together once per neutral policy, then reuse
  checked arrays across buffer/target jobs. Preserve index, missingness and the
  discovery cutoff; retain invalid cache evidence before rebuilding.
- Waddah 60-job run computed one feature frame and two horizon families. Cold
  time was 8.776s (slower than the earlier 6.739s pilot), verified job reuse 4.043s,
  peak working set 100,098,048 bytes. Small-case I/O overhead remains to optimize.

## Unreleased - Phase 5 saved-data batch pilot (2026-12-10)

- Register bounded discovery Cartesian jobs over saved datasets, all buffers,
  horizons, target and neutral policies before execution. Retain rejected plans,
  every requested duplicate, failures, cancelled attempts and resume events.
- Reuse checksummed derived results under content/engine/dependency keys. Reject
  changed sources/protected scope; record and rebuild corrupt cache entries.
- Add Batches & history > Discovery batches for planning, serial background work,
  pause/resume, status inspection and checked result reopening. An OS runner lock
  releases on process exit; an actual child-process crash/recovery test passes.
- Pilot only: parameter/rule grids, raw extraction cache, separate feature/target
  caches, parallel pools, stages and complete project import remain outstanding.

## Unreleased - dependence-aware effect planning (2026-12-10)

- Add an Effect planning view beside reliability and frozen/forecast-loss results.
  Invert a two-sided normal location alternative using the stored HAC SE, with
  user-selected practical effect, target power and separate planning alpha.
- Preserve the original family denominator for a Bonferroni planning proxy;
  unadjusted planning is explicit. Unsupported metrics/uncertainty stay N/A.
- Export hypothetical design assumptions separately from unchanged statistical
  estimates/frozen plans. Timeline scaling uses full-grid rows and assumes stable
  dependence, support and missingness; no validated power/sample-size guarantee.

## Unreleased - locked model GUI (2026-12-10)

- Add a static-logistic family mode to the existing reserve/freeze/open workflow,
  with model variants, normalization, solver and buffer settings kept available.
- Dispatch evaluations and saved-result reads by frozen family type. Restore
  frozen settings and avoid duplicate finalist entries after refresh.
- Add model-loss final views and exports with numeric forecasts/replay matrices.
  The actual Windows synthetic reserve-to-saved-result workflow passed without
  allowing estimator refitting after freeze. No MT5 or fresh market claim.

## Unreleased - locked static-model backend (2026-12-10)

- Freeze 1-16 same-configuration logistic finalists with discovery-only fitted
  preprocessing, purged coefficients and training-frequency baselines before the
  one final opening. Pool the declared horizon/loss hypotheses on a common grid.
- Evaluate with numeric coefficients only; preserve empty/one-class models,
  pending labels, cancellation consumption and source-integrity checks. Save
  checksummed forecasts, matrices, loss arrays, influences, draws and results.
- Guard the rule evaluator against opening the wrong family type. Model GUI and
  updating-model schedules are not yet integrated; no fresh market claim.

## Unreleased - forecast-loss dependent-null diagnostic (2026-12-09)

- Run a predeclared 100-trial stationary equal-risk forecast experiment through
  the actual HAC/block inference engine, with h=1/5 and two lag/block settings.
  Retain complete masked loss grids, draws, per-trial families and plans.
- Report pointwise Wilson Monte Carlo uncertainty and all unavailable counts.
  The h5 log-loss paired-t reference rejected 19/100 true nulls; HAC rejected
  4-5/100 and block percentile 8-11/100. This restricted design does not validate
  fitted-model or market coverage; settings were not retuned after inspection.

## Unreleased - walk-forward scoring-loss uncertainty (2026-12-09)

- Add a Loss uncertainty tab for matched Brier/log-loss improvements on the complete
  forecast timeline. Keep pending, neutral and unfitted rows on the grid.
- Register the pooled family before HAC estimation and joint block resampling;
  retain unavailable tests, paired-t reference, block sensitivity and replay inputs.
- Correct neutral exclusion in binary loss preparation. Independent Bartlett,
  scipy paired-t and shared-index bootstrap references pass. Inference conditions
  on exported forecasts, without refitting; nominal calibration remains unproven.

## Unreleased - simpler desktop workflow (2026-12-09)

- Replace overflowing main tabs with a synchronized sidebar, short page descriptions,
  dataset/source summary, clear next step, visible errors, and keyboard shortcuts.
- Add an offline synthetic sample and explicit positive/negative or rising/falling
  rule templates. Keep advanced model, uncertainty, regime and normalization
  settings available in expandable sections; retain every research option/default.
- Keep primary extraction/preview actions reachable at 1280x820. Format preview
  dates and numbers with raw values in tooltips; preserve full stored/exported data.
- Keep the successful dataset active after another import fails. Use a consistent
  light Qt theme and minimum chart dimensions to prevent collapsed plot layouts.
- Verification: 390 tests passed with no reported warnings. Windows native sample-
  to-direction/Returns workflow and clean closure passed, without contacting MT5.

## Unreleased - expanding and rolling walk-forward (2026-12-09)

- Add fold plans with actual-bar train/test windows, embargo and purging. Fit
  scalers/categories, coefficients and frequency baselines only on past training
  data; preserve prior history for causal rolling transforms.
- Predict each test origin once per horizon, including origins awaiting labels.
  Separate matched scoring, pending/neutral exclusions and available-baseline
  references. Keep all invalid, one-class, empty and nonconverged fold statuses.
- Add fold/aggregate scores and stability, nine plots, progress/cancellation and
  preview-history plans. Export ordered per-fold matrices/scalers/coefficients,
  unique forecasts and dimensionless Brier/log losses for numeric replay.
- Verify 20 retained Waddah fits and 990 forecasts against independent scikit-learn
  references, all plot views and export hashes/replay. Compute/display took 2.147
  seconds for that case. No fresh final validation or profitability is claimed.
- Full suite: 387 tests passed in 79.09 seconds, exit code 0; focused window/replay/
  GUI checks passed. Actual Windows rendering of the saved preview closed cleanly
  without rerunning fits. Robust loss inference, locked fitted-model plans and
  remaining Phase 4 work are still outstanding.

## Unreleased - frozen native final families (2026-12-09)

- Add an exposure ledger and native final-period reservation before display; normal
  GUI/CLI reads show only the safe research prefix. Protect across dataset/config/
  timeframe IDs and retain source-clock/coverage checks without modifying raw data.
- Freeze finalists, target/rule policies, horizons, primary metrics and inference
  settings with the split hash. Atomically consume before the one final opening,
  including failures/cancellation; retain every unavailable primary test in pooled
  correction. Mark all other metrics as exploratory diagnostics.
- Persist checksummed arrays/results; reopen saved results without reevaluation.
  Explicit release records consumption permanently. Restore frozen controls on
  plan selection and keep calculations/cancellation off the GUI thread.
- Seed 177 retained project/native sources; correctly reject the old Waddah period
  as fresh. The 1,200-row synthetic GUI lifecycle held back 240 rows, froze three
  finalists/five horizons/30 primary tests, and reproduced 135 estimates and every
  block draw from saved numeric samples. No fresh market validation is claimed.
- Keep Phase 4 open for walk-forward/fitted models, broader locked cohorts/alignment,
  power/MDE and remaining statistical integration. Safe interrupted resume remains
  Phase 5 work; an interrupted final opening stays consumed.
- Final suite: 376 tests passed in 67.50 seconds, exit code 0. Actual Windows
  saved-result loading/close passed without increasing the opening count; Python
  compilation, dependency and whitespace checks passed.

## Unreleased - Phase 4 reliability previews (2026-12-09)

- Add Wilson/ordinary references, full-grid ratio/delta HAC, joint moving-block
  intervals and pooled preview Holm/BH/BY with unavailable trials retained.
- Add Comparison > Uncertainty for conditional-mask gaps and simultaneous forecast
  contrasts, paired t references, support diagnostics and three plot views. Keep
  calculations/cancellation off the GUI thread; fix cramped nested chart layout.
- Extend preview audit to schema 2, registering intent and binding immutable plans
  before estimation; distinguish inference exclusions from empty samples.
- Export full inputs, samples, influences, every draw, families and plots, with
  exact numeric replay. Retained Waddah checks covered 60 comparison contrasts,
  270 interval rows, 20 HAC and 10 paired references; no new native jobs required.
- Retain dependent-null evidence and Monte Carlo uncertainty, including material
  undercoverage. Correct numpy grouping-key JSON serialization after the 100-trial
  comparison study completed; recover its report from retained numeric files.
- Final suite: 363 tests passed in 57.83 seconds, exit code 0; Python compilation,
  dependency and whitespace checks passed. Specification and indicator submodule unchanged.
- Phase 4 remains in progress: locked validation, frozen multi-run families,
  walk-forward, power/MDE and broader result-context integration are outstanding.

## Unreleased - native crash investigation (2026-12-09)

- Add persistent launcher diagnostics for windowless Python, callback exceptions
  and native faults, with runtime details in ignored `artifacts/runtime` logs.
- The reported memory-write crash did not reproduce. The existing 352-test suite
  exited with code 0; two new diagnostic subprocess tests passed. A separate
  Windows desktop check loaded 36 synthetic rows, rendered ten tabs and exited
  with code 0. No claim that the original intermittent crash is resolved.

## Unreleased - independent and matched-date Comparison (2026-12-09)

- Activate Comparison with pinned buffers/features/rules, per-market references,
  source-clock dates, own/common samples, coverage, paired forecasts and rank stability.
- Match feed/symbol/timeframe/clock and actual endpoints. Report conflicting OHLC;
  retain own results and exclude conflicts from common comparisons. Honor original
  state/event, warm-up, neutral and conflict-priority definitions.
- Add ten plot views, including conditional distributions and selection/horizon
  heatmaps. Preserve all outcomes, matched baselines and shared colour scales.
- Export inputs, schemas, full timelines, pairs, rank windows and plots; retain
  planned comparison windows in preview history. Fix incomplete rule-edit callbacks.
- Verify seven Waddah/SMA selections against independent counts/metrics, all plot
  views and reproduction from the verified export alone. Inference remains Phase 4.
- Final checks: 339 tests passed in 41.22 seconds; dependency, Python compilation
  and whitespace checks passed. Specification and indicator submodule unchanged.

## Unreleased - causal horizons and regimes (2026-12-09)

- Activate Horizons & Regimes with discovery-fitted trend/volatility definitions,
  editable source-clock sessions, hour-of-day slices, matched baselines and exports.
- Add horizon heatmaps, forward-return/probability curves, regime traces and
  historical rolling effects using only outcomes realized by each displayed time.
- Retain every planned slice and failed/cancelled attempt in preview history;
  show paged trials under Experiments & History. Full batch registry remains open.
- Fix a Qt native-method name collision caught by the GUI test. A fresh root
  launcher opens/responds on the normal Windows desktop. Waddah checks cover all
  875 slices, five plots and exports; 675 slices valid, 200 empty, none discarded.
- Final suite: 331 passed in 30.60 seconds. Dependency, Python compilation and
  whitespace checks pass; primary specification and indicator submodule unchanged.

## Unreleased - chronological forecast validation (2026-12-09)

- Add background logistic fitting for a selected feature or buffers of one
  configuration, purged discovery labels and an optional validation embargo.
- Show later-only model/baseline scores, ROC, calibration, probability series and
  confusion matrices. Keep missing classes, failed fits and empty samples explicit.
- Export numeric coefficients, fitted transforms, full rows, scores and plots.
  Verify synthetic leakage/failure cases and independent 500-row Waddah references.
  This is an exploratory validation preview; locked holdouts remain Phase 4 work.
- Validation: 325 tests passed; dependency check, Python compilation and diff
  whitespace checks passed. No new native MT5 extraction was needed for this slice.

## Unreleased - normalized feature/return research (2026-12-09)

- Activate Returns & Relationships with nine causal/declared feature transforms,
  discovery-only category/scaler/bin fitting, explicit missing/zero policies and
  preserved ties, empty bins and overflow bins. Return targets stay simple %.
- Add ten embedded Matplotlib views with navigation and PNG/SVG export, binned
  descriptive summaries and Pearson/Spearman/Kendall/MI diagnostics on matched rows.
- Export complete paired grids, fitted settings, source feature schemas, seeds,
  library versions and plot settings. Post-discovery preview is not a locked test.
- Verify hand references, future mutation, GUI/export and the real 500-row Waddah
  feature. Pin tested SciPy/scikit-learn/Matplotlib and their installed dependencies.

## Unreleased - monthly data and first research results (2026-12-09)

- Support MN1 calendar spacing and actual-bar horizons; bridge 0.16 compiles with
  zero errors/warnings and matches 24 real monthly rows to an independent SMA.
- Add future candle-body, extrema, range and explicitly defined volatility targets;
  retain primary price/percentage targets and declared neutral policies.
- Activate Direction & Probability with matched-date baselines, long/short/neutral/
  ambiguous groups, descriptive return summaries, charts and reproducible export.
- Verify hand examples, future mutation, independent-null sanity and blocked future
  feature references. Real 500-row Waddah GUI counts/means match independent checks.
- Phase 3 remains incomplete; normalization, relationship/regime/comparison plots
  and later statistical reliability retain their full required scope.

## Unreleased - extraction from the GUI (2026-12-09)

- Add terminal connection, saved settings/buffer profiles, calendar dates or last
  closed bars, guarded worker preparation and automatic result loading.
- Add paged retained-job history, observation, cancellation and explicit retry;
  an observation timeout never submits another job. Preserve edited preset aliases.
- Verify 500 Waddah rows exactly against the accepted baseline and 80 recent rows
  against independent formulas through the actual GUI. Worker preparation also
  passes. CLI remains optional; later research tabs remain unfinished.

## Unreleased - Phase 2 calculation sources (2026-12-09)

- Add immutable source graphs, payload 3, bounded native handle creation and
  reverse-order cleanup. Preserve scalar presets and payloads 1/2.
- Preserve effective/returned descriptors, measured selector 8 normalization and
  initial failed investigations. Check every custom dependency before submission.
- Reject cycles, unknown/unused nodes, nonzero buffers, known shifted MA and
  cross-program custom integer handles; retain source adapter requirements.
- Add source editing and safe clone/import/export. Prevent scalar metadata/plans
  from discarding dependencies. Features/rules receive only the selected root.
- Verify nine native cases, six rejection cases, Qt editor/root traces and actual
  release API results on build 6380. Clean worker/fixture builds; 289 tests pass.
- Verify all primitive graph inputs including signed clrNONE/returned uint and
  two buffers. Repeat the accepted edited Waddah preset with 500 exact rows.
- Record ADR 0011 and PHASE_2_SOURCES.md. Phase 2 remains active; later phases,
  graph axes, hidden timing/source adapters and other milestone work remain open.

## Unreleased - Phase 2 metadata, parameter plans and profile families (2026-12-09)

- Add immutable definition-bound input metadata, named enum choices, semantic
  bounds, default provenance and explicit reset/import/export. Keep configuration
  schema 1 unchanged; migrate the library to schema 4 preserving old settings.
- Add bounded ordered parameter lists/ranges, exact Decimal stepping, full
  Cartesian estimates, deterministic lazy iteration, budgets and Qt/CLI export.
  Planning submits no MT5 jobs and does not claim a full experiment registry.
- Add five source-available family templates and ReferenceProfiles: moving
  average, oscillator, crossover, colour index and bands, with explicit schemas.
- Compile ReferenceProfiles cleanly and verify factory defaults, all five families,
  all seven scalar price choices, exact zeros/zero-width bands and missing data.
- Retain the initial 4802 and unreadable auxiliary 4806 failures. Restore only a
  verified minimized terminal before guarded Navigator input; refresh/load pass.
- Verify 15 completed native checks plus the retained negative, actual editor/
  Waddah 12-setting planner and all five feature/rule templates on real bundles.
- Final suite: 268 passed in 8.00 seconds, zero skipped. Full evidence and remaining
  Phase 2 dependencies/jobs/MN1 requirements are in PHASE_2_PARAMETER_PROFILES.md.

## Unreleased - Phase 2 closed-source timeframe alignment (2026-12-09)

- Add fully closed source-to-target timestamp joins with explicit holding,
  publication-age, missing and coverage policies; apply delays in source bars.
- Preserve original extraction inputs in a distinct immutable alignment artifact.
  Verify hashes, identities, bounded Parquet shape and exact recomputed values.
- Add GUI/CLI alignment, cancellation, import and target/signal integration;
  expose source timestamps, age and exclusion status. Discard target buffers.
- Retain delayed-source warm-up exclusions after publication; preserve raw masks.
- Verify three real H1/H4 extraction jobs and four independent alignment cases,
  actual Qt creation/loading, Waddah event traces and immutable store import.
- Final regression: 236 passed in 7.94 seconds, zero skipped. No new MQL build
  was needed; existing bridge 0.14 remains active with permissions unchanged.
- Record full results in docs/PHASE_2_MTF.md. Source handles, richer metadata,
  remaining profiles/jobs UI and all later phases remain required.

## Unreleased - Phase 2 calculation/publication timing (2026-12-09)

- Add explicitly declared per-buffer plot-shift compensation in bridge 0.14,
  preserving calculation-bar raw values and requiring a versioned timing contract.
- Add separate actual-source-bar availability delays to derived analysis/rules,
  retaining original source/availability timestamps and unknown leading rows.
- Expose timing in GUI context, diagnostics and previews; reject reinterpretation
  of an old probe with a different shift declaration. Raw CSV stays immutable.
- Compile Worker and new ReferenceTiming with zero errors/warnings; guarded
  reload verifies bridge 0.14 with terminal permissions unchanged.
- Verify three opposite-shift/delayed-confirmation cases on 80 native H1 bars,
  exact 500-row Waddah regression, and all eight prior configured acceptance cases.
- Verify Qt delayed traces/exports and **204 passing Python tests**, zero skipped.
  Record source/binary/export/JUnit hashes in docs/evidence/phase2-timing.json.
- Keep MTF/source dependencies and remaining Phase 2 metadata/profiles/UI work
  open. No statistical, predictive, profitability or release claim is made.

## Unreleased - Phase 2 probes and causal signal previews (2026-12-09)

- Add bounded explicit-index probes with retained failures, raw diagnostics,
  same-job timeout observation/resume/cancel and strict resumed-plan checks.
- Add integrated buffer wizard, manual roles/sentinels, immutable profiles,
  previews and configured selection extraction. Verify 500 live Waddah rows and
  three buffers exactly, plus native invalid-index and resumed-cancel cases.
- Add safe typed expression DAGs, nested visual rules, explicit state/event and
  conflict policies, strict unknown propagation and causal intermediate traces.
- Add embedded candle/feature inspection, background computation/cancellation,
  configuration-scoped saved schemas and checksummed Parquet/PNG exports.
- Migrate the library to schema 3 while preserving inventory/settings/versions.
- Fix export identity after failed recomputation, stale asynchronous buffer
  previews and percentile handling of reduced-min-period windows with missing data.
- Verify hand references, future mutation invariance and Qt/CLI/profile flows;
  final suite 181 passed, zero skipped. Actual Waddah state/event counts match
  separate array references. No statistical/profitability conclusions are drawn.
- Record full evidence and remaining Phase 2 adapters/metadata/profile work in
  docs/PHASE_2_SIGNALS_AND_PROBES.md. Phases 3–7 remain unstarted.

## Unreleased - Phase 2 typed configurations and multi-buffer jobs (2026-12-09)

- Add immutable typed settings, aliases and JSON presets with schema-1-to-2
  library migration. Add a matching-profile/bundle Qt input editor and cloning.
- Add backward-compatible protocol 2 with hashed sidecars, explicit MqlParam
  inputs and same-handle multi-buffer extraction; preserve actual buffer indices.
- Validate returned values and the measured color/UINT, datetime/LONG and
  float/DOUBLE aliases while retaining the original declared input types.
- Preserve raw custom sentinels/zeros and apply declared masks only in derived
  analysis. Add actual-buffer selection to GUI and CLI target previews.
- Verify all primitive types/extreme integers/Unicode/empty strings, Waddah
  defaults/edited inputs, sentinel views, whole-job buffer failure, sidecar
  corruption and active cancellation in eight actual protocol-2 cases.
- Verify saved-configuration CLI extraction/analysis and rerun legacy lifecycle
  plus recovery/replay/exclusivity on bridge 0.13 with permissions unchanged.
- All four project MQL sources compile cleanly. Final regression: 110 passed,
  zero skipped, 3.21 seconds. Full buffer probing/wizard, causal adapters and
  visual/safe-AST signals remain Phase 2 work; Phases 3-7 have not started.

## Unreleased - recovery verification and Phase 2 library (2026-12-09)

- Persist retry budgets across worker reinitialization and record explicit lock
  rejection diagnostics in bridge 0.12. Worker compiled with zero errors/warnings.
- Verify actual second-worker rejection, owned-job interruption/resumption from
  attempt 1 to 2, immutable committed-result replay and unchanged permissions.
  Rerun live lifecycle cases and an exact 500-row Waddah comparison successfully.
- Add confined EX5 scanning, immutable indicator definitions, transactional
  catalog/audit records and persistent favourite/enabled preferences.
- Add library CLI operations and an integrated Qt discovery/search/filter page
  with background progress, cancellation and last-directory restoration.
- Scan the selected terminal: 184 EX5 files, four Waddah paths with two hashes.
  Keep entries unprobed; inventory does not imply indicator compatibility.
- Verify actual Windows junction confinement, changed-file rejection, rollback,
  CLI persistence and Qt behavior. Final suite: 86 passed, no skips, 2.39 seconds.
- Record evidence and remaining Phase 2 typed-input/multi-buffer/rule work.
  Historical clock mapping and cold terminal-process restart remain unverified.

## Unreleased - Phase 1 missing values and lifecycle (2026-12-09)

- Add a separate deterministic ReferenceMissing indicator and compile it cleanly
  with installed MetaEditor 6380; allow a validated selective compile target.
- Verify 80 live H1 rows with missing values, valid zeros, a custom sentinel
  and signed closes; retain bounded invalid-buffer and unavailable-symbol failures.
- Verify an observation timeout retains the original job, then cancellation
  ends it without a usable partial bundle.
- Compare eight closed-bar Data Window samples and visually review all five
  fixture cases. Add a guarded read/hover helper with foreground and DPI checks.
- Restore the original chart and confirm the worker with a fresh live probe.
- Retain audit reports and sanitized data-pane captures. Regression: 72 passed
  in 1.37 seconds. Active-job restart, second-worker rejection and historical
  UTC mapping remain open; later application phases are still required.

## Unreleased - Waddah Attar Explosion test indicator (2026-12-09)

- Record source-default input and buffer semantics in a manual pilot profile.
- Verify 500 EURUSD_o H1 closed bars for each of three usable buffers against
  independent formulas and exact rates/timestamps; retain all failed jobs and
  the bounded failure of the source-unwritten fourth buffer.
- Add hand-calculated Waddah reference tests; suite: 72 passed in 1.35 seconds.
- Show the indicator name and actual selected buffer index in the Qt context;
  verify a real 500-row Returns render.
- Refresh Navigator before guarded reload and use the exact worker entry's
  observed Attach to Chart command. Build-6380 reload, two-bar bridge probe and
  exact 500-row Waddah repeat passed with permissions unchanged.
- Preserve raw zeros; name the source-specific plot-empty exclusion in the
  derived pilot analysis. No predictive/profitability claim or Phase 2 completion.

## Unreleased — automated lab-worker reload

- Add a guarded Windows UI helper and one-command PowerShell wrapper for
  attaching/reloading only the verified lab worker on an explicit chart.
- Verify removal, reattachment, unchanged permissions and live bridge 0.11
  with two actual successful end-to-end runs; retain the readiness probe jobs.
- Resume ReferenceClose iCustom validation: all 320 values match closes exactly.
- Add optional pinned Windows UI dependencies and fail-closed guard tests.
  Final suite: 67 passed; no broken requirements in the main environment.
- Other EAs/settings and Phase 2 development remain outside this change.

## Unreleased — first live Phase 1 extraction

- Verified 320 EURUSD_o H1 rows, all OHLC/volume/spread/timestamps against the
  Python API, and 300 post-warmup SMA values against independent rolling means.
- Imported the actual checksummed bundle, exported five-horizon targets and
  rendered real data/returns in Qt. No statistical or profitability claim.
- Retained two failed custom-reference jobs (4802). Corrected Indicators-root
  loading; bridge 0.11 activation and custom extraction remain pending reattachment.
- Fixed compiler output discovery/staging for Shared Projects and generalized
  the GUI smoke runner. Both MQL builds clean; 59 regression tests passed.

## Unreleased — MT5 IPC diagnostics

- After the owner closed the frozen terminal, verified automatic initialization,
  explicit-path application discovery, 376 symbols and ten closed EURUSD_o H1 bars.
  Original package 5.0.6090 works; no package or security change was needed.

- Add a safe reproducible Python-terminal connection diagnostic with actual
  Windows desktop, interpreter/package version, timing and sanitized status.
- Make discovery initialization timeout configurable, defaulting to the official
  60000 ms, and release the Python client after initialization failures.
- Record longer-timeout and isolated newer-package tests; neither resolved the
  observed timeout before the owner closed the frozen instance.
- Regression suite: 59 tests passed. Python-terminal access is now verified;
  MQL custom-buffer integration remains pending.

## 0.1.0 — 2026-12-08 — development pilot

- Read and retain the complete supplied specification as the requirements source.
- Record repository/environment inspection, accepted provisional choices,
  architecture decisions, data contracts, research constraints and phase gates.
- Add independent Python contracts, validated offline imports, immutable raw
  bundles, SHA-256 integrity checks, Parquet output and schema-versioned SQLite catalog.
- Add exact close-to-close raw/percentage targets for configurable positive bar
  horizons, direction, endpoint timestamps, explicit eligibility and gap counts.
- Add deterministic synthetic causal fixture, CLI and Qt desktop shell with
  background loading, error states, data/return tables and provenance.
- Add research-only MQL5 extraction worker for one default indicator buffer,
  built-in SMA and supplied reference-close indicator.
- Add unit/integration tests and reproducible compiler/GUI smoke commands.

Live integration, manual Data Window agreement, custom EX5 behaviour, UTC/broker
clock mapping, statistical inference, profitability and packaged distribution are
not accepted by this entry. Consult docs/VALIDATION.md for actual evidence.
