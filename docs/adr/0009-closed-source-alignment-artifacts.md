# ADR 0009: closed-source alignment as a distinct derived artifact

Accepted for the incremental Phase 2 implementation, 2026-12-09.

A target bundle supplies price/decision rows and one configured source bundle
supplies buffers. The target's own indicator is discarded, preserving the
single-indicator-instance restriction. Feed/symbol/clock/synthetic identities
must match. Native source publication timestamps, including source-bar delays,
are joined backwards to target decision timestamps; nominal time offsets or
current higher-timeframe candles are never used.

Holding, maximum source-clock publication age and upper-coverage behavior are
explicit immutable policies. Missing newly published values never fall back to
older valid ones. Source and target warm-up remain visible and excluded; delayed
source warm-up is retained. Feature operators after mapping count target rows,
while source availability lags count source rows before mapping.

Alignment does not masquerade as another native MT5 extraction. A separate
versioned artifact retains both original native bundles, its recipe, mapped raw
Parquet and diagnostics, with checksums and atomic completion. Identity includes
both inputs, engine version and policy. Loading recomputes from retained inputs
and compares exact results, rather than trusting a self-consistent rehashed
Parquet file. Recursive derived inputs are rejected for this adapter.

The common dataset interface supports native and derived loaders, typed buffer
definitions, causal views and configuration identities. Native-only extraction
and probing retain their established boundary. The GUI labels the source/target
grids and uses the same engine as CLI. Heavy work runs on a cancellable thread;
existing output is never silently replaced. Full caching/queues/trial audits and
resource benchmarks remain Phase 5.

This solves external source-grid sampling, not hidden multi-symbol/timeframe
dependencies inside arbitrary EX5 code or applied-price/source-handle graphs.
Those remain required adapters. Historical UTC/DST/coverage and convergence
limits are retained. Actual fixtures/Waddah jobs, GUI flows and independent
references are recorded in PHASE_2_MTF.md.
