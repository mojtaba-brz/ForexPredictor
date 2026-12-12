# Test and reproduction instructions

For the scoped packaged-runtime MT5 discovery and scratch worker compilation
probe, see `docs/evidence/portable-native-mt5-20261212/README.md`. It uses a
running terminal for discovery and a separate scratch MQL5 tree for compilation;
it does not attach a worker or exercise chart automation.

The separate `docs/evidence/portable-worker-live-20261212/` record covers an
actual packaged DataPage automatic chart selection, live research-worker setup,
two-bar readiness test and restoration of the original worker. This is a local
native test, not a clean-machine acceptance or UTC validation.

Adaptive-selection synthetic diagnostic: `python -m scripts.validate_selection_null --output artifacts/selection-independent --trials 2000 --rows 100 --candidates 20 --seed 734021`. Its predeclared plan, full candidate and trial records, and checksums are retained under `docs/evidence/selection-independent-2000/`; a separately seeded two-trial plumbing pilot is retained alongside it. Run `python -m pytest -q -W error::RuntimeWarning tests/unit/test_selection_null.py` for replay, completeness, failure-denominator, checksum and budget checks. This IID global-null study is not a market calibration.

## Retained historical result charts

`python -m pytest -q -W error::RuntimeWarning tests/unit/test_recovered_results.py tests/unit/test_batch.py tests/integration/test_archived_results_dialog.py tests/integration/test_archived_chart.py`
checks verified artifact bytes and identities, read-only registry and ledger
access, background loading, bounded target tables, missing and ambiguous endpoint
coordinates, UTC labeling, pagination, hover inspection and toolbar reset.
Synthetic Qt rendering on the Windows backend was exercised at application scale
factors 100% and 150%. These tests do not supply actual historical screenshots or
replace real recovered-workspace and interactive display acceptance.

## Recovered discovery regression

`python -m pytest -q tests/unit/test_recovered_discovery.py tests/integration/test_workspace_backup_gui.py`
covers new-identity registration from moved datasets, semantic family
matching, immutable archived registries, explicit acknowledgement, current
ledger use, changed scope and identity rejection, cancellation and CLI.
Native workflow relocation and interactive Windows acceptance remain open.

## Research workspace backup regression

`python -m pytest -q tests/unit/test_workspace_backup.py tests/integration/test_workspace_backup_gui.py tests/unit/test_protection_backup.py`
covers committed WAL snapshots, source identity preservation, checksummed ZIP
restore, traversal/tamper rejection, existing and clean recovery, newer
exposure retention, cancellation, completed-result reopening without
reevaluation, and the offline desktop backup dialog. Direct recovered-source
selection checks pinned identity before exposure, rejects unsafe source paths,
and uses the active workspace ledger. These tests are not
native MT5, clean-machine installation, large-workspace or interactive user
acceptance. Test an actual quiescent workspace and verify its external source
report before release.

## Protection archive regression

`python -m pytest -q tests/unit/test_protection_backup.py` checks snapshot
integrity, monotonic import, duplicate avoidance, stale frozen-plan archives,
existing overlapping reservations, checksum/identity rejection, cancellation
rollback and the CLI round trip. Source and target are temporary synthetic
ledgers. No native MT5 or complete research-data restoration is established by
these tests. Export never initializes a missing ledger; import does not
recreate executable holdouts. The declaration is mandatory.


## Execution-policy gate

Full strict regression: **562 passed in 179.58s**, exit 0, no warnings
(`artifacts/pytest-execution-policies-final.xml`). Focused 29-case gate passed in
1.84s before the final excluded-trial check; that check is in the full final gate.
Native policy acceptance adds `--policies` to validate_profitability_gui.py, using
the retained native bundle, existing exposure ledger and a fresh output folder.
Final normal/150% workflows: 9.328s/9.156s. They exercise slope signals, SL/TP,
reversal, risk sizing, declared rollover, current point-swap scenarios and the
independent-event view. Source bytes and export checksums remain unchanged/valid.
Reproduce the exact same-bar/gap/financing references in test_execution_policies.py;
native sample results do not replace those controlled cases or establish profit.

## First profitability slice

Final focused engine/contract/GUI/CLI checks: 15 passed in 3.47s, including explicit
cancelled-attempt retention. Actual Windows acceptance runs
`scripts/validate_profitability_gui.py --bundle <retained-native-bundle> --output <fresh-dir>`.
It honours the existing workspace exposure ledger, uses guarded Win32 input for
primary actions, reads only current symbol contract metadata and enters explicitly
artificial cost values programmatically. Final normal/150% runs passed in
6.187s/6.313s, with raw bytes unchanged and checksum-complete exports.

CLI: `indicator-lab simulate <bundle> --schema <feature-signal-json> --execution <ExecutionSpec-json> --output <fresh-dir>`.
GUI imports are not required. Run unit/integration tests with RuntimeWarning as
error; keep hand reference and future-mutation checks separate from market claims.
Full final strict regression: **547 passed in 177.42s**, exit 0, no warnings
(`artifacts/pytest-profitability-release.xml`). Python compilation, dependency
consistency and whitespace checks pass. Earlier 546/547-test gates and failed
native driver/layout attempts remain retained; the final records above supersede
their acceptance claims.

## Native/statistical/batch checkpoint

Full local strict suite: 532 passed in 185.27s, exit 0, no warnings
(`artifacts/pytest-native-coverage-full.xml`). Fresh isolated MetaEditor
compilation and exact-chart recovery passed. Coverage-reference checks and the
larger actual scientific benchmark passed; coverage itself remains approximate.
Commands, exact scope and limitations are in NATIVE_STATISTICAL_ACCEPTANCE.md.
The Windows CI gate now treats RuntimeWarning as error.

## Ordinary-reference precision regression

Run `scripts/validate_reference_precision.py --output artifacts/reference-precision-NEW`
with the project Python. It requires a fresh directory, records every input and
100-digit Decimal reference, and treats RuntimeWarning as error. The exact
observed constant-loss case, a one-ULP variation case and three scale checks pass.
Focused strict tests: 24 passed in 6.47s; the final five independent precision
tests also passed in 0.77s. Tests check explicit N/A reasons rather than suppressing
warnings or choosing favourable estimates. Full final strict suite: **532 passed
in 192.68s**, exit 0, no warnings. RuntimeWarning was treated as error.
Evidence: artifacts/pytest-reference-precision-final.xml. The first strict gate
found three changed error-message contracts; existing wording was restored without
changing those tests. An intermediate mixed-null export warning was eliminated
by storing the policy in metadata rather than adding a sparse interval column.

## Automatic known outputs (2026-12-10)

Run the isolated native workflow with the normal research worker already active:
`.venv\Scripts\python.exe scripts/validate_waddah_gui.py --output artifacts/waddah-guided-gui-NEW --ledger data/research_locks.sqlite3`.

On 2026-12-11 the native Windows Qt workflow passed again with the active
protection ledger: 500 EURUSD_o H1 bars and three Waddah outputs were extracted;
the dataset had two exposure records in that ledger and no separate ledger was
created. Evidence is in `artifacts/waddah-shared-ledger-20261211/results.json`.
This is automated acceptance, not human acceptance or profitability evidence.
The output directory must be fresh. It uses actual Windows Qt clicks and the
connected terminal, selects the exact installed repository Waddah path, and
edits Fast_MA=10. It imports no schema/profile, does not submit orders and retains
all four bounded probe attempts. Native input-dialog discovery retains its exact
terminal/path/hash guards and verified cancellation. Result: 28.687 seconds,
three named outputs and 500 raw closed EURUSD_o H1 bars; no errors.

Unit/integration checks cover changed EX5 path/hash/types, family selectors,
conflicting/confined contracts, explicit zero sentinels versus valid colour zero,
manual-change confirmation, saved alias preservation and declared histogram
rendering without changing raw data. Full regression gate: **527 passed in
169.76 seconds**, exit 0, with the retained paired-t precision warning under
separate investigation. Evidence: artifacts/pytest-known-outputs-full.xml.
Python compilation, dependency consistency and git whitespace checks pass.

