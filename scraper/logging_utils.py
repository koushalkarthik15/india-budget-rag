"""Logging helpers for scraper runs."""

from __future__ import annotations

import logging
import logging.config
from pathlib import Path

from scraper.models import LoggingConfig
from scraper.utils import ensure_directory


def configure_logging(settings: LoggingConfig) -> None:
    """Configure console and rotating file logging."""

    ensure_directory(Path(settings.log_file).parent)
    logging.config.dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "standard": {
                    "format": "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
                }
            },
            "handlers": {
                "console": {
                    "class": "logging.StreamHandler",
                    "level": settings.level,
                    "formatter": "standard",
                },
                "file": {
                    "class": "logging.handlers.RotatingFileHandler",
                    "level": settings.level,
                    "formatter": "standard",
                    "filename": str(settings.log_file),
                    "maxBytes": settings.max_bytes,
                    "backupCount": settings.backup_count,
                    "encoding": "utf-8",
                },
            },
            "root": {
                "level": settings.level,
                "handlers": ["console", "file"],
            },
        }
    )
