# Phase 1 missing-value and lifecycle checks

Actual Windows/MT5 build-6380 checks on 2026-12-09. No order commands or
terminal security changes were used. This extends [the Waddah pilot](WADDAH_PILOT_VALIDATION.md).

## Independent missing-value fixture

`mt5/ReferenceMissing.mq5` is a separate supplied research indicator. It does
not alter ReferenceClose or Waddah. For each closed H1 bar, its source-clock
timestamp divided by 3,600 modulo five selects:

| Code | Raw source value | Extraction | Data Window |
|---|---|---|---|
| 0 | EMPTY_VALUE | NA | blank |
| 1 | zero | zero, valid | 0.00000 |
| 2 | custom plot-empty sentinel -999 | preserved -999 | blank |
| 3 | close | exact close | displayed close |
| 4 | negative close | exact negative close | displayed negative close |

The forming value is EMPTY_VALUE. A custom sentinel must subsequently be
excluded by its declared profile policy; it is not a universal numeric missing
value. The raw importer preserves it. Global zero-preservation is unchanged.
Automatic per-profile sentinel processing remains a Phase 2 requirement.

MetaEditor result: **0 errors, 0 warnings, 526 ms**. Native binary SHA-256:
`2f85cd4c70cc3fdb7a4e656453bdc0a2e80813ecb3026731e3db555df65c6352`.
The compile helper now accepts a validated -Sources selection and includes all
three project MQL files in its default build.

## Actual extraction/failure checks

Run from the normal desktop, replacing the data-directory placeholder:

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/compile.ps1 -Sources ReferenceMissing
.\.venv\Scripts\python.exe scripts/refresh_mt5_navigator.py --terminal-data <selected-data-directory> --output artifacts/lifecycle-navigator.json
.\.venv\Scripts\python.exe scripts/validate_mt5_lifecycle.py --terminal-data <selected-data-directory> --symbol EURUSD_o --output artifacts/mt5-lifecycle-20261209.json
~~~

The helper requires matching official-API terminal metadata, an idle mailbox
and the supplied compiled fixture. It retains every request/result.

| Test | Job | Observed result |
|---|---|---|
| Missing/zero/custom sentinel/positive/negative | cf47633288514d78962e5f6f046c9837 | 80 exact rows; 16 of each case; committed and imported |
| Known invalid buffer 1 on one-buffer reference | 6c13d83ba42943afb8e65a5c7042bc0d | Failed after exactly two attempts, CopyBuffer error 4806; no COMPLETE |
| Explicit nonexistent symbol | 33cb5c02c5e94a73b1c919aef67b89cf | Failed after exactly two attempts, SymbolSelect error 4305; no COMPLETE |
| Client timeout, then cancellation | 2964bf6ba8df4ba4bf06b723df4e2d44 | Same job retained after timeout, live waiting_history observed, cancelled on attempt one; no COMPLETE; mailbox cleared |

All 80 timestamps, OHLC, volumes, spread and expected buffer values matched
exactly against independent official Python rates. The manifest missing count
was 16. The history-loading first attempt retried and completed on attempt two.
This observes the actual bounded readiness path; it does not prove every
disconnected-history or broker-limit scenario.

## MT5 Data Window comparison

The known lab chart was temporarily switched from M5 to H1 while no job was
active. Only the exact native Waddah and ReferenceMissing Navigator entries
were attached. Waddah's 12 chart inputs were visually confirmed against the
source defaults, with all alerts false.

The native Data Window control was read on **eight closed bars**, source-clock
2026-12-08 22:00/23:00 and 2026-12-09 00:00 through 05:00. This includes all
five fixture codes. Every displayed OHLC/volume/spread matched the raw bundle;
both Waddah numeric plots matched to six-decimal precision, absolute tolerance
0.50001e-6. Fixture blanks, valid zero and signed close values matched.
Five data-pane captures, one per fixture code, were additionally visually
reviewed. This verifies these samples, not every possible custom EX5.

The read/hover helper is `scripts/validate_mt5_data_window.py`. It requires an
already prepared English H1 chart and explicit chart-client x positions; it
does not perform chart setup. It makes no mouse clicks. It verifies terminal
foreground and hover ownership, stabilizes consecutive control snapshots and
only compares timestamps present in both retained closed-bar datasets. It
initializes Qt before measuring coordinates to avoid DPI scaling changes.

Earlier observations lacked complete five-case coverage and were rejected.
An overlapping application was found at the supposed hover coordinates; the
helper now refuses that condition. Final accepted report:
`artifacts/data-window-validation/foreground-verified.json`. The initial failed
reports remain available and are not counted as acceptance.

After comparison, both added indicators were removed by exact name. The lab
chart returned to **EURUSD_o M5**, the Data Window returned to its original
hidden state, and the other XAUUSD_o M1 chart was preserved. A subsequent live
two-closed-H1-bar bridge-0.11 check passed:
`23cee59163d24fb69c3119f40055d53a`.

The persistent [evidence snapshot](evidence/phase1-lifecycle.json) retains the
ledger, native displayed values, compiler hashes and restoration probe.
Five sanitized data-pane PNGs are also retained there. Account titles and
credentials are not captured.

MQL references for this fixture and extraction contract:
[CopyBuffer](https://www.mql5.com/en/docs/series/copybuffer) and
[DRAW_LINE](https://www.mql5.com/en/docs/customind/indicators_examples/draw_line).
Terminal-specific results above come from actual runs, not documentation alone.

## Remaining acceptance and next milestone

Completed here: actual missing/zero mapping, sample Data Window alignment,
bounded invalid buffer/symbol failures, retained client timeout and active
cancellation. Existing checks also reject corrupt/truncated bundles and verify
completed-job import idempotency.

Still open: active-job worker detach/restart, explicit second-worker rejection,
completed-result replay across restart, historical UTC/DST/session mapping,
broader requested-range coverage and extraction-time binary hashing. Current
source-clock integers agree between MT5 Data Window, MQL and Python, but that
agreement does not establish a UTC mapping.

These limitations remain in FUTURE_WORK.md. The project still requires the
full Phase 2 library, typed inputs, simultaneous multi-buffer wizard and signal
builder, then subsequent analysis/statistics/simulation/package milestones.
No later phase or full application completion is claimed here.
