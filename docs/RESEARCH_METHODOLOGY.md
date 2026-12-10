# Accepted research definitions and guardrails

## Automated discovery scope

An extraction/discovery workflow predeclares every buffer/horizon/target/neutral/
rule request before execution, including duplicates. Failed extraction requests
remain in the family and stop analysis rather than disappearing. Discovery
calculations use only the permitted prefix, with label endpoints inside it.
Automation and cache reuse do not eliminate multiplicity, grant significance to
screened candidates, or restore freshness to inspected data. Refinement and final
validation require their own declared selection/frozen-family controls.

## Walk-forward chronological model contract

Each test chunk follows a separately fitted expanding or rolling training window.
Initial history/test/rolling lengths count actual source bars including warm-up
and missing observations; minimum eligible training support is separate. With
embargo E, each fold trains through the row immediately before its E-bar gap.
Successive test chunks are contiguous and disjoint, including a shorter last chunk.
No silent truncation to the maximum-fold budget: excessive plans fail and remain
recorded. Every requested fold/horizon fit retains its status/exclusions.

Training labels must end at or before that fold's last training decision. Fitted
min/max and discrete categories use only that past feature window; logistic
coefficients and class frequencies use eligible purged training labels. Feature
scaling may use known past unlabeled feature rows at the cutoff. Rolling transforms
retain earlier causal history outside a rolling model-fit window. Fixed C and
decision thresholds are declared before the run, not tuned using its test outcomes.

Predict on known test features even when the target endpoint is not yet available.
Score only mature eligible targets. Neutral exclusions and pending endpoints have
separate flags. Later folds can train on earlier fold outcomes only after those
labels are known by the new training cutoff. Exported test origins are unique per
horizon, never pooled repeatedly from overlapping test folds.

Aggregate metrics pool unique matched model/baseline origins, not an unweighted
average of fold scores. The matched baseline uses class frequencies from exactly
that fold's eligible training rows. An available-baseline reference is separate
when a model cannot fit. One-class/empty/nonconverged/unknown-category folds remain
visible and cannot become uniform fake predictions. Retain per-fold normalization
states, ordered input names, coefficients and matrices for numeric replay.

