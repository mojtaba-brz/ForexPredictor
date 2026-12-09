# Requirements and milestone ledger

The full primary specification is retained verbatim; this is a progress index,
not a replacement requirements list. Deferred means still required at its
milestone, unless the primary specification explicitly calls it optional/future.

| Spec area | Milestone | Current evidence / outstanding work |
|---|---|---|
| 0 instructions, inspection, incremental delivery | 0 | Inspection, records, narrow vertical slice; no Phase 2 work |
| 1 product, research only, canonical markets, dates/horizons | 0–3 | No trading calls, horizons implemented; actual broker mapping and date choices open |
| 2 desktop and independent engine | 0–1 | Qt shell, background import, CLI, local storage; charts/packaging later |
| 2 official Python discovery | 1 | Real automatic/explicit-path access restored after owner closed frozen instance; 376 symbols and ten closed EURUSD_o H1 bars verified |
| 2 MQL extraction, versioned IPC, counts/alignment | 1 | Live H1 SMA and ReferenceClose iCustom: 320 exact aligned rows; automated reload and bridge 0.11 probe verified; arbitrary user EX5/manual clock checks remain open |
| 2 discovery library, duplicate paths, typed parameter editor and buffer probes | 2 | Deferred; no exact buffer count or meaning inferred |
| 2 optional sequential tester snapshots, wrappers | later optional | Deferred; dynamic pilot explicitly rejects tester mode |
| 3 provenance, clocks, raw data integrity, closed bars | 0–1 | Checksummed schema, immutable raw, Parquet/catalog; clock and coverage flags unverified |
| 3 raw/% primary targets, endpoint/flat/missing | 1 | Hand-calculated and synthetic tests; arbitrary positive fixed-timeframe horizons |
| 3 future body/extremes/range/volatility, neutral policy and baselines | 3 | Deferred in full; pilot keeps three-way direction and labels baseline samples |
| 4 definitions/configurations/multiple buffers and saved profiles | 2 | Pilot default contract only; full entity architecture recorded |
| 4 safe visual/AST rules, event/state, missing/conflicts, trace previews | 2 | Deferred in full |
| 4 all normalization and binning methods | 3 | Deferred in full; no whole-dataset fitting |
| 5 ten integrated tabs and global comparison UX | 0–7 | Shell has all ten tabs; data/return/provenance tables work, other tabs explicitly unfinished |
| 5 all plots/exports/relationship metrics, horizon/regime/comparison | 3 | Deferred in full; no dashboard substitution |
| 6 Wilson, HAC, block bootstrap, robust flags, statistical interpretations | 4 | Contracts preserved; no inference implemented |
| 7 Holm/BH/BY, predeclared families, holdout and walk-forward/purging | 4 | Deferred in full |
| 7 SPA/Reality Check/Romano-Wolf, dependent validation | later validation | Deferred with reference-library/API feasibility review |
| 7 planned grids/budgets, trial registry, cache/cancel/resume/performance | 5 | One-slot pilot and basic cancel only; full workflow deferred |
| 8 simulation, complete costs/accounting/logs/sensitivity | 6 | Deferred in full; empty profitability tab explicitly labelled |
| 9 end-user acceptance, install/packaging/export/backup | 7 | Deferred; development setup only |
| 10 cross-indicator analysis and models | future | Explicit future work; multiple buffers of one indicator remain Phase 2 |

## Phase gates

- Phase 0: baseline inspection, owner toolkit/IPC/pilot choices, ADRs, schemas,
  offline fixture and shell. Implemented; final evidence recorded in VALIDATION.md.
- Smallest Phase 1 offline path: import → validate → store → exact targets → Qt.
  Actual test evidence required and recorded.
- Phase 1 live: real terminal discovery, worker extraction, default built-in MA,
  accessible custom EX5, manual Data Window agreement/missingness, source-clock
  verification. Discovery/history probe verified; remaining checks stay open
  where evidence is absent. See MT5_IPC_DIAGNOSTICS.md.
- Phase 2 onward: report this milestone to owner before proceeding.

## Later acceptance tests explicitly retained

Phase 2: duplicate paths, unsupported indicators, missing data, cancellation,
buffer index/shift, warmup, default inputs, multi-buffer semantics, event/state.

Phase 3: hand-calculated every target, candle-body versus close-return, exact
endpoints, crossover/compound rules, eligible samples, null and causal synthetic
datasets, injected leakage detection and future-mutation invariance of features.
The current mutation test covers primary targets only; it is not a completed
general leakage detector.

Phase 4: reference-library values, fixed seeds, empty/small/one-class samples,
correction examples, split purging/holdout immutability, dependent-null Monte
Carlo experiments with uncertainty on empirical rates.

Phase 5: parameter/feed/hash invalidation, no duplicate jobs/hidden trials,
determinism, safe resume and measured resources/runtime.

Phase 6: hand long/short/cost examples, gaps/overlap/SL-TP ambiguity/swaps,
missing contract data, no look-ahead fills, complete gross/net accounting,
equity/drawdown and no trade submission.

Phase 7: actual supported Windows GUI acceptance and package installation,
documentation, backup/export and reproducibility on a clean environment.
