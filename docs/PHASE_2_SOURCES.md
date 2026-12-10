# Phase 2: indicator calculation sources

Verified 2026-12-09 on Windows, MetaEditor/MT5 build 6380, EURUSD_o H1.
Phase 2 remains in progress; Phases 3–7 remain required and unstarted.

## Implementation and decisions

source_graph.py and SourceProtocol.mqh add stable calculation dependencies
without storing runtime handles in presets. Configuration schema 2 identifies
ordered nodes, custom binary definitions, typed inputs and explicit links.
Scalar schema 1 remains unchanged. Payload 3 extends the same atomic mailbox
with hashed sources.csv. Root multi-buffer selection, declared timing, missing
values, whole-job failure, cancellation and retries are preserved. Protocols
1/2 remain supported. Library schema 4 needs no migration.

Sources inherit one symbol/timeframe and explicitly declare unshifted, closed
data. Bounds: 16 upstream nodes plus one root, depth 8, 1 MiB per graph/sidecar,
existing native input limits, 32 root buffers and 100000 raw rows. Reject unused
nodes, cycles, forward/unknown references, nonzero upstream buffers and known
shifted MA. Every custom dependency is checked for enabled/current location and
confined binary hash before submission. Extraction-time hashing remains unverified.

Create handles in order, substitute only declared source slots, check descriptors
and release unique handles in reverse order. handle_cleanup.json records actual
IndicatorRelease results on tested success/retry/failure/cancellation paths.
This diagnostic is outside the immutable data bundle; successful calls do not
measure terminal memory reclamation. Standard native type dispatch exists, but
only MA and the supplied short-OnCalculate ReferenceSource signatures are
validated here. No broader compatibility is inferred.

Native chaining consumes buffer 0. Custom short-OnCalculate capability must be
declared from source/documentation; there is no API discovery. Ordinary custom
integer inputs cannot receive EA-local handles and require an adapter. See
[native creation](https://www.mql5.com/en/book/applications/indicators_use/indicators_icustom),
[handle ownership](https://www.mql5.com/en/book/applications/indicators_use/indicators_descriptors)
and [MA source inputs](https://www.mql5.com/en/docs/indicators/ima).

This build returns selector 8 in place of supplied source handles. Initial strict
comparisons failed; sources-native-001/002/003 and descriptor diagnostics remain
retained. Effective creation arguments and returned arrays are now both preserved.
The alias is accepted only at declared source links; it does not independently
identify a parent. Numerical references establish the tested source use.

## Actual results

ReferenceSource computes scale * source + offset, publishes one numeric buffer
and excludes the forming bar. It has two declared inputs plus implicit Apply to.
Compilation: 0 errors/0 warnings, 521 ms. EX5 SHA-256:
a7a276698b95aaa270ab835b20b1c88597e16e54722792533a78f503862013eb.
An initial two-job descriptor probe verified 80 default-close rows and 80
median-price rows, including the returned implicit argument.

Final worker compilation: 0 errors/0 warnings, 2612 ms. EX5 SHA-256:
28dd9fe115954204eff5d788ae97cae4a295362ce319fe6c8e5075a0c126ad3a.
Guarded reload readiness job 60203b3687b34d17a47f2f430ef1ebef verified bridge 0.15
on the existing EURUSD_o M5 chart. Permissions remained unchanged.

Final run artifacts/sources-native-006 contains nine cases:

| Case | Actual result |
|---|---|
| Median price, 2*x+1 | 80 rows; maximum error 0 |
| SMA(3, close), 2*x+1 | 80 rows; maximum error 3.11e-14 |
| Same saved SMA source, separate job | 80 identical values; identical configuration ID |
| Custom 2*x+1 feeding custom 3*x+2 | 80 rows equal 6*close+5; maximum error 0 |
| SMA(3) feeding SMA(5), then 2*x+1 | 80 rows; maximum error 2.09e-14 |
| Wrong declared custom signature | Failed at 2/2; no COMPLETE; handles released |
| Buffer 0 plus unreadable 3 | Failed at 2/2 with 4806; no partial bundle; handles released |
| Cancel during live waiting state | Original UUID cancelled; no COMPLETE; handles released |
| Protocol 2 after source cleanup | 80 median-price rows; independent formula and import pass |

Two additional final-build regressions pass. source-typed-001 verifies all 14
primitive input types plus the enum, Unicode/control strings, float32 rounding,
signed/unsigned extremes and two buffers through a graph root. Declared clrNONE
remains type 6/value -1 in effective arguments, while returned descriptors report
type 8/value 4294967295. The comparison treats these as distinct creation/returned
representations; a unit regression and actual native job cover the distinction.

source-waddah-regression-002 repeats the accepted edited Waddah configuration
(Fast_MA 10, BBDeviation 2.5, Sensetive 100). All 500 rows of the three buffers,
timestamps, OHLC/volumes/spread and warm-up flags match the retained baseline
exactly. This checks compatibility of the existing configured path; it does not
claim Waddah accepts source handles.

Six additional real jobs in source-negatives-002 fail at attempt 0: checksum
mismatch, self-cycle, nonzero source buffer, unknown native type, ordinary custom
integer handle and shifted upstream MA. None publishes COMPLETE or creates a
handle cleanup record. Every tested release call returns true/error 0.

Completed source cases verify exact native timestamps, independent values,
descriptor consistency, immutable import/reload and saved aliases. Final Python
regression: **289 passed in 8.92 seconds, zero skipped**,
artifacts/pytest-sources.xml.

Actual offscreen Qt rebuilt the native SMA graph, saved/cloned it without
flattening links, loaded its real bundle and exported 80 root-only rule rows.
The illustrative affine-above-close rule has 80 long states; this is a trace
check, not a predictive or trading result. Editing submitted no native jobs.
The first smoke attempt exported from an inactive top-level tab and failed plot
capture; its incomplete output remains. The corrected helper selected Features
& Signals before rendering/exporting. Final editor and preview captures were
visually inspected. Automated rendering is not interactive user acceptance.

Machine-readable evidence: [phase2-sources.json](evidence/phase2-sources.json).
Images: [source editor](evidence/source-editor.png) and
[root-only preview](evidence/source-signals.png).

## Remaining gates

TESTING.md records compile/native/negative/Qt/read-only verification commands.
The verifier reloaded all retained statuses, bundles, source descriptors and
trace member hashes without submitting jobs. ADR 0011 records the decisions.

Still required: graph parameter axes, hidden multi-symbol/MTF dependencies,
nonzero-buffer and shifted/delayed upstream adapters, individual arbitrary EX5
compatibility, calendar-aware MN1, probe metadata/resume and terminal/job GUI
integration. Source timing remains an explicit declaration. Cold terminal restart,
broker/UTC mapping, historical convergence/coverage, statistical validation,
profitability and packaged/interactive acceptance remain unproven.
