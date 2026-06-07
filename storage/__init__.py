"""File-based memory storage implementation."""
from __future__ import annotations

import json
from abc import ABC, abstractmethod
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from fi_logging import get_logger


class BaseStore(ABC):
    """Abstract base class for storage backends."""

    @abstractmethod
    def save(self, key: str, data: Any) -> None:
        """Save data with a key."""
        raise NotImplementedError

    @abstractmethod
    def load(self, key: str) -> Any:
        """Load data by key."""
        raise NotImplementedError

    @abstractmethod
    def exists(self, key: str) -> bool:
        """Check if key exists."""
        raise NotImplementedError

    @abstractmethod
    def delete(self, key: str) -> None:
        """Delete data by key."""
        raise NotImplementedError


class FileStore(BaseStore):
    """File system based storage using JSON."""

    def __init__(self, root: str = "memory_store"):
        """Initialize file store.

        Args:
            root: Root directory for storage
        """
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.logger = get_logger()

    def _get_path(self, key: str) -> Path:
        """Get file path for a key.

        Key format: agent_id/session_id/type/name
        """
        parts = key.split("/")
        path = self.root.joinpath(*parts)
        return path.with_suffix(".json") if not path.suffix else path

    def save(self, key: str, data: Any) -> None:
        """Save data to file.

        Args:
            key: Storage key (agent_id/session_id/type/name)
            data: Data to save (will be JSON serialized)
        """
        try:
            path = self._get_path(key)
            path.parent.mkdir(parents=True, exist_ok=True)

            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)

            self.logger.debug(f"Saved data to {path}")
        except Exception as e:
            self.logger.error(f"Failed to save {key}: {e}")
            raise

    def load(self, key: str) -> Any:
        """Load data from file.

        Args:
            key: Storage key

        Returns:
            Loaded data or None if not found
        """
        try:
            path = self._get_path(key)
            if not path.exists():
                self.logger.debug(f"File not found: {path}")
                return None

            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)

            self.logger.debug(f"Loaded data from {path}")
            return data
        except Exception as e:
            self.logger.error(f"Failed to load {key}: {e}")
            return None

    def exists(self, key: str) -> bool:
        """Check if key exists."""
        path = self._get_path(key)
        return path.exists()

    def delete(self, key: str) -> None:
        """Delete file."""
        try:
            path = self._get_path(key)
            if path.exists():
                path.unlink()
                self.logger.debug(f"Deleted {path}")
        except Exception as e:
            self.logger.error(f"Failed to delete {key}: {e}")
            raise

    def append(self, key: str, data: dict) -> None:
        """Append data to a JSON array file.

        Args:
            key: Storage key
            data: Data to append
        """
        try:
            path = self._get_path(key)
            path.parent.mkdir(parents=True, exist_ok=True)

            if path.exists():
                with open(path, "r", encoding="utf-8") as f:
                    items = json.load(f)
                    if not isinstance(items, list):
                        items = [items]
            else:
                items = []

            items.append(data)

            with open(path, "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False, indent=2)

            self.logger.debug(f"Appended data to {path}")
        except Exception as e:
            self.logger.error(f"Failed to append to {key}: {e}")
            raise
