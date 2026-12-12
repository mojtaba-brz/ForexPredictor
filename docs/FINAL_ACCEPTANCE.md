# Final acceptance — restricted scope

These checks do not certify a trading strategy or change primary inference,
source-clock flags, or exposure protection.

## Windows portable package

Download the ZIP and SHA-256 sidecar from the Windows portable package workflow
for the exact final commit. On a fresh Windows x64 VM or machine without the
developer checkout or Python environment, compare Get-FileHash SHA256 against
the sidecar. Extract to a writable standard-user folder with spaces and launch
Open Indicator Lab.cmd without elevation. Open the synthetic example, run
horizons 1 and 3, export results, close and reopen, relocate the whole folder,
and repeat. Verify no preexisting research data is overwritten. Record OS build,
package SHA, errors, and screenshots. Test MT5 separately with a supported
terminal and the research worker; do not enable trading. Hosted CI is not a
substitute for manual clean-machine acceptance. Package is unsigned.

## Statistical calibration

Retain the independent synthetic calibration workflow plan, frozen cutoff and
all evaluation trials. Review empirical false rejection, Monte Carlo uncertainty,
unavailable cells and failure criteria. Never tune on evaluation trials; use a
new independently seeded evaluation if the procedure changes. Compare stationary
and variance-break cases; fitted-model/refit and other market regimes remain
outside the demonstrated calibration. No nominal confidence or profitability
guarantee follows from this evidence. PR 45 is an exploratory sensitivity option
only, subject to integration review and passing CI.

## Native historical clock

Use the exact broker/server/feed and source-clock semantics. Obtain independent
UTC evidence (broker historical offset records or independently timestamped
same-feed observations) across both spring and autumn transitions and ordinary
periods. Matching MT5 worker/Python/tick OHLC integer timestamps is not independent
UTC evidence. Record source and UTC seconds, provenance, scope, and offsets.
Use at least two distinct anchors bounding each declared interval, and reject
gaps, ambiguous overlapping fall-back coordinates and uncovered timestamps.
Compare worker and Python bars and tick-derived OHLC in each interval; verify
closed-bar boundaries and FX quote valuation alignment. Do not mark the dataset
native UTC verified solely from a declared mapping. Do not use an already
exposed period as a new holdout. Historical broker evidence must be supplied
and independently checked before this gate can be closed.

## Historical charts

Recover a backup into a new workspace and open a completed campaign/stage/case.
Compare chart values with the retained numerical summary, switch numeric fields,
zoom, pan, reset, and check missing values and the disclosed first-1000-row
limit. Confirm missing or corrupted artifacts refuse display and no historical
job or holdout becomes runnable. Test the actual Windows desktop at normal
and high display scaling. The chart uses saved row order, not a time axis.

## Integration and cleanup

Merge only reviewed branches with successful current-head checks and compatible
integration. Delete only branches proven reachable from main; preserve any
unmerged work and report conflicts. Do not delete research data or exposure
history. The final package and acceptance evidence must identify the exact
integrated commit.
