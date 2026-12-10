# Native, statistical and batch checkpoint — 2026-12-10

This checkpoint is implementation evidence, not final human acceptance or a
profitability claim. Tracked numeric records are in
[native-coverage-current.json](evidence/native-coverage-current.json).

## Native compiler and recovery

All seven MQL5 programs compiled in isolated temporary directories using
MetaEditor 5.0.0.6380, with zero errors and zero warnings. Fresh source/binary
hashes and logs were retained. No compiled binary was deployed; native recovery
uses the previously installed/staged worker hash
60ca983e62821c28516e3f0a17bdd8f4cf40d84d17d52471a7131114c08640bb.

Recovery on the freshly identified EURUSD_o,M5 research chart and empty
XAUUSD_o,M1 chart passed: duplicate worker rejected, owned interrupted request
resumed with its original request/retry budget, cancellation acknowledged,
committed replay reused identical payload bytes/attempt counter, and the primary
worker restored and probed successfully. Permissions were unchanged. The first
run expected an older H1 chart pairing and stopped before attachment/removal;
that failed record is retained. The validator now reports exact mismatches before
submitting a request and verifies the selected executable's actual process path.

Reproduce with `scripts/validate_compile_isolated.ps1 -OutputDirectory <fresh-dir>`
and `scripts/validate_mt5_recovery.py` using freshly verified exact chart names.
The compiler script copies sources/includes rather than overwriting installed
binaries. Native Inputs and edited Waddah GUI evidence are recorded separately.
Fresh Data Window/scaling/compatibility acceptance remains case-specific work;
these checks do not certify every indicator, terminal build or broker.

## Coverage investigation

The existing predeclared stationary AR design ran 500 independent trials at
each of 1,200 and 4,800 rows, seed 81274, 499 block replicates, horizons 1/5,
HAC lags 12/24/48 and blocks 10/20/40. Each plan was written before simulation.
Runtimes were 45.922s and 118.207s, concurrent with other local verification;
these are observed runtimes, not isolated performance estimates. Same-seed/grid
comparisons are dependent, not independent replications or simultaneous tests.

| Design / method | True-null exclusions | Pointwise Monte Carlo 95% interval |
|---|---:|---:|
| 1,200 rows, h1 lift HAC, lag 12 | 22/500 (4.4%) | 2.92–6.57% |
| 1,200 rows, h5 lift block, length 10 | 38/500 (7.6%) | 5.59–10.26% |
| 4,800 rows, h1 lift HAC, lag 24 | 40/500 (8.0%) | 5.93–10.72% |
| 4,800 rows, h5 lift block, length 20 | 29/500 (5.8%) | 4.07–8.21% |
| 4,800 rows, h1 probability Wilson independence reference | 81/500 (16.2%) | 13.23–19.69% |

All grid results, including less favourable cells, are retained. The independence
reference undercovers strongly with dependent observations; HAC/block methods
also lack exact nominal finite-sample calibration in this design. More rows did
not uniformly improve observed coverage. No method/lag/block/default was tuned
to these outcomes. h5 compounded probability is not assumed to be 0.5; its lift
truth is zero because signal and innovations are independent.

Independent checks passed for 36 explicit masked-ratio/Bartlett variance and
normal-limit cases, 42 direct Wilson Monte Carlo intervals and moving-block
indices from a separately constructed integer generator. These check arithmetic
and implementation, not a coverage theorem. Reproduce with
`scripts/validate_statistics_null.py` and `scripts/validate_coverage_reference.py`.
The distinct ordinary t numerical defect is documented in VALIDATION.md.

## Actual scientific workload

One bounded native request extracted 20,000 closed EURUSD_o H1 bars from the
verified Waddah configuration with Fast_MA=10 and three declared outputs.
The existing workspace exposure ledger was used; this data is discovery-exposed
and must not be presented as a fresh final holdout.

120 jobs span three outputs, five horizons, two targets, two neutral policies
and state/event rules. Each uses the 12,000-row discovery prefix with declared
warm-up and endpoint purging. Serial execution took 52.273s (2.30 jobs/s), versus
30.585s (3.92 jobs/s) with two workers: 1.71x for this workload. Checked cache
reuse took 14.574s / 9.704s, with all 120 jobs cached in each mode. Every summary,
target and trace frame matched exactly; original raw bytes were unchanged.

Each worker was capped at 512 MiB committed memory (1 GiB configured total).
Observed initial worker peaks were 156,209,152 and 136,372,224 bytes. Their sum
is not a simultaneous peak or whole-application RSS; MT5/desktop/redirectors are
excluded. No extrapolation to unbounded grids or universal speedup is justified.
Reproduce using `prepare_scientific_benchmark.py` then `benchmark_cpu_batches.py`.

Full strict regression: 532 passed in 185.27s, exit 0, no warnings. CI now treats
RuntimeWarning as an error as well. Profitability and packaging remain open.
