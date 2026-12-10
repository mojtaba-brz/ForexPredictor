# IndicatorLab file IPC: mailbox v1, payloads 1/2/3

## Payload 3: calculation sources (bridge 0.15)

Payload 3 adds sources_sha256 to the payload-2 header and requires kind
custom_sources. The immutable configuration.json contains schema-2 graph nodes;
its SHA-256 is configuration_id. Existing parameters.csv contains root inputs
with int-zero source placeholders; buffers.csv selects root buffers. sources.csv
is SHA-256 checked, UTF-8, at most 1 MiB, with header:

~~~text
record,node,position,type,value_utf8_hex
~~~

Records: node identifies the next sequential index, native type, explicit input
contract and hex-encoded relative path (or '-' for a built-in); sha256 identifies
each custom binary; parameter identifies sequential typed inputs; link identifies
an input position, earlier source node and mandatory buffer 0. Node records use
the position/type columns for native indicator name/input contract. No commas or
unescaped text enter the flat wire values. All sources inherit the job grid.

Both sides validate bounded acyclic/reachable structure and input contracts.
The worker creates handles in order, resolves int-zero placeholders locally,
checks native descriptors and copies root buffers only. Manifest indicator has
sources_sha256 and source_nodes; each record includes node, indicator_type,
handle, effective_parameters and typed_parameters. The Python loader reconstructs
the sidecar hash and checks every effective/returned parameter against stable
graph links. Actual handles are provenance, never saved configuration values.

Build 6380 returns source selector 8 for native chaining. This observed alias is
accepted only at declared source slots. Effective arguments retain parent
identity; selector 8 does not independently verify it. Elsewhere equality remains
strict. Ordinary custom integer handles, nonzero source buffers and known shifted
MA sources are rejected. Hidden timing still requires a validated adapter.

Atomic completion, persisted attempts, no partial success, cancellation and the
three immutable bundle members are unchanged. handle_cleanup.json is a separate
job diagnostic with actual release API outcomes, not an immutable data member or
proof of terminal memory reclamation. Protocols 1/2 remain supported. Old workers
cannot execute payload 3; reload bridge 0.15 first. See PHASE_2_SOURCES.md/ADR 0011.

## Addressing and publish sequence

Resolve the explicitly selected terminal's data path, then MQL5/Files/IndicatorLab/v1.
This local terminal sandbox segregates instances; terminal_id is also validated.
FILE_COMMON is not used. No assumption about Python/MQL working directories.

1. Python exclusively creates enqueue.lock, rejects an occupied request.csv.
2. Create jobs/<32-hex-job-id>/; save immutable request.json and request.csv.
3. Flush and publish root request.csv by same-directory temp/rename, then release
   the Python lock. Never overwrite another job.
4. One attached MQL worker owns a non-shared worker.lock file handle. It reads
   request.csv and atomically publishes acknowledged/running/waiting_history status.
5. Load handle, retrieve default typed parameters, copy bounded closed rates
   and selected buffer, check return counts, synchronized series and readiness.
6. Compare CopyTime to every copied rate timestamp and a second stable rate
   snapshot. A changing current bar/history causes retry.
7. Publish data.csv, SHA-256-bearing manifest.json, then COMPLETE containing
   the exact manifest SHA-256. A complete-looking CSV without COMPLETE is unusable.
8. Persist final complete status and remove only the active request. Retain
   job inputs, outputs, diagnostics and hashes for audit.

Python atomic writes flush and fsync before os.replace. MQL uses FileFlush
and FileMove. This is a commit protocol, not a claim that all Windows/terminal
crash cases have been exercised. Import verifies both hashes and semantic schema.

## Wire request

UTF-8 CSV, CRLF, comma; one exact header and one row:

~~~text
protocol_version,job_id,terminal_id,symbol,timeframe_code,start,stop,kind,indicator_path,buffer_index,ma_period,warmup_rows,max_attempts,indicator_sha256
~~~

The JSON copy includes human-readable timeframe; wire uses the MT5 enum integer.
Time values are positive MQL source-clock integers, inclusive requested bar-open
bounds. Fixed-duration MT5 timeframes are supported; MN1 calendar logic is deferred.
The exact broker symbol is mandatory, including any prefix/suffix.