## Responsive workspace gate (2026-12-10)

Full suite: **517 passed in 165.49 seconds**, exit 0; one retained near-constant
paired-t precision warning. Focused layout/control gate: **35 passed in 14.69
seconds**. Tests require primary actions to be reachable at 1280x820, 1366x768
and 1280x720, keep raw selected buffer keys/neutral policies unchanged, preserve
advanced provenance, and verify checkbox editing/default reset without rewriting
previously saved settings. Python compilation and pip check pass.

Actual Windows mouse acceptance completed synthetic signal, direction, returns,
horizons, reliability and comparison operations, followed by 30 page/size checks.
All clicks verify the private acceptance window's foreground/target process.
Normal scale: 10.766 seconds; 125% application scale: 11.266 seconds. Every
recorded startup/page window frame fits the available screen. The first strict
mouse run stopped before input when Windows denied activation; the retained
retry uses the established released-Alt activation method. No terminal/account
commands are sent by this desktop workflow check.

The compiled-only native edited-settings check also passed with the new boolean
checkbox, retaining true/2.5 values and false/1.0 defaults in 10.141 seconds.
This is not human final acceptance, nominal statistical coverage or market
evidence. Profitability, full native research acceptance and packaging remain open.

Further 150% mouse acceptance passed in 11.391 seconds. At that scale, the three
requested window sizes are all clamped to the available 1256x640 logical area;
this is one actual size, not three different resolutions. A separate dialog
measurement initially found inputs 860x680 and outputs 1120x707 outside the
screen. Scrollable dialog bodies with main actions outside them now fit at
860x640 and 1120x640. Final dialog-focused checks: 31 passed in 15.28 seconds.
The actual compiled-only legacy editor passed at 150% in 9.391 seconds, retaining
true/2.5 edits and false/1.0 defaults; its frame and Continue action are on-screen.
Evidence: artifacts/desktop-usability-win32-scale150/results.json,
artifacts/native-inputs-dialog-scale150/results.json and
artifacts/pytest-workspace-usability-dialogs-final.xml. The scratch initial
dialog JSON was overwritten by remeasurement; the observed initial dimensions
are explicitly recorded from tool output in the retained summary.

Evidence: artifacts/pytest-workspace-usability-final.xml,
artifacts/pytest-workspace-usability-layout.xml,
artifacts/desktop-usability-win32-002/results.json,
artifacts/desktop-usability-win32-scale125/results.json and
artifacts/native-inputs-legacy-checkbox-001/results.json.
See [summary](evidence/desktop-usability.json). Reproduce with a fresh directory:

~~~powershell
.venv\Scripts\python.exe scripts/validate_desktop_usability.py --output artifacts/desktop-usability-new
~~~

## Legacy saved-name recovery gate (2026-12-10)

Full suite: **511 passed in 159.77 seconds**, exit 0, with the retained paired-t
precision warning. Focused gate: **34 passed in 9.19 seconds**. Tests keep factory
defaults separate from edited saved values, check cache-only reopening and
retain settings on cancelled, timed-out or failed factory reads. Dependency and
Python compilation checks pass. Evidence: artifacts/pytest-saved-input-names-full.xml
and artifacts/pytest-saved-input-names-focused.xml.

The actual Windows/MT5 ReferenceTyped legacy case recovered all fifteen names
in 9.344 seconds, retained the edited true boolean and scale 2.5 in the editor,
kept false/1.0 factory defaults and left the saved configuration unchanged after
cancellation. Evidence: artifacts/native-inputs-legacy-gui-001/results.json,
named-editor.png and edited-values.png. Reproduce with a new output directory:

~~~powershell
.venv\Scripts\python.exe scripts/validate_native_inputs_gui.py --legacy-saved --output artifacts/native-inputs-legacy-new
~~~

Partial/conflicting manual schemas and calculation graph name enrichment remain
separate work. This is native automated editor acceptance, not full human research
acceptance. PR #6's preceding native-export gate passed CI run 48513972253.

## Native input-name commit gate (2026-12-10)

Full local gate: **506 passed in 161.71 seconds**, exit 0, with one retained
near-constant paired-t precision warning. Final focused schema-preservation and
GUI group: **35 passed in 8.65 seconds**. Safety/fallback cases explicitly require
failed cancellation to stop setup, user cancellation to stop the handoff, and an
unsupported native interface to explain its fallback without changing saved values.
Automatic name caches must preserve accepted richer labels/enum constraints.
Evidence: artifacts/pytest-native-input-commit.xml and
artifacts/pytest-native-input-preserve-final.xml. Python compilation and pip check
pass. Fresh PR CI remains a separate required merge gate.

Actual MT5 build 6380 checks passed for Waddah, ReferenceProfiles and ReferenceTyped
(32 named inputs in total); all ordered values matched fresh worker observations
and every properties dialog was cancelled. The final visible Windows Qt workflow
opened the fifteen-input compiled-only ReferenceTyped editor in 5.219 seconds.
A separate 125% application-scaling check passed in 5.922 seconds (device ratio
1.25). No Windows display setting was changed. These checks cover named setup,
not full human/native research acceptance or arbitrary EX5 compatibility.
See [retained acceptance summary](evidence/native-input-metadata.json).

Reproduce using fresh output directories:

~~~powershell
.venv\Scripts\python.exe -m pytest -q --junitxml=artifacts/pytest-native-input-commit.xml
.venv\Scripts\python.exe scripts/validate_native_inputs.py --terminal-data <selected-terminal-data> --output artifacts/native-inputs-new
.venv\Scripts\python.exe scripts/validate_native_inputs_gui.py --output artifacts/native-inputs-gui-new
~~~

## Guided research integration gate (2026-12-10)

At PR #5 head c4d34ca, Windows CI run 48506293689 passed. The local
baseline instead reproduced a timestamp-tie ordering defect: 487 passed,
one failed. A frozen-clock regression now requires consecutive registrations
to return newest-first even when their timestamps are identical.

After the fix: 30 focused tests passed in 9.45 seconds; the full local suite
reported 488 passed in 157.80 seconds, with the retained nearly-constant
paired-t precision warning. Evidence: artifacts/pytest-pr5-local-baseline.xml,
artifacts/pytest-pr5-focused.xml and artifacts/pytest-pr5-local-fixed.xml.
Fresh CI on the fixed commit is required before merge.

Native read-only discovery connected immediately to MT5 build 6380 and read
ten closed EURUSD_o H1 bars. The exact Waddah Inputs dialog was opened and
cancelled with no settings applied. Win32 list text and UI Automation/Legacy
accessibility returned blank labels despite twelve visible rows. MT5's own
Save input-preset command did export all twelve actual names/defaults to a
UTF-16 .set file, including Fast_MA and BBDeviation. Cancellation was verified.
Evidence: artifacts/mt5-pr5-diagnostic.json,
artifacts/native-inputs-waddah-export.set and native-inputs-export-inspection.log.
This establishes a promising supported export mechanism; automatic integration,
other indicator families and compiled-only acceptance remain outstanding.

## Saved discovery batch history regression

Discovery batches now expose bounded 100-row metadata pages, literal ID/status
search and exact lookup of a selected batch's full definition. Refresh retains
the selected ID even after newer registrations or a status change that no longer
matches the active filter. Opening a linked discovery batch from an automated
workflow clears the filter and locates that exact identity; it must not substitute
an unrelated recent batch. Empty search results disable execution.

Focused regression commands:

~~~powershell
python -m pytest -q tests/unit/test_batch_history.py tests/integration/test_batch_gui.py tests/integration/test_job_paging_gui.py
~~~

