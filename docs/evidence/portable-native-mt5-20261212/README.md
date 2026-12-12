# Portable runtime native MT5 probe

On 2026-12-12, the previously checksum-verified `b0b0d88` candidate was run
from an extracted path containing spaces using its own Python 3.12.16 runtime.
The probe connected to the running LiteFinance-MT5-Demo terminal, discovered
380 symbols including EURUSD_o, and used MetaEditor 5.0.0.6380 to compile the
packaged worker into a newly created scratch terminal-data tree. The compilation
reported zero errors and zero warnings. `result.json` records only the scoped
technical results and hashes; it contains no account identifier.

The following command is an example; use an existing extracted package, its
original ZIP, the running terminal executable and a **nonexistent** scratch
directory. Invoke the package runtime rather than another Python installation:

```powershell
& "$package\runtime\python.exe" docs\evidence\portable-native-mt5-20261212\probe.py $package $archive $terminal $scratch
```

The probe calls the application's normal terminal discovery and portable-worker
compiler. It writes compiler state under the extracted package and scratch tree,
so use a disposable package copy. It does not attach a worker, change the real
terminal's MQL5 directory, submit orders or change account settings. This evidence
does not establish fresh-machine acceptance, live chart preparation, historical
UTC alignment or a successful extraction from this particular package. The
previously retained historical native extraction evidence is a separate check.
