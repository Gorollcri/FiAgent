"""Execution context for Agent runtime."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from memory import ConversationTurn
from tools import ToolResult


@dataclass
class ExecutionContext:
    """Context for a single execution."""

    agent_id: str
    session_id: str
    turn_id: str
    user_input: str
    memory_result: dict  # Memory retrieval result
    executed_tools: list[ToolResult] = field(default_factory=list)
    llm_response: str = ""
    metadata: dict = field(default_factory=dict)