Unit fixtures cover 205 metadata records and tied timestamps. Qt fixtures cover
102 saved records, older-page selection, empty searches and workflow handoff.
These are metadata and offline GUI tests, not scientific throughput or native
MT5 verification. No numerical engine source or saved-plan fingerprint is changed.

## Research campaign history regression

The Research stages campaign selector exposes 100 metadata rows at a time,
with Previous/Next navigation and literal search by campaign label or ID.
Refreshing locates the selected identity even after more recent campaigns
push it outside the first page. The selected campaign's full definition is
loaded only when selected. A search with no matches clears the selection
and disables stage execution.

Unit tests exercise 205 retained metadata records, timestamp ties, page
boundaries, literal wildcard characters and older-ID relocation. The existing
synthetic Qt discovery/refinement/final validation test also exercises old
selection retention and search recovery. Run the focused checks with:

~~~powershell
python -m pytest -q tests/unit/test_campaign_history.py tests/integration/test_research_stages_gui.py
~~~

These checks do not establish native MT5 acceptance or large scientific
workload performance. Other saved history selectors are unchanged.

## Automated Windows regression gate

The [Windows regression workflow](../.github/workflows/windows-regression.yml)
runs on pull requests targeting main, pushes to main and manual dispatch. It
installs the retained Windows CPython 3.10.0 x64 dependency list, installs the
project, checks dependencies, compiles Python source and executes the entire
pytest suite with offscreen Qt and noninteractive Matplotlib. The JUnit XML
is uploaded even on a failed test run when the report exists. The workflow
uses read-only repository permissions and does not initialize the indicator
submodule or start a broker terminal.

This is an offline regression gate, not evidence of live MT5 integration,
MetaEditor compilation, native desktop usability or market predictive validity.
Continue the separately documented native acceptance procedures for those
claims. Review the workflow run and its XML report; do not infer a passing gate
from the existence of the workflow file. Do not silently relax pinned
dependencies or skip failed tests to obtain a green run.

## Bounded Windows CPU workers checkpoint

Final complete gate after windowless/Arrow settings: 457 passed in 144.47 seconds,
exit 0 (`artifacts/pytest-cpu-release-gate.xml`), with the retained nearly-constant
paired-t fixture precision warning. Final actual Windows GUI group: nine passed
in 14.21 seconds (`artifacts/pytest-cpu-native-final.xml`). Dependency checks pass.

Initial complete suite: 456 passed in 139.13 seconds, exit 0
(`artifacts/pytest-cpu-final.xml`), with the retained nearly-constant paired-t
fixture precision warning. The actual Windows GUI group passed nine tests in
13.31 seconds (`artifacts/pytest-cpu-native.xml`). After adding a hidden console
worker adapter for the windowless root runtime, all 14 focused worker/GUI tests
passed in 21.93 seconds (`artifacts/pytest-cpu-windowless.xml`). Final Arrow
CPU/I/O pools are also set to one and checked in worker readiness messages.

Tests compare every serial/process summary, target and signal trace exactly;
preserve task IDs and duplicate ordinals; pause/resume; retain first terminal
failures; reject excess budgets; and prevent false recovery while a worker lease
is OS-held. Actual Windows tests allow a 16 MiB allocation then deny a 512 MiB
allocation under a 256 MiB worker cap, terminate an owned parent and wait on the
actual interpreter handle, interrupt a compute blocked on its cache writer and
resume the same jobs, kill a worker while keeping its coordinator alive, and run
from pythonw.exe. Failed-worker resource snapshots remain retained. No MT5 process
is assigned to a Job Object and no order/extraction API is used by these workers.

The first native smoke checks exposed venv redirector/interpreter PID differences
and incompatible shared nested-job hierarchies. Gated interpreter bootstrapping
and a separate private nested job per worker corrected them before successful
resource/ownership tests. Actual kernel handles, not stale files or PID lookup
alone, establish exit in the process-death tests.

Final retained-data benchmark: 120 discovery jobs from the existing 500-row
Waddah snapshot, five horizons, three buffers, two targets/neutral policies and
state/event rules. Initial serial execution took 14.433s; two bounded workers
took 11.018s including startup. Checked reuse took 4.566s and 4.845s respectively.
All summaries, targets and traces match exactly, with identical scientific task
IDs across execution modes and unchanged raw bytes. No native requests execute.

Each worker was capped at 536,870,912 committed bytes; configured aggregate
admission budget was 1,073,741,824 bytes. Recorded initial worker peaks were
67,424,256 and 67,371,008 bytes. Their sum (134,795,264) is not a simultaneous
peak or whole-application RSS. Parent CPU time in the benchmark excludes child
CPU time and is labelled accordingly. This one workload does not establish a
general speedup. Earlier measurements are retained in `cpu-waddah-pilot`.

Evidence: `artifacts/cpu-waddah-final/benchmark.json`, saved registries and CPU
session logs. Session events retain the helper-code fingerprint, actual worker
PIDs, Arrow CPU/I/O pool counts, limits and failure/peak records. Reproduce:

~~~powershell
.venv\Scripts\python.exe scripts/benchmark_cpu_batches.py --bundle "$env:APPDATA\MetaQuotes\Terminal\D0E8209F77C8CF37AD8BF550E51FF075\MQL5\Files\IndicatorLab\v1\jobs\a3b43340926844729df5cd08dce5b1e3" --locks data/research_locks.sqlite3 --output artifacts/cpu-waddah-final
~~~

The saved IDs resume on rerun; resumed timings are explicitly marked. Use another
output directory for a new cold numerical-cache measurement. Filesystem caches
are uncontrolled and repeated controlled machine benchmarks remain future work.

## Bounded planning and registry views checkpoint

Full suite: 442 passed in 119.79 seconds, exit 0
(`artifacts/pytest-registry-final.xml`), with the retained nearly-constant
paired-t fixture precision warning. Final actual Windows GUI group: eight passed
in 10.41 seconds, exit 0 (`artifacts/pytest-registry-native-final.xml`).
`python -m pip check` passed.

Coverage includes atomic serialized-budget rejection without native submission,
one compilation per compatible rule/buffer, global metadata filtering/sorting,
literal wildcard-text search, duplicates/status counts, cross-stage and predeclared
pages, stable sorted-cell identity, asynchronous result loading and complete
snapshot handoff across pages. GUI guards prohibit full `jobs()`/`trials()` list
loads during paging. Saved table space is checked at 1280x820. A native check
caught a cramped workflow table; the corrected layout passed the final group.

The 10,000-job synthetic metadata benchmark registers 7,648,894 serialized job
bytes under the 33,554,432-byte budget, displays 100 rows, and measures 43-73ms
first/next/last page, global sort and empty-failure-filter operations on this
machine. Latest whole-process peak working set: 244,035,584 bytes. Initial
registration took 0.555s; the latest measurement explicitly resumes the existing
registry. Both measurements remain in `benchmark-history.jsonl`.

No scientific jobs or new MT5 requests execute in this benchmark; many declared
horizons exceed the tiny fixture's available labels and intentionally remain
planned. These timings do not establish large scientific-job throughput or a
hard process RAM bound. Reproduce:

~~~powershell
.venv\Scripts\python.exe scripts/benchmark_registry_gui.py --output artifacts/registry-gui-10000
~~~

Evidence: `artifacts/registry-gui-10000/benchmark.json`, `benchmark-history.jsonl`,
`last-page.png` and its saved registry. The native Qt platform is recorded.

## Combined extraction/discovery checkpoint

Full suite: 432 tests passed in 119.68 seconds, exit 0
(`artifacts/pytest-workflow-final.xml`), with the retained nearly-constant
paired-t fixture precision warning. `python -m pip check` passed.

Six service/recovery tests plus the combined GUI test passed in 6.62 seconds,
exit 0 (`artifacts/pytest-workflow-service-gui.xml`). Coverage includes budget and
causal-rule rejection before native publication, same-ID timeout observation,
pause during analysis, frozen settings despite GUI edits, failures retained,
protection-ledger preservation, engine drift and idempotent batch registration.
An actual owned child process exits with code 17 immediately after committing
discovery registration; recovery completes the same batch, without duplicates.
An interrupted empty registration also resumes under the runner lock.

