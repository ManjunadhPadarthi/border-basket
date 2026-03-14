"""
Centralized logging configuration for BorderBasket.

Provides:
- Structured JSON logging for production (machine-parseable)
- Colored, human-readable console logging for development
- Rotating file handler so logs persist across restarts
- Correlation ID + user ID injection into every log line
- Per-module log levels
"""

import logging
import logging.handlers
import os
import sys
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
import json

correlation_id_var: ContextVar[str] = ContextVar("correlation_id", default="-")
request_user_id_var: ContextVar[str] = ContextVar("request_user_id", default="-")

LOG_DIR = Path(__file__).resolve().parent.parent / "logs"

SENSITIVE_FIELDS = frozenset({
    "password", "token", "access_token", "refresh_token", "secret",
    "api_key", "authorization", "cookie", "credit_card", "ssn",
    "stripe_secret_key", "jwt_secret_key",
})


def redact_dict(data: dict, depth: int = 0) -> dict:
    if depth > 4:
        return {"_redacted": "max depth"}
    out = {}
    for k, v in data.items():
        if k.lower() in SENSITIVE_FIELDS:
            out[k] = "***REDACTED***"
        elif isinstance(v, dict):
            out[k] = redact_dict(v, depth + 1)
        else:
            out[k] = v
    return out


class ContextFilter(logging.Filter):
    """Injects correlation_id and user_id from contextvars into every record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = correlation_id_var.get("-")  # type: ignore[attr-defined]
        record.user_id = request_user_id_var.get("-")  # type: ignore[attr-defined]
        return True


class JSONFormatter(logging.Formatter):
    """Outputs one JSON object per log line — ideal for log aggregators."""

    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "correlation_id": getattr(record, "correlation_id", "-"),
            "user_id": getattr(record, "user_id", "-"),
            "module": record.module,
            "func": record.funcName,
            "line": record.lineno,
        }
        if record.exc_info and record.exc_info[1]:
            log_entry["exception"] = self.formatException(record.exc_info)
        if hasattr(record, "extra_data"):
            log_entry["data"] = record.extra_data  # type: ignore[attr-defined]
        return json.dumps(log_entry, default=str)


class ColoredConsoleFormatter(logging.Formatter):
    """Human-friendly colored output for terminal / dev mode."""

    COLORS = {
        "DEBUG": "\033[36m",     # cyan
        "INFO": "\033[32m",      # green
        "WARNING": "\033[33m",   # yellow
        "ERROR": "\033[31m",     # red
        "CRITICAL": "\033[1;31m",  # bold red
    }
    RESET = "\033[0m"
    DIM = "\033[2m"

    def format(self, record: logging.LogRecord) -> str:
        color = self.COLORS.get(record.levelname, "")
        cid = getattr(record, "correlation_id", "-")
        uid = getattr(record, "user_id", "-")

        ts = datetime.now(timezone.utc).strftime("%H:%M:%S.%f")[:-3]
        level = f"{color}{record.levelname:<8}{self.RESET}"
        name = f"{self.DIM}{record.name}{self.RESET}"
        cid_str = f"{self.DIM}cid={cid[:8]}{self.RESET}" if cid != "-" else ""
        uid_str = f"{self.DIM}uid={uid[:8]}{self.RESET}" if uid != "-" else ""
        ctx = " ".join(filter(None, [cid_str, uid_str]))
        ctx_block = f" [{ctx}]" if ctx else ""

        msg = record.getMessage()
        base = f"{self.DIM}{ts}{self.RESET} {level} {name}{ctx_block} {msg}"

        if record.exc_info and record.exc_info[1]:
            base += "\n" + self.formatException(record.exc_info)
        return base


def setup_logging(
    level: str = "INFO",
    json_logs: bool = False,
    log_to_file: bool = True,
    log_dir: Path | None = None,
) -> None:
    """
    Call once at application startup (in gateway lifespan).

    Args:
        level: Root log level (DEBUG, INFO, WARNING, ERROR).
        json_logs: True for structured JSON (production), False for colored console (dev).
        log_to_file: Whether to also write logs to rotating files.
        log_dir: Directory for log files. Defaults to <project>/logs/.
    """
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Remove any pre-existing handlers
    root.handlers.clear()

    ctx_filter = ContextFilter()

    # --- Console handler ---
    console = logging.StreamHandler(sys.stdout)
    console.addFilter(ctx_filter)
    if json_logs:
        console.setFormatter(JSONFormatter())
    else:
        console.setFormatter(ColoredConsoleFormatter())
    root.addHandler(console)

    # --- File handlers ---
    if log_to_file:
        target_dir = log_dir or LOG_DIR
        target_dir.mkdir(parents=True, exist_ok=True)

        json_fh = logging.handlers.RotatingFileHandler(
            target_dir / "borderbasket.log",
            maxBytes=10 * 1024 * 1024,  # 10 MB
            backupCount=5,
            encoding="utf-8",
        )
        json_fh.addFilter(ctx_filter)
        json_fh.setFormatter(JSONFormatter())
        root.addHandler(json_fh)

        error_fh = logging.handlers.RotatingFileHandler(
            target_dir / "errors.log",
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        error_fh.setLevel(logging.ERROR)
        error_fh.addFilter(ctx_filter)
        error_fh.setFormatter(JSONFormatter())
        root.addHandler(error_fh)

    # Quieten noisy third-party loggers
    for noisy in ("aiokafka", "kafka", "botocore", "urllib3", "httpcore", "httpx", "watchfiles"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)

    root.info(
        "Logging initialised  level=%s  json=%s  file=%s  dir=%s",
        level, json_logs, log_to_file, log_dir or LOG_DIR,
    )
