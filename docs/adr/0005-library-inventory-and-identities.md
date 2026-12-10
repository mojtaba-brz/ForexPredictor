# ADR 0005: confined inventory and immutable indicator definitions

Date: 2026-12-09. Status: implemented for Phase 2 library slice.

Inventory an explicitly selected Indicators directory without executing binaries
or inferring their semantics. Skip all symlinks and Windows reparse points,
including junctions. Preserve a reason for inaccessible, oversized or unstable
files. Hash binaries incrementally and check their file identity/size/mtime for
changes. No proprietary-source requirement or decompilation is introduced.

An IndicatorDefinition is schema version + root scope + exact relative path +
binary SHA-256. A separate location key excludes the binary hash and owns mutable
favourite/enabled preferences. An updated EX5 creates a new immutable definition
at the same location. Two paths remain separate even when their bytes match;
path-specific dependencies or user interpretation may differ. The actual four
Waddah paths/two hashes demonstrate why basename deduplication is unacceptable.

Store this inventory in a separate versioned SQLite file, leaving the accepted
dataset schema intact. Publish a completed scan in one transaction. Preserve
old definitions and preferences; mark unobserved locations without claiming
they were deleted. Retain failed/cancelled scan attempts while preserving the
previous inventory. Reject unknown schema versions and corrupted immutable
definitions. This is library audit history, not the Phase 5 experiment registry.

Keep scanner/storage independent of Qt; use a Qt worker thread for the integrated
page. A discovered file is unprobed. Typed metadata, configuration aliases,
buffer probes and library-driven job selection remain separate domain operations
and must not infer compatibility from file existence or a checked Enabled box.