The actual Windows combined workflow/navigation tests passed four tests in
5.53 seconds, exit 0 (`artifacts/pytest-workflow-native.xml`), using synthetic
fixtures. A separately rendered 1280x820 page is retained as
`artifacts/workflow-layout.png`.

Retained Waddah benchmark: two prior completed parameter extractions, three
buffers, three horizons, two targets, two neutral policies and two state/event
rule variants produce 144 discovery requests. Initial execution took 18.110s
(18.719 process CPU seconds); a second predeclared family reused all 144 checked
results in 6.139s (6.328 CPU seconds). Whole-process peak working set was
104,267,776 bytes. No native request publication/observation was allowed by the
benchmark; raw data bytes were unchanged. This is one bounded historical workload,
not a general scaling or inference acceptance claim.

Evidence: `artifacts/workflow-waddah-pilot/benchmark.json` and its saved registries.
Reproduce on this workspace with:

~~~powershell
.venv\Scripts\python.exe scripts/benchmark_workflow.py --extraction-registry artifacts/extraction-live-pilot/extractions.sqlite3 --library data/library.sqlite3 --extraction-plan 55d032454f514520a459bfc4761ce854 --locks data/research_locks.sqlite3 --output artifacts/workflow-waddah-pilot
~~~

The script persists workflow IDs before execution. Reruns resume them and mark
timings as previously registered, rather than relabelling a resumed run as cold.

A separate actual end-to-end workflow completed two new EURUSD_o H1 Waddah
Fast_MA 10/11 native requests and all 24 predeclared discovery jobs in 10.417s,
exit 0. Native IDs: `f2edf1aa2086483b9ff595b9617eb369` and
`17483454ec5848e7902d7cd13c357a8d`. Resuming retained the same native IDs and
result paths without rewriting raw data. Both historical CSVs exactly matched
the corresponding previously formula-checked parameter extractions. Evidence:
`artifacts/workflow-live-pilot/verification.json`, `state.json` and
`repeated-history-check.json`. No compilation, trading setting change or fresh
final-validation claim is made by this pilot.

## Parameter extraction GUI and live checkpoint

Full suite: 425 passed in 113.38 seconds, exit 0
(`artifacts/pytest-extraction-final.xml`), with the retained nearly-constant
paired-t fixture precision warning. After final date/setup-label, reference-reset
and rejected-plan control changes, all four Windows extraction/navigation/error
workflow tests passed in 4.88 seconds, exit 0
(`artifacts/pytest-extraction-usability-native.xml`). The first follow-up caught
a Qt placeholder leaving the saved-plan combo unselected; explicit initial
selection corrected it before the successful rerun.

29 focused protocol/recovery/extraction tests passed in 2.80 seconds
(`artifacts/pytest-extraction-gui.xml`). The actual Windows GUI handoff test
passed in 2.13 seconds, exit 0 (`artifacts/pytest-extraction-gui-native.xml`),
using synthetic fixtures and no live terminal access.

The separate real-terminal pilot completed two EURUSD_o H1 Waddah Fast_MA
variants (10 and 11), each with 500 closed bars, in 7.229 seconds. Native UUIDs
are `b4133dfe794546598527644f702e1e7a` and
`5c74a4b8cbe2421db8acab4c92b225f2`. Explicit reuse produced two cache hits
without native attempts; raw bytes were unchanged. Evidence:
`artifacts/extraction-live-pilot/verification.json` and `state.json`.

Independent last-200-bar source-formula checks passed for both numeric buffers
at absolute tolerance 1e-8 (largest error 8.27e-13), with exact color-buffer
agreement on those 200 rows per variant. Details:
`artifacts/extraction-live-pilot/independent-reference.json`. This verifies the
tested historical tail, not full-history initialization, repaint freedom,
general broker compatibility or profitability. No MQL recompilation was needed.

## Parameter extraction backend checkpoint

60 related extraction/parameter/bridge/data-GUI tests passed in 4.12 seconds,
exit 0 (`artifacts/pytest-extraction-backend-related.xml`). New tests write actual
protocol request/sidecar files in a synthetic terminal fixture, deliver checksummed
configured bundles, verify two typed parameter variants, retain the exact native
UUID across observation timeout/resume, and prohibit publication/observation on
explicit checked snapshot hits. Feed changes alter task identity; missing buffer
declarations, budget overflow and invalid observation limits cannot submit jobs.
Automatic multi-interval observation reuses each UUID and retains worker failures.
No actual MT5 process, compiler or broker was used in this backend increment. GUI
and live integration plus partial-publication recovery remain unverified.

## Batch rule-variant checkpoint

Full suite: 420 tests passed in 110.10 seconds, exit 0, with the retained
paired-t precision warning (`artifacts/pytest-batch-rules-final.xml`). Four final
rule/GUI checks passed in 4.90 seconds (`artifacts/pytest-batch-rules-guard.xml`).
They compare every batched summary and complete trace to the standalone causal
signal/direction engines, verify state/event cache separation and reuse, require
all five condition groups, reject negative future lags and budget overflow before
execution, and retain duplicate requested jobs with checked reuse. The actual
Windows GUI passed two availability/event-rule workflows in 3.36 seconds, exit 0
(`artifacts/pytest-batch-rules-native.xml`), using synthetic saved data.

Retained Waddah benchmark (`artifacts/batch-waddah-pilot/benchmark-rules.json`):
120 jobs, 300-row discovery prefix from 500 native rows, three buffers, five
horizons, two targets, two neutral policies and two state/event variants. First
execution 14.993s, aggregate process CPU 14.984s, verified reuse 4.963s, process
peak working set 102,932,480 bytes. Exactly one causal frame, two full target
families and six signal traces were computed, with 119/118/114 respective hits.
Raw input bytes were unchanged and no MT5 jobs were created. These are small
retained-data measurements, not fresh-market, significance or general scalability
validation. Typed-parameter extraction scheduling and broader stages remain open.

## Saved walk-forward reopening checkpoint

The full existing suite passed 416 tests in 105.45 seconds, exit 0, with the
retained paired-t precision warning (`artifacts/pytest-walk-forward-reopen-final.xml`).
The final four import checks passed in 5.82 seconds
(`artifacts/pytest-walk-forward-reopen-guard.xml`), including a delayed import
that must not replace newly loaded active data. Tests also prohibit fitting,
verify numeric predictions/settings round trip, re-export/reopen, unchanged
global horizons, retained previous views on failure, checksum rejection, missing
or unplanned forecast origins despite recomputed member hashes, and active final
lock rejection. The Windows plugin passed three archive GUI checks in 5.75 seconds,
exit 0 (`artifacts/pytest-walk-forward-reopen-native.xml`), with synthetic inputs.
These checks validate supported archive structure/replay; checksums are not
signatures and cannot attest authentic causal provenance against deliberate forgery.

## Batch I/O optimization checkpoint

The full existing suite passed 412 tests in 101.12 seconds, exit 0, with the
retained paired-t precision warning (`artifacts/pytest-batch-io-final.xml`).
A subsequently added operation-count regression test plus related lock tests
passed 14 tests in 5.25 seconds (`artifacts/pytest-batch-overhead-guard.xml`):
three jobs still perform three source loads, with six dependency lookups per
plan/run cycle and no version-one CREATE/schema-version rewrite statements.
The Windows GUI test passed 1 test in 2.23 seconds, exit 0
(`artifacts/pytest-batch-io-native.xml`).

