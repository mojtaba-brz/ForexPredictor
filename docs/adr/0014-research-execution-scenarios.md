# 0014: Research execution scenarios

Status: accepted first slice, 2026-12-10.

Keep predictive targets unchanged. Executable return is a separate chronological
simulation. The first slice enters at the first available bar open at/after the
signal decision timestamp and exits at an open after h actual holding bars.
This explicitly differs from the canonical close-to-close predictive target;
bar-close approximations and SL/TP policies remain required follow-ups.

Use explicitly declared bid OHLC and linear profit-currency contract scenarios.
Apply spread once through long ask entry/short ask exit and adverse slippage on
both sides. Charge account-currency commission per lot per side. Financing is
signed, prorated elapsed-day carry, explicitly not broker rollover/triple swap.
No missing cost silently becomes zero; a zero-cost gross view requires a named
explicit scenario. Unknown FX conversion fails; constant conversion is an
explicit scenario, not historical FX evidence. No margin model is implied.

Start with fixed lots and one position per symbol. Record skipped signals and
retain unfinished end-of-data positions with liquidation equity. Do not select
trades retrospectively for complete outcomes. Equity includes estimated exit
commission and financing; drawdown is sampled at bar-close liquidation marks,
not intrabar/tick equity. Annualized risk remains N/A without justified sampling.

Current MT5 contract metadata is read in an isolated bounded process, verifying
the selected executable/data directory, exact symbol and supported calculation/
chart modes. Read symbol fields only, never account or order state. Snapshot
assumptions remain explicit and are not historical broker validation.

Register every GUI/CLI execution attempt before simulation. Preserve raw inputs,
signal traces, settings, trade/event logs and equity in checksum-complete exports.
The engine remains independent of Qt and MT5. No trading API is introduced.
Scenario identities include the loaded engine-source hash, numerical-library
versions and exact numeric input/trace fingerprints. Packaging must retain the
engine source resource needed for that hash; no packaged claim is made yet.

Remaining mandatory work: additional exits/overlap/sizing, broker rollover swaps,
historical FX/contract adapters, complete metrics/MFE/MAE, cost sensitivity,
matched benchmarks, robust intervals and frozen out-of-sample profitability.

## Accepted execution-policy follow-up

The v2 loop adds horizon bar-close approximations, SL/TP, first-quote gap fills,
stop-first/target-first/require-ticks ordering, reversals, independent events,
equity-notional/nominal-stop-risk sizing and declared calendar rollover weights.
Unknown intrabar times use explicit bounds: financing debits use the upper bound,
credits the lower bound. Exact exit-bar excursions remain N/A; known complete-bar
and assumed-fill bounds are retained. Require-ticks cases withhold outcomes and
full equity, remain excluded in the trial ledger, and halt dependent portfolio
simulation. Independent events use initial scenario capital for sizing and never
produce portfolio equity/drawdown. Exposure uses source-time bounds after warm-up.
Current point-swap rates may populate an explicit scenario, never an inferred
historical schedule. Cost sensitivity, robust/OOS inference, justified annualized
risk and historical conversion remain open follow-ups.
