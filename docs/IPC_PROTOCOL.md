# IndicatorLab file protocol version 1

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

Array physical order is explicitly ascending. CopyBuffer is requested over the
same start/end timestamps as rates; CopyTime equality verifies the timeline.
No inference of semantic buffer count from failures. EMPTY_VALUE and nonfinite
values export as NA; numeric zero is retained. Arbitrary custom sentinels,
shifted buffers, MTF alignment and delayed publication need later adapters.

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

Inspect stale locks/requests and ensure their owner is stopped before manually
archiving them. Do not remove active files or another worker's lock automatically.
In particular, Python must never delete worker.lock while its handle is owned.
