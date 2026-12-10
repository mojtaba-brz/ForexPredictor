# Using the current pilot yourself

## Back up and recover research data

Use **Backups → Back up research data**. Stop other instances and research
jobs, then choose a ZIP destination outside the workspace. The archive
includes retained workspace files, SQLite snapshots, exposure history, and
validated dataset bundles referenced by saved validation/extraction/discovery
plans or currently opened in the GUI. Missing sources are listed in the
manifest. Other external artifacts, unregistered files and unfinished native
jobs are not captured automatically.

**Backups → Restore research archive** verifies every archived file and
recovers into a new folder. It does not replace the active workspace. Newer
exposure history is merged, never overwritten; completed final result files
are reconnected only when their checksummed family matches. Archived unfinished
reservations are never reopened. The recovery marker records original and
recovered source paths and pinned dataset identities. After recovery, select
**Open selected recovered dataset** to research a recovered bundle using the
current workspace's exposure ledger. The loader verifies the archived dataset
identity before recording exposure or displaying values. Historical absolute paths, executable workflows and
immutable plan definitions are not silently rebound. Review the recovery map
before reusing files; do not treat independently restored ledgers as proof
of fresh data.

For offline/clean-machine recovery, stop all writers first:

```powershell
python -m indicator_lab.cli workspace-backup export research.zip --declaration "All workspace writers stopped"
python -m indicator_lab.cli workspace-backup restore research.zip recovered --active-ledger data/research_locks.sqlite3 --declaration "Latest known archive; archived reservations consumed"
```

On a genuinely new installation without an existing ledger, use
`--new-workspace` instead of `--active-ledger`. This cannot attest to any
inspection after the saved archive or outside the application. Add
`--include-bundle PATH` to export for additional known external datasets.
Use **Backups → Reuse recovered discovery plan** to choose a saved discovery
batch from a recovered folder. This creates a new, non-executed batch using
the current workspace and ledger. Recovered dataset IDs, original trial
settings and discovery row counts must match. A changed scope, missing
source or historical protected-prefix view is rejected; do not broaden the
original plan automatically. The original registry remains unchanged.
Review the new batch and click Run when ready. Final holdouts, native
extraction jobs and campaign workflows are never resumed from the archive.

For scripting, use `workspace-backup list-discovery recovered` or
`workspace-backup reuse-discovery recovered BATCH_ID --active-ledger data/research_locks.sqlite3 --declaration "Discovery only; all writers stopped"`
with `python -m indicator_lab.cli`. Complete relocated workspace activation
and automatic recovery of native workflows remain separate requirements.

## Research protection archives (advanced backup utility)

Close any running research and retain the latest archive with your data backups.
From the application environment, run:

```powershell
python -m indicator_lab.cli protection-backup export protection.json
python -m indicator_lab.cli protection-backup import protection.json --declaration "Latest known archive; archived reservations will be consumed, not reopened."
```

Use `--ledger PATH` before the export/import subcommand to select a different
research ledger explicitly. The default uses the configured research-lock path.
An export retains the original exposure, plan, event and metadata records, with
a checksum, and never modifies the source ledger. The import merges protection
into the current ledger without replacing it. All archived reserved, frozen,
opened, completed, failed and released final intervals are treated as consumed;
it deliberately does **not** recreate runnable plans or restore result files.
An overlapping existing unopened plan may become ineligible for final opening.
Never import over an active evaluation; do not use an older backup to claim
freshness. These files contain research provenance and should be kept private.
Checksums detect corruption, not authenticity or inspection outside the ledger.
Full research-data backup, relocation and runnable-plan recovery are separate
outstanding requirements.


Research actions are at the top of the Features, Reliability and Compare pages.
The shared context shows the indicator/output names; expand **Dataset details
and timeframe alignment** for technical provenance. Boolean input settings use
On/Off checkboxes. **Batches & history** opens saved discovery batches; raw dataset
provenance remains available in its own tab. In Features, use a template and
**Compute preview**; optional rule saving/importing is under **Rule behavior and
saved definitions**. **Export preview** becomes available after calculation.

## Start with an installed indicator

1. Launch **Open_Indicator_Lab.pyw** and click **Connect to MT5** on Data & MT5.
2. Open **Indicators**, search for your indicator and click **Start research**.
3. Review its named settings, change values if needed, then **Save and continue**.
4. Choose the market/history and find or reuse its outputs before starting research.

Input names come from matching profiles, saved metadata, matching adjacent source
or MT5's own native input-preset export. On supported English MT5, the app may
briefly bring MT5 forward, save input metadata internally and cancel its dialog.
No indicator settings are applied there. Keep MT5 dialogs closed during setup.
No schema import or manual input names/types are required for supported cases.

**Reset to defaults** restores the declared defaults; opening saved settings
retains your edited values. Import/export, calculation sources and technical
provenance remain under **Advanced input definitions and tools**. Native preset
export gives real identifiers, which can differ from MT5's displayed comments.
If names cannot be retrieved, the reason is shown; numbered placeholders are
explicitly not real names. Native enum labels/groups and arbitrary indicators
are not guaranteed. See [verified cases](VALIDATION.md) and [the metadata
contract](adr/0012-native-input-preset-metadata.md).

Old saved configurations with numbered inputs refresh their names automatically
when you click **Edit settings** while connected. The app reads factory metadata
separately and retains your edited values. Later openings reuse the cached names.
If retrieval is unavailable, you can still review the saved values with the
displayed explanation. A cancelled refresh leaves the saved settings unchanged.

