# ADR 0003: one worker and atomic file IPC

Date: 2026-12-08. Status: accepted provisional IPC location by owner.

Use MQL5/Files/IndicatorLab/v1 in the explicitly selected terminal's sandbox.
Each UUID job retains request JSON/CSV, status and raw output. Publish the
single active request last. Both sides write temporary files and rename;
publish COMPLETE only after CSV and manifest checksums.

Use a flat versioned CSV request instead of introducing a general JSON parser
in MQL for this narrow slice. The full request JSON remains in the audit folder.
Only one request is outstanding; Python submitter lock and MQL exclusive file
handle prevent concurrent clients/workers. Stale state requires inspection,
never automatic deletion or duplicate retry.

Python MT5 integration provides discovery, not general custom-buffer reads.
Use MQL iMA/iCustom, IndicatorParameters, CopyRates, BarsCalculated, CopyTime and
CopyBuffer. Verify counts, timestamp arrays and a repeated stable rate snapshot.
Custom dynamic paths run on ordinary charts only; tester wrappers/declarations
remain later optional work. No DLL/security changes.

Primary references:

- https://www.mql5.com/en/docs/python_metatrader5
- https://www.mql5.com/en/docs/series/copybuffer
- https://www.mql5.com/en/docs/series/indicatorparameters
- https://www.mql5.com/en/docs/files/filemove

Consequence: exact atomicity, crash recovery and terminal-specific alignment
must be verified on the target terminal. Successful compilation alone is
insufficient. The pre-submission EX5 hash does not verify its binary at runtime.

2026-12-08 update: custom profiles resolve explicitly through the MQL5-root
Indicators directory. iCustom's caller-directory-first fallback could otherwise
load an EX5 different from the one hashed by Python. Bridge 0.11 implements
this correction; its runtime activation is verified separately after reattachment.
