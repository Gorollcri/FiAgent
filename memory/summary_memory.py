"""L2 Summary Memory - Compressed historical summary."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Optional
from fi_logging import get_logger

from storage import FileStore
from .base import ConversationTurn


class SummaryMemory:
    """L2 Summary Memory - stores compressed summary of past conversations."""

    def __init__(self, agent_id: str, root: str = "memory_store"):
        """Initialize summary memory.

        Args:
            agent_id: Agent identifier
            root: Root directory for storage
        """
        self.agent_id = agent_id
        self.store = FileStore(root)
        self.logger = get_logger()
        self.current_summary = ""
        self.last_update = None

    def _get_summary_key(self, session_id: str) -> str:
        """Get storage key for summary."""
        return f"{self.agent_id}/{session_id}/l2/summary"

    def _get_history_key(self, session_id: str) -> str:
        """Get storage key for full history entries."""
        return f"{self.agent_id}/{session_id}/l2/history"

    def load(self, session_id: str) -> str:
        """Load summary from storage.

        Args:
            session_id: Session identifier

        Returns:
            Summary text or empty string if not found
        """
        try:
            key = self._get_summary_key(session_id)
            data = self.store.load(key)
            if data and isinstance(data, dict):
                self.current_summary = data.get("summary", "")
                self.last_update = data.get("last_update")
                self.logger.debug(f"Loaded summary for {session_id}")
                return self.current_summary
            return ""
        except Exception as e:
            self.logger.error(f"Failed to load summary: {e}")
            return ""

    def retrieve(self, session_id: str, query: str = "") -> str:
        """Retrieve summary.

        Args:
            session_id: Session identifier
            query: Search query (unused in v0)

        Returns:
            Summary text
        """
        if not self.current_summary:
            self.load(session_id)
        return self.current_summary

    def update(
        self,
        session_id: str,
        recent_turns: list[ConversationTurn],
        llm_client=None,
    ) -> str:
        """Update summary by generating new one from recent turns.

        Args:
            session_id: Session identifier
            recent_turns: Recent turns to summarize
            llm_client: LLM client for generating summary (optional)

        Returns:
            Updated summary
        """
        if not recent_turns:
            return self.current_summary

        try:
            if llm_client:
                # Use LLM to generate summary
                summary = self._generate_summary_with_llm(
                    recent_turns, llm_client
                )
            else:
                # Simple rule-based summary
                summary = self._generate_simple_summary(recent_turns)

            self.current_summary = summary
            self.last_update = datetime.now().isoformat()

            # Save to storage
            key = self._get_summary_key(session_id)
            self.store.save(
                key,
                {
                    "summary": summary,
                    "last_update": self.last_update,
                    "turns_count": len(recent_turns),
                },
            )

            self.logger.info(
                f"Updated summary for {session_id} ({len(recent_turns)} turns)"
            )
            return summary
        except Exception as e:
            self.logger.error(f"Failed to update summary: {e}")
            return self.current_summary

    def _generate_simple_summary(
        self, recent_turns: list[ConversationTurn]
    ) -> str:
        """Generate simple summary from recent turns.

        In v0, this is a rule-based summary.
        """
        if not recent_turns:
            return ""

        summary_lines = []
        summary_lines.append("## Conversation Summary")
        summary_lines.append(f"Total turns: {len(recent_turns)}")
        summary_lines.append("")

        # Extract key topics from turns
        for i, turn in enumerate(recent_turns[-3:], 1):  # Last 3 turns
            summary_lines.append(f"**Turn {i}:**")
            # Take first 100 chars of user input and response
            user_preview = turn.user_input[:100] + (
                "..." if len(turn.user_input) > 100 else ""
            )
            summary_lines.append(f"- User: {user_preview}")

        return "\n".join(summary_lines)

    def _generate_summary_with_llm(
        self, recent_turns: list[ConversationTurn], llm_client
    ) -> str:
        """Generate summary using LLM."""
        # Build conversation text
        conv_text = "\n".join(
            [
                f"User: {turn.user_input}\nAgent: {turn.agent_response}"
                for turn in recent_turns
            ]
        )

        # Create prompt
        prompt = f"""Summarize the following conversation concisely, highlighting key topics and decisions:

{conv_text}

Summary:"""

        messages = [{"role": "user", "content": prompt}]

        try:
            response = llm_client.invoke(messages)
            self.logger.debug("Generated summary with LLM")
            return response
        except Exception as e:
            self.logger.error(f"Failed to generate summary with LLM: {e}")
            # Fallback to simple summary
            return self._generate_simple_summary(recent_turns)

    def save_history_entry(
        self, session_id: str, turn: ConversationTurn
    ) -> None:
        """Append a turn to history.

        Args:
            session_id: Session identifier
            turn: ConversationTurn to save
        """
        try:
            key = self._get_history_key(session_id)
            self.store.append(key, turn.to_dict())
            self.logger.debug(f"Saved history entry for {session_id}")
        except Exception as e:
            self.logger.error(f"Failed to save history entry: {e}")

    def clear(self, session_id: str) -> None:
        """Clear summary."""
        self.current_summary = ""
        self.last_update = None
        self.logger.info(f"Cleared summary for {session_id}")
