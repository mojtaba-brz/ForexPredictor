# First live extraction — 2026-12-08

Phase boundary: smallest Phase 1 path only. Phase 2 has not started.
This record separates successful extraction/comparison from pending manual and
custom-indicator acceptance.

Follow-up: ReferenceClose job d3a87882bc9143d7b733393301c7c7d2 now passes on
bridge 0.11, with all 320 buffer values exactly matching the independent Python
closes. Automatic lab-worker reload is also verified; see WORKER_AUTOMATION.md.
The earlier attempts below remain part of the audit.

## Terminal and worker

Owner attached IndicatorLabWorker on EURUSD_o M1 and provided the readiness log
at 15:55:51.149. The job explicitly requested H1; the host chart does not set the
requested extraction timeframe. Terminal build 6230, Python package 5.0.6090.
Terminal identity: dd8bfc17576a8531.

Actual attached worker file was under Experts/Shared Projects/ForexPredictor/mt5,
not the previously suggested Experts/IndicatorLab installation path.
Jobs use the existing terminal-local MQL5/Files/IndicatorLab/v1 mailbox.

## Successful built-in SMA job

Job ID: 56feeb52575e41ffad7097e80fdbf045.
Dataset ID: 7cc21de55cb554732cb321efbfe317b456a7f7c4e03b3c15810f0eb7d1487627.

Requested symbol EURUSD_o, H1, built-in SMA(14), PRICE_CLOSE, zero shift, buffer 0.
Range uses observed source-clock integers 1795068000 through 1796734800 inclusive,
selected from a live Python snapshot of 320 closed bars plus the forming bar
used only to verify exclusion/last decision time.

- 320 rows exported, ascending unique timestamps.
- Every bar timestamp and next-actual-open decision matched the Python snapshot.
- All 320 OHLC, tick-volume, real-volume and spread rows matched exactly.
- 300 SMA values after the declared 20-row warmup matched an independent
  pandas rolling 14-close mean with absolute tolerance 1e-10.
- Largest observed absolute SMA difference: 3.108624468950438e-14.
- No missing SMA values; current forming bar excluded.
- Three gaps reported; no price or indicator interpolation.
- Manifest and CSV SHA-256 checks passed; completed bundle imported unchanged.

This verifies this source-clock timeline against the Python API. It does not
establish a broker-to-UTC/DST conversion or complete broker history outside the
captured pilot window. Warmup convergence for arbitrary indicators is unproven.

## Import, targets and desktop

Raw preserved under data/datasets/<dataset-id>/raw, with Parquet and catalog
entry. Primary targets calculated for horizons 1, 2, 3, 5 and 10; last h labels
remain missing and the first 20 observations are warmup.

| Horizon | Eligible rows |
|---|---:|
| 1 | 299 |
| 2 | 298 |
| 3 | 297 |
| 5 | 295 |
| 10 | 290 |

Actual Qt background import/render showed 320 rows in the data and returns
tabs. Offscreen images were saved; the returns image was visually inspected.
This is not interactive user acceptance or a statistical/profitability claim.

## Custom reference attempts and loader correction

The previously compiled ReferenceClose binary was absent from the source
directory. A fresh actual MetaEditor compilation passed with zero errors and
warnings. With the terminal running, MetaEditor published it under
Indicators/Shared Projects/ForexPredictor/mt5, rather than next to the source.
It was copied into Indicators/IndicatorLab/ReferenceClose.ex5, with equal hashes.

Both attempts below are retained in the terminal job audit:

| Job | Attempts | Result |
|---|---:|---|
| cd6072f35984474e919284cb4bf4ab02 | 10 | Failed: indicator handle unavailable, 4802 |
| b2effc5f10834a9fb83353208c211865 | 3 | Failed: indicator handle unavailable, 4802 |

No COMPLETE marker or valid dataset was accepted for either failure. The worker
cleared the active request and retained failure statuses and original inputs.
No failed trial is silently discarded.

iCustom normally searches the calling program directory before Indicators.
The profile and Python hash refer specifically to Indicators, so the loader
was corrected to use an explicit MQL5-root-relative Indicators path, avoiding
caller-directory shadowing. Primary documentation:
https://www.mql5.com/en/docs/indicators/icustom

Updated worker: MQL property 1.001, bridge 0.11; readiness includes the bridge
version. Both updated MQL sources compiled with zero errors/warnings. The
published worker and staged build binary hashes match.

The attached worker did not automatically reload after compilation: its
subsequent error messages still used the old relative load path, and no new
readiness event appeared. Therefore the second failure does not validate the
new loader. Owner reattachment has been requested; bridge 0.11 runtime testing
is pending. No claim is made that the loader correction resolves error 4802.
This paragraph describes the earlier checkpoint. The follow-up above records
the subsequently successful reference job after bridge 0.11 became active.

A separate short SMA version-check job, f86b744342e643b1ba6ad4c92ad19247,
completed with 320 rows and explicitly reported bridge 0.10, confirming the
running instance is older than the compiled bridge 0.11. It is included in
the evidence ledger along with both failed custom attempts.

## Build and verification changes

- compile.ps1 now locates fresh binaries in either source-adjacent or native
  Shared Projects output and stages them consistently under build/mt5.
- gui_smoke.py accepts expected row count/source and data/returns tab selection,
  so the real bundle is tested without pretending it is the synthetic fixture.
- Regression suite after these changes: 59 tests passed in 1.31 seconds.
- Final live-build compile: worker 0 errors/0 warnings (1394 ms), reference
  0 errors/0 warnings (522 ms).

## Retained evidence and reproduction

Local artifacts include:

- mt5-pilot-reference-rates.parquet: independent Python rate snapshot.
- mt5-pilot-live-state.json: requests, exact range and job locations.
- mt5-pilot-builtin-verification.json: row/indicator comparison results.
- mt5-pilot-h1-analysis/: target Parquet, summary and manual-check samples.
- mt5-pilot-data.png and mt5-pilot-returns.png: real Qt renders.
- pytest-live-pilot.xml and compiler logs.

Small persistent evidence snapshot: docs/evidence/phase1-live.json.
All research requests/results remain in their original terminal job folders.

To open the successful live bundle from this repository:

~~~powershell
.\.venv\Scripts\python.exe -m indicator_lab gui --bundle "C:\Users\mojta\AppData\Roaming\MetaQuotes\Terminal\D0E8209F77C8CF37AD8BF550E51FF075\MQL5\Files\IndicatorLab\v1\jobs\56feeb52575e41ffad7097e80fdbf045"
~~~

## Remaining gates

1. Completed: bridge 0.11 active, automated worker reload verified.
2. Completed: ReferenceClose iCustom job matches all 320 closes exactly.
3. Check sample bars/SMA manually in MT5 Data Window; samples are recorded in
   artifacts/mt5-pilot-h1-analysis/manual-data-window-check.json.
4. Selected EX5 now verified: [Waddah Attar Explosion](WADDAH_PILOT_VALIDATION.md),
   500 rows per usable buffer with independent formulas and explicit source
   sentinel policy. Live missing/zero cases, cancellation/restart/second-worker
   behaviour and UTC mapping remain open as applicable.
5. Report acceptance status to owner before any Phase 2 development.

2026-12-09 follow-up: [Data Window and lifecycle checks](PHASE_1_LIFECYCLE_VALIDATION.md)
verify eight displayed bars, all five missing/zero/sentinel fixture cases,
bounded failures and active cancellation. Historical clock mapping and worker
restart/second-instance checks remain explicitly open.