## Set discovery CPU and memory limits

In **Discovery batches > New discovery batch**, expand **CPU execution and worker
memory**. Default **In-app serial** keeps the existing row/cell limits. Choose
**Bounded Windows processes** to use 1-8 workers (also limited by available CPUs).
Set per-worker MiB and the total worker budget; worker count times the per-worker
limit must fit the total. These settings are saved with the plan and also apply
when creating an Automated workflow from the current discovery settings.

The caps apply to committed numerical-worker memory, excluding the desktop,
MT5 and venv launcher overhead. They are separate from serialized-family limits
and do not reserve physical RAM. Workers use one numerical-library thread each.
Small/cached batches can run faster serially. MT5 extraction remains one worker.

**Pause** stops dispatch and requests calculation checkpoints. Completed results
remain saved; unfinished work stays planned. A stopped parent terminates its CPU
workers, and resume checks OS-owned leases before recovery. Worker errors remain
visible; duplicate failed requests retain their rows without silent retries.
Changing execution budgets never changes the scientific target or correction
family. No final-validation operation is added by parallel discovery.

## Browse large plans

Saved batch, extraction and workflow views show 100 jobs per page. Use
**Previous / Next**, the status filter, or search by request/task ID, error or
path. Click a column heading to sort across all matching jobs. Counts always
show the complete registered family, including failures and duplicates.

Select a row to inspect its definition or open its saved result. Result loading
runs in the background. In Automated workflows, switch **Execution jobs** to
**Predeclared discovery family** to inspect trials before execution. Expand
the **New ...** section to prepare another plan; selecting a saved plan closes
setup controls and leaves more space for jobs.

**Send all completed snapshots to discovery** includes completed/cached snapshots
on every page, regardless of the current filter. Filters change the view, not the
saved research scope. Oversized serialized families fail with a visible 32 MiB
budget error; explicitly narrow a new plan rather than accepting a hidden subset.
If the analysis engine changes, execution may require explicit replanning;
existing checksummed saved results remain readable.

## Run extraction and discovery together

In **Batches & history > Automated workflows**, use **Prepare extraction plan**
and **Choose discovery settings** to set up the two steps. Return to Automated
workflows, refresh plans and select the intended extraction. Check the displayed
discovery settings, then **Save combined workflow**. The saved plan freezes those
settings; later edits affect only newly saved workflows.

Review the saved extraction and discovery job counts, then **Run / resume
workflow**. Both steps run in the background. **Pause** stops at a checkpoint and
retains the original MT5 request. A bounded observation timeout shows Waiting;
Run resumes that same attempt. **Open discovery jobs** opens the linked results.

Every extraction must complete before discovery runs. Failed/cancelled requests
remain in the family and require explicit replanning to change scope. Discovery
job failures remain visible too. Budget errors cannot submit native requests.
Reserve final data before research: this workflow uses only the permitted research
prefix and cannot freeze or open final validation. It does not automatically rank
winners or make repeated searches statistically independent.

## Run parameter extractions without terminal commands

Open **Batches & history > MT5 parameter extractions**. Choose a completed
configured reference snapshot, then load a parameter plan saved in **Indicators**
or import its JSON. Check the terminal folder, symbols, timeframes and historical
dates. Confirm buffer roles and timing remain valid across the chosen parameters;
this requires knowledge of the indicator. Set a job budget and **Register
extraction plan**, then review the saved requests before **Run / resume**.

Prepare the research worker in **Data & MT5** first. **Stop observing** leaves
the native request intact; **Run / resume** watches the same request IDs.
**Reuse checked retained exact snapshots** is optional and uses old data rather
than fetching a fresh broker snapshot. Errors remain visible in the saved plan.

Use **Send all completed snapshots to discovery** to populate the discovery batch
inputs. Review that batch and plan it separately. Reserve any final validation
period before displaying or analysing its data.

## Compare feature and signal variants in a batch

In **Batches & history > Discovery batches**, expand **Optional feature / signal
variants**. Enter an approved feature expression and long/short conditions, choose
state/event and conflict behavior, then **Add variant**. `BUFFER` means the buffer
currently being iterated; named buffers from the same configuration may also be
used. For example, feature `change(BUFFER,1)`, long `BUFFER > 0`, short `BUFFER < 0`
uses the familiar positive/negative rule; it is not an indicator-specific claim.

Each variant multiplies dataset x buffer x horizon x target x neutral jobs.
Increase the budget explicitly if appropriate. With no variants, the existing
buffer-availability analysis runs. The saved plan stores concrete causal feature
and signal definitions for every job. Traces are cached across compatible jobs
and retained as `traces.parquet` alongside each completed summary/target artifact.
Planning rejects future lags and unsupported expressions; no arbitrary Python is
executed. All results remain descriptive discovery screening.

## Reopen a saved walk-forward run

Under **Reliability > Walk-forward**, choose **Open saved run** and select a
completed export folder containing `COMPLETE` and `walk-forward.json`. The app
checks all members, fold coverage, input chronology, numeric replay and current
final-period protection before displaying the saved results. No estimator is fit.

The settings panel describes the saved run and becomes read-only. Saved plot
choices and table search are restored; global active input and horizon controls
remain unchanged. Load a dataset to start a new analysis. Reopening does not make
an old period fresh, and archived values cannot bypass a current final lock.
Failed imports retain the previous successful view. Full library/project import
and automatic refit/resume of a saved research plan are separate later work.

