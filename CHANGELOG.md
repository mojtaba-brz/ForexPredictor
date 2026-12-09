# Changelog

## Unreleased — automated lab-worker reload

- Add a guarded Windows UI helper and one-command PowerShell wrapper for
  attaching/reloading only the verified lab worker on an explicit chart.
- Verify removal, reattachment, unchanged permissions and live bridge 0.11
  with two actual successful end-to-end runs; retain the readiness probe jobs.
- Resume ReferenceClose iCustom validation: all 320 values match closes exactly.
- Add optional pinned Windows UI dependencies and fail-closed guard tests.
  Final suite: 67 passed; no broken requirements in the main environment.
- Other EAs/settings and Phase 2 development remain outside this change.

## Unreleased — first live Phase 1 extraction

- Verified 320 EURUSD_o H1 rows, all OHLC/volume/spread/timestamps against the
  Python API, and 300 post-warmup SMA values against independent rolling means.
- Imported the actual checksummed bundle, exported five-horizon targets and
  rendered real data/returns in Qt. No statistical or profitability claim.
- Retained two failed custom-reference jobs (4802). Corrected Indicators-root
  loading; bridge 0.11 activation and custom extraction remain pending reattachment.
- Fixed compiler output discovery/staging for Shared Projects and generalized
  the GUI smoke runner. Both MQL builds clean; 59 regression tests passed.

## Unreleased — MT5 IPC diagnostics

- After the owner closed the frozen terminal, verified automatic initialization,
  explicit-path application discovery, 376 symbols and ten closed EURUSD_o H1 bars.
  Original package 5.0.6090 works; no package or security change was needed.

- Add a safe reproducible Python-terminal connection diagnostic with actual
  Windows desktop, interpreter/package version, timing and sanitized status.
- Make discovery initialization timeout configurable, defaulting to the official
  60000 ms, and release the Python client after initialization failures.
- Record longer-timeout and isolated newer-package tests; neither resolved the
  observed timeout before the owner closed the frozen instance.
- Regression suite: 59 tests passed. Python-terminal access is now verified;
  MQL custom-buffer integration remains pending.

## 0.1.0 — 2026-12-08 — development pilot

- Read and retain the complete supplied specification as the requirements source.
- Record repository/environment inspection, accepted provisional choices,
  architecture decisions, data contracts, research constraints and phase gates.
- Add independent Python contracts, validated offline imports, immutable raw
  bundles, SHA-256 integrity checks, Parquet output and schema-versioned SQLite catalog.
- Add exact close-to-close raw/percentage targets for configurable positive bar
  horizons, direction, endpoint timestamps, explicit eligibility and gap counts.
- Add deterministic synthetic causal fixture, CLI and Qt desktop shell with
  background loading, error states, data/return tables and provenance.
- Add research-only MQL5 extraction worker for one default indicator buffer,
  built-in SMA and supplied reference-close indicator.
- Add unit/integration tests and reproducible compiler/GUI smoke commands.

Live integration, manual Data Window agreement, custom EX5 behaviour, UTC/broker
clock mapping, statistical inference, profitability and packaged distribution are
not accepted by this entry. Consult docs/VALIDATION.md for actual evidence.
