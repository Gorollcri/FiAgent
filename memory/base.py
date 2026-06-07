"""Memory system base classes and data structures."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Any, Optional


@dataclass
class ConversationTurn:
    """A single turn in the conversation."""

    turn_id: str
    timestamp: str  # ISO format datetime
    user_input: str
    agent_response: str
    metadata: dict = None

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return asdict(self)

    @staticmethod
    def from_dict(data: dict) -> ConversationTurn:
        """Create from dictionary."""
        return ConversationTurn(**data)


@dataclass
class MemoryRetrievalResult:
    """Result of memory retrieval."""

    summary: str  # L2 summary
    recent_turns: list[ConversationTurn]  # L1 recent turns
    metadata: dict = None  # L1/L2 size and trigger info


class BaseMemory(ABC):
    """Abstract base class for memory systems."""

    @abstractmethod
    def retrieve(self, query: str = "") -> dict:
        """Retrieve memory.

        Returns:
            dict with keys: summary, recent_turns, metadata
        """
        raise NotImplementedError

    @abstractmethod
    def write(self, user_input: str, output: str) -> None:
        """Write a new turn to memory."""
        raise NotImplementedError

    @abstractmethod
    def clear(self) -> None:
        """Clear all memory."""
        raise NotImplementedError