## Run a saved-data discovery batch

Reserve any final period before adding its source: unreserved research loads are
conservatively recorded as inspected. Open **Batches & history > Discovery batches**. Add completed dataset folders,
set the global horizon list, choose target/neutral axes, discovery fraction and
job budget, then **Register discovery plan**. All buffers are included. Review the saved job
list before **Run / resume selected batch**. Work uses only the chosen discovery
prefix, with labels ending inside it; this pilot does not submit MT5 extractions.

**Pause** stops at a calculation checkpoint. Select the same saved batch and
**Run / resume** to continue. Completed work is retained; failed jobs keep their
error and are not silently retried. Replan explicitly for changed input/settings.
Click a completed/cached job to open its checked summary. Duplicate requests stay
in the plan and may reuse verified results. Cached data do not establish freshness
or statistical significance; all batches here are descriptive discovery screening.

## Plan a meaningful effect

After calculating reliability, open **Effect planning** in its result tabs. Choose
one metric and read its units, then enter a positive hypothetical practical-effect
magnitude. Set target power and planning alpha; confidence level remains a separate
interval setting. A zero value means no practical threshold has been entered.

The view shows approximate minimum detectable effect, hypothetical power at your
chosen effect, and a full-timeline size multiplier. It uses stored HAC uncertainty,
not an independent count of signal rows or the observed effect as the alternative.
Default Bonferroni planning retains the original planned-family size, including
unavailable tests. It is a proxy, not BY/BH/Holm power inversion. Unsupported
metrics and frozen-family diagnostics show N/A with a reason.

The calculation assumes a stable sampling rate, missingness, conditional support,
long-run covariance and estimator behavior. It cannot guarantee the proposed
sample size will meet lag/block/support requirements. After-final thresholds are
exploratory and cannot alter the frozen test or make data fresh. Exports retain
`effect-planning.csv` and its assumptions separately from the source result.

## Lock a static model family

In **Reliability > Locked final validation**, reserve an unopened native bundle
first. Choose **Static logistic models** at the top of the setup page. Expand
**Model finalist settings**, choose normalization, buffer(s) and model settings,
then **Add model finalist** for each variant (maximum 16). Shared horizon,
target-neutral and uncertainty settings apply to the whole frozen family.
The static increment supports close-to-close targets and native buffers from the
reserved configuration. Custom expressions and updating model schedules remain
later work. Models train only on purged discovery rows; validation may guide
selection before freezing. No final-period refitting occurs.

**Freeze** stores every finalist and both Brier/log-loss primary tests per horizon.
Frozen controls show the first model; the definitions/status tab retains every
model's exact settings and fitted state. **Open final holdout once** permanently
consumes the final period, including failure/cancellation. The **Model final
result** page provides intervals, exclusions and block sensitivity; export retains
all forecasts, matrices, loss grids and draws. **Open saved result** reads the
checksummed result without reevaluation. These scoring effects are not returns
or evidence of economic usefulness; fresh market acceptance remains unverified.

## Start here

Double-click `Open_Indicator_Lab.pyw` in the repository root. Use the left sidebar
for navigation. **Data & MT5** offers **Connect to MT5**, **Open saved dataset**,
and **Try synthetic sample**. The sample requires no terminal connection and is
clearly labeled synthetic.

After opening data, click **Define signals**. Choose a rule template and **Use
template**, review its conditions, then **Compute preview**. **View direction
research** leads to the direction screen; press **Calculate direction and probability**.
Templates explicitly replace feature/rules using the first buffer; they do not
calculate automatically. Their positive/negative and rising/falling definitions
are conveniences, not indicator-specific research recommendations.

Advanced settings expand in place and keep their values when collapsed. Dataset
provenance and alignment are under **Dataset details**; retained jobs and worker
setup are under expandable sections on **Data & MT5**. **Data preview** shows the
first 500 rows with source-clock dates, rounded display numbers and raw-value
tooltips; analysis and exports retain full precision. Ctrl+O opens a dataset;
Ctrl+Enter applies the horizon list. The original long workspace names in this
guide correspond to the short sidebar labels (for example **Reliability**).

## Forecast-loss uncertainty

After **Reliability > Walk-forward > Run walk-forward**, open **Loss uncertainty**.
Choose confidence and advanced dependence/correction settings, then calculate.
Positive Brier/log-loss improvement means lower model loss than the matched
past-training frequency baseline. These are scoring quantities, not returns.
Review interval methods, unavailable reasons and block-length sensitivity; export
retains forecast replay matrices and all chronological loss masks/draws.
This exploratory inference conditions on the fitted forecasts; it does not refit
models during resampling or control repeated adaptive model searches.

## Run walk-forward forecasts

1. Load a dataset or the safe research prefix of a reserved plan. Open
   **Statistical Reliability & Validation > Walk-forward**.
2. Select the buffer, last computed feature, or all buffers of this configuration.
   Choose normalization, expanding/rolling mode, initial history, test chunk size,
   rolling training length if needed, minimum eligible training and embargo.
3. Set binary/three-way direction, neutral threshold and model settings, then
   **Run walk-forward**. The parent horizon list supplies the requested horizons.
   Each fold is registered before fitting; progress/cancellation remains available.
4. Review aggregate matched scores, fold metrics, boundaries/support/failure reasons
   and stability. The available-baseline reference is distinct from the matched
   baseline when a model cannot fit. Forecasts with pending outcomes stay unscored.
