# Phase 2: typed configurations and multi-buffer extraction

This document records the typed-configuration checkpoint. The subsequent
[probe and signal increment](PHASE_2_SIGNALS_AND_PROBES.md) implements the bounded
wizard and causal rule builder and migrates the library further to schema 3.
The later [timing increment](PHASE_2_TIMING.md) enables explicitly declared
nonzero shifts/lags on bridge 0.14; restrictions below describe the 0.13 snapshot.

Implemented and verified on 2026-12-09 with terminal/compiler 6380, bridge
**0.13**, MQL property 1.003. This is a further Phase 2 slice; the complete
buffer wizard, bounded probing and signal builder remain required.

## Behavior and architecture

- Immutable IndicatorConfiguration holds an inventoried path/hash/scope and
  ordered typed inputs with explicit names or unknown-name labels. A canonical
  SHA-256 identifies it. Aliases are mutable pointers; earlier configurations
  remain accessible by ID. Saving different settings does not overwrite their
  immutable documents. JSON presets round-trip the typed values.
- The Library page's **Configure selected** editor loads an explicit matching
  manual input profile, validated extraction bundle or preset. It supports
  editing names/types/values, save/clone, reset to loaded values and preset
  import/export. Saved choices are filtered to the selected definition.
  Reset is not a claim of automatic factory-default discovery for every EX5.
- Library SQLite schema 2 migrates schema 1 transactionally, preserving inventory
  and preferences. It adds immutable configurations and separate aliases. The
  dataset catalog remains schema 1. Unknown future schemas are rejected.
- Configured CLI extraction requires an enabled, observed, current definition
  in the selected terminal's inventory. It rehashes the EX5 before publication;
  a different terminal root, disabled location or changed binary is rejected.
  The legacy explicit-path command remains available separately.
- Protocol 2 uses one IND_CUSTOM handle with explicit MqlParam descriptors and
  copies every selected buffer against one checked ascending price timeline.
  All selected copies must succeed. CSV columns preserve actual indices and
  requested order, rather than relabelling a selected buffer as buffer_0.
- Raw bundles retain standard NA and all finite values, including zeros and
  custom sentinels. Declared per-buffer sentinels are masked only in a derived
  analysis view. The GUI selects the actual buffer; analysis eligibility uses
  that buffer's declared missing policy. Raw bytes remain unchanged on import.

Current explicit limits: 63 custom inputs plus the custom-name descriptor,
1-MiB configuration JSON, 16-KiB UTF-8 per string, 1–32 selected buffers and the
existing 100,000-bar extraction bound. Unsupported input types fail explicitly.
Signed/unsigned integers have exact native bounds; floats are explicitly rounded
to float32 where declared. Strings support commas, quotes, Unicode and control
characters other than NUL. No eval or executable expression syntax is used.

Buffer definitions include configuration ID, index, name/role, sentinels, shift
and availability lag. This extraction slice rejects nonzero shifts/lags until
the required causal adapters are validated. Same-timeframe operation is explicit.
Enums can be passed as their declared integer values; friendly enum-choice
metadata and applied-price/source-handle adapters remain subsequent work.

## Measured native parameter aliases

IndicatorParameters on build 6380 returns these representations for the supplied
typed fixture:

| Declared input | Returned descriptor | Value policy |
|---|---|---|
| color | TYPE_UINT | exact 32-bit color representation; clrNONE becomes 4294967295 |
| datetime | TYPE_LONG | exact integer timestamp |
| float | TYPE_DOUBLE | exact declared float32 value promoted to double |

Other tested primitive input types retain their descriptors. The declared type
remains in configuration identity, and actual returned descriptors remain in
raw provenance. Only these measured aliases are accepted; a changed value or an
unrelated type fails validation. Names and enum meanings are not inferred from
EX5 return types. Default-type probe job: bac2ab19b5614023b7e488185bd30b85.

## Actual build and terminal checks

The worker and ReferenceClose/ReferenceMissing/new ReferenceTyped all compiled
with **zero errors and zero warnings**. The final worker compile took 1716 ms;
its EX5 SHA-256 is
`41dbac3d188be82a2c16e4be1dab31560feb38f2c7d856ce583237754c3be480`.
Legacy readiness job aa0e215412084e58b303e3f4adb43761 verified the running bridge
with two closed H1 bars and unchanged permissions.

Accepted configured run: artifacts/configured-mt5-accepted.json.

