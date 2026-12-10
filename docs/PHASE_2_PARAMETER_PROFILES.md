# Phase 2: input metadata, parameter plans and example profiles

Verified 2026-12-09 on Windows, MT5/MetaEditor build 6380 and existing worker
0.14. This increment implements explicit parameter semantics and the five
required profile families. Source-handle graphs, calendar-aware MN1, probe shift
metadata, terminal/job GUI controls and remaining usability work remain Phase 2.
Phases 3–7 remain required and unstarted.

## Metadata, defaults and planning

InputMetadata is separate from unchanged IndicatorConfiguration schema 1. It
binds names/labels/descriptions/units, typed defaults, explicit enum choices and
optional numeric bounds to the exact inventoried definition path/hash/scope.
No names, meanings or legal ranges are inferred from EX5. Unsupported types,
duplicate choices, invalid defaults and mismatched layouts fail explicitly.
Default origin is required. Manual declarations do not establish factory truth;
the supplied reference defaults were separately compared to actual native
IndicatorParameters. Waddah defaults match the previously accepted native preset.

The editor supports friendly enum/boolean controls, metadata JSON editing and
import/export, saving immutable metadata aliases, reset to loaded values and
reset to declared defaults. Loading metadata preserves current typed values.
Changing a label leaves the execution configuration unchanged; changing a typed
value creates another immutable configuration. Metadata aliases may move while
old documents remain addressable by ID. Library schema 4 migrates schema 3 and
earlier without replacing saved configurations/preferences; the data catalog
stays schema 1. This is not a complete Phase 5 experiment registry.

ParameterPlan embeds the base configuration and metadata snapshot, explicit
ordered list/range axes and configuration budget. Range endpoints are inclusive
when reached by the step; otherwise the final reached value remains within the
bounds. Decimal stepping avoids repeated floating addition. Descending unsigned
and datetime ranges use a signed step without changing the value type. Native
float32 rounding is explicit; duplicate values after normalization are rejected,
not silently removed. Booleans/strings use explicit lists.

The exact Cartesian estimate precedes iteration. Oversized plans remain
reviewable/savable with within_budget=false, but cannot yield configurations;
no partial selection or hidden pruning occurs. Expansion is lazy and deterministic.
Current bounds: 1–1000 values per axis, at most 63 input positions, 1-MiB documents,
configuration budget 1–100000 (default 1000). Full scalable batching remains Phase 5.
The Qt planner runs validation/preview off the GUI thread, previews at most five
configurations, marks changed plans stale and saves/imports/exports snapshots.
The CLI plan-parameters exports the plan, estimate, preview and checksummed
COMPLETE marker. Neither path submits MT5 jobs or performs statistical selection.
Parameter products do not remove multiplicity; full families/audits remain later.

## Five source-available family templates

