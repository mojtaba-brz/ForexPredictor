# Architecture and contracts

Requirements authority: the supplied Codex specification, all sections.

~~~mermaid
flowchart LR
  CLI[CLI] --> Core[Validation and target engine]
  GUI[PySide6 desktop] --> Worker[Background import thread]
  Worker --> Core
  CLI --> IPC[Versioned files per terminal and job]
  MT5[MQL5 extraction EA] <--> IPC
  IPC --> Bundle[CSV and provenance manifest]
  Bundle --> Core
  Core --> Store[Immutable raw plus Parquet and SQLite catalog]
  Store --> DuckDB[Local analytical queries]
~~~

The small codebase uses modules domain, targets, storage, bridge, gui and cli.
They correspond to the specification's logical components. Split modules into
the proposed packages as their milestones introduce enough code.
The engine has no Qt imports. Terminal discovery accepts an injected API, and
offline analysis never requires a terminal connection. No network service exists.

## Implemented schemas, version 1

domain.ExtractionRequest is an immutable validated contract and canonical JSON
serialization. A UUID job ID and terminal path fingerprint prevent ambiguous
mailbox selection. A separate exact wire header maps fixed fields to MQL.
Terminal identity does not contain an account number or credential.

DefaultProfile describes one buffer with an unknown numeric role by default,
explicit shift/availability lag and typed-parameter slot. Configuration identity
is a deterministic SHA-256 of canonical fields. MQL response typed parameters
come from IndicatorParameters, with numeric MQL types and positional values;
friendly names/enum semantics cannot be inferred. No editor is promised yet.

Bundle schema:

- COMPLETE: lowercase SHA-256 of exact UTF-8 manifest bytes.
- manifest.json: protocol_version, source_id, symbol, timeframe,
  clock_semantics, snapshot_time, synthetic, extracted_at, warmup_rows,
  row_count, data_sha256, indicator and provenance.
- data.csv: exact ordered columns
  bar_open_timestamp,decision_timestamp,open,high,low,close,tick_volume,real_volume,spread_points,buffer_0.
- UTF-8, comma delimiter, decimal dot, round-trip %.17g, explicit NA for buffer
  missingness. Required price/time/volume fields cannot be missing. Zero buffer
  values remain valid; zero/nonfinite prices reject the bundle. Negative prices
  are retained and reported, with the specified arithmetic unchanged.
- Canonical key: (source_id, symbol, timeframe, bar_open_timestamp). The real
  worker's source ID fingerprints terminal identity and broker feed/server.
- Ascending unique source timestamps; every decision is the next actual open.
  Last decision uses the next actual bar outside the output range. Decisions
  must be no later than extraction snapshot. No implicit UTC conversion.
- Profile declares plot_shift=0 and availability_lag_bars=0 for this pilot only.
  The worker does not infer a custom indicator's true shift or causality.
- Provenance records requested and actual ranges, platform/bridge build, server,
  returned inputs, pre-submit EX5 hash, point/digits, tick size/value, contract size,
  warmup policy, missing count and unverified UTC/coverage flags.

Validation uses exact CSV bytes; imports copy and reverify the snapshot before
publishing storage. data/datasets/<content-id>/raw is immutable by application
policy. Derived bars.parquet is separate. SQLite PRAGMA user_version=1 creates
an idempotent dataset registry; unknown future schemas are rejected.
DuckDB can query the Parquet files directly (covered by an actual integration test).
Hashes provide integrity and stable IDs, not authentication.

Primary labels are separate columns for every horizon: raw price change,
percentage return, three-way direction and actual endpoint timestamp. Last h
rows remain missing. Eligibility excludes missing feature/target and warmup,
with separately reported, overlapping reason counts. No features use labels.

## Entity boundaries to preserve in later phases

These are architecture contracts, not implementations:

| Entity | Identity / contents | Milestone |
|---|---|---|
| IndicatorDefinition | terminal-relative path, binary hash, extraction capability | 2 |
| IndicatorConfiguration | definition ID + ordered typed inputs; immutable version and alias | 2 |
| BufferDefinition | config ID, index, user name/role, sentinel, shift, availability | 2 |
| FeatureDefinition | one config's buffers, safe operation DAG, causal windows/scaling | 2–3 |
| SignalDefinition | rule schema, event/state, missing/conflict/neutral policy | 2 |
| ExperimentDefinition | data/provenance IDs, hypotheses/family, dimensions, splits, seed/budget | 4–5 |
| ExecutionPolicy | decision/entry/exit, costs/units/overlap; simulation only | 6 |

Experiment state, holdout consumption, full trial registry and migrations for
these entities must arrive before dependent statistical/selection features.
The current dataset catalog is not advertised as an experiment registry.

## Concurrency and future growth

One exclusive MQL worker file handle per terminal; one outstanding request.
Qt loads/validates/analyzes bounded imports on a QThread and receives results
through signals. Closing during active import waits for completion; import is
not currently cancellable. MQL extraction cancellation is cooperative between
terminal calls/output rows. Resume/queues/process pools are Phase 5 work.

No automatic raw cache reuse, source scanning, trading simulation, model fitting
or statistical claims are implemented. They retain their full specified scope
in the requirements traceability record.

An optional Windows development helper automates only the lab worker's
attachment/reload on an explicit chart. It is separate from the GUI/domain engine
and verifies the live bridge through the existing file protocol. It does not
restart the terminal, change permissions or add a background service.
See WORKER_AUTOMATION.md.
