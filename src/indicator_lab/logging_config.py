"""Small structured stderr logger; research outputs stay on stdout."""
from datetime import datetime, timezone
import json
import logging
import sys


class JsonFormatter(logging.Formatter):
    def format(self, record):
        return json.dumps({
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname, "event": getattr(record, "event", "message"),
            "command": getattr(record, "command", None), "message": record.getMessage(),
        }, ensure_ascii=False)


def command_logger() -> logging.Logger:
    logger = logging.getLogger("indicator_lab.cli")
    logger.handlers.clear()
    logger.propagate = False
    logger.setLevel(logging.INFO)
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    return logger