The cProfile evidence (`artifacts/batch-io-profile.pstats`) attributed substantial
measured overhead to repeated schema scripts and package metadata reads; its
instrumented timings are not compared as production benchmarks. The unprofiled
current Waddah benchmark (`artifacts/batch-waddah-pilot/benchmark-io-optimized.json`)
recorded 5.979s cold, 2.386s verified reuse, 6.406s aggregate process CPU and
99,540,992-byte peak working set. Raw data stayed unchanged and no MT5 jobs were
created. Prior benchmark JSON files remain retained. Single-run host/cache state
can differ; this is small-workload evidence, not a controlled universal speedup.

## Shared-array cache checkpoint

Full suite: 412 tests passed in 105.61 seconds, exit 0, with the retained
paired-t precision warning (`artifacts/pytest-array-cache-final.xml`). Six focused
array/batch tests passed in 6.41 seconds; after a SHA256-key path guard, five
array/recovery checks passed in 3.76 seconds. Tests compare cached/fresh target
frames exactly, count full-horizon calculations, verify unchanged terminal N/A
rows and discovery cutoffs, reject different grids/policies, separate feed keys,
and retain/rebuild corrupt artifacts. The Windows batch GUI check passed 1 test
in 2.57 seconds, exit 0 (`artifacts/pytest-array-cache-native.xml`).

Retained Waddah 60-job measurements are in
`artifacts/batch-waddah-pilot/benchmark-array-cache.json`: one causal frame
computed/59 hits, two full five-horizon families computed/58 hits; first execution
8.776 seconds, 8.344 process CPU seconds, checked job-result reuse 4.043 seconds,
peak process working set 100,098,048 bytes. Raw input bytes were unchanged and
no MT5 jobs were submitted. The first run was slower than the prior 6.739-second
pilot: this small workload does not demonstrate a speedup, and I/O/hash overhead
needs optimization. Both earlier and new benchmark evidence are retained.

## Phase 5 saved-data batch pilot

Full suite: 410 tests passed in 102.33 seconds, exit 0, with the retained
paired-t precision warning (`artifacts/pytest-batch-final.xml`). Focused recovery
checks passed four tests in 4.04 seconds. Tests cover budget rejection recording,
all duplicate requests, cache verification/corruption recovery, source/version
changes, unchanged completed results, pause/resume, and an actual owned child
process terminated while holding the runner lock. The surviving runner then
recovers the registered interrupted job after the OS lock is released.

Actual Windows GUI planning/run/cache/open checks passed 1 test in 2.35 seconds,
exit 0 (`artifacts/pytest-batch-native.xml`), using synthetic data.

The retained Waddah 500-row/three-buffer EURUSD_o H1 bundle produced 60 jobs
(5 horizons x 2 targets x 2 neutral policies x 3 buffers), each on a 300-row
discovery prefix. Current pilot benchmark: 6.739 seconds first execution, 5.938
process CPU seconds, 4.240 seconds verified cache reuse, 94,830,592-byte process
peak working set. Platform/Python and batch IDs are retained in
`artifacts/batch-waddah-pilot/benchmark-recovery.json`; earlier benchmark evidence
is preserved separately. Input bytes were unchanged and no MT5 jobs were created.
These are small retained-data measurements, not general scalability, fresh-final,
or extraction-cache acceptance. Shared feature/target caching and parallel stages
remain outstanding; this deliberately serial pilot does not claim their behavior.

## Effect planning checkpoint

Full suite: 406 tests passed in 99.09 seconds, exit 0, with the retained
near-constant paired-t warning (`artifacts/pytest-effect-planning-final.xml`).
Eight focused checks passed in 8.80 seconds. Normal-location power and MDE match
installed statsmodels references; root inversion verifies target power directly,
SE doubling gives MDE doubling/timeline multiplier quadrupling, observed estimate
changes do not change hypothetical planning, unsupported SEs/metrics remain N/A,
and the original family denominator and source tables remain unchanged. The
reference solve_power has finite root tolerance, so MDE is compared at 1e-7
absolute tolerance, with power itself independently checked to 1e-12.

The actual Windows locked-model GUI test exercised practical effect/target power,
separate export and unchanged frozen family: 1 passed in 5.25 seconds, exit 0
(`artifacts/pytest-effect-planning-native.xml`). These are synthetic mathematical
and integration checks, not empirical prospective power or sample-size calibration.

## Locked model GUI checkpoint

Full suite: 403 tests passed in 97.65 seconds, exit 0, with the retained
near-constant paired-t precision warning (`artifacts/pytest-frozen-model-final.xml`).
The new end-to-end GUI test reserves an unopened synthetic bundle, opens only
the safe prefix, adds two fitted-normalization/C variants, freezes eight tests,
prohibits estimator fitting, opens final once, renders three interval views,
verifies export hashes, reloads without reevaluation and restores frozen controls.
The actual Windows Qt plugin passed the same test in 4.52 seconds, exit 0
(`artifacts/pytest-frozen-model-native.xml`). This is programmatic desktop evidence
on synthetic data, not a fresh broker/market final-validation or calibration claim.

## Locked static-model backend checkpoint

Related classification, normalization, loss-inference, lock lifecycle and existing
final GUI checks passed: 39 tests in 11.04 seconds, process exit 0
(`artifacts/pytest-frozen-model-backend.xml`). Expanded binary/three-way and
raw/fitted-normalization cases then passed six model tests in 3.86 seconds
(`artifacts/pytest-frozen-model-edge.xml`). They prohibit estimator fitting after
freeze, replay all final probabilities from ordered matrices/coefficients, verify
one-opening/cancel/source-tamper consumption, wrong-evaluator protection, checksum
rejection and retained one-class/unavailable hypotheses. All inputs are synthetic.

A near-constant paired-t fixture emits SciPy precision-loss warning; this is
retained, not evidence of valid reference inference. The broader Qt process also
emits the previously documented shutdown Property/resource warning while exiting
0. The static-model backend has no model-plan GUI or native MT5 acceptance yet.

## Forecast-loss null diagnostic

`scripts/validate_forecast_loss_null.py --output <new-folder>` runs the actual
loss engine on a predeclared stationary equal-risk design. The completed run
`artifacts/forecast-loss-null-100/report.json` used 100 independent trials, 800
rows, 199 block replicates, h=1/5, lag/block pairs 12/10 and 24/20, seed 67341,
and took 42.666 seconds. Plans were written before estimates. Trial directories
retain masked chronological losses, definitions, summaries, intervals, draws and
metadata; no failed interval is silently omitted from the denominators.

For h5 log loss, HAC rejection was 5/100 (MC95 2.2-11.2%) and 4/100
(1.6-9.8%); block percentile was 11/100 (6.3-18.6%) and 8/100 (4.1-15.0%).
The paired-t independence reference was 19/100 (12.5-27.8%). BY family-any
rejection was 2/100 (0.6-7.0%) and 3/100 (1.0-8.5%). These pointwise Monte
Carlo intervals are not simultaneous across cases. No exact nominal coverage
or general market claim is established. Mirrored exogenous probabilities have
equal expected proper loss against a symmetric Gaussian future-sum target; the
benchmark is not a fitted frequency baseline. Full refit/selection uncertainty
and nonstationary designs remain open.

Six focused tests passed in 5.05 seconds (`artifacts/pytest-forecast-null.xml`),
covering symmetry/determinism, pending/internal masks, experiment bookkeeping,
retained draws/inputs and existing inference/GUI integration. Application engine
code was unchanged by this diagnostic increment.

## Forecast-loss checkpoint

394 tests passed in 91.38 seconds, exit 0, no reported warnings
(`artifacts/pytest-forecast-loss-final.xml`). New checks independently reconstruct
full-grid Bartlett variance, scipy paired t and all shared-index block draws,
verify deterministic replay, unavailable-family retention, cancellation, neutral/
pending origins, GUI plots, audit binding and export hashes. The same GUI test
passed using the actual Windows Qt plugin (1 passed in 4.16 seconds, exit 0;
`artifacts/pytest-forecast-loss-native.xml`). Data are synthetic. Dedicated
dependent-null coverage experiments and full-procedure refit uncertainty remain
unverified; these checks do not establish nominal statistical calibration.


