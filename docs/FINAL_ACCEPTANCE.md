# Final acceptance — restricted scope

These checks do not certify a trading strategy or change primary inference,
source-clock flags, or exposure protection.

## Windows portable package

Build the Windows ZIP and SHA-256 sidecar from the final integrated commit and
retain the portable workflow and local verification evidence. The user waived
the previously requested independent clean-Windows manual test. That test was
not performed; the separate hosted-runner smoke check is not a manual acceptance
result. The package is unsigned.

The previous runtime was CPython 3.10.0, whose series reached upstream end of
life on 2026-10-01 (https://peps.python.org/pep-0619/). The package workflow now
uses the separately published python-build-standalone CPython 3.12.16 Windows
runtime, downloaded from release 20261208 and verified against SHA-256
`a5cba4b190026e24b39c7c86393158f3efb13650ae082620470fdc8cdab7bd74`.
Dependency versions are unchanged. A local package passed isolated startup and
synthetic analysis under a standard user, and a Windows Qt window opened and
closed. The relocated b0b0d88 candidate's Python 3.12.16 runtime connected
read-only to the running MT5 build 6380, discovered 380 symbols including
EURUSD_o, and compiled its packaged worker with MetaEditor build 6380 into an
isolated scratch MQL5 tree (zero errors and warnings). The retained probe and
sanitized results are in `docs/evidence/portable-native-mt5-20261212/`. The same
candidate's packaged DataPage, with a preselected terminal and blank chart
field, automatically selected EURUSD_o,M5 and prepared its research worker on
the running terminal. A two-bar bridge 0.16 readiness job passed; the original
worker was restored and passed its own two-bar readiness job. The retained
evidence is in `docs/evidence/portable-worker-live-20261212/`. This did not
exercise a human Connect or Prepare click. The runtime archive checksum
establishes integrity relative to the pinned release, not independent code signing.
A relocated candidate passed startup and synthetic analysis in a short standard-user
path containing spaces. A second relocation under a deeply nested project path
failed when Windows could not load a PyArrow DLL because the path was too long.
Install in a short user-writable path; this failure is not a clean-machine pass.

## Statistical calibration

Retain the independent synthetic calibration workflow plan, frozen cutoff and
all evaluation trials. The calibration command exits unsuccessfully if either
declared synthetic gate fails, after writing the complete report. Review empirical
false rejection, Monte Carlo uncertainty,
unavailable cells and failure criteria. Never tune on evaluation trials; use a
new independently seeded evaluation if the procedure changes. Compare stationary
and variance-break cases; fitted-model/refit and other market regimes remain
outside the demonstrated calibration. No nominal confidence or profitability
guarantee follows from this evidence. PR 45 is an exploratory sensitivity option
only. The retained CI artifact for run 48730979777 was checked against its
GitHub SHA-256 and all seven COMPLETE member hashes. Its independent evaluation
reports stationary 2/200 (97.5% one-sided upper bound 0.035655) and variance
break 5/200 (upper bound 0.057375), with no unavailable evaluation trials.
The ordinary normal cutoff has 61/200 and 39/200 composite failures respectively.
These are family failure rates, not individual interval coverage. For an
illustrative predeclared paired-accuracy cell at horizon 5, HAC lag 12 and block
length 10, all 200 evaluation intervals were available. Under the stationary
null, ordinary paired-t, HAC and moving-block rejection counts were 20/200,
12/200 and 14/200; their pointwise Wilson 95% Monte Carlo intervals were
[0.0657, 0.1494], [0.0347, 0.1019] and [0.0422, 0.1141]. Under the
variance-break null, counts were 31/200, 20/200 and 21/200, with intervals
[0.1114, 0.2116], [0.0657, 0.1494] and [0.0697, 0.1552]. These are
illustrative pointwise summaries, not simultaneous bounds or universal coverage.
The independent evaluation uses a cutoff frozen from separate calibration streams. This does not
establish moving-block bootstrap coverage, sparse conditional signals, fitted-model
or refitting uncertainty, or general market validity. Existing finite-sample and
multiple-selection limits remain open. The ordinary, forecast-loss, comparison
and execution null-study reports now include planned-trial composite failure
rates and Wilson Monte Carlo intervals, counting unavailable trials as failures;
legacy rejection rates are conditional on available intervals. Family reports
also count a trial with any unavailable planned test as a composite failure.
These conservative failure rates are not estimates of unknown rejection outcomes.
Study-level exceptions still stop those scripts; completed studies must be checked
for all planned rows before treating a report as complete.

A separate predeclared stationary diagnostic used 200 evaluation trials, 120
rows, a sparse mask threshold of 2.4, 99 bootstrap replicates, and seed 1549210.
All planned HAC and moving-block cells were unavailable in all 200 trials;
the composite failure rate was 200/200, with pointwise Wilson 95% interval
[0.9812, 1.0]. An independent two-trial plumbing pilot used seed 987210; neither
sample was used to tune a procedure. No fitted-model or market inference follows.
The plan, full trial records, report and checksums are retained in
`docs/evidence/sparse-small-independent-200/`.

A separate predeclared IID diagnostic compares two exchangeable logistic models
fitted on 60 shared training labels and distinct independent Gaussian features.
The 200 evaluation trials use 200 independent test rows, 99 resamples and seed
534021; a separate two-trial plumbing pilot used seed 334021. The data,
frozen-loss resampling and model-refit resampling use separate random streams. The unconditional
expected log-loss difference is zero by symmetry, while its exact conditional
expectation given the fitted models and test features is generally nonzero.
All 800 planned intervals and 19,800 refit draws were available. Frozen-model
paired-t, HAC and moving-block intervals excluded unconditional zero in 44/200,
40/200 and 50/200 trials respectively. Their pointwise Wilson 95% Monte Carlo
intervals were [0.1682, 0.2824], [0.1505, 0.2609] and [0.1951, 0.3143].
An exploratory IID train-and-test refit percentile bootstrap excluded zero in
0/200 [0, 0.0189]. Against the distinct exact conditional target, misses
were 13, 20, 24 and 0 of 200 respectively. These targets differ: the unconditional
null results do not alone invalidate conditional fitted-model intervals. This is
one synthetic IID diagnostic, not validation of refitting methods, selected models,
dependence, overlapping horizons, market coverage or a production method change.
Plans, all trial rows and refit draws, software versions and hashes are retained in
`docs/evidence/fitted-refit-independent-200/`. A prior run discovered a
possible shared random stream; its complete records and source are retained in
`docs/evidence/fitted-refit-preliminary-200/` as superseded preliminary evidence.

A separate predeclared selection diagnostic generated 20 independent Gaussian
null candidates, each with 100 search observations and 100 independent
evaluation observations. In 2,000 independent trials (seed 734021), choosing
the smallest search p-value rejected the global null in 1,245/2,000 trials
(pointwise Wilson 95% interval [0.6010, 0.6435]). Holm correction over the
entire declared search family rejected in 98/2,000 [0.0404, 0.0594]; testing the
selected candidate on the independent evaluation sample rejected in 113/2,000
[0.0472, 0.0675]. All planned trials were available. An independently seeded
two-trial plumbing pilot (seed 334022) did not tune the evaluation. Plans, all
candidate p-values, trial outcomes, software versions and hashes are retained
in `docs/evidence/selection-pilot-2/` and
`docs/evidence/selection-independent-2000/`. This illustrates one IID global
null only; it does not validate repeated holdout reuse, model fitting, dependent
data, or adaptive market research, and does not change production inference.

## Native historical clock

On 2026-12-12, the running terminal identified LiteFinance Global LLC /
LiteFinance-MT5-Demo, build 6380. Read-only EURUSD_o H1 Python API checks for
four bars near the spring and autumn transitions and in February and July
matched bid-tick OHLC exactly. Four bounded worker jobs, each covering two
bars in the same four sampled periods, matched Python timestamps and OHLC;
MA(1) matched the closes and every recorded decision coordinate matched the
following Python bar. The native February dataset was rejected by both FX
entry points because its UTC mapping is unverified. These are sample-level
interface and gate checks, not independent UTC evidence or general indicator-
availability verification. Job IDs, records and hashes are retained in
`docs/evidence/native-clock-litefinance-20261212/`; the bridge was 0.16.
No trading calls were made. Broker-published 2026 spring and autumn notices,
an MT5-demo notice and the general seasonal schedule are linked in that
evidence folder; they do not establish exact transition instants or independently
verify this historical feed.

The user selected the clock shown by MT5 as the research time basis and waived
independent UTC verification as a delivery prerequisite. The worker obtains bar
open coordinates from MT5 CopyRates/CopyTime and writes those source coordinates;
the sampled worker, Python and tick records agree as described above. MetaQuotes
documents CopyTime as bar-opening history and uses CopyRates bar times as chart
coordinates in its ChartTimePriceToXY example. On the active EURUSD_o M5 chart,
the Data Window displayed 2026-12-10 19:20 and OHLC 1.08015, 1.08026, 1.07987,
1.07987. That same bar and all four prices matched both the Python API and a
checksummed two-bar worker extraction. The Data Window was then restored to its
previous hidden state. This is one directly observed candle, not proof covering
all dates. Evidence is `docs/evidence/native-clock-litefinance-20261212/native-display-clock-20261212.json`.
See https://www.mql5.com/en/docs/series/copytime and
https://www.mql5.com/en/docs/chart_operations/charttimepricetoxy.

This decision does not establish a UTC mapping or infer daylight-saving rules
from broker location. `utc_mapping_verified` remains false and FX paths requiring
verified alignment continue to reject the native dataset. Any future UTC
verification requires feed-specific independent evidence and bounded anchors;
ambiguous or uncovered periods must remain rejected. Do not use an already
exposed period as a new holdout.

## Historical charts

The user waived real recovered-workspace inspection and screenshots. The retained
Qt interaction and rendering checks use synthetic fixtures and do not establish
that a particular real workspace has been inspected. Previous rows and Next rows
navigate saved rows in bounded pages of 1,000; the numerical table follows the
selected chart page. The summary chart
uses saved row position, not time. Loading the retained target table is a
separate background verification step. Its chart uses retained endpoint bar-open
coordinates when strictly ordered and unambiguous. It labels an axis UTC only
when the retained source manifest explicitly declares UTC, verified alignment,
and a non-synthetic source; otherwise it labels source-clock seconds or falls
back to row positions. Missing values and endpoints are omitted. Target viewing
rejects files over 256 MiB, tables above 100,000 rows or 3,000,000 cells,
and unsupported non-numeric field types.
Unviewed artifacts are still checksum-verified in bounded chunks instead of
being fully buffered in memory. Displayed target bytes are read with the size
limit enforced during the read and are the same bytes whose checksum is checked.
Because the discovery engine identity includes `batch.py`, this loader change
also changes the identity for new plans; existing saved identities are not
rewritten, and unfinished plans with the old engine must be replanned explicitly.
Automated tests check that changed, missing or corrupted artifacts refuse display
and no historical job or holdout becomes runnable.

## Integration and cleanup

Merge only reviewed branches with successful current-head checks and compatible
integration. Delete only branches proven reachable from main; preserve any
unmerged work and report conflicts. Do not delete research data or exposure
history. The final package and acceptance evidence must identify the exact
integrated commit.
