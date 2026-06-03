"""Central logging setup — plain-English logs anyone can follow.

Goals
-----
* One call (``setup_logging()``) configures everything.
* Logs go to BOTH the console and a rotating file (``logs/rm_copilot.log``).
* Messages are written for a *non-technical* reader: full sentences,
  friendly icons, and no code jargon — e.g. "The agent decided to search the
  customer database" rather than "invoking query_customers tool".
* Secrets (API keys) are never logged.

Usage
-----
    from logging_config import setup_logging, get_logger
    setup_logging()
    log = get_logger("agent")
    log.info("The agent started working on the request.")
"""
from __future__ import annotations

import logging
import logging.handlers
import os
from pathlib import Path

# Friendly component labels keyed by logger name, so a reader sees
# "Agent" / "Database" instead of "agent.orchestrator".
_FRIENDLY = {
    "app": "Server",
    "http": "Web Request",
    "agent": "Agent",
    "agent.trace": "Agent",
    "llm": "AI Provider",
    "tools": "Tools",
    "service.customer": "Customers",
    "service.transaction": "Transactions",
    "service.scoring": "Scoring",
    "service.product": "Products",
    "service.messaging": "Messaging",
    "service.compliance": "Compliance",
    "db": "Database",
    "ml": "ML Model",
}

_CONFIGURED = False


class FriendlyFormatter(logging.Formatter):
    """Readable one-line format: time | LEVEL | Component | message."""

    LEVEL_LABEL = {
        "DEBUG": "detail ",
        "INFO": "info   ",
        "WARNING": "warning",
        "ERROR": "ERROR  ",
        "CRITICAL": "CRITICAL",
    }

    def format(self, record: logging.LogRecord) -> str:
        ts = self.formatTime(record, "%Y-%m-%d %H:%M:%S")
        level = self.LEVEL_LABEL.get(record.levelname, record.levelname)
        component = _FRIENDLY.get(record.name, record.name)
        msg = record.getMessage()
        line = f"{ts} | {level} | {component:<12} | {msg}"
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


def setup_logging(level: str | None = None, log_dir: Path | None = None) -> None:
    """Configure root logging once. Safe to call multiple times."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    level_name = (level or os.getenv("LOG_LEVEL", "INFO")).upper()
    log_level = getattr(logging, level_name, logging.INFO)

    root = logging.getLogger()
    root.setLevel(log_level)
    # Clear any handlers a library may have attached so our format wins.
    root.handlers.clear()

    formatter = FriendlyFormatter()

    # Console (stdout) ----------------------------------------------------
    console = logging.StreamHandler()
    console.setFormatter(formatter)
    console.setLevel(log_level)
    root.addHandler(console)

    # Rotating file -------------------------------------------------------
    base = log_dir or Path(__file__).resolve().parent / "logs"
    base.mkdir(parents=True, exist_ok=True)
    file_handler = logging.handlers.RotatingFileHandler(
        base / "rm_copilot.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(log_level)
    root.addHandler(file_handler)

    # Quiet the noisy, ugly default request logger from Flask's dev server —
    # we emit our own readable request lines instead (see app.py).
    logging.getLogger("werkzeug").setLevel(logging.WARNING)

    _CONFIGURED = True
    get_logger("app").info(
        f"Logging is ready. Level = {level_name}. "
        f"A copy of every log line is saved to: {base / 'rm_copilot.log'}"
    )


def get_logger(name: str) -> logging.Logger:
    """Return a named logger (use one of the keys in _FRIENDLY for a nice label)."""
    return logging.getLogger(name)
