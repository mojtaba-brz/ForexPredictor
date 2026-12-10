# ADR 0011: stable calculation sources and runtime-local handles

Status: accepted provisionally for the tested Phase 2 increment, 2026-12-09.

Saved integer handles cannot identify indicators: handles belong to the calling
MQL program and may change across jobs. Native chaining consumes buffer 0;
custom short OnCalculate capability cannot be discovered through the API. See
[ownership](https://www.mql5.com/en/book/applications/indicators_use/indicators_descriptors)
and [creation](https://www.mql5.com/en/book/applications/indicators_use/indicators_icustom).

Keep scalar configuration schema 1 unchanged. Add SourceGraphConfiguration
schema 2 with ordered typed nodes, exact custom definitions, explicit contracts
and links to earlier nodes. Bound inputs contain int-zero placeholders. All
nodes must feed the selected custom root; reject cycles, forward references,
unused nodes, depth over 8, more than 16 upstream nodes and oversized documents.
All nodes inherit the job symbol/timeframe and explicitly declare unshifted,
closed source data. Nonzero source buffers, cross-grid/delayed sources and known
shifted MA sources require a validated adapter. Ordinary custom integer inputs
cannot receive another program's handles; reject them explicitly.

Add payload 3 inside the existing v1 mailbox. Its hashed sources.csv is a bounded
flat graph, avoiding a second JSON interpreter inside the worker. Preserve root
parameter/buffer sidecars. Create sources in order, substitute EA-local handles,
check returned descriptors and copy only root buffers. Release unique handles
in reverse order on success, failed creation/retry, cancellation or detach.
Job diagnostics record actual release return codes, not terminal memory usage.
Immutable imports still contain the same three checksummed raw bundle members.

Build 6380 normalizes supplied source handles to selector 8 for short custom
Apply to and built-in MA source slots. Persist both effective creation arguments
and actual returned descriptors. Accept this observed alias only at explicitly
bound native source slots, with strict equality elsewhere. Selector 8 does not
independently identify the parent; effective creation arguments retain that
identity. Numerical fixture references establish the tested chain behavior.

Store graph JSON in the existing immutable configuration store; no database
migration is needed. Verify every custom dependency's enabled/current location
and confined pre-submission hash. Scalar editors/plans must preserve or explicitly
reject graphs rather than flatten them. Provide guided source selection and a
bounded advanced editor. Only root buffers/configuration enter feature/rule
analysis. These are calculation dependencies, not predictive combinations.

Graph axes, hidden dependencies and causal source adapters remain required.
Standard native type dispatch does not verify each signature or arbitrary EX5.
See [actual evidence and limits](../PHASE_2_SOURCES.md).
