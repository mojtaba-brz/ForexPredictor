# ADR 0006: explicit typed configurations and protocol-2 bundles

Date: 2026-12-09. Status: implemented for the current Phase 2 slice.

Keep protocol 1 and its immutable bundles readable. Extend the existing single
mailbox/worker with a distinct version-2 header and hashed parameter, buffer and
configuration sidecars. Do not silently reinterpret legacy selected-buffer aliases.
Use IndicatorCreate with one IND_CUSTOM handle and explicit ordered MqlParam
descriptors. Capture returned native values/types and reject count/value drift.

The configuration's canonical JSON hash is its immutable ID. It contains the
inventoried definition and ordered declared parameters/names; aliases are separate
mutable pointers. The library migrates schema 1 to 2 transactionally, adding
configuration/alias tables without changing the dataset catalog.

Retain declared color/datetime/float types even though build 6380 returns
UINT/LONG/DOUBLE aliases. Accept only the observed exact-value mappings and
preserve the actual returned types in provenance. Float32 rounding is explicit.
Never convert large integer inputs through a JSON or UI floating-point widget.

Select buffers of one configuration only. Preserve actual indices and ordering
in protocol-2 CSV columns. A failed selected copy fails the whole job. Buffer
metadata records declared roles, sentinels and timing. Preserve finite raw zeros
and custom sentinels, then apply the declared exclusion only in a derived view.
Select the actual buffer consistently in GUI/CLI eligibility and target previews.

Names/defaults/enum meanings require explicit source metadata, a validated bundle
or manual overrides. Do not infer semantic meaning from a path, sign or color
code. Nonzero shifts/availability and MTF/source-handle adapters remain explicit
unsupported states until their causal implementations are verified. No DLL or
trading/security setting is enabled. No cross-indicator combination is introduced.

See PHASE_2_CONFIGURATIONS.md and IPC_PROTOCOL.md for actual evidence and limits.
