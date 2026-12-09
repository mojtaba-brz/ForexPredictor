"""Reproduce an MT5 connection attempt without account reads or trading calls."""
from __future__ import annotations

import argparse
import ctypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import struct
import sys
import time


def desktop_name() -> str | None:
    if os.name != "nt":
        return None
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    user = ctypes.WinDLL("user32", use_last_error=True)
    kernel.GetCurrentThreadId.restype = wintypes.DWORD
    user.GetThreadDesktop.argtypes = [wintypes.DWORD]
    user.GetThreadDesktop.restype = wintypes.HANDLE
    user.GetUserObjectInformationW.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
        wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
    ]
    user.GetUserObjectInformationW.restype = wintypes.BOOL
    handle = user.GetThreadDesktop(kernel.GetCurrentThreadId())
    output = ctypes.create_unicode_buffer(512)
    required = wintypes.DWORD()
    if not user.GetUserObjectInformationW(handle, 2, output, ctypes.sizeof(output), ctypes.byref(required)):
        return f"unavailable (Windows error {ctypes.get_last_error()})"
    return output.value


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--terminal", type=Path, default=Path(r"C:\Program Files\MetaTrader 5\terminal64.exe"))
    parser.add_argument("--timeout-ms", type=int, default=60000)
    parser.add_argument("--api-directory", type=Path, help="optional isolated package probe directory")
    parser.add_argument("--output", type=Path, default=Path("artifacts/mt5-diagnostic.json"))
    parser.add_argument("--symbol", help="optional exact broker symbol for a read-only 10-closed-H1-bar probe")
    args = parser.parse_args(argv)
    if not 1000 <= args.timeout_ms <= 120000:
        parser.error("--timeout-ms must be between 1000 and 120000")
    if args.api_directory:
        sys.path.insert(0, str(args.api_directory.resolve(strict=True)))
    import MetaTrader5 as mt5
    report = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "python": sys.executable, "bits": struct.calcsize("P") * 8,
        "desktop": desktop_name(), "pid": os.getpid(),
        "package": mt5.__version__, "package_path": mt5.__file__,
        "terminal_executable": str(args.terminal), "timeout_ms": args.timeout_ms,
    }
    print(json.dumps({"event": "connecting", **report}, indent=2), flush=True)
    started = time.monotonic()
    try:
        report["initialized"] = mt5.initialize(str(args.terminal), timeout=args.timeout_ms)
        report["elapsed_seconds"] = round(time.monotonic() - started, 3)
        if not report["initialized"]:
            report["error"] = mt5.last_error()
        else:
            info = mt5.terminal_info()
            if info is None:
                report["error"] = mt5.last_error()
            else:
                report["terminal"] = {key: getattr(info, key) for key in
                                      ("build", "connected", "path", "data_path", "maxbars")}
                report["version"] = mt5.version()
                symbols = mt5.symbols_get()
                report["symbol_count"] = len(symbols) if symbols is not None else None
                report["eurusd_candidates"] = [s.name for s in symbols if "EURUSD" in s.name.upper()] if symbols else []
                if args.symbol:
                    rates = mt5.copy_rates_from_pos(args.symbol, mt5.TIMEFRAME_H1, 1, 10)
                    report["closed_bar_probe"] = {
                        "symbol": args.symbol, "timeframe": "H1", "start_position": 1,
                        "rows": len(rates) if rates is not None else None,
                        "error": mt5.last_error() if rates is None else None,
                    }
    finally:
        mt5.shutdown()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)
    return 0 if report.get("initialized") and "terminal" in report else 2


if __name__ == "__main__":
    raise SystemExit(main())
