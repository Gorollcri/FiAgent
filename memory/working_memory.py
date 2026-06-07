"""L1 Working Memory - Recent conversation turns."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Optional
from fi_logging import get_logger

from .base import ConversationTurn


class WorkingMemory:
    """L1 Working Memory - stores recent N turns in memory."""

    def __init__(self, max_turns: int = 6):
        """Initialize working memory.

        Args:
            max_turns: Maximum number of turns to keep in memory
        """
        self.max_turns = max(1, max_turns)
        self.turns: list[ConversationTurn] = []
        self.logger = get_logger()

    def add_turn(self, user_input: str, agent_response: str) -> ConversationTurn:
        """Add a new turn to working memory.

        Args:
            user_input: User's input
            agent_response: Agent's response

        Returns:
            The created ConversationTurn
        """
        turn_id = f"turn_{len(self.turns)}"
        turn = ConversationTurn(
            turn_id=turn_id,
            timestamp=datetime.now().isoformat(),
            user_input=user_input,
            agent_response=agent_response,
            metadata={},
        )

        self.turns.append(turn)

        # Trim to max_turns (keep only recent ones)
        if len(self.turns) > self.max_turns:
            removed = self.turns.pop(0)
            self.logger.debug(f"Removed oldest turn: {removed.turn_id}")

        return turn

    def get_recent(self, limit: Optional[int] = None) -> list[ConversationTurn]:
        """Get recent turns.

        Args:
            limit: Number of turns to return (default: all)

        Returns:
            List of recent ConversationTurn objects
        """
        if limit is None:
            return self.turns.copy()
        return self.turns[-limit:] if self.turns else []

    def get_all(self) -> list[ConversationTurn]:
        """Get all turns."""
        return self.turns.copy()

    def clear(self) -> None:
        """Clear all working memory."""
        self.logger.info(f"Clearing working memory ({len(self.turns)} turns)")
        self.turns.clear()

    def estimate_size(self) -> int:
        """Estimate memory size in characters."""
        size = 0
        for turn in self.turns:
            size += len(turn.user_input) + len(turn.agent_response)
        return size

    def to_dict(self) -> dict:
        """Export as dictionary."""
        return {
            "max_turns": self.max_turns,
            "turns": [turn.to_dict() for turn in self.turns],
        }

    @staticmethod
    def from_dict(data: dict) -> WorkingMemory:
        """Create from dictionary."""
        mem = WorkingMemory(max_turns=data.get("max_turns", 6))
        for turn_data in data.get("turns", []):
            mem.turns.append(ConversationTurn.from_dict(turn_data))
        return mem