5. The plots switch among ROC/calibration/probabilities/confusion, fold scores and
   improvements, cumulative loss improvement, coverage and training/test windows.
   **Export** retains all rows, per-fold input order/scalers/coefficients and replay
   matrices; tables display the first 1,000 search matches without dropping exports.

Scoring losses and their cumulative differences are not trading returns/equity.
Changing controls does not rewrite retained results. Repeated walk-forward previews
can be used for selection and are not an independent final holdout. Locked fitted-
model plans and dedicated forecast-loss calibration remain under development.

## Reserve and evaluate a final period once

1. Open **Statistical Reliability & Validation > Locked final validation** before
   opening the proposed final history elsewhere in the app. Choose the native
   bundle; this step displays identity/dates without prices or indicator values.
2. Set source-clock discovery, validation and research ends. Confirm no prior
   outside inspection, then **Reserve final period and open safe prefix**. Existing
   exposure cannot be overridden by the checkbox. Already inspected Waddah history
   cannot become fresh; use genuinely uninspected data for an independent test.
3. Develop fixed features/rules using the safe prefix. Pin/include the finalists in
   **Comparison**, then **Add included pinned Comparison selections** in the plan.
   The current locked increment requires matching native coverage in one cohort.
4. Choose horizons, target/neutral policy, primary HAC metrics, confidence, alpha,
   correction, support, lags, block sizes, replicates and seed. **Freeze**. These
   definitions cannot change for this final period; saved controls show the frozen
   values on reopening.
5. **Open final holdout once** confirms permanent consumption, including errors or
   cancellation. All frozen tests run together. **Open saved result** reads the
   completed result without running the test again; **Export** retains full numeric
   samples, draws, inputs and definitions.

**Declare consumed / release** permits later exploration while permanently recording
consumption; future independent validation needs fresh data. An interrupted opening
may still have an active worker and remains consumed. Automatic exact-plan crash
recovery is not implemented yet. Keep the research-lock database with your backups.
External inspection and source/market aliases cannot be certified by software.
Discovery/validation preview fitting controls are separate; frozen fitted-model
walk-forward support remains future work. Synthetic demos make no market claim.

## Estimate uncertainty

Open **Statistical Reliability & Validation** for a loaded dataset and optional
last computed feature/rules. Choose nominal confidence separately from alpha,
minimum support, HAC lags, block lengths (for example `10,20,40`), replicates and
seed, then calculate. Results include all methods and N/A reasons. The chart
switches between intervals, block sensitivity and replicate distributions.

For matched comparisons, calculate in **Comparison**, then open its **Uncertainty**
workspace. Scope, conditions, neutral policy and reference come from the last
completed comparison; editing comparison settings does not change retained results.
Click **Calculate comparison uncertainty**. Conditional gaps and paired forecasts
have distinct sample counts. Export there alone, or use **Export comparison** to
include matching uncertainty and full portable inputs.

These intervals are approximate exploratory results. Dependent synthetic studies
show finite-sample undercoverage; neither confidence nor adjusted p is a probability
that an indicator will work. The separate locked final workflow below protects
one native fixed-feature/rule family; walk-forward previews are available above. Empty, sparse
and degenerate cases retain reasons instead of a pass score.

If Windows reports a Python application error, dismiss it with **OK**, then reopen
the root launcher. Each launch now keeps a diagnostic log in `artifacts/runtime`:
runtime details, uncaught Python exceptions and native fault tracebacks when Python
can capture them. Note the action that triggered the error. A clean restart does
not establish that an intermittent native crash is fixed.

Double-click **Open_Indicator_Lab.pyw** in the repository root. In **MT5 & Data**:

1. Select terminal64.exe and click **Connect**.
2. Select saved settings and their buffer profile (for the tested pilot,
   **Waddah fast 10** / **Waddah explicit source-backed buffers**).
3. Choose symbol/timeframe, last closed bars or calendar dates, and warm-up.
4. Click **Extract and open results**. The result loads automatically; continue
   in **Features & Signals** for rules and previews.

If the worker needs preparation, select the existing lab chart and click
**Prepare worker**. This uses the guarded helper and preserves terminal permissions.
It currently requires this project in the selected terminal's Shared Projects
folder. Retained jobs below the controls support open/observe, cancellation and
explicit retry. Observe a timed-out job rather than submitting it again.
Calendar dates use the terminal/source clock; UTC mapping remains unverified.
Later statistical/comparison/profitability tabs remain unfinished. The CLI below
is optional for the GUI paths described above.

## Open the verified real dataset

In **Returns & Relationships**, choose the selected buffer or last computed
feature, a normalization method and an explicit discovery-prefix percentage.
Choose binning and sample scope, then **Calculate relationships**. Fitted ranges,
categories and bin boundaries use only discovery values. Post-discovery preview
is exploratory, not a locked final holdout. Rolling transforms use known past/
current values; undefined denominators follow the selected missing/zero policy.
The plot controls select horizon, plot and bin; the toolbar provides pan/zoom/save.
Exports retain all paired rows, fitted settings, source schema and the current plot.
ATR scaling applies only to features; future returns remain simple percentages.