The examples are five presets of the new supplied ReferenceProfiles indicator,
not a claim of five arbitrary commercial EX5 integrations. Its scalar applied-
price choices follow [MetaQuotes' price definitions](https://www.mql5.com/en/docs/constants/indicatorconstants/prices).
Colour index is explicitly a separate buffer, as described by
[the native drawing API](https://www.mql5.com/en/docs/customind/indicators_examples/draw_color_histogram).

| Template | Selected buffers | Definition |
|---|---|---|
| Moving average | 0 | SMA of the selected applied price |
| Zero-centred oscillator | 0 | Fast SMA minus slow SMA |
| Two-line crossover | 0,1 | Fast/slow SMA, explicit cross-above/below rules |
| Colour index | 0,1 | Applied-price change; 0 positive, 1 negative, 2 flat |
| Multi-buffer bands | 0,1,2 | SMA centre and +/- width times population rolling std |

Default inputs are family MA=0, fast=5, slow=10, width=2 and Close=1. Equal/reversed
periods and zero band width are legal, preserving constant/zero observations.
Raw zero is not a sentinel in these examples. An undefined relative-band feature
for zero width stays missing. The source uses rolling updates with periodic
recalculation; the independent reference tolerance is 1e-9 price units, with
actual errors recorded below. A forming source bar is never published.

Each JSON template pins path/binary/source hashes, declared metadata, preset
overrides, buffer names/roles, feature and illustrative rule schema. Loading it
does not infer semantics. Saving an unchanged template installs its configuration
and buffer/feature/rule aliases. Edited configurations are saved without silently
rebinding a different family's rules. Arbitrary settings still use the manual
buffer/rule workflow. Rebuilding the EX5 requires explicit template regeneration
and validation; a changed hash does not silently rebind an old profile.

## Actual build, terminal and GUI results

ReferenceProfiles compiled with **0 errors, 0 warnings, 584 ms**. Binary SHA-256:
`bec79e90b47a9e6ff85d31ad3521b9eb2261734948a0debd7629914bfed1f2ab`.
No worker rebuild, advisor replacement or terminal permission change was needed.

The accepted record has **15 completed native checks and one retained negative**:
native factory descriptors, five families, the other six applied-price values,
equal-period oscillator zeros, zero-width bands, a controlled all-missing dataset,
and the unreadable auxiliary-buffer test. Family/price comparisons use 80 closed
EURUSD_o H1 rows and a separately retained 320-bar Python-API reference.
Maximum measured errors: SMA <=5.11e-15, oscillator <=3.11e-15, bands <=1.92e-13;
colour magnitudes/codes match exactly. Native defaults match the declared typed
defaults, and the explicit MA preset exactly matches the default extraction.
All five bound feature/signal templates were evaluated on their actual bundles;
their counts/IDs/trace hashes are retained. No inferential or trading claim follows.

The first request failed with 4802 after the new binary was compiled. Navigator
refresh initially failed because MT5 was minimized at off-screen icon geometry.
The guarded focus helper now restores only the verified terminal before native
input. A successful observed Refresh and later actual extractions establish
recovery; no terminal security settings changed. The original failed job
39949569279c4620a4a43d197155a3c0 remains retained with its ten-attempt failure.

The original auxiliary-buffer test incorrectly expected an accessible all-missing
buffer 3. MT5 instead returned bounded 4806 for job
987ad93f0fc94b869ea6d1a5159d86c7; no COMPLETE exists. This is retained as unreadable,
not absence or missing-value evidence. The 14 completed checks were reread and
revalidated without duplicate submissions. A separate exact one-closed-bar request
to the already verified ReferenceMissing fixture produced one raw NA and no
eligible finite buffer values. The earlier failed test reports were not rewritten.

The actual Qt editor verifies named price selection/reset and typed booleans.
The Waddah example plan varies Fast_MA [10,20], BBDeviation 2.0..3.0 by 0.5 and
Sensetive [100,150]: **2 x 3 x 2 = 12 settings**, budget 12. Terminal job inventory
is unchanged by creating/saving/exporting this plan. Metadata and defaults preserve
the previously accepted Waddah default/fast-10 identities. The
[profile editor](evidence/parameter-profile-editor.png) and
[parameter plan](evidence/parameter-plan.png) were visually inspected.

[Machine-readable evidence](evidence/phase2-parameters.json) records accepted and
failed jobs, hashes, family traces, compiler output, GUI and tests. Accepted native
summary: artifacts/profiles-native-accepted/state.json; earlier failures remain
in profiles-native-001/002. Qt evidence: artifacts/parameters-gui-002.

## Validation and remaining work

**268 tests passed in 8.00 seconds, zero skipped.** New coverage includes immutable
metadata/schema migration, friendly defaults/reset, import preserving edits,
exact inclusive/descending ranges, duplicate float32 values, huge Cartesian
estimates without expansion, budgets, five template bindings and Qt/CLI plan
flows without terminal submission. Python compileall, diff checks and retained
evidence verification pass. This does not establish interactive release acceptance,
arbitrary indicator/broker compatibility, statistical validity or profitability.

~~~powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/compile.ps1 -Sources ReferenceProfiles
.\.venv\Scripts\python.exe scripts/make_example_profiles.py
.\.venv\Scripts\python.exe -m pytest -q --junitxml=artifacts/pytest-parameters.xml
.\.venv\Scripts\python.exe scripts/validate_parameter_evidence.py --terminal-data <selected-terminal-data-directory>
~~~

The native validator supports a new explicit run or --resume-report to reread
terminal cases and complete the remaining controlled case. Observation timeouts
continue watching the same UUID. The evidence verifier submits no job.
Handle-valued applied-price/source dependencies, internal multi-symbol/MTF
adapters, calendar MN1 and terminal/job GUI controls remain required Phase 2 work.
