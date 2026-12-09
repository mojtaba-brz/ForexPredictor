# Using the current pilot yourself

The Phase 1 GUI currently supports completed-data inspection and configurable
bar-horizon returns. New extractions use the CLI. Indicator discovery/editing,
visual rules, statistical analysis, comparison plots and profitability controls
are later milestones; their tabs currently show an explicit placeholder.

## Open the verified real dataset

Open PowerShell in this ForexPredictor repository folder. The environment is
already installed on this machine; do not recreate it.

~~~powershell
$labPython = Join-Path (Get-Location) '.venv\Scripts\python.exe'
$terminalData = (Get-Item .).Parent.Parent.Parent.FullName
$bundle = Join-Path $terminalData 'MQL5\Files\IndicatorLab\v1\jobs\56feeb52575e41ffad7097e80fdbf045'
& $labPython -m indicator_lab gui --bundle $bundle
~~~

This opens the previously verified 320-row EURUSD_o H1 SMA extraction.
MT5 does not need to be open to inspect a completed bundle.
For explicitly synthetic practice data instead:

~~~powershell
& $labPython -m indicator_lab gui --bundle examples/synthetic
~~~

## Use the GUI

- MT5 & Data: inspect OHLC, volumes, spread, selected buffer and warmup flag.
- Returns & Relationships: inspect raw price changes, percentage returns,
  direction, endpoint timestamps and eligibility.
- Change Horizons to a comma-separated list such as 1,3,5,10, then Recalculate.
  Horizons count actual available bars, not elapsed clock time.
- Experiments & History: inspect the manifest, missingness, gaps and horizon
  counts. This is dataset provenance, not a complete experiment registry yet.
- Open extraction bundle selects another completed job directory. Choose the
  folder containing data.csv, manifest.json and COMPLETE, rather than a CSV alone.

Tables preview at most 500 rows. N/A means undefined/missing; the last h rows
cannot have an h-bar future label. Return percentage and raw price units remain
separate. Source timestamps are not yet a verified UTC/session mapping.

## Request a fresh SMA extraction

Keep the intended MT5 terminal open with the lab worker attached. If needed:

~~~powershell
.\scripts\reload-worker.ps1 -Chart 'EURUSD_o,M1'
~~~

The host chart can be M1 while the request explicitly extracts H1.
The next example reuses the already tested historical source-clock range.
The integer dates are MQL source-clock values, not workstation local times.
General calendar-date selection is not implemented in the GUI yet.

~~~powershell
$job = & $labPython -m indicator_lab enqueue --terminal-data $terminalData --symbol EURUSD_o --timeframe H1 --start 1795068000 --stop 1796734800 --period 14 --warmup 20 | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Extraction submission failed; inspect the error.' }

& $labPython -m indicator_lab wait --terminal-data $terminalData --job $job.job_id
if ($LASTEXITCODE -ne 0) { throw 'Extraction failed or timed out; inspect status before retrying.' }

& $labPython -m indicator_lab gui --bundle $job.location
~~~

For another symbol, use its exact broker name from discovery:

~~~powershell
& $labPython -m indicator_lab discover --terminal 'C:\Program Files\MetaTrader 5\terminal64.exe'
~~~

## Try a custom indicator

Only a declared same-timeframe, zero-shift/lag, default-input custom indicator
and one manually selected buffer are supported in this slice.
You must know the buffer/sentinel/availability contract; the program does not
infer its meaning. Arbitrary custom compatibility is not guaranteed.

For the supplied, verified reference, replace the SMA enqueue command with:

~~~powershell
$job = & $labPython -m indicator_lab enqueue --terminal-data $terminalData --symbol EURUSD_o --timeframe H1 --start 1795068000 --stop 1796734800 --custom 'IndicatorLab\ReferenceClose' --buffer 0 --warmup 0 | ConvertFrom-Json
~~~

For your EX5, replace IndicatorLab\ReferenceClose with its actual path relative
to MQL5/Indicators, without .ex5. Keep its folder components. Choose the correct
buffer index and justified warmup. Follow the same wait/open steps above.
Custom input editing and buffer discovery are not implemented yet.

## Save outputs

After closing the GUI (or in another repository PowerShell window):

~~~powershell
& $labPython -m indicator_lab import $job.location --store data
& $labPython -m indicator_lab analyze $job.location --horizons 1 2 3 5 10 --output artifacts/my-analysis-01
~~~

Import preserves raw files and creates Parquet plus catalog metadata.
Analysis writes summary.json and targets.parquet. Use a new output directory
for every analysis; an existing directory is deliberately rejected.
No statistical significance or profitability inference is provided by this pilot.

To cancel an extraction:

~~~powershell
& $labPython -m indicator_lab cancel --terminal-data $terminalData --job $job.job_id
~~~

Cancellation is cooperative; a timeout alone does not cancel or duplicate a job.
Inspect its status before submitting another request. Retain failed jobs.
For detailed diagnostics and actual acceptance evidence, see MT5_ACCEPTANCE.md,
WORKER_AUTOMATION.md and PHASE_1_LIVE_VALIDATION.md.