Binary Brier is squared P(up) error; three-way Brier sums squared class errors.
Log loss uses natural logs and the declared float64 clipping convention, matching
[installed scikit-learn 1.7.2](https://scikit-learn.org/1.7/modules/generated/sklearn.metrics.log_loss.html). Baseline-minus-model loss differences are dimensionless,
with positive values indicating better scores; they are not executable returns.
Cumulative loss plots use label endpoint order, not an equity curve. Fold stability
means/min/max/std are descriptive, not independent-sample inference. Repeated
walk-forward previews are exploratory; final protected periods remain hidden.
Robust loss inference and frozen fitted-model final families remain required.

## One-opening final-period contract

A reserved native dataset defines actual chronological discovery/validation/final
boundaries. Date requests exceeding coverage fail; requested and actual boundaries
are retained. Before displaying final values, commit its protected half-open bar-data
interval. Research reads expose only the prefix ending at the final first bar open;
full-period buffer diagnostics are withheld. Exposure matches declared source/symbol/
synthetic identity across dataset IDs, configurations and timeframes. Conflicting
clock declarations cannot create freshness. Retained project/native sources seed
prior exposure conservatively. Changing/losing the ledger or using source aliases,
external tools/windows or correlated markets cannot establish independent freshness.
The owner must explicitly declare no prior outside inspection.

Finalists preserve raw dataset hashes, configuration/feature/rule definitions,
condition/state/event/conflict/neutral policies, target, horizons and statistical
settings. The frozen hash also binds the reserved split. All selected primary HAC
hypotheses across finalists/horizons are pooled before the single opening; every
unavailable test remains in the adjustment denominator. Remaining metrics are
explicitly exploratory diagnostics with no primary adjusted p-value.

The initial locked engine supports fixed causal native features/rules in one cohort
with identical research bar/OHLC coverage. Past history remains for causal warm-up;
features and targets are calculated only through the research end. Final origins
retain their complete grid, with last h labels missing. Common availability across
finalists precedes their condition masks. No fitted model/scaler uses final labels.
Normal previews within the research prefix retain their own explicit discovery
controls; this increment does not enforce a model-training protocol for them.

SQLite commits consumption before preparation. Cancellation/failure/crash never
restores freshness or allows another family opening. A completed checksummed result
can be reopened/replayed without reevaluation. Explicit release declares the period
consumed for further exploration, and the ledger prevents reserving it as fresh.
Interrupted-run recovery and broader locked model/cohort/alignment support
remain required. Exploratory walk-forward is implemented separately; synthetic
lifecycle checks are not independent market validation.

## Implemented exploratory reliability

Single-dataset previews estimate probabilities, lift, relative lift, conditional/
baseline means, their difference, median and chosen Pearson/Spearman/Kendall
correlation. Wilson/ordinary t are independence references. HAC uses full-grid
ratio/delta influences, zero outside masks, Bartlett cov_hac with declared finite-
sample correction and lag at least h-1. Median and rank-correlation intervals use
blocks; no Pearson/density surrogate is inserted. Known parameter bounds limit
Wald intervals without trimming observations.

Comparison contrasts are selection minus pinned reference. Conditional mean/up
probability gaps may use different event dates; subtract the two ratio influences
and jointly resample their masks. Only simultaneous usable directional forecasts
get paired accuracy/signed-event contrasts and a paired t reference. No independent
two-sample test is substituted for shared market data. Signed event returns are
predictive arithmetic, not fills, costs or P&L.

Nonwrapping moving blocks retain the complete chronological grid, masks and
outcomes; every comparison/horizon in a cohort shares indices. Only declared
leading warm-up and explicit source-clock bounds trim the span. Internal missing,
no-signal and unavailable labels remain on the grid. Require declared support and
informative blocks in every component, every replicate finite and nondegenerate
intervals; otherwise retain N/A with reasons. Export all draws and index hashes.

Before estimation, freeze the requested preview's pooled HAC test descriptors.
Holm/BH/BY retain unestimable tests in the denominator using p=1 for adjustment
only; unavailable raw/q values remain N/A. Independence t references stay outside
this primary family. Pointwise confidence is separate from alpha and adjusted p;
no simultaneous coverage or control across repeated/preselected previews is claimed.

Finite-sample diagnostics do not establish nominal coverage. The original 200-trial
AR study observed HAC conditional-probability rejection 17/200 (8.5%; Monte Carlo
95% 5.4 to 13.2%) at one setting, versus Wilson 33/200 (16.5%). A separate 100-trial
comparison study found h=5 conditional-mean block intervals excluded zero 12/100
at L=10 (Monte Carlo 95% 7.0 to 19.8%) and 11/100 at L=20 (6.3 to 18.6%). Independent-pairs
t references rejected zero 13/100 for h=5 paired contrasts (7.8 to 21.0%). BY had any
adjusted rejection in 3/100 and 4/100 trials for the two settings, with broad Monte
Carlo intervals; these rates do not validate global control or all market designs.
Plans, unsuccessful report-finalization logs and every trial remain retained.
One-cohort native fixed-feature/rule final families now have a protected
one-opening workflow. Exploratory walk-forward is also implemented. Broader
frozen model/search families, robust loss inference and power/MDE remain required;
locking does not repair approximate interval coverage.

The full supplied specification remains authoritative. This record identifies
contracts that every milestone must preserve; it does not claim their methods
are all implemented. See the traceability table and validation report.

## Implemented pilot

For horizon h, a positive integer number of actual successive available bars:

~~~text
raw_change[t,h] = close[t+h] - close[t]
return_pct[t,h] = 100 * (close[t+h] / close[t] - 1)
direction[t,h] = comparison(close[t+h], close[t]) in {-1, 0, +1}
~~~

No ATR normalization of the primary return. Raw change and percentage units stay
separate. Zero/nonfinite prices are invalid, no arbitrary trimming. Arithmetic
overflow is missing, never a displayed infinity. Negative finite prices retain
the specified formula and are reported in diagnostics. Flat outcomes remain a
third class by default. Explicit percentage neutral thresholds and conditional-binary
exclusion are implemented; numeric outcomes remain unchanged and excluded counts visible.
Last h rows have no endpoint; labels remain missing. Gaps are reported, not filled.

Only closed bars, ascending unique source keys, conservative next-actual-open
availability. Warmup and missing buffers exclude eligibility with explicit reason
counts (which may overlap). Zero buffer values are valid. No implicit imputation.
Conditional rule studies use declared eligibility and conditions. Baseline frequencies are explicitly
labelled own available price sample or matched valid-buffer dates.

Offline fixture: a deterministic exogenous driver takes -1/0/+1 states and causes
the next close percentage return to equal 0.1 times that driver. Contains one
48-hour gap, explicit missing buffers, flats, and warmup. This confirms formulas
and plumbing only; it is not market predictability evidence.

## Implemented causal timing and rule previews

Typed single-configuration DAGs, explicit comparisons/nested groups and state/
event/conflict semantics are implemented and tested. Undefined inputs propagate
strictly; a first event without a known preceding state remains unknown. Traces
and counts are separate from computed conditional studies and executable trade returns.

Declared plot displacement is removed by native CopyBuffer addressing to retain
calculation-bar raw values. Additional publication lag counts actual source bars
and preserves its original source timestamp and warm-up exclusion. Derived
warm-up is the union of current and delayed-source masks; raw masks stay intact.
This corrects the case of a raw warm-up value being published after the original
boundary. It does not establish hidden dependencies or general repainting safety.

For external timeframe alignment, only verified fully closed source publications
at or before each target decision are eligible. Explicit last-closed/exact-close,
source-clock age and query/snapshot coverage policies apply. A newly missing
value does not revert to an older valid value. Source-bar delays occur before
mapping; later feature windows operate on target rows. Input feed/symbol/clock
must match, raw inputs remain retained, and target-input indicator buffers are
discarded to preserve one-indicator research. Repeated held states are dependent
observations; uncertainty and multiple-testing controls remain required later.
See PHASE_2_TIMING.md and PHASE_2_MTF.md for exact policies, actual tests and limits.

Explicit parameter metadata and ordered list/range plans are now implemented.
Defaults/ranges/choice meanings must come from declared metadata, not inferred
EX5 semantics or observed target results. The supplied family defaults and scalar
applied-price choices have actual native evidence. Plans estimate the complete
Cartesian count before iteration, reject normalized duplicates and enforce a
budget; oversize intent is not silently pruned. Planning submits no jobs and
does not establish a registered inferential family or eliminate multiplicity.
All five supplied family rules are illustrative, with no profitability claim.
See PHASE_2_PARAMETER_PROFILES.md; full trial registration and temporal validation
remain required before model/search inference.

## Targets and features retained for Phase 2–3

- Candle-body target close[t+h]-open[t+h] and its direction remain distinct from
  cumulative close-to-close movement. Future max high/current close, current
  close/future min low, range and specifically defined volatility are retained.
- Actual trade MFE/MAE must be relative to actual entry and direction; extremes
  do not imply their intrabar order.
- Multiple buffers of one indicator may combine; cross-indicator combinations
  remain future work.
- Safe AST/visual rules, never eval; only past/nonnegative lag. Arithmetic,
  comparisons, sign/slope/second difference, thresholds, bands/distances,
  trailing patterns/persistence/bars-since, causal rolling operations, trailing
  slope divergence, colours/transitions and AND/OR/NOT remain in scope.
- Cross above requires valid previous A<=B and current A>B. Undefined inputs
  stay missing. Explicit state/event and buy/sell conflict policy; default
  ambiguous conflict produces no trade.
- Raw/fixed-range/causal rolling z-score, min-max, percentile, relative-price
  distance and optional feature-only ATR scaling are retained. Windows, minimum
  periods, zero variance and invalid policies explicit. Train-only fixed scalers,
  quantile/fixed/manual bins; counts/ties/empty/overflow bins retained.
- Own eligible and common matched-date indicator comparisons must both be shown.
  Models, bins, regimes and selection thresholds use only discovery data.

## Phase 4 inference contracts (partly implemented)

- Confidence level 90/95/99% is distinct from significance threshold. Wilson
  via statsmodels is independence-based approximate uncertainty, not the
  probability an effect is true or a forecast accurate.
- Bootstrap full chronological aligned rows including masks/outcomes. Do not
  concatenate sparse signal rows; preserve serial and paired dependence.
  Block length/replicates/seed, sensitivity, overlap and degeneracy explicit.
- Ordinary one-sample and paired t tests are descriptive independent-sample
  references. Welch is for truly independent groups. HAC/Newey-West inference
  uses an appropriate full-row moment/regression and lags reflecting overlap.
  Conditional vs shared unconditional baseline uses block lift/HAC; never an
  independent two-proportion test against overlapping baseline.
- Exact binomial against a fixed external null only under independence.
  Appropriate independent contingency tests optional; dependence-preserving
  permutation requires a valid null structure. Never random time shuffling.
- Report N, up/down/flat, sample definition, baseline, absolute/relative lift,
  moments/quantiles, effect sizes, CI, raw/adjusted p-values, missingness and flags.
  N/A with reasons for empty/constant/one-class/zero-denominator cases.
- Pearson, Spearman, Kendall, mutual information, logistic regression,
  test-only ROC-AUC/Brier/calibration, baseline Brier/log loss, balanced accuracy,
  precision/recall/coverage/confusion matrices retained where meaningful.
  MI estimation is not itself a significance test.
- Predeclare families before inspecting results; retain every attempted config,
  feature, horizon, regime, market and metric used for selection. Primary versus
  exploratory metrics explicit. Holm, BH and BY via statsmodels; default broad
  dependent searches use BY unless justified otherwise. Correction cannot
  repair an invalid underlying p-value. No retrospective family splitting.
- Dependence-aware approximate power/MDE, practical thresholds and stability
  matter; no universal confidence score or significance-equals-usefulness claim.
- Chronological discovery/validation/final holdout with owner-selected dates;
  suggested 60/20/20 is provisional. Freeze candidates/families before one-time
  holdout opening. Consumed holdout cannot become tuning data silently.
- Purge labels crossing split boundaries, causal warmup, justified gap/embargo,
  past-only walk-forward fits and one test prediction per timestamp. Related
  FX markets are not independent replications.

## Implemented exploratory comparisons

Each selection is evaluated independently. Common availability intersects only
identical feed/symbol/timeframe/source-clock cohorts and actual origin/endpoint
timestamps. Conflicting shared start/endpoint OHLC is reported and excluded from
common results; own results remain. Signal conditions are applied after availability
matching, so conditional means can still describe different event subsets. Their
gap is not an ordinary paired t-test. Paired forecast contrasts require simultaneous
usable +/-1 actions under the original conflict policy. Neutral/unresolved actions
abstain; priority-resolved actions remain valid. Full joint masks/timelines are
exported for joint ratio/paired inference in Comparison > Uncertainty. Signed event returns
are predictive descriptions, not an execution model. Ranks require declared support
and two supported selections in the cohort; average ties are explicit. Stability
windows use only labels realized by each anchor, without compressing event rows.

## Implemented exploratory regimes

Trend efficiency is absolute trailing net close change divided by the sum of
absolute one-bar changes over W actual bars; a complete constant window has zero
efficiency. Values above the discovery quantile are up/down trends by signed net
change; ties remain range. Volatility is trailing W one-bar simple percentage
returns' population std. Two discovery quantiles define low/middle/high, with
ties assigned to the lower category; empty categories remain explicit. No future
prices fit these boundaries. Discovery/all-date applications are in-sample views.
Source-clock decision-hour/session windows make no geographic timezone/DST claim.
Rolling history moves labels to endpoint decision times before rolling the full
bar grid; it never places still-unknown future returns on the decision bar.

## Simulation and scalability retained for Phase 5–7

Predictive event returns are separate from executable trade P&L. Default proposed
entry is next feasible open/tick after availability; OHLC fills are approximate.
Costs/spread/commission/slippage/swaps, contract units and currency conversions
must be explicit; missing costs never silently become zero. An explicit zero-cost
gross view is allowed. No double-counting spread with bid/ask fills.

Overlap policy is explicit; default proposal one position per symbol. Independent
overlapping event returns do not form compounded tradable equity. Future SL/TP
ambiguity needs conservative/documented ordering, never unstated optimistic fills.
Sharpe/Sortino require correctly spaced portfolio returns and declared annualisation.
No annualising overlapping event returns.

Planned Cartesian product and budgets precede execution. Coarse-to-fine searches
do not remove multiplicity. Full trial registry, deterministic keys/seeds, cache
provenance and verified warmup/coverage, safe checkpoints, bounded CPU/memory and
real benchmarks are required before scale claims. SPA/Reality Check and
Romano-Wolf require specified benchmarks, common timeline, costs and dependence
in the later validation phase.

Calculation-source graphs describe the selected indicator's native calculation,
not cross-indicator predictive combinations. Features/rules remain bound to the
root configuration and published buffers. Upstream symbol/timeframe, zero shift
and closed availability are explicit declarations; hidden MTF or delayed data
cannot be made causal by graph ordering alone. Unsupported source policies need
validated adapters. Native descriptor selector 8 does not independently verify
the source's identity; effective arguments and measured fixture values are
separate provenance/evidence. No statistical inference follows from successful
source extraction. See PHASE_2_SOURCES.md and ADR 0011.
