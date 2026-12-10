# Phase 2: declared plot shifts and availability delays

Follow-up: [closed-source timeframe alignment](PHASE_2_MTF.md) now implements
external source/target joins. MTF/source limitations below describe this earlier
timing checkpoint; hidden dependencies and source-handle adapters remain open.

Verified 2026-12-09 with MT5/MetaEditor build 6380, bridge **0.14**, property
1.004. This increment enables explicitly declared per-buffer plot shifts and
publication delays on a single source timeframe. MTF/source-handle alignment,
richer input metadata/grids, profile families and terminal/job GUI controls
remain required Phase 2 work. Phases 3–7 remain unstarted.

## Timing definitions

Plot shift is a display displacement, separate from publication time. MetaQuotes
documents that PLOT_SHIFT affects CopyBuffer addressing and cannot be queried
reliably for a third-party indicator. The user must declare it; parameter names,
signs or future availability are not inferred. See
[MetaQuotes' CopyBuffer chapter](https://www.mql5.com/en/book/applications/indicators_use/indicators_copybuffer)
and [API reference](https://www.mql5.com/en/docs/series/copybuffer).

For a selected source bar with native reverse index S and declared plot shift P,
the worker requests CopyBuffer starting at **S − P**, with a count equal to the
verified actual-bar rate span. This recovers calculation-bar values. A negative
start for a positively shifted plot addresses displaced values; it does not
request a future computational observation. Positive and negative plot shifts
can differ between buffers in the same handle. Exact first/last positions,
CopyTime, count, rates and unchanged current-bar checks still guard extraction.
BarsCalculated must cover the oldest requested calculation bar, not merely the
number of output rows. Missing/invalid selected buffers still fail the whole job.

The immutable raw CSV stores calculation-bar values. The native provenance
includes a versioned buffer_alignment contract identifying shift compensation,
actual-source-bar lag units and unknown pre-range history. The loader requires
this exact contract for every nonzero shift or lag. Older protocol-1 and zero-
offset protocol-2 bundles remain valid. A foreign/missing timing contract cannot
silently convert an old plotted series into an accepted calculation-bar series.
The existing protocol-2 header and hashed buffers.csv layout are unchanged.

Availability lag L is an additional nonnegative count of **actual source bars**.
The derived observation at row t is the raw calculation value from row t−L,
after declared sentinel exclusion. It is usable at row t's verified decision
timestamp. Source and availability timestamps accompany delayed buffers. The
first L rows remain missing; neither pre-range terminal history nor wall-clock
offsets are fabricated. Rows, raw values, gaps and primary future-return targets
are preserved. A long lag may leave the entire selected view unknown, which is
reported rather than silently shortened or filled.

Shifts are bounded integers in [−100000,100000]; lags in [0,100000]. Plot shift
is compensated only by the native extractor, never applied again as a pandas
shift. Publication delay is applied only in derived analysis/signals/previews,
not written back to raw CSV. Delay can model a retrospectively assigned
confirmation value only when its required publication lag is known. Removing a
visual shift alone does not establish causal availability of an arbitrary EX5.
The owner's non-repainting assumption is retained; no general compatibility or
automatic leakage-detection claim follows from these fixture checks.

## GUI behavior

Buffer wizard profiles already hold per-buffer shifts/lags; extraction now
accepts validated nonzero values with the upgraded worker. The global context
shows selected shift compensation and analysis delay. Data remains raw;
Returns and Features & Signals use derived availability consistently. Delayed
source/availability timestamps are inspectable and included in Parquet exports.

The wizard can preview a declared sentinel/delay policy separately from raw
values. A retained probe made with a different plot-shift declaration cannot
be reinterpreted as a compensated preview; the user must extract the selection
with the correct declaration. Ordinary candidate probes currently declare zero
plot shift and do not discover it automatically. All jobs/reports remain retained.

## Actual build and terminal evidence

Changed sources compiled cleanly:

| Source | Result | Elapsed |
|---|---|---|
| IndicatorLabWorker | 0 errors, 0 warnings | 1702 ms |
| ReferenceTiming, final opposite-shift fixture | 0 errors, 0 warnings | 534 ms |

Worker EX5 SHA-256:
`8653e2c1ea0e40c51b574757e7bd8a85291bbf9e14fb044fa24dad8a9a413e7e`.
Fixture EX5 SHA-256:
`ae421fe4d9b4aeae9a99463b81fce4cd48df47e4db1454e9caf7f3aba49a8828`.
The guarded helper reloaded only the existing lab worker on EURUSD_o,M5;
readiness job 7ccd76df86bf4d9d8bacea1782b53098 returned two rows from bridge 0.14.
Recorded permission states remained Signals=0 and Algo=1; no settings changed.

ReferenceTiming is a deterministic test-only indicator. Buffer 0 is source close
with plot shift P. Buffer 1 is historically assigned close[t+2], plotted with
shift −P, and explicitly declared available two source bars later. Its two
unconfirmed trailing raw values are EMPTY_VALUE in this run. This deliberately
tests delayed confirmation; it is not an allegedly predictive research result.

| Case | Native job | Result |
|---|---|---|
| Buffer shifts −3/+3, lag 0/2 | c42eacb7a0f541a5bcd2fca959d59a79 | 80 raw/derived rows match independent closed-rate references exactly |
| Shifts 0/0, lag 0/2 | 2ebfc4b3d394467d9e52398a426c6477 | Same exact arrays; missingness retained |
| Shifts +3/−3, lag 0/2 | 560a56c5712e4811b1a4a99ed3d079e0 | Same exact arrays and source/availability timestamps |
| Waddah positional-copy regression | 64524a9f5c934fbc9ca4b8cf662cb8d5 | All 500 raw rows and three buffers exactly match retained baseline |

All three timing cases have identical raw CSV hashes despite different display
shifts. Raw delayed-buffer missingness is two trailing cells; the derived view
has two leading unknown cells. Every later derived confirmation equals the
then-available close, with the original earlier source timestamp retained.
Import checks preserve the raw bytes. Historical timestamps retain source-clock
semantics; UTC/DST mapping is still unverified.

The established eight configured acceptance cases were rerun successfully on
0.14: primitive/extreme typed inputs, Unicode and empty strings, valid zeros,
explicit custom sentinel masks, Waddah defaults/edits, whole-job invalid-buffer
failure, sidecar corruption rejection and active cancellation. The current
80-row missing fixture has 17 valid raw zeros, 17 finite −999 sentinels and 33
missing cells in its declared derived view. These counts describe the new
window; the earlier 0.13 report describes its own window.

Actual Qt loading/selected-buffer analysis shows the first two delayed rows as
N/A while the Data tab retains raw values. A Features & Signals demonstration
using buffer_1−buffer_0 produces two unknown rows and 78 exact zero differences;
its long/short comparisons have 78 neutral eligible states and no directional
actions. The [retained screenshot](evidence/timing-signal-preview.png) was visually
inspected. Automated rendering does not establish interactive release acceptance.

[Machine-readable evidence](evidence/phase2-timing.json) includes the four timing
jobs, eight regression jobs, compiler logs/binary hashes, source hashes, reload
proof, exact export member hashes and JUnit results. Raw artifacts:
artifacts/timing-mt5-001.json, configured-mt5-bridge014.json,
timing-signals-001 and pytest-timing.xml.

## Tests and reproducibility

**204 Python tests passed in 5.65 seconds, zero skipped.** Added coverage includes
exact offset types/bounds, positive/negative display displacement, missing/sentinel
and valid-zero delays, actual-bar gaps, insufficient pre-range history, future-
mutation invariance, mandatory timing contracts, raw import preservation,
analysis/signal consistency, Qt initial-unknown display and probe-preview guards.
Python compileall, git diff --check and retained-evidence verification pass.
The primary specification hash and indicator submodule remain unchanged.

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "& .\scripts\compile.ps1 -Sources @('IndicatorLabWorker','ReferenceTiming')"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/reload-worker.ps1 -Chart 'EURUSD_o,M5'
.\.venv\Scripts\python.exe -m pytest -q --junitxml=artifacts/pytest-timing.xml
.\.venv\Scripts\python.exe scripts/validate_timing_evidence.py --terminal-data <selected-terminal-data-directory>
~~~

The native validator is scripts/validate_timing_mt5.py with explicit terminal,
symbol, Waddah reference bundle and new report path; it publishes four research
jobs. timing_gui_smoke.py loads the retained timing fixture and exports exact
causal traces. validate_timing_evidence.py only rereads evidence and publishes no
MT5 job. Source-less/custom indicators require their own declared timing profile.

An initial compiler invocation passed a comma-list as a literal PowerShell
argument and was rejected before compilation. A direct helper call was then
blocked by the existing script execution policy; the documented process-scoped
invocation above compiled successfully without changing persistent policy. One
GUI context edit introduced a string-concatenation syntax error caught by three
regression tests; it was corrected before the accepted suite and GUI renders.

Remaining gates: fully closed higher-timeframe as-of joins and missing/coverage
rules; source/applied-price dependencies; richer manual/enumerated inputs and
grids; complete example profiles; GUI terminal/jobs; historical clock mapping,
cold terminal-process restart and warm-up convergence. All target, inferential,
experiment, simulation and distribution requirements remain required later.
