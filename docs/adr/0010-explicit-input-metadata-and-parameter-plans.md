# ADR 0010: explicit input metadata and bounded parameter plans

Accepted for the incremental Phase 2 implementation, 2026-12-09.

Keep configuration schema 1 unchanged. Names/labels, enum choices, semantic bounds
and declared defaults live in a separate immutable document bound to the exact
definition path/hash/scope, with an explicit default-origin statement. Loading
metadata retains current values; reset is a separate action. A manual declaration
is not proof of factory defaults. Supplied source defaults are checked against
native descriptors. Library schema 4 stores documents/aliases without replacing
earlier settings, definitions or user preferences.

Parameter plans embed the base configuration, metadata snapshot and ordered
list/range axes. Validate exact native types, use Decimal range stepping and
reject duplicates after float32 normalization. Estimate the full Cartesian
product before lazy expansion; enforce the declared configuration budget and
retain oversized plans as reviewable intent without executing a subset. Plans
submit no jobs and are not an experiment family, queue, cache or trial registry.
Full multiplicity/audit/scalability remains required in Phases 4/5.

Provide the five required families as source-available presets of one reference
indicator with known buffer mappings and illustrative rule schemas. Pin binary
and source hashes; do not infer roles from values or silently bind old profiles
to changed binaries. Changes to a template's settings do not automatically carry
a different family's semantic rules. Users can define arbitrary metadata and
profiles explicitly through the existing editors.

Actual scalar applied-price enum choices are verified against native arrays;
this does not implement handle-valued input dependency graphs. An unreadable
auxiliary index is retained as a failure rather than relabelled all-missing.
Known missing behavior is tested with the separate controlled missing fixture.
See PHASE_2_PARAMETER_PROFILES.md for actual evidence, failures and remaining work.