| Case | Job | Result |
|---|---|---|
| All primitive inputs, extreme integers, float, Unicode/control string, integer enum; buffer order 1,0 | 0ac6c683230442d78b06fa3b11712848 | 80 exact aligned rows; affine-close and string-length references agree |
| Empty string and valid zero output | a4f74bb2382444958ed800d93dc09b98 | 80 rows; zero string-length buffer preserved |
| Explicit custom sentinel policy | b75e49065c5d42448613cbee1b3a3cca | 80 rows; 17 valid zeros, 16 raw -999 sentinels; derived missing count 32 |
| Waddah defaults, buffers 0/1/2 in one job | 2737342c4c834ddb9733e661cde313f9 | All 500 values per buffer exactly match the retained default pilot |
| Waddah Fast_MA=10, BBDeviation=2.5, Sensetive=100 | 47f5c4d5ac044ff3a3b20baa21724e96 | 500 rows per buffer match independent price calculations |
| Known unusable buffer 3 alongside buffer 0 | 38bf680d28864143bf3434a587fb75be | Whole job failed after two attempts; no COMPLETE |
| Changed parameter sidecar with original hash | 8d559cdb31cb47f595f4e4197ed9dc4f | Rejected before attempt one; no COMPLETE |
| Cancellation of an active protocol-2 request | b0739326a13f42c09dfc18007619a471 | Cancelled on attempt one; no COMPLETE |

For the edited Waddah configuration the reference uses EMA10-minus-EMA20,
negative absolute change times 100, and -5 times population rolling 10-close
standard deviation. Maximum absolute errors: buffer 0 **7.387940086089895e-12**,
buffer 1 **4.440892098500626e-14**, buffer 2 **0**; tolerance 1e-10. The reference
retains 2,500 earlier closes before the output window. This is a measured sample
comparison, not a universal warmup or repainting guarantee.

The actual saved-configuration CLI path was separately verified with job
a3b43340926844729df5cd08dce5b1e3. It exported all three 500-row buffers and
analysed buffer_2 explicitly with warmup=100: 399 eligible one-bar observations.
This verifies units and plumbing, not predictive significance.

Backward compatibility was separately checked on the final bridge: the legacy
four-case lifecycle suite and actual duplicate-worker/restart/committed-replay
suite both passed again. Restored legacy probe:
ad880393eb9b4fc0bb6165e21ac00922. The research worker remains on EURUSD_o M5;
the secondary XAUUSD_o M1 chart is empty of advisors. No permissions changed.

Earlier trials remain retained. One run rejected color's returned type before
the native alias was established. Another acceptance-script assertion wrongly
expected equal fixture-class counts in every 80-bar window; actual timestamps
cross gaps and classes need not be equally frequent. The assertion was corrected
to derive expected counts from the exact source timestamps, without modifying
or deleting market data. Neither failed trial is counted as a passing suite.

## Tests and GUI evidence

**110 tests passed in 3.21 seconds**, zero skipped. Coverage includes primitive
bounds, float32 and alias validation, Unicode/empty strings, sidecar publication,
mixed/duplicate configuration rejection, schema migration, immutable clones,
library enablement/hash checks, semantic bundle corruption, sentinel-derived
views, CLI preset/enqueue and Qt editing/buffer selection.

The actual 12-input Waddah editor and 500-row selected-buffer Returns tab were
rendered offscreen and visually inspected. These are not full interactive
desktop/installer acceptance. Source-order buffer selection was tested with
reversed indices, not just 0/1/2 order.

Persistent summary: [evidence/phase2-configured.json](evidence/phase2-configured.json).
Reproduce the live suite only on the normal desktop with an idle selected
terminal and the compiled fixtures:

~~~powershell
.\.venv\Scripts\python.exe scripts/validate_configured_mt5.py --terminal-data <selected-data-directory> --waddah-run artifacts/waddah-pilot-ce20835848e0 --output artifacts/configured-new-run.json
~~~

See [the user guide](USER_GUIDE.md) for normal configuration and extraction
commands. Primary references: [IndicatorCreate](https://www.mql5.com/en/docs/series/indicatorcreate),
[MqlParam](https://www.mql5.com/en/docs/constants/structures/mqlparam),
[data types](https://www.mql5.com/en/docs/constants/indicatorconstants/enum_datatype)
and [IndicatorParameters](https://www.mql5.com/en/docs/series/indicatorparameters).
The alias table and numeric results above are supported by actual terminal runs.

## Remaining work

Still Phase 2: full buffer wizard/bounded probes and raw/plot previews, richer
manual metadata/enum choices, parameter lists/ranges, applied-price/source
adapters, shifted/MTF availability adapters, all example profile families and
the visual/safe-AST feature/signal builder. GUI-driven terminal/job controls
also remain required. Phases 3–7 have not started. Historical UTC/DST mapping,
runtime EX5 hashing and cold terminal-process restart remain unverified.