Kinds: builtin_ma (SMA, PRICE_CLOSE, zero shift, buffer 0) or custom_default
(Indicators-relative path without .ex5, default arguments, manually selected buffer).
Parameter names and meanings are not inferred. Built-in hash is not applicable;
custom EX5 is SHA-256 hashed in Python before submit. Relative path containment is
checked before reading; no recursive library scan is implemented yet.

CSV control characters and unsafe paths are rejected. Numeric bounds:
buffer 0–511, period 1–10000, warmup 0–100000, attempts 1–300.
Worker maximum output 100000 rows. Retry timer is 2 seconds, although terminal
history calls can themselves block; attempts are bounded, not a real-time deadline.
Default attempts=30, client timeout=65 seconds; timeout does not cancel the job.

## Missingness and chronology

Array physical order is explicitly ascending. Bridge 0.14 verifies the actual
first/last native bar positions and copies the corresponding count, compensating
each declared plot shift. CopyTime equality and stable rates verify the timeline.
No inference of semantic buffer count from failures. EMPTY_VALUE and nonfinite
values export as NA; numeric zero is retained. Declared custom sentinels and
publication lags are applied only in derived views. External source/target
alignment is implemented separately in Python; hidden source dependencies remain
unsupported until their adapters are validated.

Current forming bar is excluded even when requested dates include it.
Decision time is the next actual available bar open, including across gaps.
The last row must have a verified next actual open outside the output range.
Warmup excludes the first declared rows; prehistory convergence is not proven.
The raw manifest reports requested/observed bounds and explicitly marks boundary
coverage unverified. Complete means the observed bundle is committed, not that
the broker supplied the whole requested calendar range.

## Errors, cancellation and retention

Statuses: acknowledged, running, waiting_history, complete, failed, cancelled,
interrupted. Status JSON includes protocol, job ID, attempt/max_attempts and detail.
Missing readiness is retried; invalid request/unsupported mode fails explicitly.
A malformed header/unsafe job ID is retained without execution and logged to Experts.
Permission/status-write failures stop the worker timer with mailbox retained.

Client cancellation atomically creates jobs/<id>/cancel. The worker checks it
between operations and output rows. No partial data is imported. Data committed
before a cancellation arrives can complete; inspect COMPLETE/status.
Client wait times out without deleting work or automatically creating a duplicate.

Worker detachment writes interrupted status and retains request. An explicit
reattachment retries retained work; existing COMPLETE is preserved. Cancellation
marker remains effective. Failed-job retry uses a new UUID and retains the old
failure. Full safe checkpoint/resume and automated cleanup are Phase 5, not
implemented here.

Bridge 0.12 adds an internal jobs/<id>/attempt.txt counter, atomically committed
before each attempt and reloaded after EA reinitialization. The same request's
max_attempts budget is not renewed by restart. Missing legacy counters initialize
at zero; invalid counters fail explicitly. A crash can conservatively consume
an attempt. COMPLETE replay skips extraction and preserves payload hashes and
the counter. This does not change the protocol-1 CSV/manifest contract.
last_lock_rejection.json records the latest unsuccessful worker-lock acquisition
with chart, bridge and native error; it is not an experiment registry.
Actual duplicate-worker, EA restart and committed-replay evidence is in
PHASE_1_RECOVERY_VALIDATION.md. Cold MT5 process restart is still unverified.

Inspect stale locks/requests and ensure their owner is stopped before manually
archiving them. Do not remove active files or another worker's lock automatically.
In particular, Python must never delete worker.lock while its handle is owned.

## Protocol 2: configured multi-buffer jobs

Bridge 0.13 accepts both headers in the same version-1 mailbox layout and holds
the same single-worker lock. Protocol 1 retains its exact legacy CSV columns.
Protocol 2 appends configuration_id, parameters_sha256 and buffers_sha256 to
the existing request header. kind is custom_configured; buffer_index contains
semicolon-separated actual indices in requested order. ma_period remains a
legacy placeholder and does not override configured custom inputs.

