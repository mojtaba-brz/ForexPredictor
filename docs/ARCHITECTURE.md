# Architecture and contracts

## Bounded numerical subprocesses

`ExecutionLimits` separates inline serial execution from optional Windows process
execution, caps workers at eight/available CPUs, and requires N times per-worker
committed memory to fit the configured total. Execution settings are retained in
plan requests but excluded from scientific task identities. The same
`BatchStore.execute_job` performs all calculations in both modes.

`cpu_pool.py` starts private stdio-gated workers, fixes numerical thread counts
to one, and reads the actual interpreter PID before releasing its input gate.
Windows venv redirector PIDs differ from interpreter PIDs and may own separate
parent job hierarchies. Each interpreter therefore receives its own nested
[Windows Job Object](https://learn.microsoft.com/en-us/windows/win32/procthread/nested-jobs),
with process/job committed-memory limits and kill-on-last-handle-close. Caps use
[extended limit information](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_extended_limit_information);
the aggregate bound follows from the per-worker caps and admission budget. It is
not a desktop/MT5/RSS cap or physical-RAM reservation. The windowless parent uses
its sibling python.exe for hidden worker pipes, with CREATE_NO_WINDOW.

Per-worker OS leases are held before readiness and throughout computation. The
coordinator checks leases before resetting interrupted jobs; leftover files alone
never prove a live/stopped owner. Parent exit closes job handles and kills actual
interpreters; leases also guard the shutdown race before recovery. Only handles
to privately bootstrapped workers can be terminated. No terminal process is
assigned or controlled. SQLite transitions remain under the registry runner lock.

At most N tasks are in flight, with one active computation per task ID. Duplicate
requests remain registered and reuse checked results; failed duplicate requests
retain the first terminal failure explicitly. Pause stops dispatch and sets a
private cooperative checkpoint marker. Cache creation uses per-key OS writer
locks, bounded wait/cancellation and atomic completion; process death releases
locks without stealing stale files. Interrupted temporary/orphan result artifacts
remain retained; arbitrary orphan reconciliation is separate future work.

Resource events report per-worker commit peaks and their sum. That sum is an upper
bound on simultaneous worker commit, not a simultaneous peak or whole-process RSS.
The GUI and MT5 stay outside numerical-worker limits. Pools currently execute only
the registered descriptive discovery engine, not arbitrary inference engines.

## Bounded planning and experiment views

Discovery jobs and workflow trial definitions have separate 32 MiB UTF-8
serialized budgets, in addition to the 10,000-job and raw extraction-plan limits.
Expansion rejects atomically before accepting any job subset. Rejection records
and requested families remain retained. Rule compilation is shared across
compatible horizon/target/neutral requests; distinct trial ordinals are preserved.
These are serialized-family bounds, not an OS-enforced process RAM quota.

`registry_views.py` reads metadata through short-lived read-only SQLite
connections (100ms busy timeout). Pages default to 100 and cannot exceed 200 rows.
Filters/search/sorts apply to the entire saved family; original totals and status
counts remain independent of filtering. Workflow stage union queries attach both
registries read-only. Spec blobs and scientific arrays are excluded from paging.
One full definition is fetched only when its saved ordinal is selected.

`job_pager.py` binds every cell to stage/ordinal identity, so visual reordering
cannot change the result opened. Saved artifact verification/parquet loading now
uses the batch worker. Predeclared workflow trials have their own paged view.
The completed-snapshot handoff intentionally queries all completed rows, even
when the visible extraction view is filtered or on another page. No analysis
family is narrowed implicitly by a UI filter.

## Saved extraction/discovery orchestration

`workflows.py` owns a schema-1 SQLite registry with immutable requests, every
planned discovery trial and append-only stage events. Planning binds an accepted
extraction plan's definitions, complete Cartesian family/budget, compiled causal
rules, analysis/orchestration code and dependency identities, registry paths and
protection ledger. A discovery UUID is committed before any execution.

The OS runner lock proves an earlier owner released work before recovery.
Extraction runs through the existing same-attempt observer. All native snapshots
must complete and validate before research registration; failed/cancelled
extractions cannot silently narrow the family. Actual discovery reads still pass
through the final-protection ledger. Returned job definitions must match every
predeclared trial. Completed analysis failures remain visible.

`BatchStore.plan(batch_id=...)` acquires its runner lock and atomically binds
identical settings to a saved ID. An interrupted empty registration can resume;
different settings or rejected plans cannot reuse it. This closes the crash
window between discovery registration and workflow bookkeeping. It does not
provide a distributed transaction across SQLite files or general project import.

`WorkflowPage` runs orchestration off the GUI thread with checkpoint progress,
elapsed time, pause, all job statuses and linked-result navigation. This operational
chain implements predeclared discovery; discovery refinement, finalist selection
and frozen validation remain explicit separate research operations.

## Registered parameter extraction

`extraction_batches.py` uses a separate schema-1 registry and the OS runner lock.
It expands validated typed ParameterPlan configurations under job/serialized-byte
budgets, verifies current enabled EX5 locations, and registers all jobs before
publishing any request. Buffer declarations are rebound to each configuration ID
only after the caller explicitly declares timing/role invariance; the code does
not infer that invariant from an EX5. The reference manifest binds the native
terminal and feed source identity without inspecting account credentials.

An allocated native UUID is persisted before bridge submission. Existing attempts
are observed rather than replaced; intervals and total observation time are
bounded. A pause stops observation and retains the native operation. Completed
bundles must pass existing loader checks plus exact feed/config/buffer/range/
warmup/attempt checks before entering the optional retained-snapshot index.
Corrupt reuse is recorded and never accepted as a hit. `resume_submission` checks
existing request/sidecar bytes under the exclusive producer lock, fills only
missing matching members, and publishes only an unobserved request. Native status
or completion means observation only. Foreign active requests, mismatched bytes,
reparse paths and held/stale producer locks are never overwritten. Observation
timeout never allocates a replacement attempt.

`ExtractionPage` runs this service off the GUI thread. It loads a configured
reference and saved/imported parameter plan, requires an explicit buffer
invariance declaration, and hands completed paths to discovery planning without
opening prices. The bounded live Waddah pilot is evidence for its tested feed,
period and parameters, not general broker compatibility.

## Batch feature/signal axis

Batch requests optionally contain bounded feature/long/short/mode/conflict records.
Planning substitutes the BUFFER token with a validated native column and compiles
using existing FeatureDefinition/SignalDefinition contracts. Concrete immutable
schemas enter the task hash; aliases do not change mathematical identity. Every
requested duplicate retains its ordinal job row. Signal caches bind those schemas,
source/configuration prefix, dependencies and causal engine files. Raw targets
remain independently shareable across rule variants. The same standalone
signal/direction functions produce summaries and complete trace artifacts.

## Saved walk-forward inspection

`walk_forward_archive.py` accepts the strict fixed export member set, verifies
checksums and bounded Parquet cell/decompression metadata before reading arrays,
reconstructs the declared fold plan and complete forecast-origin coverage, then
replays probabilities using numeric coefficients/matrices only. The existing
exposure ledger commits observation before GUI emission and rejects protected
periods. `SavedWalkForwardWorker` keeps import/replay work off the GUI thread;
settings/results are restored for inspection without replacing active inputs or
silently starting a refit. This archive format is checksummed, not cryptographically
signed or proof of authentic causal research against deliberate forgery.

## Registry initialization and batch metadata

Batch/validation registries inspect schema version on each connection and run
schema initialization only for version zero. Existing valid version-one schemas
are used directly; unsupported versions still fail. Validation keeps BEGIN
IMMEDIATE and durable commits. Package metadata is read once per plan/run/cache
instance rather than once per task, while producer files, sources, research scope
and cached artifacts retain their per-job verification. Source-data loading is
not replaced by unchecked in-memory reuse.

## Shared numerical arrays

`array_cache.py` separates source/configuration-specific causal feature frames
from target arrays keyed by price grid and feed/symbol/timeframe/clock context.
Targets bind every requested horizon, neutral policy and producer/dependency hash;
identical prices can share targets across buffer settings without sharing causal
feature availability. Checksum/index/policy/grid checks precede use. Invalid
artifacts are retained under unique quarantine names before recomputation.
Batch execution prepares the full horizon family per policy and selects only a
job's requested columns, preserving original result shapes and terminal N/A rows.
Array creation is cell-budgeted and serialized by the existing batch runner lock.
Arbitrary normalized/rule-feature arrays and raw extraction caching remain open.

## Saved-data batch pilot

`batch.py` owns a separate schema-1 SQLite registry with immutable requests/task
specifications, ordinal jobs, append-only execution events and a checked derived
cache. Identity includes dataset/configuration/manifest, discovery prefix,
buffer/horizon/target/neutral policy, numerical dependencies and engine sources.
Planning keeps only source metadata after each bounded load. Execution is serial
and verifies source/research access before reuse. Atomic result directories contain
checksummed summary/target arrays and metadata; corrupt cache reuse is recorded
and recomputed. The OS-held runner lock prevents concurrent execution and is
released by process death, permitting explicit recovery without assuming a stale
lock file proves an old worker stopped. `batch_gui.py` integrates background work,
pause/resume and recorded failures into the existing history workspace. This
increment is not yet a full staged/parallel extraction-and-research scheduler.

## Effect-size planning

`effect_planning.py` numerically inverts both tails of the normal-location test
using an existing HAC SE. It uses only a user hypothetical effect for power and
full timeline size for prospective scaling. Supported smooth mean/difference
metrics are explicit; medians/correlations/relative ratios and unavailable SEs do
not silently receive a different planning model. The original family denominator
is preserved under a Bonferroni proxy. `effect_planning_gui.py` adds a result tab
and separate exported design artifacts without changing research/frozen settings.
This is approximate planning, not empirical calibration or economic acceptance.
Reference formula/API: https://www.statsmodels.org/v0.14.0/generated/statsmodels.stats.power.NormalIndPower.power.html

## Locked static logistic models

`model_validation.py` extends the existing exposure/one-opening ledger with the
`frozen-logistic.v1` family type. Training uses the safe prefix and the declared
purged discovery cutoff, not final outcomes. Frozen normalizers, ordered buffers,
coefficients and frequency baselines feed numeric-only inference; no estimator
fit runs after opening. Complete final-origin grids and common per-horizon masks
feed the forecast-loss engine. Opening precedes input preparation and remains
consumed on failure/cancel. Separate strict result loading verifies all retained
forecast/replay arrays against the frozen-family hash. The locked-validation GUI dispatches by family engine, restores saved model
settings and exposes one-time/saved result views. Updating schedules remain open.

## Forecast-loss inference

`forecast_inference.py` validates complete walk-forward origin grids and recomputes
proper scoring losses from probabilities/labels. Full-grid masked-mean influences
feed Bartlett HAC; common nonwrapping block indices resample pairs/masks jointly.
`forecast_inference_gui.py` binds the family to the preview audit before estimation,
reuses reliability tables/plots and exports forecast replay inputs. The parent
walk-forward busy/cancel/close guard includes this worker. These conditional
forecast-process intervals do not account for full training/selection uncertainty.

## Desktop presentation

`ui.py` owns the light palette, expandable sections and scroll surfaces. The sidebar
and retained ten-page tab index stay synchronized; dense pages use ordinary/advanced
controls with unchanged research defaults. The synthetic getting-started action
uses the existing fixture/import path. Rule templates call the same restricted
expression engine. Preview formatting affects display only; failed imports retain
the last successful bundle path and results. Calculations remain in existing workers.

## Walk-forward model previews

`walk_forward.py` plans expanding/rolling train windows and nonoverlapping test
chunks on actual source rows. It reuses the logistic engine with explicit train
start/evaluation stop, minimum support and pending-label prediction policy.
Normalization accepts an explicit past fit start while retaining causal transform
history. Shared feature frames/targets are prepared once; each fold retains its
own fitted state/input order. Coefficients and numeric matrices replay forecasts
without executable model deserialization.

Aggregate model/baseline scores share test origins; available-baseline rows are
separate. Fold/horizon descriptors bind to preview audit schema 2 before fitting;
failed/cancelled plans and invalid/empty fold results remain recorded. Work, matrix
and fold budgets fail explicitly rather than hiding unfinished folds.
`walk_forward_gui.py` adds background fitting, tables, filtering, progress/cancel,
plots and checksummed exports under Statistical Reliability. Forecast score plots
share a Qt-independent renderer with the existing logistic preview. The main close
guard reaches this worker; normal dataset access preserves final-period protection.
This preview is separate from the one-opening fixed-rule/feature final engine.
Dedicated forecast-loss calibration and frozen fitted-model final families remain open.

## Protected final evaluation

`validation.py` adds a separate version-1 SQLite exposure/plan/event store. Immediate
transactions serialize reservation, freeze and one-time opening across threads and
processes. Frozen-family hashes bind the split, finalist raw IDs/definitions and
all test settings. Consumption commits before data preparation; failed/cancelled
openings cannot silently become fresh. Complete results persist through a staging
directory and checksummed marker, then a completed ledger entry. Reopening verifies
hashes and reads saved arrays; it does not run inference again.

Normal GUI dataset/comparison/buffer-probe reads and CLI analysis/signals/diagnostics
pass through `open_research_bundle`; protected sources become explicit derived
prefix views with new IDs and restricted diagnostics, preserving immutable raw
inputs. Alignment involving protected history fails until its source-exposure
adapter is supported. Raw low-level storage readers remain available to internal
verification/evaluation; this is a research protocol, not an access-security system.
Legacy project exports and retained native jobs conservatively seed prior exposure.

`validation_gui.py` adds reservation, finalists/family freezing, one-opening controls,
read-only results and explicit consumed release under Statistical Reliability.
Workers handle preparation/estimation; the parent close guard reaches them. The
first end-to-end locked engine covers native fixed causal features/rules within one
cohort and common availability, preserving complete final timelines and purging
labels beyond the research end. Fitted model/walk-forward, wider cohort/alignment
support, full batch auditing and safe interrupted-run recovery remain required.

## Phase 4 preview engines

`statistics.py` implements immutable chronological samples, masked-ratio/delta HAC,
Wilson/ordinary references, joint moving blocks and preview corrections.
`comparison_inference.py` adapts retained common-market grids to conditional
contrasts and simultaneous forecast pairs, with immutable copied arrays and joint
cohort resampling. Ordinary paired references never replace joint-mask inference.
No cross-indicator predictive combinations are introduced.

Reliability and Comparison > Uncertainty share result tables/plots/export UI;
Qt workers handle preparation/inference, progress and cancellation. The main close
guard reaches both workers. Source comparisons remain immutable snapshots;
exports include uncertainty only when it belongs to that comparison preview.
SQLite preview schema 2 adds an additive exclusion count, records intent before
preparation, binds the family/descriptors before estimates, and retains failed,
cancelled, empty and excluded attempts. It is not the final batch registry or
holdout-lock store. Per-preview families cannot control repeated adaptive searches.

Requirements authority: the supplied Codex specification, all sections.

Phase 1 acceptance utilities: separate deterministic MQL reference indicators
exercise close alignment and missing/zero/sentinel behavior. Live acceptance
scripts retain failed and cancelled jobs, compare native Data Window values
and capture only sanitized data panes. They are developer-invoked helpers;
chart setup and the normal desktop are explicit prerequisites. Their evidence
does not replace the required Phase 2 metadata, sentinel adapters, multi-buffer
entities or user-facing extraction controls. See PHASE_1_LIFECYCLE_VALIDATION.md.

~~~mermaid
flowchart LR
  CLI[CLI] --> Core[Validation and target engine]
  GUI[PySide6 desktop] --> Worker[Background import thread]
  Worker --> Core
  CLI --> IPC[Versioned files per terminal and job]
  MT5[MQL5 extraction EA] <--> IPC
  IPC --> Bundle[CSV and provenance manifest]
  Bundle --> Core
  Core --> Store[Immutable raw plus Parquet and SQLite catalog]
  Store --> DuckDB[Local analytical queries]
~~~

The small codebase uses modules domain, targets, storage, bridge, gui and cli.
They correspond to the specification's logical components. Split modules into
the proposed packages as their milestones introduce enough code.
The engine has no Qt imports. Terminal discovery accepts an injected API, and
offline analysis never requires a terminal connection. No network service exists.

## Implemented schemas, version 1

domain.ExtractionRequest is an immutable validated contract and canonical JSON
serialization. A UUID job ID and terminal path fingerprint prevent ambiguous
mailbox selection. A separate exact wire header maps fixed fields to MQL.
Terminal identity does not contain an account number or credential.

DefaultProfile describes one buffer with an unknown numeric role by default,
explicit shift/availability lag and typed-parameter slot. Configuration identity
is a deterministic SHA-256 of canonical fields. MQL response typed parameters
come from IndicatorParameters, with numeric MQL types and positional values;
friendly names/enum semantics cannot be inferred. No editor is promised yet.

Bundle schema:

- COMPLETE: lowercase SHA-256 of exact UTF-8 manifest bytes.
- manifest.json: protocol_version, source_id, symbol, timeframe,
  clock_semantics, snapshot_time, synthetic, extracted_at, warmup_rows,
  row_count, data_sha256, indicator and provenance.
- data.csv: exact ordered columns
  bar_open_timestamp,decision_timestamp,open,high,low,close,tick_volume,real_volume,spread_points,buffer_0.
- UTF-8, comma delimiter, decimal dot, round-trip %.17g, explicit NA for buffer
  missingness. Required price/time/volume fields cannot be missing. Zero buffer
  values remain valid; zero/nonfinite prices reject the bundle. Negative prices
  are retained and reported, with the specified arithmetic unchanged.
- Canonical key: (source_id, symbol, timeframe, bar_open_timestamp). The real
  worker's source ID fingerprints terminal identity and broker feed/server.
- Ascending unique source timestamps; every decision is the next actual open.
  Last decision uses the next actual bar outside the output range. Decisions
  must be no later than extraction snapshot. No implicit UTC conversion.
- Profile declares plot_shift=0 and availability_lag_bars=0 for this pilot only.
  The worker does not infer a custom indicator's true shift or causality.
- Provenance records requested and actual ranges, platform/bridge build, server,
  returned inputs, pre-submit EX5 hash, point/digits, tick size/value, contract size,
  warmup policy, missing count and unverified UTC/coverage flags.

Validation uses exact CSV bytes; imports copy and reverify the snapshot before
publishing storage. data/datasets/<content-id>/raw is immutable by application
policy. Derived bars.parquet is separate. SQLite PRAGMA user_version=1 creates
an idempotent dataset registry; unknown future schemas are rejected.
DuckDB can query the Parquet files directly (covered by an actual integration test).
Hashes provide integrity and stable IDs, not authentication.

Primary labels are separate columns for every horizon: raw price change,
percentage return, three-way direction and actual endpoint timestamp. Last h
rows remain missing. Eligibility excludes missing feature/target and warmup,
with separately reported, overlapping reason counts. No features use labels.

## Entity boundaries to preserve in later phases

IndicatorDefinition, typed IndicatorConfiguration and BufferDefinition now have
immutable implementations. Feature/Signal definitions now use safe causal DAGs;
Experiment/Execution rows remain contracts for subsequent slices:

| Entity | Identity / contents | Milestone |
|---|---|---|
| IndicatorDefinition | selected-directory scope, exact relative path, binary hash; capability unprobed until verified | 2, inventory implemented |
| IndicatorConfiguration | definition + ordered declared typed inputs/names; immutable JSON hash and separate alias | 2, implemented |
| BufferDefinition | config ID, index, user name/role, sentinel, shift, availability; declared shifts/lags implemented on bridge 0.14 | 2 |
| FeatureDefinition | one config's safe DAG and causal windows implemented; normalization/scaling later | 2–3 |
| SignalDefinition | immutable rule schema, explicit event/state and missing/conflict/neutral policy implemented | 2 |
| ExperimentDefinition | data/provenance IDs, hypotheses/family, dimensions, splits, seed/budget | 4–5 |
| ExecutionPolicy | decision/entry/exit, costs/units/overlap; simulation only | 6 |

Full experiment state, holdout consumption and trial-registry migrations remain
required before confirmatory claims from selected statistical models/searches.

Library discovery uses its own version-4 SQLite file, immutable definitions/configurations/research schemas and
separate mutable location preferences/observations. Atomic scan publication and
explicitly closed connections keep the dataset catalog unchanged. A Qt worker
thread provides progress/cancellation without running MT5 indicators. See
adr/0005-library-inventory-and-identities.md and PHASE_2_LIBRARY.md.

Protocol-2 bundles contain actual selected buffer indices/columns, an embedded
hashed configuration, returned native input descriptors and per-buffer metadata.
The loader supports both protocol versions. Raw values stay immutable; declared
custom sentinels are excluded only in a derived analysis view. GUI/CLI selection
uses the chosen actual buffer consistently. See
adr/0006-typed-configurations-and-buffer-protocol.md and PHASE_2_CONFIGURATIONS.md.
The current dataset catalog is not advertised as an experiment registry.

The buffer wizard retains one UUID per explicit candidate observation, never
infers exact counts/roles, and resumes the same timed-out job. Feature/rule DAGs
have strict types, unknown propagation, causal bounds, cancellation and trace
budgets. The chart and exports retain a successful computation's schema even
after a later computation fails. Background preview generations discard stale
selections. See adr/0007-causal-rule-dags-and-buffer-observation.md and
PHASE_2_SIGNALS_AND_PROBES.md. QPainter uses the current Qt Widgets dependency;
the full analytical plot suite and packaging/license review remain later gates.

Bridge 0.14 extracts calculation-bar values using exact native bar positions
minus each declared plot shift. A versioned provenance contract prevents loading
nonzero offsets under ambiguous raw indexing. A separate derived actual-bar
publication delay preserves raw values, source/availability timestamps and unknown
pre-range history. Data remains raw; return/features/signals consume the causal
view. MTF/source dependencies remain required next work. See
adr/0008-calculation-bar-and-publication-timing.md and PHASE_2_TIMING.md.

External timeframe alignment is a distinct derived artifact, not another native
extraction. A native price input supplies only prices/decisions; one configured
native source supplies buffers. Closed publication times join backwards to target
decisions under explicit holding/age/coverage/missing policies. Source delays and
warm-up remain in source units before mapping. Raw inputs, recipe and mapped
values are retained; loading recomputes exact results. A common dataset interface
supports native/aligned import, analysis and Qt without double-applying delays.
See adr/0009-closed-source-alignment-artifacts.md and PHASE_2_MTF.md. Hidden
dependencies, source-handle graphs and Phase 5 caching/queues remain required.

InputMetadata now stores explicit default-origin statements, typed choices,
labels and semantic bounds separately from configuration schema 1. Library
schema 4 adds definition-scoped metadata/aliases without replacing configurations.
Parameter plans embed the base and metadata snapshot, estimate all ordered axes
before lazy iteration, enforce budgets and submit no jobs. Example templates bind
exact binaries to five supplied family presets and buffer/feature/rule schemas;
editing a different family does not silently inherit its old semantic rules.
See ADR 0010 and PHASE_2_PARAMETER_PROFILES.md. Full experiment families, queues,
cache and registered execution remain later work.

## Concurrency and future growth

ComparisonSelection freezes one independent buffer/feature/rule definition and
dataset identity; it never creates cross-indicator features. ComparisonPage keeps
pinned inputs while the current dataset changes. ComparisonWorker computes own
and cohort-common samples, exact endpoint matching and price-conflict exclusions
off the UI thread, then records every planned window/slice in the preview audit.
Conditional mean gaps are distinct from paired forecast contrasts. Rank windows
use realized labels on the complete cohort decision timeline. Exports retain raw
numeric inputs, manifests, schemas, masks and versions; export-only replay passes.
Shared describe_outcomes supplies the same stable descriptive formulas to horizons
and comparison. Frozen families/uncertainty and full experiment scheduling remain
separate later milestones.

HorizonsPage fits RegimeSpec thresholds on discovery price windows and uses
the same complete eligible grid for category/condition baselines. Rolling labels
are moved to their actual endpoint closes before trailing aggregation. A bounded
preview audit (SQLite schema 2) records plans before calculation and retains every
slice/failed/cancelled attempt. History pages 500 trials at a time; it does not
provide the Phase 5 scheduler, inferential families, resume or holdout locks.

ForecastPage runs bounded L2 logistic fits on a QThread. Discovery labels crossing
the cutoff are purged; validation may start after an actual-bar embargo. Transform
fits use discovery only, and the baseline uses exactly the eligible training rows.
Complete aligned rows, numeric coefficients, failures and class denominators are
retained; exports require no executable model deserialization. Cancellation waits
for a current solver call. Repeated previews do not implement a locked holdout.

NormalizationFit/BinFit freeze discovery-only feature/category/boundary state;
rolling transforms remain causal and raw targets are unchanged. RelationshipsPage
uses the same complete paired grid for diagnostics, bins and plots, with explicit
scope/neutral exclusions. Matplotlib 3.10.8 supplies embedded Qt navigation and
scientific export (PSF-style license); SciPy 1.15.3/scikit-learn 1.7.2 supply
descriptive coefficients/MI. Full dependency/license packaging remains Phase 7.

research_targets extends the immutable raw data with separate future labels;
labels are never inserted into the feature engine's input dataset. TargetPolicy
preserves numeric movements while making neutral exclusions explicit. ResearchPage
runs matched-sample direction/return summaries on a QThread and receives only
same-dataset/configuration rule traces. Phase 4 inference remains separate.

DataPage integrates terminal discovery, historical selection, worker preparation
and retained extraction jobs. Blocking terminal/extraction operations run on a
QThread; validated results feed the existing background dataset loader. Job
history reads retained requests/statuses and never resubmits on timeout. This
single-job interface does not replace the required Phase 5 experiment registry.

ADR 0011 adds configuration schema 2 for stable calculation dependencies and
payload 3 for a hashed source graph. The EA creates/substitutes native handles;
manifests preserve effective and returned descriptors separately. Selector 8 is
confined to declared source links and cannot independently prove parent identity.
Every custom dependency is checked before submission. Only root buffers enter
feature/rule analysis. Scalar presets remain schema 1; library schema 4 needs no
migration. Source adapters/graph axes remain required. See PHASE_2_SOURCES.md.

One exclusive MQL worker file handle per terminal; one outstanding request.
Qt loads/validates/analyzes bounded imports on a QThread and receives results
through signals. Closing during active import waits for completion; import is
not currently cancellable. MQL extraction cancellation is cooperative between
terminal calls/output rows. Resume/queues/process pools are Phase 5 work.

Automatic verified raw-cache reuse and executable trading simulation remain
unimplemented. Library scanning and exploratory inference are implemented; their
remaining scope and locked validation are retained in the requirements ledger.

An optional Windows development helper automates only the lab worker's
attachment/reload on an explicit chart. It is separate from the GUI/domain engine
and verifies the live bridge through the existing file protocol. It does not
restart the terminal, change permissions or add a background service.
See WORKER_AUTOMATION.md.