## Desktop usability checkpoint

Final suite: **390 passed in 88.77 seconds**, exit code 0, with no reported
warnings (`artifacts/pytest-gui-usability-final.xml` and `.log`). New interaction
checks cover offline sample -> explicit template -> signal preview -> direction,
sidebar synchronization, reachable actions at 1280x820, advanced-value retention,
source-clock display/raw tooltips, import-error recovery and date-range labels.
Existing terminal-fixture extraction/recovery, locked-final and research checks pass.

The actual Windows Qt plugin completed the synthetic workflow, rendered direction
and Returns charts, exposed all ten navigation entries and advanced controls,
verified visible toolbar icons and full-chart scrolling, and closed its own test
window cleanly (process exit 0; `artifacts/gui-usability/desktop.json` and
`desktop-*.png`). This programmatic desktop check contacted no MT5 terminal;
it adds no compilation, broker, fresh-final, or statistical calibration claim.

## Walk-forward model checkpoint

Final verification passed 387 tests in 79.09 seconds with process exit code 0
(`artifacts/pytest-walk-forward-final.xml`), including nonlexical buffer order
and the updated input context. Window tests
independently reconstruct past scaling ranges, purged training masks, scikit-learn
coefficients, class frequencies and test probabilities for expanding and rolling
windows. Verify future-mutation invariance, causal warm-up outside rolling fit
windows, unique test origins, pending labels, empty/one-class/unknown-category/
nonconverged folds, binary/three-way scores and exact replay through JSON/matrices.
GUI checks cover nine views, full export hashes, search, source choices, audit
plans/failures/cancellation, protected prefixes and the parent close guard.

Retained Waddah EURUSD_o H1 data: 500 rows/three buffers, rolling 200-row training,
initial 300-row history, 50-origin test chunks and two-bar embargo. Four folds and
five horizons produced 20 fits, all independently matched to scikit-learn; 990
forecasts matched, including 21 pending-label forecasts that remained unscored.
Aggregate Brier/log loss matches independent metrics on exactly the paired origins.
All nine plots rendered; export hashes and numeric coefficient/matrix replay pass.
Compute plus initial display took 2.147 seconds for this case. Native raw files
were unchanged, and no new MT5 jobs were submitted.
Evidence: `artifacts/walk-forward-waddah/verification.json` and `gui.png`.

An actual Windows-platform check loaded and rendered the saved preview, then
closed with exit code 0 without rerunning fits
(`artifacts/walk-forward-waddah/desktop.json`). This is one controlled desktop
path, not complete release acceptance. Some focused pytest interpreters emitted
one uncollectable PySide6 Property warning during final interpreter shutdown;
explicit post-test collection reported no garbage, and standalone GUI checks and
the full suite exited with code 0. No causal link to the earlier memory-write
crash is established; retain this limitation for runtime follow-up.

Walk-forward previews remain exploratory. They do not establish fresh final
validation, significance or profitability. Robust forecast-loss inference, locked
fitted-model plans, power/MDE and other retained Phase 4 requirements remain open.

## Locked native final-family checkpoint

376 tests passed in 67.50 seconds with process exit code 0
(`artifacts/pytest-locked-validation-final.xml`). New lifecycle checks cover
market-time exposure across dataset/config/timeframe IDs, safe-prefix display,
immutable split/family hashes, concurrent opening (one winner), permanent consumed
failure/cancellation, source-file changes, coverage limits, common availability,
end-boundary label purging and invariance to later price/feature mutation.
Checksummed saved results and primary Holm/BY values match independent references;
unavailable tests stay in the planned denominator. GUI/CLI/buffer-preview checks
cover protected reads, restore frozen settings, export, saved reopening and release.

The synthetic end-to-end GUI demonstration used 1,200 rows, a 960-row safe prefix,
240 hidden final rows, three finalists and five horizons. It froze 30 primary tests
(20 estimable, 10 unavailable) and produced 135 estimates/585 interval rows.
Saved samples reproduce estimates, raw p-values and all block draws; saved arrays
and primary correction match. Compute/display took 5.32 seconds for this case.
The first automation assertion incorrectly expected 960 visible table rows;
the existing table intentionally displays the first 500. The same still-reserved
plan was resumed after correcting that assertion, without another reservation or
opening. Evidence: `artifacts/locked-validation-gui/verification.json` and rendered
`frozen-plan.png` / `final-result.png`.

A separate actual Windows-platform check loaded the completed synthetic result,
restored frozen controls and closed with exit code 0. The ledger's opening count
remained exactly one; no inference was rerun
(`artifacts/locked-validation-gui/desktop-saved-final.json`). This is one controlled
desktop path, not complete Phase 7 acceptance or a clean-machine release.

The real project ledger conservatively imported 177 retained exports/native jobs,
with zero unreadable entries. Attempting to reserve the previously inspected
Waddah period as fresh correctly failed
(`artifacts/locked-legacy-exposure-check.json`). No fresh market final validation,
new MT5 extraction, MQL compilation, broker compatibility or profitability is
claimed by this increment. External inspection/aliases remain outside software
attestation; interrupted-opening recovery and broader model/cohort/alignment
support remain required.

## Phase 4 comparison uncertainty checkpoint

Final verification passed 363 tests in 57.83 seconds with process exit code 0
(`artifacts/pytest-comparison-inference-final.xml`). Unit tests
compare full-grid joint-mask influences to hand moments and a numerical ratio
derivative, Bartlett variance to a direct sum and statsmodels, moving-block draws
to independently generated indices, paired references to SciPy, and pooled BY
to statsmodels. Cover immutable arrays, missing timelines, degenerate/empty/
one-class samples, overlapping horizons, multiple cohorts and cancellation.
Qt checks exercise settings, all plot modes, filtering, audit binding, close
cancellation, standalone/combined export checksums and exact export-only replay.

Retained native Waddah data (500 rows, four rule selections, five horizons):
60 contrast estimates and 270 interval rows; all points checked against the
descriptive comparison, 20 HAC and 10 paired references independently checked.
Three views for four metrics render without collapsed-layout warnings; the chart
was visually inspected. Exact estimates, intervals and draws replay from export
samples. Evidence: `artifacts/comparison-inference-live-final/verification.json`
and `gui.png`. Compute plus initial display took 4.588 seconds for this case.
This is retained-data/offscreen Qt evidence; no new native jobs, compiler run,
broker compatibility or interactive desktop acceptance is claimed here.

`scripts/validate_comparison_null.py --output <new-folder>` runs the predeclared
100-trial dependent-null design (800 rows, 199 replicates, h=1/5, two lag/block
settings). `artifacts/comparison-null-v1` retains its plan, all 4,000 interval
observations and 600 family observations. All trials completed; the original
report JSON failed on numpy grouping keys, then was rebuilt from retained numeric
files after fixing serialization. A two-trial end-to-end regression now checks
report generation. No simulation settings or outcomes were changed during recovery.
Nominal 95% block intervals excluded zero 12/100 and 11/100 times for h=5 mean gaps;
pointwise Monte Carlo intervals and all method/family rates remain in the report.
This is a finite-sample warning, not validated nominal coverage.

An independent run with seed 98123, 300 trials, 800 rows and 199 replicates
(`artifacts/comparison-null-independent-300`) excluded zero in 25/300 h5 mean-gap
intervals for each block length 10 and 20 (pointwise Wilson 95% interval
5.71%–12.01%). Outcomes share trials across settings; these intervals are not
simultaneous. Reproduce with `python scripts/validate_comparison_null.py --output <new-folder> --trials 300 --rows 800 --replicates 199 --seed 98123`. This
confirms a calibration warning in this synthetic design, not general validity.

Reproduce the full suite with `.venv\Scripts\python.exe -X faulthandler -m pytest -q`.
Locked holdout, frozen multi-run families, walk-forward, power/MDE and broader
uncertainty integration are still required before Phase 4 is complete.