Open **Forecast validation** in this tab, choose binary or three-way direction,
then **Train and validate**. It uses the discovery prefix and normalization above;
chart sample scope/binning do not change the model split. Labels ending after
training are purged; an optional embargo delays validation by actual bars.
Use the current feature or all buffers of this configuration. One-hot models use
all fitted category columns. Scores and four plot views compare later predictions
with class frequencies from the same eligible training rows. Empty classes and
nonconverged/invalid fits show N/A with reasons. Export includes full numeric input/
prediction grids and coefficients. This repeatable preview is exploratory; it does
not reserve a final holdout or establish statistical significance/profitability.

For research results, compute rules in **Features & Signals**, then open
**Direction & Probability**. Select close-to-close or future candle-body direction,
the neutral percentage threshold and three-way/binary policy, then calculate.
The table/chart compares signal groups to a baseline on the same eligible dates.
Export saves the full target values, table, exact settings and chart. Probabilities
are fractions; lift is percentage points. These are descriptive results without
confidence intervals or significance tests yet. Monthly MN1 selection is available
in MT5 & Data and counts actual closed bars rather than fixed 30-day intervals.

In **Horizons & Regimes**, select the buffer or last computed rules, discovery
prefix and scope. Trend uses trailing price efficiency; volatility uses trailing
one-bar percentage-return population std. Windows require all observations;
thresholds fit only discovery. Sessions accept `Name=HH:MM-HH:MM`, separated by
semicolons; these are source-clock decision times with no inferred timezone/DST.
Overnight/overlapping windows and dates outside the declared sessions are retained.
Choose a within-regime or all-eligible baseline, then calculate. Filter the table
by regime/condition/category; use **Plots** for heatmaps, forward outcomes, rolling
stability and regime traces. Rolling effects appear only after outcome endpoints
close. Export saves all slices, inputs, complete grids, definitions and plot.
**Experiments & History > Research preview attempts** retains each attempt and
all slices, including empty/failed/cancelled cases. It is not the full batch queue.

In **Comparison > Selections & settings**, pin the current buffer, last successful
feature, or last successful rules and condition. Open another dataset and pin more;
the previous selections keep their definitions. **Add extraction bundle** adds a
buffer independently. Include 2-16 selections, pin a reference within each market,
set source-clock scope/dates and ranking metric/support/window, then compare.
Results show each selection's own sample and the common available dates within
each feed/symbol/timeframe/clock. Different markets stay separate; conflicting
shared OHLC is reported and excluded from common samples. Conditional means can
use different event dates. Paired accuracy/event differences require simultaneous
usable actions and honor declared conflict priorities; neutral/unresolved actions
abstain. Rank windows use only labels realized by their displayed time. No costs
or executable equity are inferred. Tables filter/sort; **Plots** includes ten
views and navigation. Export retains all inputs, definitions, rows and plots.
Restart the root launcher after source updates to load the new tab implementation.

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
.\scripts\reload-worker.ps1 -Chart 'EURUSD_o,M5'
~~~

The host chart can be M5 while the request explicitly extracts H1.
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

## Start indicator research without importing a configuration file

1. Connect the intended MT5 instance in **Data & MT5**. Select the market,
   timeframe, historical range and warm-up. Prepare the existing lab worker if
   needed.
2. Open **Indicators**, search for the installed indicator and click
   **Start research** (or double-click the indicator). Existing configurations
   can be reused. For a new indicator the app automatically attempts to read
   its ordered typed default inputs through the native worker, trying outputs
   0–3 only after definitive buffer-read failures. A timeout retains the
   original job; it never triggers another submission.
3. Review the retrieved values, keep defaults or edit values, then **Save and
   continue**. The app creates metadata from the observed types and defaults;
   it first reuses an unambiguous known named schema, then automatically
   checks bundled profiles bound to the exact EX5 hash and path. If a
   neighboring MQ5 source is available, all ordered types and defaults must
   match native observations before displaying its labels. Adjacent source
   labels are identified as source-derived, not verified build provenance.
   Unknown input names remain numbered and are explicitly identified as
   unavailable; enum labels and bounds are not invented. Manual input definitions and specialized tools are optional
   advanced recovery features, not part of the ordinary workflow.
4. In Data & MT5, choose the history and click **Start research**. If no output
   profile is saved, the guided output dialog inherits the exact selected
   market/configuration and resolves the historical range automatically.
   **Find readable outputs** probes indices 0–3; extra candidate indices and
   timing/sentinel controls are in Advanced. Click a readable row to preview
   it against price. Readability is not evidence of meaning or causal timing.
5. Check the desired readable outputs and confirm their roles, missing-value
   conventions, shifts and delays. **Save outputs and continue** retains the
   profile and automatically continues the explicitly requested research
   extraction with the same resolved historical range. The separate
   **Find / preview outputs** action saves settings without starting research.
   Use the subsequent research tabs and existing holdout safeguards.

No user-supplied configuration files or manual input schema are required for
supported indicators. Optional imports/exports remain available. Internally,
the existing checksummed MT5 bridge and local library continue to store
requests and settings. The bounded discovery search cannot establish an
EX5's total buffer count, human-readable parameter names or timing semantics.
Indicators that cannot provide a readable sample or require unusual
initialization may need a specialized adapter. All new native paths require
real-terminal acceptance; offline Qt and mocked tests do not establish it.
Do not use previewed history as untouched validation data.

## Browse the indicator library

Open **Indicator Library & Configurations**, choose the intended terminal's
MQL5/Indicators folder and press **Refresh library**. Search by name or path.
The tree keeps same-named files in separate folders; hover for their complete
relative paths and hashes. Your favourite/enabled checkboxes persist across
refreshes and application restarts. Scan cancellation retains the prior inventory.

