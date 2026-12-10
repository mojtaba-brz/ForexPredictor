# Phase 2: fully closed source-to-target alignment

Verified 2026-12-09 on Windows, MT5 build 6380 and the existing bridge 0.14.
This increment adds integrated GUI/CLI alignment and a distinct immutable
derived dataset format. Source/applied-price handle dependencies, richer input
metadata/grids, profile families and terminal/job GUI controls remain Phase 2
requirements. Phases 3–7 remain unstarted.

## Definitions and implementation

The target extraction supplies OHLC, volumes, spread and its actual decision
timeline. Its indicator buffers are discarded. Exactly one configured source
extraction supplies indicator buffers; multiple buffers of that same instance
are supported. Inputs must share exact source/feed identity, broker symbol,
clock semantics and synthetic status. Alignment does not combine indicators or
convert clocks. Historical UTC/DST mapping remains explicitly unverified.

For target decision D, select the latest source publication time <=D. Native
decision times are verified next actual opens, so a source candle merely
containing D is insufficient. No nominal-duration timestamp floor, interpolation,
current-forming source candle or future close is used. Declared publication lag
is applied in **source bars before alignment**, not target bars afterwards.
Calculation, close and delayed availability timestamps accompany every buffer.
Feature lags/rolling windows subsequently operate on actual target rows; these
are distinct units and are labelled in the GUI.

Two explicit holding policies are provided: last fully closed observation, or
only target decisions exactly at source publication. Optional maximum publication
age uses source-clock seconds. A new source NA/custom sentinel remains missing
in the causal view; the engine never falls back to an older valid value. Zero
remains valid unless explicitly declared a sentinel. Finer-to-coarser sampling
selects the most recent closed observation, without aggregation.

Holding is bounded by the source extraction's observation coverage. Coverage end
is max(last verified source decision, min(source snapshot, requested source stop)).
The last observed close can be later than its requested-open bound. Beyond that,
the declared query/snapshot bound permits holding during an uncompleted source
interval without inventing its eventual close. Later target rows are retained
missing and counted, or rejected by an explicit upper-coverage error policy.
Before the first source publication, observations stay unknown in either mode.
Coverage describes observed/query bounds, not a guarantee of complete broker
calendar history; input gap and coverage caveats remain in provenance.

Target and source warm-up masks are retained separately and their union excludes
analysis rows. The timing helper was corrected so delaying an observation also
retains its original warm-up exclusion. Raw warm-up remains unchanged. This may
add derived exclusions after a raw boundary; it is not silently treated as a
fully warmed value. Hand tests cover both native delayed and mapped warm-up.

Aligned Data shows mapped raw observations, preserving finite sentinels. Both
original raw native bundles remain inside the artifact. Analysis/signals mask
declared sentinels without applying source lags a second time. Target prices and
the primary close-to-close return formulas remain unchanged. Repeated held states
are not independent observations; dependence-aware inference remains Phase 4.

## Artifact, UI and integrity

The new causal_alignment format is separate from native protocol 1/2. It contains
alignment.json, aligned.parquet, diagnostics.json, inputs/price and inputs/indicator
with each original COMPLETE/manifest.json/data.csv, and a final COMPLETE member
hash map. Recipe identity includes both input dataset IDs, immutable holding/
expiry/coverage/missing policies and engine version. It is not keyed only by an
indicator/feature ID. Native extraction inputs are required; recursive alignment
inputs are rejected rather than hiding earlier transformations.

Loading verifies confined members/checksums/input identities, bounds Parquet shape
and memory, recomputes alignment from retained inputs and compares exact values
and diagnostics. Rehashing an altered output is insufficient to make it valid.
Exports stage under a verified sibling directory and rename only after validation.
Cancellation removes only owned staging data and preserves inputs. Existing
outputs are never overwritten. The importer/catalog, CLI targets/signals and Qt
loader support both native and aligned datasets. This is not a full Phase 5 job
registry/cache or a performance benchmark. Alignment has an explicit 8-million
estimated-cell default budget; larger jobs/chunking remain Phase 5 work.