## Native crash investigation (2026-12-09)

The complete suite passed 352 tests in 43.68 seconds with process exit code 0
and Python fault tracing enabled (`artifacts/pytest-crash-investigation.xml`).
Two subsequent launcher diagnostic subprocess tests passed, including an uncaught
exception with stderr unavailable. A separate Windows-platform desktop probe
loaded 36 synthetic rows, rendered all ten tabs and closed with exit code 0
(`artifacts/crash-check-desktop.json`). These checks did not reproduce or explain
the user's reported native memory-write crash. Launcher logs now persist under
`artifacts/runtime`; fault traces depend on Python's handler being able to run.

## Comparison checkpoint

339 tests passed in 41.22 seconds; `artifacts/pytest-comparison.xml`.

`tests/unit/test_comparison.py` checks own/common masks, cohort separation,
price revisions, actual endpoint mismatches, discovery purging, future mutation,
constant/empty/tied cases and declared conflict priorities. Qt integration checks
pinning, references, filters, failure/cancellation, exports and all ten plot views;
the histogram regression retains baseline extremes. Rule edits notify consumers
only after complete node metadata exists. The real check uses seven Waddah/SMA
selections, verifies 70 own/common estimates and realized-time ranks/paired scores,
and reproduces the numeric result from verified export inputs alone. These are
analytical/GUI checks, not a clean-machine release or statistical validation.

## Horizon/regime checkpoint

331 tests passed in 30.60 seconds; `artifacts/pytest-horizons.xml`.

Run `.venv\Scripts\python.exe -m pytest -q` for the complete suite. New regime
tests cover hand formulas, missing/constant/negative prices, discovery fits,
overnight/overlapping sessions and future-mutation invariance. Integration tests
check matched baselines, actual-endpoint rolling availability, full slice audits,
failed/cancelled attempts, unknown audit schemas, GUI plots/history and exports.
The real 500-row Waddah check verifies 875 requested slices and five plot views;
its 200 empty slices remain retained. Artifacts are local under `artifacts/`.
No new native MT5 extraction/compilation is needed for this analytical increment.

## Latest source-dependency checkpoint

289 passed in 8.92 seconds, zero skipped; artifacts/pytest-sources.xml. Tests cover
stable graph IDs, descriptor/creation-argument consistency, bounded DAGs,
source eligibility/hash changes, payload publication, immutable import, corrupt
provenance and Qt cloning without flattening. Native and Qt evidence is separate
in PHASE_2_SOURCES.md and evidence/phase2-sources.json.

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "& .\scripts\compile.ps1 -Sources @('IndicatorLabWorker','ReferenceSource')"
.\scripts\reload-worker.ps1 -Chart 'EURUSD_o,M5' -ExpectedBridge '0.15'
.\.venv\Scripts\python.exe -m pytest -q --junitxml=artifacts/pytest-sources.xml
.\.venv\Scripts\python.exe scripts/validate_sources_mt5.py --terminal-data <selected-terminal-data-directory> --output artifacts/my-sources-run
.\.venv\Scripts\python.exe scripts/validate_source_protocol_failures.py --terminal-data <selected-terminal-data-directory> --native-report artifacts/my-sources-run/state.json --output artifacts/my-source-negatives
.\.venv\Scripts\python.exe scripts/validate_source_typed_mt5.py --terminal-data <selected-terminal-data-directory> --native-report artifacts/my-sources-run/state.json --output artifacts/my-source-typed
.\.venv\Scripts\python.exe scripts/validate_source_waddah_regression.py --terminal-data <selected-terminal-data-directory> --output artifacts/my-waddah-regression
.\.venv\Scripts\python.exe scripts/source_gui_smoke.py --terminal-data <selected-terminal-data-directory> --native-report artifacts/my-sources-run/state.json --output artifacts/my-source-gui
.\.venv\Scripts\python.exe scripts/validate_source_evidence.py --terminal-data <selected-terminal-data-directory> --native artifacts/my-sources-run --negative artifacts/my-source-negatives --gui artifacts/my-source-gui --typed artifacts/my-source-typed --waddah artifacts/my-waddah-regression
~~~

Use new run directories. Live helpers require the selected running terminal on
the normal desktop, source fixtures compiled/visible in Navigator and an idle
mailbox. The fixture demonstration explicitly uses EURUSD_o H1; it is not a
broker-universal test. Each observation timeout resumes the same UUID. Failed
runs remain retained. Do not repeat a still-live request on observation timeout.
The final evidence helper publishes no native jobs. GUI rendering is offscreen,
with Features & Signals active for chart capture, not interactive acceptance.
Compiler default sources now include ReferenceSource. Other native signatures,
detach/cold-restart source lifecycle and memory reclamation remain unverified.

The primitive-type helper uses the previously accepted Typed reference extremes
alias and compiled ReferenceTyped fixture from configured acceptance. The Waddah
helper defaults to the retained edited 500-bar reference job; use --reference-job
to select another explicitly accepted configured bundle. These reproduce this
terminal's development evidence, not a clean-machine installation procedure.

Use the isolated Windows CPython 3.10 environment from README. No test logs in
this repository constitute statistical validation of real indicators.

## Python suite

~~~powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m pytest -q --junitxml=artifacts/pytest.xml
~~~

Unit tests cover hand-calculated percentage/raw targets, actual bar-count
endpoints across gaps, missing tails, invalid horizons/prices, finite negative
prices, overflow, zero buffers, flats, warmup/sample counts, known causal
synthetic relation, future-mutation effects, tampered/incomplete bundles,
duplicate/invalid/forming/shifted input, raw preservation, Parquet/SQLite
idempotency and actual DuckDB queries.

Bridge tests cover schema/unsafe paths, Unicode wire paths, exclusive submit,
busy mailbox, timeout, cancellation marker, injected read-only MT5 API success
and failure/shutdown. Mock tests do not establish terminal integration.

Integration tests run CLI generation/import/analysis and the actual Qt shell
using an offscreen platform, background loading and error state. A source scan
checks new code for known order-submission calls; this is a bounded regression
check, not a general security proof.

## Offline demonstration

~~~powershell
.\.venv\Scripts\python.exe -m indicator_lab import examples/synthetic --store data
.\.venv\Scripts\python.exe -m indicator_lab analyze examples/synthetic --horizons 1 2 3 5 10 --output artifacts/pilot
.\.venv\Scripts\python.exe scripts/gui_smoke.py --bundle examples/synthetic --output artifacts/gui-smoke.png
~~~

Analysis output directory must be new. For repeat runs choose another name.
The fixture is deterministic with a known relation, a gap and missing values.
It is a plumbing test, not significance, model or trading evidence.

Qt smoke saves the real rendered window for inspection and checks 36 rows and
ten tabs. It uses installed Segoe UI explicitly when needed because the Windows
offscreen plugin may not discover system fonts. A readable rendered image does
not prove interactive desktop or packaging acceptance.

## MQL5

~~~powershell
powershell -ExecutionPolicy Bypass -File scripts/compile.ps1
~~~

The script runs the installed MetaEditor, requires new logs, and rejects any
errors or warnings. Generated binaries and raw logs are ignored by Git.
Fresh binaries are staged under build/mt5 from the compiler's actual output
location. An attached worker may require removal and reattachment after a rebuild.
The default build includes Worker, ReferenceClose, ReferenceMissing and ReferenceTyped. To
compile only the missing-value fixture, pass -Sources ReferenceMissing.
See MT5_ACCEPTANCE.md for real runtime and Data Window checks, including a
custom EX5. Compile and Python tests are insufficient substitutes.

## Later validation

Statistical reference-library tests, dependent-null Monte Carlo experiments,
full leakage-safe feature tests, holdout/purging, execution accounting and clean
Windows installer tests are retained in REQUIREMENTS_TRACEABILITY.md and
FUTURE_WORK.md. They have not been executed by the Phase 0/1 pilot.

