"""Memory Manager - Coordinates L1 and L2 memory."""
from __future__ import annotations

import uuid
from fi_logging import get_logger
from time import perf_counter

from .base import ConversationTurn, MemoryRetrievalResult
from .working_memory import WorkingMemory
from .summary_memory import SummaryMemory


class MemoryManager:
    """Manages L1 and L2 memory together."""

    def __init__(
        self,
        agent_id: str,
        session_id: str,
        working: WorkingMemory,
        summary: SummaryMemory,
        summary_update_interval: int = 3,
    ):
        """Initialize memory manager.

        Args:
            agent_id: Agent identifier
            session_id: Session identifier
            working: WorkingMemory instance
            summary: SummaryMemory instance
            summary_update_interval: Update summary every N turns
        """
        self.agent_id = agent_id
        self.session_id = session_id
        self.working = working
        self.summary = summary
        self.summary_update_interval = max(1, summary_update_interval)
        self.turn_count = 0
        self.logger = get_logger()

    def retrieve(self, query: str = "") -> dict:
        """Retrieve combined memory.

        Args:
            query: Search query (unused in v0)

        Returns:
            Dictionary with summary and recent_turns
        """
        started_at = perf_counter()
        self.logger.info(f"memory.retrieve.start query_len={len(query)}")

        recent_turns = self.working.get_recent()
        l1_chars = self.working.estimate_size()
        l2_summary = self.summary.retrieve(self.session_id, query)

        elapsed_ms = (perf_counter() - started_at) * 1000
        self.logger.info(
            f"memory.retrieve.done elapsed_ms={elapsed_ms:.2f} "
            f"recent_turns={len(recent_turns)} l1_chars={l1_chars} l2_summary_chars={len(l2_summary)}"
        )

        return {
            "summary": l2_summary,
            "recent_turns": recent_turns,
            "metadata": {
                "l1_chars": l1_chars,
                "l1_turn_count": len(recent_turns),
                "l2_summary_chars": len(l2_summary),
            },
        }

    def write(self, user_input: str, output: str) -> None:
        """Write a new turn to memory.

        Args:
            user_input: User's input
            output: Agent's response
        """
        started_at = perf_counter()
        self.logger.info(
            f"memory.write.start user_chars={len(user_input)} output_chars={len(output)}"
        )

        # Create turn
        turn = self.working.add_turn(user_input, output)
        self.turn_count += 1

        # Save to L2 history
        self.summary.save_history_entry(self.session_id, turn)

        # Check if we should update summary
        if self.turn_count % self.summary_update_interval == 0:
            self.logger.info(
                f"Triggering summary update at turn {self.turn_count}"
            )
            self.summary.update(
                self.session_id,
                self.working.get_all(),
                llm_client=None,
            )

        elapsed_ms = (perf_counter() - started_at) * 1000
        self.logger.info(
            f"memory.write.done elapsed_ms={elapsed_ms:.2f} turn_count={self.turn_count}"
        )

    def load_session(self) -> None:
        """Load session data from storage."""
        self.logger.info(f"Loading session {self.session_id}")
        self.summary.load(self.session_id)

    def clear(self) -> None:
        """Clear all memory."""
        self.logger.warning(f"Clearing memory for {self.session_id}")
        self.working.clear()
        self.summary.clear(self.session_id)
        self.turn_count = 0
