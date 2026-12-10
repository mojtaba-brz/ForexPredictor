# ADR 0012: native input names through cancelled MT5 preset export

Accepted 2026-12-10 for Windows-first indicator setup.

On the observed English MT5 build 6380, the Inputs table is owner-drawn:
Win32 ListView, UI Automation and Legacy accessibility return blank row names.
MT5's supported Save operation exports actual parameter identifiers and values
as a UTF-16 input preset. Use this mechanism when exact profiles, saved metadata
and conservative adjacent-source matching cannot supply names.

Identify one running terminal by executable process path and verified terminal
data directory. Resolve the full selected Navigator path, exact binary hash,
chart and indicator dialog title; reject ambiguous or restricted dialogs. Hold
the existing producer guard while observing the native interface. Export only
to a fresh application-owned location and cancel the indicator dialog. Never
confirm attachment, Reset, trading, security or account controls. A cleanup
failure stops setup rather than accepting metadata or continuing a second job.

Require the complete exported name/value sequence to match every ordered native
IndicatorParameters value. Do not treat preset optimization ranges as legal input
bounds. Unsupported encodings/layouts/representations fail closed. Export gives
identifiers, not necessarily human labels, input groups or enum choices. Source
and binary-bound profiles retain their distinct provenance and richer semantics.

Cache immutable metadata under the exact indicator scope/path/hash, with a
preset checksum. Changing the binary invalidates reuse. Edited configurations
reuse compatible metadata without changing its declared factory defaults.
The engine and execution configuration schemas are unchanged.

Windows control dependencies are pinned runtime requirements. Shared guarded
controls also serve the existing worker setup helper. English UI/build-specific
acceptance is required; this is not universal EX5 compatibility or license
circumvention. Export mismatch, hidden Navigator or inaccessible desktop has a
clear fallback; manual schemas remain optional advanced recovery.
