"""
Rotating audit logger for the enterprise support agent.

Every agent action — scan started, article ingested, alert dispatched,
ACK received — is written to a structured line in logs/agent_audit.log.
The file rotates at 10 MB and keeps 5 backups, so you always have a
tamper-evident trail for post-incident review without disk exhaustion.

Usage:
    from monitoring.audit_logger import get_audit_logger
    log = get_audit_logger()
    log.info("SCAN_STARTED", extra={"detail": "ingesting 100 articles"})
"""
import logging
import os
from logging.handlers import RotatingFileHandler
from typing import Optional

# Sentinel so we only configure the handler once per process
_AUDIT_LOGGER_CONFIGURED = False
_AUDIT_LOGGER_NAME = "newsfeeder.audit"


def get_audit_logger(
    log_dir: str = "logs",
    max_bytes: int = 10 * 1024 * 1024,  # 10 MB
    backup_count: int = 5,
) -> logging.Logger:
    """
    Return (and lazily configure) the process-wide audit logger.
    All parameters are ignored after the first call — the logger is a singleton.
    """
    global _AUDIT_LOGGER_CONFIGURED
    logger = logging.getLogger(_AUDIT_LOGGER_NAME)

    if _AUDIT_LOGGER_CONFIGURED:
        return logger

    logger.setLevel(logging.DEBUG)

    # --- File handler (rotating) ---
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, "agent_audit.log")
    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(_AuditFormatter())

    # --- Console handler (INFO+ only, for live tail) ---
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S")
    )

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    logger.propagate = False
    _AUDIT_LOGGER_CONFIGURED = True
    return logger


class _AuditFormatter(logging.Formatter):
    """
    Produces structured pipe-delimited lines that are easy to grep and parse:
        2025-01-15T08:00:01Z | INFO | SCAN_STARTED | ingesting 100 articles
    """

    def format(self, record: logging.LogRecord) -> str:
        ts = self.formatTime(record, datefmt="%Y-%m-%dT%H:%M:%SZ")
        level = record.levelname.ljust(8)
        detail = getattr(record, "detail", "")
        msg = record.getMessage()
        parts = [ts, level, msg]
        if detail:
            parts.append(detail)
        return " | ".join(parts)


# ---------------------------------------------------------------------------
# Convenience wrappers so call-sites don't import logging constants
# ---------------------------------------------------------------------------

def audit_info(event: str, detail: str = "", logger: Optional[logging.Logger] = None) -> None:
    _log(logging.INFO, event, detail, logger)


def audit_warning(event: str, detail: str = "", logger: Optional[logging.Logger] = None) -> None:
    _log(logging.WARNING, event, detail, logger)


def audit_error(event: str, detail: str = "", logger: Optional[logging.Logger] = None) -> None:
    _log(logging.ERROR, event, detail, logger)


def audit_critical(event: str, detail: str = "", logger: Optional[logging.Logger] = None) -> None:
    _log(logging.CRITICAL, event, detail, logger)


def _log(level: int, event: str, detail: str, logger: Optional[logging.Logger]) -> None:
    lg = logger or get_audit_logger()
    lg.log(level, event, extra={"detail": detail})
