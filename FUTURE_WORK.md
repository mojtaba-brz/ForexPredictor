# Future work and retained milestones

This file preserves required later work. It does not remove any method or
architectural constraint from the primary specification.

## Immediate Phase 1 acceptance

- Verified: first live EURUSD_o H1 SMA extraction, 320 exact rate rows and 300
  independent SMA comparisons; raw import, target output and Qt render pass.
- Completed: bridge 0.11 activated, ReferenceClose iCustom verified on 320 bars,
  and guarded automatic reload tested. Both earlier failed jobs are preserved.
- Maintain Windows helper compatibility explicitly when terminal UI/build/language
  changes; unsupported or ambiguous UI must stop without replacing another advisor.

- Python terminal IPC timeout resolved after owner closed the frozen instance;
  automatic/explicit discovery and a ten-closed-bar EURUSD_o H1 probe verified.
- Keep live checks on the normal desktop and investigate if the freeze recurs;
  the underlying cause of the frozen process is not established.
- Select real broker symbol, historical range, timeframe and accessible custom EX5.
- Install/attach the research worker, execute built-in SMA and reference/custom
  jobs, compare exact timestamps/OHLC/buffers against MT5 Data Window.
- Exercise missing values, invalid index, loading history, retries/timeouts,
  cancellation, terminal restart, exclusive worker lock and partial-file failures.
- Verify broker/UTC clock and date coverage; capture safe provenance.
- Strengthen extraction-time EX5 hash guarantees and warmup convergence/coverage
  before cache reuse or reproducibility claims.

## Required remaining application milestones

- Phase 2: terminal/indicator discovery tree without symlink loops, duplicate
  relative paths, search/favourites/enablement, type-safe inputs and presets,
  manual metadata, bounded probes, multi-buffer wizard, source/shift/MTF/sentinel
  adapters, profiles for MA/oscillator/crossover/colour/bands, visual safe rules.
- Phase 3: all additional target formulas and neutral modes; causal feature
  transforms/binning; all probability, return, relationship, calibration,
  horizon/regime/matched-date comparison plots and exports in their tabs.
- Phase 4: full dependence-aware statistics, Wilson reference intervals,
  bootstrap/HAC, raw/adjusted tests, families, Holm/BH/BY, purging,
  chronological holdout/walk-forward, power/MDE and dependent-null experiments.
- Later validation: assess available arch APIs and suitable implementations for
  Hansen SPA, White Reality Check and Romano-Wolf with declared benchmark,
  aligned loss arrays, costs and dependence. Do not silently substitute tests.
- Phase 5: complete experiment audit registry, Cartesian estimates, budgets,
  stages, deterministic task IDs/caches, bounded workers/memory, safe checkpoint
  pause/cancel/resume and representative-machine benchmarks.
- Phase 6: executable research simulation, first feasible entry, explicit costs,
  contract/currency/sizing/overlap policies, holding and SL/TP exits, ambiguity,
  trade logs, gross/net/equity/drawdown/sensitivity and correct risk metrics.
- Phase 7: actual desktop acceptance, chart library/license selection,
  signed/packaged distribution decisions, clean-machine install, troubleshooting,
  local backup/export/reproducibility and interpreter maintenance.
- Optional sequential as-of tester/snapshot extraction with explicit dynamic
  indicator declarations or generated verified wrappers, when feasible.

## Explicitly future cross-indicator research

Do not implement these in the initial milestones. Multiple buffers of a single
indicator are included in Phase 2 and are not part of this deferral.

- Indicator-to-indicator Pearson/Spearman and nonlinear dependence.
- Lagged correlations, clustering and redundancy analysis.
- Conditional predictive power controlling for baseline features.
- Incremental information: conditional mutual information, nested out-of-sample
  models, incremental ROC-AUC/Brier/log loss and ablation.
- Combination rules, ensembles and machine learning.
- Dimensionality reduction and cross-market stability.
- More realistic tick execution and portfolio simulation.

All future models require leakage-safe temporal validation, declared selection
families, dependence-aware inference and multiplicity controls.
