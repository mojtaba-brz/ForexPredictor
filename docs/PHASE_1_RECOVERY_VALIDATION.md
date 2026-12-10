# Worker recovery and exclusivity: actual verification

2026-12-09, Windows, installed terminal/compiler 6380, bridge **0.12**, MQL
property version 1.002. Protocol and raw CSV schema remain version 1.

Inspection found that the earlier worker reset its attempt count on reload.
The worker now atomically persists jobs/<id>/attempt.txt before an attempt and
loads that counter when accepting retained work. Reinitialization cannot
silently renew the same request's budget. A legacy job without a counter starts
at zero; malformed/out-of-budget counters fail explicitly. A crash after the
counter is committed may conservatively consume an attempt without producing
data. Committed results take precedence over a new extraction attempt.

The worker also writes last_lock_rejection.json when exclusive lock acquisition
fails. It records the attempted chart, bridge and native error, without account
credentials. This diagnostic is the latest rejection, not a full event registry.

## Commands and observed results

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/compile.ps1 -Sources IndicatorLabWorker
.\scripts\reload-worker.ps1 -Chart 'EURUSD_o,M5'
.\.venv\Scripts\python.exe scripts/validate_mt5_recovery.py --terminal-data <selected-data-directory> --primary-chart 'EURUSD_o,M5' --empty-chart 'XAUUSD_o,M1' --output artifacts/mt5-recovery-20261209-final.json
~~~

Replace the placeholder. The secondary chart must already exist and have **no
advisor**. The helper verifies this, uses only the reviewed lab worker and
refuses any foreign-advisor replacement. It coordinates Python submitters with
the enqueue lock and only interrupts its own retained test request.

- Compiler: **0 errors, 0 warnings, 1660 ms**. Staged/native binary SHA-256:
  `97a9840b13e11b9ee4f029b6053bcbc82e6136432a15f55875e2de7a92908349`.
- Initial reload/probe `6c0f1e533e7648729ea2888461baf422` returned two valid
  closed H1 bars and bridge 0.12; existing permissions were preserved.
- Attaching a second instance to the verified empty XAUUSD_o M1 chart produced
  native file-open error **5004**, a fresh worker_lock_not_acquired diagnostic,
  and automatic unloading of that instance. The original worker retained its
  exclusive lock; the secondary chart had no advisor afterward.
- Request `7210e6acafab4d258b1fef1c8bc01111` entered waiting_history on a known
  invalid reference buffer. The helper removed only the verified primary worker.
  Its status became interrupted at **attempt 1**. After reattachment it resumed
  the identical request bytes at **attempt 2**, preserving max_attempts=30, then
  cancelled without COMPLETE. Permissions remained Signals=0, Algo Trading=1.
- For completed job `476d360931b1435da05bf1bea3ce1f42`, the helper republished
  the same request to simulate the crash window after COMPLETE but before
  mailbox cleanup. The worker retained the committed result. Data, manifest and
  COMPLETE hashes, dataset identity and attempt-counter bytes stayed unchanged.
- Final live SMA(1) job `77411c51cecf44f394ae0b448a07ceb2` passed with two exact
  closes. The original EURUSD_o M5 chart was made active again.
- The four [lifecycle cases](PHASE_1_LIFECYCLE_VALIDATION.md) were rerun on bridge
  0.12 and passed, including exactly bounded invalid-buffer and symbol failures.
- Waddah buffer-1 job `e122d4a149fe44d29eed7ebf13463c8e` matched **all 500**
  retained values and timestamps exactly after the bridge change.

The first recovery trial passed duplicate-worker rejection but failed while
reopening the Experts list after the sole advisor was removed. MT5 did not open
an empty Experts dialog. The test job was retained, the primary worker was
restored through the verified Navigator path, and the original job's cancellation
was finalized. That failed trial is retained as artifacts/mt5-recovery-20261209.json;
it is not counted as a successful recovery run. The corrected helper tracks a
chart it just emptied and still declines unexpected replacement prompts.

Persistent summary: [evidence/phase1-recovery.json](evidence/phase1-recovery.json).
The terminal metadata, user-selected symbols and active research worker are
verified here; this is not broker-wide compatibility evidence. This tests EA
detach/reattach and a simulated commit/cleanup crash window. A cold restart of
the entire MT5 process was not performed. Historical UTC/DST/session mapping,
extraction-time EX5 hash verification and broader range/warmup guarantees remain
open. No statistical or profitability result follows from these checks.

Primary platform references: [event handling](https://www.mql5.com/en/docs/basis/function/events)
and [FileOpen](https://www.mql5.com/en/docs/files/fileopen). Actual terminal
results, rather than reference documentation alone, support the claims above.
