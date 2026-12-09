# Automated lab-worker attachment and reload

Implemented and actually tested on Windows, MT5 build 6230, English Navigator,
normal Default desktop, EURUSD_o M1 chart and bridge 0.11.
This is a user-invoked development helper, not a background monitor or scheduled task.

## One command

From the repository in a normal desktop PowerShell:

~~~powershell
.\scripts\reload-worker.ps1 -Chart 'EURUSD_o,M1'
~~~

The chart label is explicit: substitute the actual existing lab chart caption.
The terminal data folder is derived from this repository's MQL5 location.
For an unattached worker, the same command attaches it. For an existing lab
worker, it performs the verified removal/reattachment cycle.
An optional -AttachOnly refuses an already running worker.
After a future bridge update, pass -ExpectedBridge with the intended version.

Build first when source changes:

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/compile.ps1
.\scripts\reload-worker.ps1 -Chart 'EURUSD_o,M1' -ExpectedBridge '0.11'
~~~

The helper does not restart MT5 or change permissions. A separate PowerShell
execution-policy configuration may be needed on another machine; the helper
does not change global policy.

## Optional UI dependencies

These are already installed in this development workspace. For a fresh checkout:

~~~powershell
.\.venv\Scripts\python.exe -m pip install --target artifacts/windows-ui-tools -r scripts/requirements-windows-ui.txt
~~~

The four tested packages are pinned separately from the application runtime:
pywinauto 0.6.9, pywin32 312, comtypes 1.5.0 and six 1.17.0.
No MT5 DLL setting is enabled. Windows API calls are made by Python outside MT5.

## Actual procedure and guards

1. Require the normal Default desktop and one visible terminal. Verify the
   terminal data directory through whitelisted official API metadata.
2. Verify the installed lab-worker binary equals the staged build/mt5 binary.
3. Find exactly one existing chart with the requested caption. Find the exact
   Navigator path, not a fuzzy match or a screenshot coordinate.
4. Hold the Python enqueue lock and refuse a currently active extraction.
5. If the worker is running, open the chart's actual labelled Expert List menu
   command. Select only the row matching IndicatorLabWorker and the exact chart.
6. Verify that row's properties identify the supplied research worker. Record
   permission states, close properties, remove that exact row and wait for the
   exclusive worker lock to be released.
7. Reattach the exact Navigator entry. Verify the program/chart properties and
   unchanged permission states before accepting the dialog. A prompt proposing
   replacement of another EA is declined, never answered Yes.
8. Verify the new worker lock. Submit a two-closed-H1-bar SMA(1) research job,
   retaining its request/result like other jobs. Require a valid checksummed
   response reporting the requested bridge version.

No order/account-information APIs are called. No global trading, DLL, Signals
or account settings are changed. Other chart/EA rows are not removed.
The script uses inspected native menu captions and verified labelled dialog
commands because pointer/synthetic button clicks were unreliable on this UI.
This is not a guarantee of compatibility with other MT5 builds/languages/layouts.

Opening properties and pressing OK did not force a reload. The accepted
implementation explicitly removes and reattaches the verified lab worker.
Terminal journal writes may be buffered, so a fresh log line is optional;
the live two-bar response verifies the running version.

## Evidence

Two actual end-to-end runs passed: the Python helper and the exact PowerShell
wrapper. Both reported:

- old_worker_stopped=True and verified_lab_remove_and_reattach;
- unchanged permission states (Signals 0, Algo Trading 1, preserved from user state);
- running_bridge=0.11, two valid closed bars and success=True.

Probe jobs: 8794cd87926f4357966bb1f3d14e45f0 and
1a77e9ebe5df44469dc46b0cac488511.
Reports are in artifacts/mt5-worker-automated-reload-final.json and the unique
artifacts/worker-ui/ run directory.

Separately, after bridge 0.11 became active, ReferenceClose iCustom job
d3a87882bc9143d7b733393301c7c7d2 succeeded with all 320 buffer values matching
the independent Python closes exactly. This resolves the custom-reference
blocker, without asserting arbitrary user-indicator compatibility.

Regression suite: 67 passed in 1.47 seconds. Guard tests include wrong advisor,
wrong chart, visible Market restrictions, unsafe/inactive buttons and declining
a foreign-advisor replacement. Earlier failed UI experiments were not accepted
as success; the live reload/probe results above are the acceptance evidence.

Persistent sanitized summary: docs/evidence/worker-automation.json.
No Phase 2 analysis functionality was added.
