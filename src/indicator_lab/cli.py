from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import uuid

from .bridge import (cancel, discover_terminal, submit, terminal_identity,
                     terminal_mailbox, wait_for_job)
from .domain import ExtractionRequest, TIMEFRAMES, canonical_json, digest
from .fixtures import create_synthetic_bundle
from .logging_config import command_logger
from .storage import import_bundle, load_bundle
from .targets import analysis_summary


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(description="MT5 Indicator Research Lab — simulated research only")
    commands = root.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="create explicit deterministic synthetic bundle")
    demo.add_argument("destination", type=Path)
    analyze = commands.add_parser("analyze", help="validate bundle and calculate exact close targets")
    analyze.add_argument("bundle", type=Path)
    analyze.add_argument("--horizons", nargs="+", type=int, default=[1, 2, 3, 5, 10])
    analyze.add_argument("--output", type=Path, required=True)
    importer = commands.add_parser("import", help="preserve raw bundle and convert to Parquet")
    importer.add_argument("bundle", type=Path)
    importer.add_argument("--store", type=Path, default=Path("data"))
    gui = commands.add_parser("gui", help="launch integrated desktop shell")
    gui.add_argument("--bundle", type=Path)
    discovery = commands.add_parser("discover", help="read terminal status and actual symbols")
    discovery.add_argument("--terminal", type=Path, required=True)
    discovery.add_argument("--timeout-ms", type=int, default=60000)
    enqueue = commands.add_parser("enqueue", help="submit one default single-buffer extraction")
    enqueue.add_argument("--terminal-data", type=Path, required=True)
    enqueue.add_argument("--symbol", required=True, help="exact broker symbol, never guessed")
    enqueue.add_argument("--timeframe", choices=TIMEFRAMES, default="H1")
    enqueue.add_argument("--start", type=int, required=True, help="MQL5 source-clock integer, inclusive")
    enqueue.add_argument("--stop", type=int, required=True, help="MQL5 source-clock integer, inclusive")
    enqueue.add_argument("--custom", default="", help="zero-shift Indicators-relative EX5 path without extension")
    enqueue.add_argument("--buffer", type=int, default=0)
    enqueue.add_argument("--period", type=int, default=14)
    enqueue.add_argument("--warmup", type=int, default=20)
    enqueue.add_argument("--attempts", type=int, default=30)
    for command in ("wait", "cancel"):
        sub = commands.add_parser(command)
        sub.add_argument("--terminal-data", type=Path, required=True)
        sub.add_argument("--job", required=True)
        if command == "wait":
            sub.add_argument("--timeout", type=float, default=65.0)
    return root


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    logger = command_logger()
    try:
        if args.command == "demo":
            print(create_synthetic_bundle(args.destination))
        elif args.command == "analyze":
            dataset = load_bundle(args.bundle)
            frame, summaries = analysis_summary(dataset.bars, args.horizons)
            args.output.mkdir(parents=True, exist_ok=False)
            frame.to_parquet(args.output / "targets.parquet", index=False)
            report = {"dataset_id": dataset.dataset_id, "horizons": args.horizons,
                      "diagnostics": dataset.diagnostics, "results": summaries}
            (args.output / "summary.json").write_bytes(canonical_json(report))
            print(json.dumps(report, indent=2, allow_nan=False))
        elif args.command == "import":
            dataset, location = import_bundle(args.bundle, args.store)
            print(json.dumps({"dataset_id": dataset.dataset_id, "location": str(location),
                              "diagnostics": dataset.diagnostics}, indent=2))
        elif args.command == "discover":
            print(json.dumps(discover_terminal(args.terminal, timeout_ms=args.timeout_ms), indent=2, ensure_ascii=False))
        elif args.command == "enqueue":
            terminal_id = terminal_identity(args.terminal_data)
            kind = "custom_default" if args.custom else "builtin_ma"
            # Validate relative path before ever touching an indicator file.
            request = ExtractionRequest(
                uuid.uuid4().hex, terminal_id, args.symbol, args.timeframe, args.start, args.stop,
                kind, args.custom, args.buffer, args.period, args.warmup, args.attempts,
                "0" * 64 if args.custom else "")
            if args.custom:
                indicators = (args.terminal_data / "MQL5" / "Indicators").resolve(strict=True)
                indicator = (indicators / (args.custom.replace("\\", "/") + ".ex5")).resolve(strict=True)
                if not indicator.is_relative_to(indicators):
                    raise ValueError("custom indicator resolves outside selected Indicators directory")
                request = ExtractionRequest(**{**request.to_dict(), "indicator_sha256": digest(indicator.read_bytes())})
            location = submit(terminal_mailbox(args.terminal_data), request)
            print(json.dumps({"job_id": request.job_id, "location": str(location)}, indent=2))
        elif args.command == "wait":
            location = wait_for_job(terminal_mailbox(args.terminal_data), args.job, args.timeout)
            dataset = load_bundle(location)
            print(json.dumps({"bundle": str(location), "diagnostics": dataset.diagnostics}, indent=2))
        elif args.command == "cancel":
            cancel(terminal_mailbox(args.terminal_data), args.job)
        elif args.command == "gui":
            from .gui import launch
            return launch(args.bundle)
        logger.info("Command completed", extra={"event": "command_completed", "command": args.command})
        return 0
    except (ValueError, OSError, RuntimeError, TimeoutError, ImportError) as error:
        logger.error(str(error), extra={"event": "command_failed", "command": args.command})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