The main window's Align timeframes action opens an explicit input/policy dialog
and performs loading, alignment and writing on a cancellable QThread. The global
context identifies source H4 -> target H1 and source-bar lag units. The Data tab
is explicitly derived; exact source timestamps/statuses/age are inspectable.
No live orders, terminal permissions or MQL code were changed in this increment.

## Actual MT5 and Qt results

| Native input | Job | Rows |
|---|---|---|
| EURUSD_o H1 target prices, period-1 MA buffer discarded | 3de6a81573e644ac8fb4f6312405bc0c | 240 |
| H4 ReferenceTiming, opposite shifts +3/-3 and lag 0/2 | 04256d32788044b8859655d73aad1e1f | 100 |
| H4 Waddah fast 10, three buffers, explicit zero/sentinel policy | b80a7d35a8c94fed928a1044b434f771 | 100 |

Each completed on attempt 2. H1 prices and H4 fixture prices/values match official
Python-API references. Independent scalar timestamp joins exactly match every
buffer in four derived cases:

| Alignment | Target rows | Available | Other statuses |
|---|---|---|---|
| Timing hold-last-closed | 240 | 240 | 0 |
| Timing exact source publication | 240 | 60 | 180 not_source_close |
| Timing maximum age 3600 source-clock seconds | 240 | 120 | 120 stale |
| Waddah hold-last-closed | 240 | 240 | 0 |

Target history contains two spacing gaps; source history contains three. Joins
use actual timestamps across them. Native fixture confirmation after its two-H4-
bar delay equals the then-available H4 close, never a currently forming H4 value.
The source warm-up context precedes all target rows in these actual runs; unit
fixtures separately exercise mapped warm-up and pre-source missingness.

The real Qt dialog produced the same dataset ID as CLI/domain alignment. Its
timing feature difference has 240 exact zeros and 240 neutral eligible states.
The Waddah event demonstration produces 239 known/eligible target rows: 8 long,
4 short, 227 neutral, no ambiguity and one first-row unknown. Every action and
feature value matches a separate array calculation. These are demonstration
rules and counts, not significance, predictive value or executable profitability.
The real Waddah alignment was imported into the immutable local store and reloaded.

[Machine-readable evidence](evidence/phase2-mtf.json) records jobs, input/API/export
hashes, exact recipe results and tests. The [Waddah preview](evidence/mtf-signal-preview.png)
and [alignment dialog](evidence/mtf-alignment-dialog.png) were visually inspected.
These are actual Windows offscreen Qt flows, not interactive release acceptance.
This run establishes extraction/alignment on the selected feed; H4 Waddah formula
convergence and arbitrary broker/indicator compatibility are not established.

## Verification and remaining work

**236 tests passed in 7.94 seconds, zero skipped.** New coverage includes hand
joins, exact-close/age/coverage policies, source/finer grids, delayed warm-up,
zero/sentinel/NA handling, future mutation invariance, source mismatch/budgets,
immutable import/export, rehashed corruption, cancellation, strict native inputs,
CLI target/signal flows and the actual Qt dialog/main-window integration.
Python compileall, git diff --check and retained-evidence verification pass.

Early tests found integer buffers unable to receive NaN; mapping now explicitly
uses the native double value type. A QDialog finished-signal/method naming
collision was fixed. These failed runs precede the accepted full suite. No MQL
compilation was claimed or needed for this Python-only increment; prior bridge
0.14 compile/runtime evidence remains in PHASE_2_TIMING.md.

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q --junitxml=artifacts/pytest-mtf.xml
.\.venv\Scripts\python.exe scripts/validate_mtf_evidence.py --terminal-data <selected-terminal-data-directory>
~~~

validate_mtf_mt5.py publishes three native jobs and creates four derived artifacts
with explicit symbol/terminal/new output directory. Observation expiry continues
watching the same UUID. mtf_gui_smoke.py uses retained inputs through the real Qt
dialog. Evidence verification publishes no MT5 job. Remaining required work is
tracked in FUTURE_WORK.md, including source handles, metadata/profiles, GUI jobs,
calendar-aware MN1, historical clock/coverage and the later research phases.
