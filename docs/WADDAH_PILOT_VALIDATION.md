# Waddah Attar Explosion: Phase 1 pilot

Verified on 2026-12-09 with installed terminal/MetaEditor build 6380,
EURUSD_o H1, source-default inputs and bridge 0.11. This is extraction and
formula validation. It does not establish predictive power, profitability,
general repainting safety or compatibility with other brokers/builds.

## Configuration and source findings

The selected source is
`MT4-5-IndicatorCollection/MT5-Indicators/waddah_attar_explosion.mq5`.
It compiled with **zero errors and zero warnings** in the collection build.
The source and submodule were not modified. The source-backed configuration is
recorded in [the pilot profile](../examples/profiles/waddah_attar_explosion.default.json).
Its 12 default input values agree with MT5's returned parameter descriptors.
All alert switches remain false.

| Buffer | Meaning in this exact source | Independent check |
|---|---|---|
| 0 | Signal Line: negative Bollinger upper-minus-lower width | -4 times the population rolling 20-close standard deviation |
| 1 | Negative magnitude of MACD main change | -abs(150 times the change in EMA20-minus-EMA40) |
| 2 | Histogram color index | 1/Lime for positive MACD main change; 2/Magenta for negative change |
| 3 | Registered auxiliary buffer, never assigned in source | Bounded live copy failed; excluded as unusable |

Both numeric plots are nonpositive. Their sign is not a long/short signal.
Color carries the direction of the MACD change. The source leaves its color
unassigned at exactly zero change; the profile does not invent a neutral code.
The numerical comparison excludes ambiguous near-zero reference changes;
there were **zero** such cases in this sample.

The numeric plots declare zero as their plot-empty value. Raw bundles preserve
zeros. Only the explicit derived pilot analysis masks those zeros, with counts
reported separately. There were zero numeric zeros or missing values here.
The generic GUI/CLI does not yet apply arbitrary indicator sentinel profiles.
Full parameter editing, simultaneous multi-buffer extraction and safe visual
rules remain Phase 2 requirements. This pilot uses separate single-buffer jobs.

Source SHA-256:
`799a219d23d5ea29a2d230de050340d0aa9730008862701eb422be47e5e91eff`.
Compiled EX5 SHA-256:
`eb8f5374790222245508c8a480939c687e1a024fa73eaec1c5e1143aab1a0e46`.
These identify this run; changing the build requires new validation.

## Actual checks and results

The independent Python snapshot contains 3,000 closed H1 bars and one forming
bar. The last 500 closed bars are exported, with 2,500 preceding reference
bars for EMA initialization. The first 100 exported bars are additionally
excluded from derived analysis as declared warmup. This one observed convergence
check is not a universal warmup guarantee.

All 500 OHLC/volume/spread rows and bar timestamps match the snapshot exactly.
Decision timestamps match the next actual bar open, including four gaps.
The forming bar is excluded. Source-clock integers are retained; UTC mapping
has not been verified. Primary targets count actual bars across gaps.

| Buffer | Compared rows | Maximum absolute error | Acceptance tolerance |
|---|---:|---:|---:|
| 0 | 500 | 2.665335833984539e-12 | 1e-10 |
| 1 | 500 | 6.661338147750939e-14 | 1e-10 |
| 2 | 500 | 0 | exact |

The independent EMA uses a finite-history seed and pandas `ewm(adjust=False)`;
the 2,500-bar prehistory makes its observed difference negligible in this run.
Population band dispersion uses `ddof=0`. Unit tests also cover hand-calculated
band width, upward/downward EMA steps, flat-price color ambiguity and invariance
of earlier reference values to future price mutations. They do not prove the
general historical non-repainting behavior of an arbitrary EX5.

Checksummed bundles were imported into immutable raw/Parquet/catalog storage.
Numeric buffers produced primary targets for horizons 1, 2, 3, 5 and 10; eligible
counts are 399, 398, 397, 395 and 390. No signal rule or inference is applied.
Qt rendered all 500 rows in the Returns tab with the indicator name and actual
selected buffer index. This was an offscreen render, not interactive acceptance.
The complete regression suite passed: **72 tests in 1.35 seconds**.

## Loading failure and repeatability

Three initial buffer-0 jobs failed with error 4802. A byte-identical short-path
copy and a worker rebuild alone did not resolve loading. The compiled collection
was absent from the terminal's Navigator inventory. After Navigator Refresh,
the native collection path became visible and the same Waddah binary loaded.
The observed missing inventory/refresh transition explains this run's loading
failure; it is not a general diagnosis for every MT5 4802 error.

The reload wrapper now refreshes Navigator first and resolves Attach to Chart
from the selected worker entry's actual context menu. It retains all advisor,
chart, permission and exclusive-lock guards. A build-6380 live reload passed,
followed by a two-bar bridge probe and a fresh **500-row exact repeat** of Waddah
buffer 1. The worker remains attached on EURUSD_o M5; requests explicitly use H1.
No order or security-setting changes were made.

Successful initial jobs:

- Buffer 0: `eadb9f959bf147ef8b3c12ebfdd59d24`.
- Buffer 1: `7a2e0884c7164dc7b88bd1e2129dd356`.
- Buffer 2: `903862beaf3f4afba1d5e9b51262d188`.
- Buffer 1 after reload: `b9d7e8fcf44a4180b90df3c0e871492e`.

Buffer-3 job `b765bf6adea9428fbc8321d1ca16e584` failed after eight attempts
with error 4806 and has no COMPLETE marker. Earlier failures and the bounded
unused-buffer failure remain in the job ledger. No failed run was imported
as a successful dataset.

## Reproduce and inspect

Run the retained offline comparison from this repository:

~~~powershell
.\.venv\Scripts\python.exe scripts/validate_waddah_pilot.py --run artifacts/waddah-pilot-ce20835848e0 --store data
~~~

This verifies retained bundles without submitting new jobs. Generated reference
prices, raw job locations, comparisons, aligned buffers, derived targets and
Qt screenshot are in that ignored artifact directory. A compact persistent
snapshot is [docs/evidence/waddah-pilot.json](evidence/waddah-pilot.json).
The [user guide](USER_GUIDE.md#waddah-attar-explosion-test-indicator) contains
commands to inspect and request Waddah yourself.

At this checkpoint manual Data Window checks were not confirmed. The subsequent
[lifecycle follow-up](PHASE_1_LIFECYCLE_VALIDATION.md) verifies eight displayed
samples, missing/zero cases and cancellation. UTC/DST mapping and active-job
restart remain open. Later statistical,
simulation and packaging milestones remain required in FUTURE_WORK.md.