The current terminal has four Waddah copies with two hashes. The tested version
is under Shared Projects/ForexPredictor, hash starting eb8f5374. Discovery does
not execute files, and the library currently labels capability Unprobed.
Enabled is currently a saved library preference/filter; legacy explicit-path
CLI extraction remains separate until the configuration/job integration slice.
See [library details and CLI commands](PHASE_2_LIBRARY.md).

## Configure and extract multiple buffers

Select the exact indicator file in the Library tree and press **Configure
selected**. For the verified ForexPredictor Waddah build, load
examples/profiles/waddah_attar_explosion.default.json with **Load input profile**.
Other files need matching manual metadata, a preset, or a validated extraction
bundle; the editor does not guess names or enum meanings. Edit values, choose an
alias and **Save / clone settings**. Reset restores the loaded values. A separate
alias keeps multiple settings; earlier configurations remain available by ID.

The live test saved Waddah defaults and Waddah fast 10 (Fast_MA=10,
BBDeviation=2.5, Sensetive=100). To request all three usable buffers:

~~~powershell
$job = & $labPython -m indicator_lab enqueue --terminal-data $terminalData --symbol EURUSD_o --timeframe H1 --start 1794304800 --stop 1796792400 --configuration 'Waddah fast 10' --buffers 0 1 2 --warmup 100 | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Configured submission failed; inspect the error.' }
& $labPython -m indicator_lab wait --terminal-data $terminalData --job $job.job_id
if ($LASTEXITCODE -ne 0) { throw 'Configured extraction failed; inspect status.' }
& $labPython -m indicator_lab gui --bundle $job.location
~~~

Use the global **Buffer** selector to inspect a selected buffer's returns and
eligibility. The raw Data table contains all extracted buffers. A configured
selection must use the current enabled library definition and matching EX5 hash.
An unusable selected buffer fails the entire job, rather than returning a partial
set. Buffer probing, declared shifts/lags, input metadata and external timeframe
alignment are available below; handle-valued source dependencies remain under development.

Preset CLI equivalents:

~~~powershell
& $labPython -m indicator_lab configuration list
& $labPython -m indicator_lab configuration export 'Waddah fast 10' --output artifacts/waddah-fast10-preset.json
& $labPython -m indicator_lab configuration import artifacts/waddah-fast10-preset.json --alias 'Waddah fast10 copy'
& $labPython -m indicator_lab analyze $job.location --buffer-column buffer_2 --horizons 1 2 3 5 10 --output artifacts/my-configured-analysis
~~~

Choose a new export/analysis output path on repeat runs. Presets bind to a
specific inventoried path/hash/scope; another terminal needs explicit rebinding,
not an automatic substitution. See [configured validation](PHASE_2_CONFIGURATIONS.md).

## Legacy default-input custom extraction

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
This legacy command uses source defaults. Use saved configurations above for
edited inputs/multiple buffers. The wizard below observes explicit candidate
indices within a bounded budget; it never infers an exact count or semantic role.

## Waddah Attar Explosion test indicator

The selected source-default configuration has three usable buffers: 0 is the
negative Bollinger width, 1 is the negative MACD-change magnitude, and 2 is the
color index (1/Lime positive change, 2/Magenta negative change). Buffer 3 is
unwritten and is excluded. Negative numeric values do not mean a short signal.
See [the verified profile and results](WADDAH_PILOT_VALIDATION.md).

To inspect the retained 500-row H1 histogram bundle offline, using the variables
from the first example:

~~~powershell
$waddahBundle = Join-Path $terminalData 'MQL5\Files\IndicatorLab\v1\jobs\7a2e0884c7164dc7b88bd1e2129dd356'
& $labPython -m indicator_lab gui --bundle $waddahBundle
~~~

To request the same tested source-clock range again, with MT5 open:

~~~powershell
.\scripts\reload-worker.ps1 -Chart 'EURUSD_o,M5'
$waddahPath = 'Shared Projects\ForexPredictor\MT4-5-IndicatorCollection\MT5-Indicators\waddah_attar_explosion'
$job = & $labPython -m indicator_lab enqueue --terminal-data $terminalData --symbol EURUSD_o --timeframe H1 --start 1794304800 --stop 1796792400 --custom $waddahPath --buffer 1 --warmup 100 | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Waddah submission failed; inspect the error.' }
& $labPython -m indicator_lab wait --terminal-data $terminalData --job $job.job_id
if ($LASTEXITCODE -ne 0) { throw 'Waddah extraction failed; inspect status.' }
& $labPython -m indicator_lab gui --bundle $job.location
~~~

Use the actual existing worker chart caption if it changes. The worker host
chart may be M5 while the requested data is H1. Use --buffer 0 or --buffer 2
for the other verified buffers; this pilot extracts one buffer per job.
That command uses the legacy single-buffer path. Saved typed configurations and
combined multi-buffer rules are now available through the workflow below.
The GUI preserves raw numeric zeros; the dedicated offline validator records
the source-specific plot-empty exclusion only in its derived analysis.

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

## Configure buffers and build your own rules

Open **Indicator Library & Configurations**, choose the actual terminal's
MQL5/Indicators directory, and refresh. Search for Waddah and select its exact
path. **Configure selected** loads matching source-backed input metadata, a
preset or a validated bundle. Edit inputs and save a configuration alias before
opening **Buffer wizard**. A scan alone does not establish indicator compatibility.