Before publishing request.csv, Python writes all three immutable job sidecars:

- configuration.json: canonical typed configuration; its SHA-256 is configuration_id.
- parameters.csv: position,mql_type,value_utf8_hex; zero-based contiguous input
  positions excluding the custom-name slot. Empty UTF-8 strings use a hyphen.
- buffers.csv: index,name_utf8_hex,role,plot_shift,availability_lag_bars,sentinels;
  empty names/sentinel lists use a hyphen, multiple finite sentinels use a pipe.

The worker verifies sidecar hashes, bounds and positions before creating one
IND_CUSTOM handle. It prepends the exact MQL5-root-relative indicator name as
the required TYPE_STRING descriptor. Returned input count, types and values
must match, allowing only the measured color/UINT, datetime/LONG and float/DOUBLE
aliases while preserving declared types in configuration identity. No input
names or semantic meanings are inferred from EX5.

All selected buffer copies must have the complete checked rate count. Data CSV
contains the existing nine bar columns followed by actual buffer_<index> names
in requested order. A bad selected index fails the entire job. Standard
EMPTY_VALUE/nonfinite output becomes NA; finite custom sentinels and zeros stay
raw. Per-buffer sentinels are applied only in an explicit derived view.

The version-2 manifest embeds the hashed configuration, actual returned typed
parameters, selected buffer definitions and sidecar hashes. The Python loader
revalidates their identities and consistency, column order and missing-cell
counts before import. Legacy missing_buffer_rows remains unchanged in version 1;
version 2 uses missing_buffer_cells and reports per-buffer missingness separately.
COMPLETE/checksums, cancellation, persisted retry counters and replay remain the
same atomic protocol. No silent partial success is accepted.

Current limits and actual typed/multi-buffer terminal evidence are in
[PHASE_2_CONFIGURATIONS.md](PHASE_2_CONFIGURATIONS.md). The following 0.14 timing
extension enables declared offsets. External MTF sampling uses the distinct
derived format described below; source-handle dependencies remain pending.

## Bridge 0.14 timing extension

The protocol-2 wire layout is unchanged. buffers.csv accepts explicitly declared
integer plot shifts in [-100000,100000] and availability lags in [0,100000].
For each selected buffer, CopyBuffer starts at the last source bar's exact native
position minus its declared PLOT_SHIFT, with the checked actual-bar rate count.
Raw data is indexed by calculation bar, not shifted chart location.

provenance.buffer_alignment must equal this versioned contract:

~~~json
{
  "schema_version": 1,
  "raw_buffer_indexing": "calculation_bar",
  "plot_shift_policy": "subtract_declared_plot_shift_from_CopyBuffer_start_pos",
  "availability_lag_policy": "delay_by_actual_extracted_source_bars",
  "pre_range_policy": "unknown"
}
~~~

The loader requires the contract for nonzero offsets and rejects unsupported
contracts. Each selected entry in indicator.buffers contains its actual declared
display shift/publication lag. Legacy indicator-level zero-offset fields describe
the undelayed calculation-bar raw grid; they do not override the per-buffer policy.
Old zero-offset bundles remain supported. An old worker rejects nonzero sidecars
explicitly; reload 0.14 before using the extension.

Derived analysis masks declared sentinels, delays by actual source bars and adds
buffer_<index>_source_timestamp and buffer_<index>_availability_timestamp for
delayed buffers. Leading unavailable history remains NA. CSV checksums/values,
rate decisions, targets, completion/retry/cancellation/replay are unchanged.
See [timing evidence and limits](PHASE_2_TIMING.md).

## External timeframe alignment

MQL continues to extract one native source timeframe per job. Python can join a
configured source bundle to another native price bundle using verified closed
publication times, without changing either extraction's IPC payload. The
causal_alignment artifact has its own schema/recipe/member-hash completion,
retained native inputs and recomputed mapped Parquet. It does not claim to be
another protocol-1/2 extraction. Same feed/symbol/clock, holding/age/coverage,
publication delays and missing/warm-up behavior are explicit and validated.
See [actual MTF evidence](PHASE_2_MTF.md) and ADR 0009.
