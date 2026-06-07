"""Logging configuration for fiAgent."""
from __future__ import annotations

import logging
import json
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional


# Default rotation policy: 10 MB per file, keep 5 backups
_DEFAULT_MAX_BYTES = 10 * 1024 * 1024  # 10 MB
_DEFAULT_BACKUP_COUNT = 5


class DevLogger:
    """Development logger manager."""

    _logger: Optional[logging.Logger] = None
    _message_logger: Optional[logging.Logger] = None

    @classmethod
    def configure(
        cls,
        level: int = logging.INFO,
        log_file: Optional[str] = None,
        log_to_console: bool = True,
        max_bytes: int = _DEFAULT_MAX_BYTES,
        backup_count: int = _DEFAULT_BACKUP_COUNT,
    ) -> logging.Logger:
        """Configure the main logger with rotating file handler.

        Args:
            level: Logging level
            log_file: Path to log file (None to disable file logging)
            log_to_console: Whether to also log to stdout
            max_bytes: Max bytes per log file before rotation (default 10 MB)
            backup_count: Number of rotated backups to keep (default 5)
        """
        cls._logger = logging.getLogger("fiagent")
        cls._logger.setLevel(level)

        # Clear existing handlers
        cls._logger.handlers.clear()

        # Console handler
        if log_to_console:
            console_handler = logging.StreamHandler(sys.stdout)
            console_handler.setLevel(level)
            formatter = logging.Formatter(
                "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
            console_handler.setFormatter(formatter)
            cls._logger.addHandler(console_handler)

        # Rotating file handler
        if log_file:
            file_path = Path(log_file)
            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                file_path,
                maxBytes=max_bytes,
                backupCount=backup_count,
                encoding="utf-8",
            )
            file_handler.setLevel(level)
            formatter = logging.Formatter(
                "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
            file_handler.setFormatter(formatter)
            cls._logger.addHandler(file_handler)

        return cls._logger

    @classmethod
    def get_logger(cls) -> logging.Logger:
        """Get the main logger."""
        if cls._logger is None:
            cls._logger = logging.getLogger("fiagent")
            if not cls._logger.handlers:
                cls._logger.addHandler(logging.NullHandler())
        return cls._logger

    @classmethod
    def configure_message_logger(
        cls,
        log_file: str,
        max_bytes: int = _DEFAULT_MAX_BYTES,
        backup_count: int = _DEFAULT_BACKUP_COUNT,
    ) -> logging.Logger:
        """Configure logger for message payloads with rotation.

        Args:
            log_file: Path to message log file
            max_bytes: Max bytes per log file before rotation (default 10 MB)
            backup_count: Number of rotated backups to keep (default 5)
        """
        cls._message_logger = logging.getLogger("fiagent.messages")
        cls._message_logger.setLevel(logging.DEBUG)
        cls._message_logger.handlers.clear()
        cls._message_logger.propagate = False

        file_path = Path(log_file)
        file_path.parent.mkdir(parents=True, exist_ok=True)

        file_handler = RotatingFileHandler(
            file_path,
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
        file_handler.setLevel(logging.DEBUG)
        formatter = logging.Formatter(
            "%(asctime)s - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        file_handler.setFormatter(formatter)
        cls._message_logger.addHandler(file_handler)

        return cls._message_logger

    @classmethod
    def get_message_logger(cls) -> logging.Logger:
        """Get the message logger."""
        if cls._message_logger is None:
            cls._message_logger = logging.getLogger("fiagent.messages")
            if not cls._message_logger.handlers:
                cls._message_logger.addHandler(logging.NullHandler())
        return cls._message_logger


def get_logger() -> logging.Logger:
    """Convenience function to get the main logger."""
    return DevLogger.get_logger()


def get_message_logger() -> logging.Logger:
    """Convenience function to get the message logger."""
    return DevLogger.get_message_logger()


def configure_logging(
    level: int = logging.INFO,
    log_file: Optional[str] = None,
    log_to_console: bool = True,
) -> logging.Logger:
    """Convenience function to configure logging."""
    return DevLogger.configure(level, log_file, log_to_console)


def log_json(logger: logging.Logger, event: str, payload: dict, level: int = logging.DEBUG) -> None:
    """Write a compact structured JSON log entry."""
    logger.log(
        level,
        "%s %s",
        event,
        json.dumps(payload, ensure_ascii=False, default=str),
    )
