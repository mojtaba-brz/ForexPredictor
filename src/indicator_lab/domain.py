"""Legacy protocol-1 contracts; configured protocol 2 lives in configurations."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import PureWindowsPath
import re

PROTOCOL_VERSION = 1
TIMEFRAMES = {
    **{f"M{n}": (n, n * 60) for n in (1, 2, 3, 4, 5, 6, 10, 12, 15, 20, 30)},
    **{f"H{n}": (16384 + n, n * 3600) for n in (1, 2, 3, 4, 6, 8, 12)},
    "D1": (16408, 86400), "W1": (32769, 604800), "MN1": (49153, None),
}


def next_month_open(source_timestamp: int) -> int:
    """Calendar boundary on the encoded source clock; no UTC mapping claim."""
    current=datetime.fromtimestamp(source_timestamp,timezone.utc)
    year=current.year+(current.month==12)
    month=1 if current.month==12 else current.month+1
    return int(datetime(year,month,1,tzinfo=timezone.utc).timestamp())
REQUEST_FIELDS = (
    "protocol_version", "job_id", "terminal_id", "symbol", "timeframe_code",
    "start", "stop", "kind", "indicator_path", "buffer_index", "ma_period",
    "warmup_rows", "max_attempts", "indicator_sha256",
)


def canonical_json(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class ExtractionRequest:
    job_id: str
    terminal_id: str
    symbol: str
    timeframe: str
    start: int
    stop: int
    kind: str = "builtin_ma"
    indicator_path: str = ""
    buffer_index: int = 0
    ma_period: int = 14
    warmup_rows: int = 20
    max_attempts: int = 30
    indicator_sha256: str = ""
    protocol_version: int = PROTOCOL_VERSION

    def __post_init__(self) -> None:
        if type(self.protocol_version) is not int or self.protocol_version != PROTOCOL_VERSION:
            raise ValueError("unsupported protocol version")
        if not re.fullmatch(r"[a-f0-9]{32}", self.job_id):
            raise ValueError("job_id must be 32 lowercase hex characters")
        if not re.fullmatch(r"[a-f0-9]{16}", self.terminal_id):
            raise ValueError("terminal_id must be 16 lowercase hex characters")
        if not self.symbol or any(ord(c) < 32 or c in ',"/\\' for c in self.symbol):
            raise ValueError("invalid explicit broker symbol")
        if self.timeframe not in TIMEFRAMES:
            raise ValueError("Select a supported MT5 timeframe")
        for value in (self.start, self.stop, self.buffer_index, self.ma_period,
                      self.warmup_rows, self.max_attempts):
            if type(value) is not int:
                raise ValueError("integer request fields must be integers")
        if not 0 < self.start < self.stop <= 32503680000:
            raise ValueError("expected positive source-clock start < stop")
        if not 0 <= self.buffer_index <= 511 or not 1 <= self.ma_period <= 10000:
            raise ValueError("invalid buffer index or MA period")
        if not 0 <= self.warmup_rows <= 100000 or not 1 <= self.max_attempts <= 300:
            raise ValueError("invalid warmup or retry budget")
        if self.kind not in ("builtin_ma", "custom_default"):
            raise ValueError("only builtin_ma and custom_default supported in Phase 1")
        path = PureWindowsPath(self.indicator_path)
        if self.kind == "custom_default":
            if (not self.indicator_path or path.is_absolute() or path.drive or path.root
                    or '..' in path.parts or any(ord(c) < 32 or c in ',\":' for c in self.indicator_path)
                    or path.suffix.lower() == '.ex5'):
                raise ValueError("custom path must be relative to Indicators, without .ex5")
            if not re.fullmatch(r"[a-f0-9]{64}", self.indicator_sha256):
                raise ValueError("custom EX5 requires a pre-submission SHA-256")
        elif self.indicator_path or self.buffer_index != 0:
            raise ValueError("built-in MA has a single declared buffer 0")

    def to_dict(self) -> dict:
        return asdict(self)

    def wire_values(self) -> dict:
        result = self.to_dict()
        result["timeframe_code"] = TIMEFRAMES[self.timeframe][0]
        result["indicator_sha256"] = self.indicator_sha256 or "builtin_not_applicable"
        return {key: result[key] for key in REQUEST_FIELDS}


@dataclass(frozen=True)
class DefaultProfile:
    """One configuration, one buffer; no inferred custom indicator semantics."""
    kind: str
    relative_path: str
    buffer_index: int
    role: str = "unknown_numeric"
    plot_shift: int = 0
    availability_lag_bars: int = 0
    extraction_mode: str = "historical_non_repainting_assumed"
    typed_parameters: tuple = ()
    indicator_sha256: str | None = None

    @property
    def configuration_id(self) -> str:
        return digest(canonical_json(asdict(self)))
