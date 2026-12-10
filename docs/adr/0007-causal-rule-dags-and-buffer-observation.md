# ADR 0007: causal rule DAGs and explicit buffer observations

Status: accepted for the incremental Phase 2 implementation, 2026-12-09.

The specification requires safe expressions, exact per-bar previews and bounded
buffer discovery without invented semantics. Feature and signal definitions are
immutable canonical JSON bound to exactly one IndicatorConfiguration. The editor
compiles a small typed AST into an allowlisted DAG; it never evaluates Python.
Bounds on nodes, depth, fixed windows/lags, constants and trace cells constrain
work. Targets, future fields, attributes, subscripts and external instances are
rejected. Constants and valid zero outputs remain distinct from missing inputs.

Strict unknown propagation, explicit state/event semantics and conflict policy
make ambiguous or missing data visible. Warm-up excludes actions without removing
raw traces. Cached nodes permit exact intermediate inspection. Window definitions
and edge cases are documented and hand/future-mutation tested. Derived cache keys
in Phase 5 must include DatasetID and definition IDs; feature identity alone does
not encode data provenance or a dataset's declared sentinel policy.

The existing Qt Widgets runtime supplies an embedded QPainter candle/trace plot.
This avoids another chart runtime dependency for this slice and supports separate
axes, zoom, pan, inspection and PNG export. It does not replace the full Phase 3
analytical plot suite. Packaging and license review remain Phase 7 requirements.

Probing is a sequence of explicit one-buffer configured jobs with a declared
candidate/retry/observation budget. Every observation retains its job and errors.
No exact count or semantic role is inferred. Persisting a UUID before publication
allows timeout observation to resume without duplicates; a publication gap is an
explicit recovery condition. Resumed reports must match the configuration, plan,
terminal and published requests. Terminal failures need an explicit new run.
The configured extraction remains one handle for all explicitly selected buffers.

Library schema 3 stores feature/signal/buffer documents and configuration-scoped
aliases while preserving earlier immutable versions. This does not claim an
experiment registry or holdout lock. Exports commit member hashes only after all
files succeed; a failed recomputation cannot replace the successful result's
schema identity. All GUI computations/probes/preview loads run on QThreads and
use cooperative cancellation where supported.

Nonzero shift/lag, MTF and source-handle adapters remain explicit errors until
validated. They are required future Phase 2 work, not removed requirements.