Live pilot evidence is recorded separately in PHASE_1_LIVE_VALIDATION.md.
Windows UI attachment/reload and fail-closed guard tests are documented in
WORKER_AUTOMATION.md. The optional helper is tested separately from headless Qt.

Actual missing-value, failure/cancellation and native Data Window results are
in [PHASE_1_LIFECYCLE_VALIDATION.md](PHASE_1_LIFECYCLE_VALIDATION.md).
The live helper scripts require the normal Windows desktop and an idle selected
terminal; they are explicit acceptance commands, not automatic pytest jobs.
The Data Window helper requires prior chart setup and never clicks the chart.
Latest regression run: 72 passed in 1.37 seconds, plus the separately recorded
four live lifecycle cases and eight Data Window bar comparisons.

Latest Phase 2 library/recovery checkpoint: **86 passed, zero skipped, 2.39
seconds**, JUnit output artifacts/pytest-phase2-library.xml. The new library
checks include actual Windows junction loops/outside paths, immutable identity,
preferences across binary replacement, cancelled/failed scans, changed files,
transaction rollback, CLI and Qt flows. `scripts/library_gui_smoke.py` renders
the integrated tab against a selected real directory. See PHASE_2_LIBRARY.md.
`scripts/validate_mt5_recovery.py` verifies duplicate-worker rejection and an
owned interrupted/replayed request; see PHASE_1_RECOVERY_VALIDATION.md for actual
jobs, guards and limits. These are separate from ordinary headless tests.

Latest configured checkpoint: **110 passed, zero skipped**, plus eight actual
protocol-2 acceptance cases and the saved-configuration CLI path. The typed
editor and selected-buffer Qt renders were visually inspected. See
PHASE_2_CONFIGURATIONS.md and artifacts/pytest-configured-final.xml. The new
ReferenceTyped covers primitive input types; a compiled fixture is not itself
proof of runtime behavior, so its actual returned descriptors and output values
are checked separately by scripts/validate_configured_mt5.py.

Latest probe/rule checkpoint: **181 passed, zero skipped**, JUnit output
artifacts/pytest-signals-probes.xml. See PHASE_2_SIGNALS_AND_PROBES.md for actual
native jobs, export hashes, independent state/event references and limitations.
New tests distinguish mock IPC lifecycle checks from actual terminal evidence.
They cover expression types/security/unknowns/hand formulas, 15 causal future
mutation cases, trace budgets and cancellation, immutable schema/alias versions,
strict schema imports, GUI nested rules, failed recomputation export identity,
buffer profiles/ordered CLI extraction, malformed resume reports, invalid
budgets, constant/all-missing/valid-zero buffers, timeout/same-job cancellation
and stale preview rejection.

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q --junitxml=artifacts/pytest-signals-probes.xml
.\.venv\Scripts\python.exe scripts/signals_gui_smoke.py --bundle <three-buffer-bundle> --output artifacts/signals-new --mode event
.\.venv\Scripts\python.exe scripts/buffer_wizard_smoke.py --bundle <three-buffer-bundle> --probe-report artifacts/waddah-probe-phase2.json --output artifacts/wizard-new
.\.venv\Scripts\python.exe scripts/validate_signals_probes.py --bundle <retained-reference-bundle>
~~~

Smoke output directories must be new. buffer_wizard_smoke uses the explicit
source-backed Waddah profile and retained probe observations; adding --extract
publishes one real job and requires the running terminal/worker. Ordinary pytest
never compiles the fake EX5 bytes in its temporary terminal fixtures or treats
them as broker/native compatibility proof. No new MQL compilation was needed
for this Python-only increment. Readable offscreen renders are not interactive
Windows acceptance or a packaged installation test.

Latest timing checkpoint: **204 passed in 5.65 seconds, zero skipped**, JUnit
artifacts/pytest-timing.xml. New timing tests cover exact bounded metadata,
separate display/publication handling, actual-bar gaps, missing/sentinel/zero
values, unknown pre-range history, future mutation invariance, mandatory native
contracts, analysis/signal/Qt consistency, raw preservation and probe mismatch.
See [actual timing checks](PHASE_2_TIMING.md) and
[evidence](evidence/phase2-timing.json): two changed sources compile cleanly,
three opposite-shift/delay cases and exact Waddah repeat pass, and all eight
configured acceptance cases pass again on bridge 0.14.

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -Command "& .\scripts\compile.ps1 -Sources @('IndicatorLabWorker','ReferenceTiming')"
.\.venv\Scripts\python.exe -m pytest -q --junitxml=artifacts/pytest-timing.xml
.\.venv\Scripts\python.exe scripts/validate_timing_evidence.py --terminal-data <selected-terminal-data-directory>
~~~

The default compiler target list now also includes ReferenceTiming. Its first
buffer is shifted close; its second is a deliberately backfilled two-bar
confirmation with opposite display shift. It is a timing fixture, not a
predictive signal. scripts/validate_timing_mt5.py publishes four native jobs;
scripts/timing_gui_smoke.py renders/exports retained actual timing values.
The evidence verifier publishes no MT5 job. Source-less indicators with unknown
shift/delay semantics and MTF/source dependencies still need explicit metadata
and further validation; fixture success is not a general compatibility claim.

Latest MTF checkpoint: **236 passed in 7.94 seconds, zero skipped**,
artifacts/pytest-mtf.xml. New hand/synthetic cases cover closed-source timestamps,
future mutations, finer/coarser grids, source-bar delays and warm-up, explicit
holding/age/coverage, sentinel/zero/missing values, feed mismatch, bounded work,
cancellation, artifact identities, rehashed corruption, raw import and Qt/CLI
flows. These tests are separate from three actual H1/H4 native inputs and four
independent join references in PHASE_2_MTF.md and evidence/phase2-mtf.json.

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q --junitxml=artifacts/pytest-mtf.xml
.\.venv\Scripts\python.exe scripts/validate_mtf_evidence.py --terminal-data <selected-terminal-data-directory>
~~~

validate_mtf_mt5.py publishes three native research requests with explicit
terminal/symbol/new output directory. It retains and observes the same UUID
across timeouts. mtf_gui_smoke.py uses retained native inputs through the real
Qt dialog and exports causal traces. Evidence verification publishes no job.
No MQL source changed; prior bridge-0.14 compilation is the build evidence.
Actual H4 Waddah joins do not establish indicator convergence, significance,
profitability, arbitrary broker compatibility or packaged/interactive acceptance.

Latest metadata/profile checkpoint: **268 passed in 8.00 seconds, zero skipped**,
artifacts/pytest-parameters.xml. New tests cover metadata/default/type integrity,
schema-3-to-4 migration, choice controls/reset, import preserving edits, exact
inclusive/descending ranges, float32 duplicate rejection, huge product estimates,
budgets, template binding and Qt/CLI plans without submission. Actual native
family/price/default/missing checks and retained failures are separate evidence
in PHASE_2_PARAMETER_PROFILES.md and evidence/phase2-parameters.json.

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/compile.ps1 -Sources ReferenceProfiles
.\.venv\Scripts\python.exe scripts/make_example_profiles.py
.\.venv\Scripts\python.exe -m pytest -q --junitxml=artifacts/pytest-parameters.xml
.\.venv\Scripts\python.exe scripts/validate_parameter_evidence.py --terminal-data <selected-terminal-data-directory>
~~~

validate_profiles_mt5.py publishes explicit native tests or --resume-report
rereads retained terminal cases without duplicating them. The current accepted
record has 15 completions and an unreadable auxiliary negative. The earlier
failed reports remain unchanged. The all-missing case uses a precise closed-bar
ReferenceMissing request, not the unreadable buffer. parameter_gui_smoke.py
verifies actual Qt defaults/choices and a 12-setting Waddah plan with unchanged
job inventory. Evidence verification publishes no job. The compiler's default
source list now includes ReferenceProfiles; worker 0.14 remains unchanged.
