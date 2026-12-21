"""Centralized, secret-safe application logging."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

_CONFIGURED = False


def get_logger(name: str) -> logging.Logger:
    global _CONFIGURED

    logger = logging.getLogger(name)

    if not _CONFIGURED:
        log_dir = Path("logs")
        log_dir.mkdir(parents=True, exist_ok=True)

        handler = RotatingFileHandler(
            log_dir / "aicr.log",
            maxBytes=2_000_000,
            backupCount=5,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter(
            "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
        ))

        root = logging.getLogger("aicr")
        root.setLevel(logging.INFO)
        if not root.handlers:
            root.addHandler(handler)

        _CONFIGURED = True

    logger.setLevel(logging.INFO)
    logger.propagate = True
    return logger
