# Phase 2: bounded probes, explicit buffers and causal signals

This checkpoint is followed by [declared calculation/publication timing](PHASE_2_TIMING.md),
which enables nonzero per-buffer shifts/lags with bridge 0.14. The zero-offset
restriction below describes the earlier bridge-0.13 checkpoint.

Verified 2026-12-09 on Windows, Python 3.10, Qt 6.10.1 and the existing native
bridge 0.13 / MT5 build 6380. This is a tested Phase 2 increment. Nonzero offsets,
MTF/source adapters, richer input metadata/grids and the complete example profile
families remain required. Phases 3–7 have not started.

## Implemented behavior

The Library page opens a Buffer wizard for a saved typed configuration. It runs
explicit candidate indices sequentially through the terminal's single worker,
with a user-adjustable candidate budget, retry count, preview size and observation
timeout. A completed probe plan can contain failed observations. `buffer_count`
remains null; a failed CopyBuffer never establishes absence or an exact count.
Readable observations report missingness, constant/all-missing status, whether
observed values are integers, and raw timestamp/value previews. Integers do not
automatically acquire color or arrow semantics.

The wizard permits explicit manual indices and per-configuration names, roles,
sentinels, plot shifts and availability lags, and saves/loads/imports/exports
immutable BufferProfile schemas with aliases. Extraction still rejects nonzero
shifts/lags until the causal adapter is implemented and validated. It does not
silently ignore this metadata. Selected indices are copied together by one
protocol-2 handle. A candle/buffer preview supports pan, zoom and raw or explicitly
declared sentinel exclusion. Superseded asynchronous previews are discarded.

Each planned UUID is persisted before submission. An observation timeout retains
that exact job. The same report path resumes it, and cancellation reaches that
retained job. Terminal failures remain in the report; a deliberate fresh report
is needed for another attempt. Changed plans, unsafe/duplicate indices or job IDs,
different published requests, disabled locations and changed binaries are rejected.
A crash between preparing and publishing is surfaced rather than creating a
replacement job automatically. General queues/checkpoint resume remain Phase 5.

Features & Signals provides nested visual AND/OR/NOT conditions and a restricted
expression editor. Expressions compile to bounded, typed JSON DAGs; there is no
Python evaluation, attribute access, indexing, user callable, I/O or future/target
column access. Names are limited to the loaded configuration's buffers and
approved contemporaneous price fields. Past lags must be fixed nonnegative
integers; windows, powers, depth, nodes and trace cells have explicit bounds.

Supported operations include arithmetic/comparison/sign, past lag/change/trailing
OLS slope/second difference, threshold/crossovers, distance/relative band position,
trailing min/max/mean/population standard deviation/quantile/percentile, persistence,
bars since a known event, color changes, state transitions, rising/falling and
divergence from opposed trailing slopes. Cross-above is previous A<=B and current
A>B with all four observations known. Percentile uses midranks among known
observations and requires the current value; optional reduced min_periods is
explicit. No future pivots are used.

Boolean unknowns propagate strictly, including False AND unknown and True OR
unknown. Numeric truthiness is rejected. State mode retains every occurrence;
event mode selects false-to-true transitions and requires known previous/current
states. Bars-since loses knowledge after a missing input until another known
event. Simultaneous long/short defaults to flagged ambiguous/action zero;
long-priority, short-priority and explicit neutral policies are selectable.
Warm-up rows retain traces but receive no eligible action. The displayed feature
and rules are separate definitions; missing feature counts are reported even
when a rule using different known inputs is valid.

Exact intermediate values, rules, unknowns, conflicts and actions can be inspected
on the embedded candle/feature chart and trace table. The chart and exports use
all rows; the table displays the first 500. Changed settings are marked stale.
Failed recomputation retains the previous successful values **and their original
schemas**, preventing mixed-schema exports. Immutable exports contain schemas,
all Parquet traces, summary and PNG, with a final checksummed COMPLETE marker.
CLI exports omit the GUI PNG. Partial exports lack COMPLETE and are not accepted.

SQLite library schema 3 migrates schemas 1/2, retaining inventory/configurations
and adding immutable feature/signal/buffer definitions with per-configuration
aliases. Earlier versions survive alias changes. This is not a Phase 5 experiment
registry. Future derived caches must include dataset identity (including raw and
missing policies) as well as feature/signal identity.

## Actual native and GUI evidence

The user-selected Waddah configuration used Fast_MA=10, BBDeviation=2.5 and
Sensetive=100, configuration
`32fc4f77084d3b81eb4c7668919525598530003d0034703eb3704be2d9e4aeed`.
The EURUSD_o H1 source-clock range was 1794304800–1796792400, 500 closed bars,
with 100 excluded warm-up rows. This is historical broker data, not a synthetic
fixture. UTC/DST mapping remains unverified.