In Buffer wizard, choose that saved configuration, exact broker symbol and
timeframe. A loaded dataset supplies its range; currently start/stop are inclusive
source-clock integers. Set the candidate indices and explicit budgets, then probe.
Jobs run sequentially. Review failures and raw diagnostics; do not infer an exact
buffer count or color meaning. Check the desired indices explicitly, or add a
manual index. Set names, roles and custom sentinels yourself and save a profile.
Click a readable row to preview its raw values. The declared-policy checkbox
previews sentinel exclusions and availability delay while preserving raw data.
Bridge 0.14 supports explicitly declared per-buffer plot shifts and publication
lags. Reload the current worker before using nonzero offsets. Plot shift is the
indicator's display displacement, compensated by native copying; publication lag
is an additional delay measured in actual source bars. The first lag rows remain
unknown. A probe made with a different shift declaration cannot be reinterpreted
silently: extract with the correct metadata for a compensated preview. Current
candidate probes assume zero shift. External timeframe alignment is described
below; hidden/source-handle dependencies remain open.

**Extract selection** requests all checked buffers together and loads the
validated result into the main window when complete. **Cancel active work**
requests cooperative cancellation. If observation times out, **Observe retained
extraction** or **Resume same probe observation** watches the original job. A
timeout never means a new job should be submitted automatically. Failed jobs and
reports remain available for diagnosis; a fresh probe is an explicit new run.

Open **Features & Signals**. Choose a safe feature expression and define long
and short conditions with nested visual AND/OR/NOT groups, or use the restricted
expression tab. Examples include change(buffer_0,1), cross_above(buffer_0,0),
rolling_mean(buffer_0,20) and persistence(buffer_0>0,3). Numeric expressions must
be compared explicitly when used as boolean rules. Negative lags, target/future
fields, arbitrary functions and references to other indicators are rejected.

Choose **state** for every true occurrence or **event** for a known false-to-true
transition. The default conflict policy flags simultaneous long/short as ambiguous
and produces no action. Unknown inputs remain unknown, including the first event
row; warm-up rows remain visible but have no eligible action.

Click **Compute preview**. Inspect the feature, rules, actions or any intermediate
trace. Wheel zooms, dragging or arrow keys pans, Home/End moves to the edges, and
clicking a bar shows its exact values. Price and feature have separate scales.
The table displays the first 500 rows; chart inspection and export include all
rows. Save an alias for the schemas or import matching schemas later. Exports
contain schemas.json, traces.parquet, summary.json, preview.png and a checksummed
COMPLETE marker. Choose a new output directory. Changing rules marks the preview
stale; exports retain the last successful computed schemas until recomputation.

The saved local alias **Waddah fast 10** has Fast_MA=10, BBDeviation=2.5 and
Sensetive=100. It is an explicit test setting, not a recommended trading setup.
For a reproducible CLI demonstration on a three-buffer bundle:

~~~powershell
& $labPython -m indicator_lab signals $threeBufferBundle --feature 'abs(buffer_1)/abs(buffer_0)' --long 'buffer_2==1 and buffer_1<buffer_0' --short 'buffer_2==2 and buffer_1<buffer_0' --mode event --output artifacts/my-signals-01
& $labPython -m indicator_lab signals $threeBufferBundle --schema artifacts/my-signals-01/schemas.json --output artifacts/my-signals-reproduced-01
~~~

Set $threeBufferBundle to a completed three-buffer extraction directory. The
CLI export contains exact values/schemas/checksums; the GUI additionally exports
the plot. These are causal rule previews. Probability inference, statistical
validation, profitability and packaged-release acceptance are later milestones.
See [actual probe and rule evidence](PHASE_2_SIGNALS_AND_PROBES.md).

For delayed buffers, the global context shows the declared shift and analysis
lag. Data remains raw; Returns and Features & Signals use observations available
at the displayed decision row. The inspector/export retains delayed source and
availability timestamps. A plot shift or publication lag must come from explicit
indicator metadata; successful extraction does not establish that an arbitrary
EX5's hidden dependencies are causal. See [verified timing behavior](PHASE_2_TIMING.md).

## Use a higher-timeframe indicator on another price timeline

Obtain two completed extraction bundles from the same feed and exact broker
symbol: a target price timeline (for example H1) and a configured indicator source
(for example H4). Use the buffer wizard's timeframe field to request the source.
Include sufficient earlier source bars for warm-up and any publication lag.
Request the source through the target range's end if you want to hold its most
recent closed value during a still-forming source interval. A legacy default-input
price bundle is acceptable; the indicator source must use saved typed settings.

Click **Align timeframes...** in the main window. Select the target price bundle,
configured source bundle and a new output directory. Choose either holding the
last fully closed observation or using only decisions at source publication.
Optionally limit publication age in source-clock seconds. Choose whether target
rows after source coverage end remain missing or cause an error. Create the
alignment; the application verifies and saves it, then loads it into the usual
tabs. Native inputs remain inside the saved artifact. Existing outputs cannot
be overwritten. Cancel is cooperative and preserves both input datasets.

The target input contributes prices only; its own indicator is discarded. The
source may supply multiple buffers of one configuration. A new missing source
value stays missing, source/target warm-up remains excluded, and publication lags
count source bars before mapping. Later feature windows count target rows.
The context labels source/target timeframes; individual bars show source close,
availability, publication age and exclusion status. On an aligned dataset the
Data tab contains mapped values; the original extractions remain in inputs/price
and inputs/indicator. No cross-indicator combination or future HTF close is used.

