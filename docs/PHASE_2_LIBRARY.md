# Phase 2, first slice: indicator library

Historical first-slice report. The subsequent
[configured extraction slice](PHASE_2_CONFIGURATIONS.md) implements typed settings,
presets, the input editor and multi-buffer jobs, and migrates this catalog to schema 2.

Implemented: confined recursive EX5 inventory, immutable binary definitions,
duplicate-filename distinction, search, favourite/enabled preferences, refresh,
scan cancellation and the integrated Library tab. No indicator is executed by
scanning. Parameter editing, probes, saved configurations, multi-buffer extraction
and the signal builder remain required subsequent Phase 2 slices.

## Actual environment findings

The selected terminal's MQL5/Indicators folder contained **184 EX5 files in 29
directories**, scanned with no reported issues in **0.3325 seconds** on this
machine. This measures a local scan, not a general large-job benchmark.

There are **four paths** named waddah_attar_explosion.ex5, with **two different
binary hashes**. The selected research version remains the ForexPredictor native
Shared Projects path, hash eb8f5374790222245508c8a480939c687e1a024fa73eaec1c5e1143aab1a0e46.
Two older copies have hash 9d7b3719e894252f806cf83195b10f8e851b3ecb6b6b64e4313c6dfa229dee2b.
The library keeps every path distinct. No old copy is treated as the tested build.

The real Qt Library tab rendered all four search matches under their folder
hierarchy and labelled them **Unprobed**. Offscreen rendering was visually
inspected; it is not full interactive desktop acceptance.

## Architecture and behavior

- `library.py` is independent of Qt and MT5. It reads only the explicitly selected
  inventory directory, skips symlinks/reparse points, confines resolved paths,
  hashes in 1-MiB chunks and rejects files that change while being hashed.
  Oversized, inaccessible or skipped paths are reported with reasons.
- IndicatorDefinition identity includes schema version, selected-directory scope,
  exact relative EX5 path and binary SHA-256. Mtime/size are diagnostics. The
  location identity omits the binary hash so preferences survive binary updates.
- `data/library.sqlite3` is a dedicated version-1 catalog; the dataset catalog is
  unchanged. Definitions are immutable. Current observations, enabled/favourite
  preferences and scan audit records are separate. Connections are closed
  explicitly, schema creation and inventory publication are transactional, and
  unknown future schema versions are rejected.
- A successful refresh preserves preferences and marks previously known but
  unobserved files explicitly. Such a flag is not proof of deletion; permissions
  may have prevented observation. Failed/cancelled scans keep the previous
  inventory, and their audit records are retained when the catalog is writable.
- The Qt page runs scanning in QThread, exposes progress/cancel/error states,
  restores the last successful directory, and retains the ten-tab workspace.
  Search is case-insensitive; a full relative path and hash are available in
  tooltips. Favourite and enabled checkboxes are persistent preferences.

Enablement currently controls library filtering and records a selection
preference. The legacy explicit-path Phase 1 enqueue command does not yet consult
this catalog. Phase 2 configuration/job integration must enforce enabled choices
before it offers library-driven extraction. A file inventory alone establishes
neither buffer count nor successful loading or semantic meaning. All discovered
files remain capability=unprobed until a separate verified probe is implemented.

## Use and actual test commands

GUI: open the application, select **Indicator Library & Configurations**, choose
the intended MQL5/Indicators folder and press **Refresh library**. Search by name
or folder path, then use favourite/enabled checkboxes and filters.

CLI equivalents:

~~~powershell
.\.venv\Scripts\python.exe -m indicator_lab library scan '<selected-terminal-data>\MQL5\Indicators'
.\.venv\Scripts\python.exe -m indicator_lab library list --search waddah_attar_explosion
.\.venv\Scripts\python.exe -m indicator_lab library set <location-id> --favourite yes --enabled no
.\.venv\Scripts\python.exe -m indicator_lab library list --favourites
~~~

Replace placeholders; location_id comes from scan/list JSON. Override the
catalog before the subcommand with `library --database <path> scan ...` when
working with a separate project. The default maximum binary size is 256 MiB;
scan --max-binary-bytes changes that explicit limit.

Tests cover duplicate paths, exact hashes, binary identity changes with preserved
preferences, failed/cancelled refresh retention, unobserved files, permission and
size errors, actual Windows junction loops/outside targets, reparse classification,
changed files during hashing, immutable-definition mismatch/rollback, schema
rejection, CLI persistence and real Qt background scanning/search/preferences.
Test EX5 bytes are explicitly synthetic file fixtures and are not compilation
evidence. The initial Qt test had an incorrect iterator import; it was corrected,
then the full suite passed. No test is skipped in the accepted run.
Final full run: **86 passed, zero skipped, 2.39 seconds**. Python compileall
and git diff --check also passed; the indicator submodule and supplied
specification bytes remain unchanged.

Local evidence: artifacts/library-native-scan.json, library-native-summary.json,
library-native-gui.png and pytest-library.xml. Persistent summary:
[evidence/phase2-library.json](evidence/phase2-library.json).

Next: typed parameter metadata/configuration identities and presets, followed by
actual MQL parameterized multi-buffer extraction, bounded probes, causal buffer
adapters, profiles and the visual/safe-expression signal builder. Every remaining
Phase 2 acceptance condition and all later phases remain in FUTURE_WORK.md.