| Observation | Actual job | Result |
|---|---|---|
| Candidate 0 | a7e21055a3e1417d88c21ad5b712da79 | 500 values exactly match baseline; none missing |
| Candidate 1 | 180e0861285a48d98dd7e907efdf6426 | 500 values exactly match baseline; none missing |
| Candidate 2 | 85c8c6db23334341ba7cef6e2a9967b3 | 500 values exactly match baseline; observed codes 1/2 |
| Candidate 3 | 36c46f2ce8484d48ba368d8a9296581c | CopyBuffer failed after 2 attempts, error 4806; no COMPLETE |
| Timeout, resume, cancel | e07ca4331a774d47950eea313ea3e07f | First observer returned waiting; same job cancelled on attempt 1; no duplicate |
| Wizard profile extraction | 55dc93c73d4042f98a86bc6771a553e1 | All raw columns/timestamps exactly match retained 500-row baseline; explicit roles and sentinel metadata round-trip |

The wizard profile declares numeric plot-empty zeros for buffers 0/1 and color
codes from supplied source metadata. Raw data is preserved. The source leaves
zero-change color unspecified; no neutral interpretation is inferred. Negative
numeric plots are magnitudes, not automatic bearish signals.

The explicit demonstration feature is abs(buffer_1)/abs(buffer_0). The long rule
is buffer_2==1 AND buffer_1<buffer_0; short uses color 2 with the same comparison.
These are reproducible demonstration choices, not discovered factory rules or a
recommendation. Separate direct NumPy calculations exactly match all feature
values and actions:

| Mode | Rows | Warm-up | Known rules | Eligible | Long | Short | Neutral | Ambiguous |
|---|---|---|---|---|---|---|---|---|
| State | 500 | 100 | 500 | 400 | 125 | 137 | 138 | 0 |
| Event | 500 | 100 | 499 | 400 | 39 | 43 | 318 | 0 |

The event's first row is unknown because there is no observed preceding state.
GUI exports have 13 unique intermediate node traces. Counts establish neither
predictive information nor statistical significance or executable profitability.

Accepted evidence: [machine-readable results](evidence/phase2-signals-probes.json),
artifacts/signals-event-003, artifacts/signals-state-001,
artifacts/buffer-wizard-001 (native extraction), and
artifacts/buffer-wizard-002 (readable render). Offscreen screenshots were visually
inspected; they do not establish interactive acceptance or packaged installation.
The initial standalone wizard render lacked explicit font setup and displayed
missing glyphs. The smoke runner now uses the application's installed Segoe UI
setup; the native extraction was not repeated for this rendering-only correction.

Earlier failures remain documented: UTF-8 hashing initially received text rather
than bytes; a hidden preview widget initially prevented PNG export. Both were
fixed and accepted exports rerun. artifacts/signals-event-001 is partial and
has no COMPLETE. A new migration test first expected schema 2; it was corrected
to the implemented schema 3. New wizard tests initially supplied scan records
without the joined directory root; the fixture now uses the actual catalog view.

## Verification commands and remaining gates

Run the full regression suite and compiler-independent Python syntax check:

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q --junitxml=artifacts/pytest-signals-probes.xml
.\.venv\Scripts\python.exe -m compileall -q src scripts
git diff --check
~~~

The final suite has **181 passing tests in 4.98 seconds, zero skipped**. New coverage includes
hand-calculated operators and unknowns, 15 future-mutation invariance cases,
forbidden expressions, bounds/cancellation, probe failures/timeouts/resume,
changed binary and malformed report rejection, schema/alias round trips,
nested visual rules, failed recomputation export integrity and ordered profiles.
Mock-worker cases are explicitly separate from the actual native jobs above.
No MQL source changed in this increment; prior bridge-0.13 compile logs remain
the compilation evidence, not the new Python test result.

Revalidate retained native and GUI artifacts without publishing another job:

~~~powershell
.\.venv\Scripts\python.exe scripts/validate_signals_probes.py --bundle <retained-three-buffer-bundle>
~~~

The scripts buffer_wizard_smoke.py and signals_gui_smoke.py exercise the real
Qt flow; the former publishes exactly one native job only with --extract.
Retain an active job's UUID if an observer times out.

Remaining Phase 2 gates: terminal/status/job controls in the Data page; friendly
enum/manual metadata and ranges/lists; applied-price/source-handle dependencies;
causally validated plot shift/availability lag and MTF mapping; all five example
profile families; richer visual historical-pattern editing and usability checks.
Cold terminal-process restart, source-clock mapping, stronger extraction-time
binary guarantees and warm-up convergence also remain unverified. Full target,
statistics, experiment, simulation and release requirements remain in FUTURE_WORK.
