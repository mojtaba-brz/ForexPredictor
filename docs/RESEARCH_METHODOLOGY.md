# Accepted research definitions and guardrails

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
third class. No selected neutral threshold or conditional-binary mode exists yet.
Last h rows have no endpoint; labels remain missing. Gaps are reported, not filled.

Only closed bars, ascending unique source keys, conservative next-actual-open
availability. Warmup and missing buffers exclude eligibility with explicit reason
counts (which may overlap). Zero buffer values are valid. No implicit imputation.
No conditional signal study is claimed. Baseline frequencies are explicitly
labelled own available price sample or matched valid-buffer dates.

Offline fixture: a deterministic exogenous driver takes -1/0/+1 states and causes
the next close percentage return to equal 0.1 times that driver. Contains one
48-hour gap, explicit missing buffers, flats, and warmup. This confirms formulas
and plumbing only; it is not market predictability evidence.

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

## Inference retained for Phase 4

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