Equivalent CLI commands, using paths to your two completed native extractions:

~~~powershell
& $labPython -m indicator_lab align --price-bundle $h1Prices --indicator-bundle $h4Indicator --holding last_closed --output artifacts/my-h4-on-h1-01
& $labPython -m indicator_lab gui --bundle artifacts/my-h4-on-h1-01
& $labPython -m indicator_lab import artifacts/my-h4-on-h1-01 --store data
~~~

Set $h1Prices and $h4Indicator to the actual input directories. Add
--holding at_close_only or --max-age-seconds 3600 for those explicit policies.
Timestamps stay in the shared source clock; UTC/DST mapping remains unverified.
Repeated held states do not become independent trials. Statistical reliability
and simulation remain later milestones. See [verified MTF results](PHASE_2_MTF.md).

## Named choices, defaults and parameter plans

In **Configure selected**, load a matching input profile, metadata JSON or a
validated input bundle. **Edit metadata...** declares ordered names/types,
labels, enum choices, semantic bounds, units and default origin; it can also
start from an empty declaration when no schema is known. Nothing is guessed
from an EX5 filename. Use source information or returned inputs to declare the
correct order/layout. Save or export metadata to keep it. Loading metadata
preserves current values. Named choices show their underlying typed values.

**Reset loaded values** restores the last loaded settings. **Reset declared
defaults** uses the metadata's defaults and states their origin. Manual defaults
are declarations; they are not automatically discovered factory truth. The
supplied source-backed examples and Waddah default preset have separate native
verification. Preset exports still use configuration schema 1; metadata and
parameter plans have their own reproducible exports.

The five examples are under examples/profiles/families. Compile ReferenceProfiles
if necessary, refresh Navigator and select its exact EX5 in the Library. Load
one template and save it to install its settings, buffer and feature/rule aliases.
Then extract with Buffer wizard and load the matching rule aliases in Features
& Signals. The families are MA, zero-centred oscillator, crossover, colour index
and bands. They are illustrative source-available presets, not trading advice.
A changed binary hash requires explicit regeneration/verification; old templates
are not silently rebound. Changed settings do not automatically inherit another
family's buffer/rule meaning.

Click **Parameter lists/ranges...** for the current configuration and metadata.
Check inputs to vary, choose an explicit JSON value list or numeric start/stop/
step, and set a configuration budget. Unchecked inputs stay fixed. Estimate the
whole Cartesian product before saving/exporting. Only the first five settings
are previewed; the total count includes every combination. Oversized plans can
be reviewed but cannot expand beyond their budget. This dialog submits no MT5
jobs. Full batch execution and experiment auditing remain Phase 5 work.

For example Fast_MA [10,20], BBDeviation 2.0..3.0 by 0.5 and Sensetive [100,150]
produce 12 settings. Ranges include only reached values inside their inclusive
bounds; descending numeric steps are supported. Booleans/strings use lists.
Float32-rounded duplicates are rejected explicitly. Save a plan alias or export
the plan JSON; it includes base settings and the metadata snapshot.

~~~powershell
& $labPython -m indicator_lab plan-parameters artifacts/my-plan.json --output artifacts/my-plan-review-01
~~~

Use a new output directory. This writes the validated plan, estimate, up to five
preview configurations and completion checksums; it does not enqueue jobs.
See [actual parameter/profile results](PHASE_2_PARAMETER_PROFILES.md).

## Calculation sources

Use **Calculation sources...** in the configuration editor only when source or
documentation establishes that the selected custom indicator uses short
OnCalculate and accepts an extra Apply to input. MT5 cannot discover this
capability. This changes how the selected indicator is calculated; feature/rule
analysis still uses only its root buffers.

Choose built-in SMA of close and its period, or a saved configuration as source.
For short OnCalculate, Apply to is the final extra integer input. If your loaded
schema already includes it (as ReferenceSource's returned defaults do), clear
**Append the extra Apply to input** and select that existing position. Otherwise
explicitly append it. Click **Replace dependencies with this source** to prepare
the graph, then **Validate and apply graph**. This explicitly replaces any previous
source graph for the root. Save a new alias or export the whole preset.

Advanced JSON permits editing all node inputs and links within bounded graph
validation. Sources must precede consumers and all feed the root. Never enter
runtime handle numbers: a link uses a source node index and an int-zero input
placeholder. Use only native buffer 0 and unshifted, closed data on the same
symbol/timeframe. Cross-grid/delayed sources and other buffers require adapters.
Ordinary custom integer inputs cannot accept EA-local handles.

For the supplied ReferenceSource, ordered inputs are Scale, Offset and Apply to
(position 2). The native example Source SMA 3 uses period 3, Scale 2 and Offset 1;
its output is 2*SMA(close,3)+1. This is a calculation fixture, not a trading rule.
The editor locks the scalar table for graph presets so Save/clone/export cannot
discard dependencies. Edit values through Calculation sources instead. Scalar
metadata/default reset and parameter axes do not replace graphs implicitly;
graph parameter axes remain pending.

Extract through the existing Buffer wizard or CLI saved-configuration path.
Every custom node must remain enabled/current in the selected terminal library.
Worker 0.15 is required. Failed signatures/readiness remain explicit failed jobs;
there is no automatic source fallback. Features & Signals receives only the
root's buffer columns. See [actual checks and limits](PHASE_2_SOURCES.md).
