# MT5 Python IPC diagnosis — 2026-12-08

This is a follow-up to the Phase 0/1 snapshot in VALIDATION.md. It concerns
Python-to-terminal initialization. The MQL extraction worker has not been
deployed, so this is not a worker job-file timeout.

**Resolved on 2026-12-08 after the owner forcibly closed the frozen terminal.**
Both automatic initialization and the application's explicit-path discovery
now succeed. Terminal is connected, 376 symbols were discovered, and ten closed
H1 bars for EURUSD_o were retrieved. The original pinned package 5.0.6090 works.

## Original failing call

The original checks used C:\Python\Python310\python.exe, 64-bit, with official
MetaTrader5 package 5.0.6090. The essential call was:

~~~python
import MetaTrader5 as mt5

ok = mt5.initialize(
    r"C:\Program Files\MetaTrader 5\terminal64.exe",
    timeout=10000,
)
print(ok)
print(mt5.last_error())
mt5.shutdown()
~~~

Observed:

~~~text
False
(-10005, 'IPC timeout')
~~~

No login, password or server arguments were supplied. No order call was made.
The original wrapper would only read terminal status and symbol names if
initialization succeeded; it did not reach those reads.

MetaQuotes documents -10005 as internal timeout and a default initialization
timeout of 60000 ms:

- https://www.mql5.com/en/docs/python_metatrader5/mt5lasterror_py
- https://www.mql5.com/en/docs/python_metatrader5/mt5initialize_py

## Follow-up evidence

- Installed terminal executable remains build 6230, 64-bit.
- Python is 64-bit and the terminal and tools use Windows session 1.
- 60000-ms initialization with package 5.0.6090 still failed: 63.969 seconds
  inside the sandbox and 64.672 seconds in an outside-sandbox diagnostic.
- Official package 5.0.6231 was installed into artifacts/mt5-api-probe only.
  The pinned application package was not changed. Its 60000-ms initialization
  also failed: 64.516 seconds sandboxed and 64.468 seconds outside.
- A normal tool command's desktop was CodexSandboxDesktop-..., whereas the
  outside-sandbox desktop was Default. Running terminal PID 33116, started by
  the earlier check, has no accessible main window. Access to its thread
  desktop could not be read (Windows error 5).
- An orphaned/isolated terminal instance is therefore a hypothesis, not a
  confirmed root cause. Longer timeout and package replacement did not fix it.
- No DLL, AutoTrading, Python trading permission, login or account settings were
  changed. Trading permissions are not inferred to be the cause.

## Reproducible safe diagnostic

Run from the repository. It uses no account-information or trading APIs:

~~~powershell
.\.venv\Scripts\python.exe scripts\diagnose_mt5.py --output artifacts/mt5-diagnostic.json
~~~

Optional isolated package comparison:

~~~powershell
.\.venv\Scripts\python.exe scripts\diagnose_mt5.py --api-directory artifacts/mt5-api-probe --output artifacts/mt5-diagnostic-new-api.json
~~~

The report includes the actual Windows desktop, interpreter/package path,
architecture, timeout, elapsed time, connection status and error. On success
it records only whitelisted terminal fields, version, symbol count and EURUSD
candidate names. An explicit --symbol adds a read-only closed-H1-bar count.
It always shuts down the Python client, including failed initialization.

Application discovery now defaults to 60000 ms and accepts --timeout-ms,
bounded to 1000–120000. Failed initialization also releases the client.
These changes improve diagnostics/resource cleanup; they do not themselves
establish that the terminal connection is fixed.

Actual regression run after these changes: 59 tests passed in 1.35 seconds,
including failed-initialization cleanup and configurable-timeout validation.
JUnit: artifacts/pytest-ipc.xml.

## Resolution and verification

The owner reported forcibly closing the frozen instance and requested a fresh
mt5.initialize() call. The agent did not terminate any terminal process.
The retry was run outside the GUI sandbox on the normal Default desktop:

- mt5.initialize() with no arguments: True, 3.703 seconds.
- Version: (500, 6230, "25 Sep 2026"); connected=True.
- Installation path matches C:\Program Files\MetaTrader 5.
- Data folder matches this project's D0E8209F77C8CF37AD8BF550E51FF075 terminal.
- 376 actual broker symbols; EURUSD_o is available and visible.
- Ten requested closed H1 bars from position 1 returned all ten rows.
- Explicit-path diagnostic: True, reported elapsed 0.000 seconds.
- Actual application discover_terminal() call: succeeded in 0.125 seconds.

No package upgrade, credentials, security or trading settings were needed.
Before-and-after evidence supports the frozen instance as the immediate blocker;
it does not establish why MT5 froze. Desktop isolation remains a launch-context
consideration, not a proven original root cause.

Retained result snapshot: docs/evidence/mt5-reconnection.json.
Local full reports: artifacts/mt5-reconnect-auto.json,
artifacts/mt5-reconnect-explicit.json and
artifacts/mt5-project-discovery-reconnected.json.

Future agent-driven live checks should use the normal Windows desktop and the
explicit installed path. Do not start a second terminal from the GUI sandbox.
The running terminal is left open; Python shutdown only releases the API client.

Python-terminal access and this read-only history probe are now verified.
MQL custom-buffer extraction, Data Window comparison, UTC mapping and full
broker compatibility remain separate Phase 1 acceptance checks.
