# ADR 0002: immutable source clock bundles and local storage

Date: 2026-12-08. Status: accepted implementation choice within owner-approved scope.

Preserve MQL datetime integers as source-clock coordinates, without asserting
UTC equivalence. Use the next actual bar open as conservative decision time.
Do not calculate exchange sessions or UTC dates until source mapping is verified.
Keep the synthetic source explicitly synthetic.

CSV is the bridge interchange; exact-byte SHA-256 manifest and completion marker
commit the bundle. Preserve raw files, convert to Parquet, use SQLite migration
version 1 for dataset metadata and DuckDB for local Parquet queries. No
distributed system. CSV parser uses round-trip precision.

Primary return remains simple percentage return, raw change is separate, and
horizons count actual rows, including across gaps. Missing endpoints, invalid
prices, warmup and missing buffers are explicit. Broader targets are deferred
to Phase 3 without changing their accepted definitions.

Consequence: broker clock mapping, history boundary completeness and indicator
as-of availability remain gates, not inferred facts.
