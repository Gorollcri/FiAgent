"""Tool definitions and schemas."""
from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Optional


@dataclass
class ToolSchema:
    """Tool schema definition."""

    name: str
    description: str
    parameters: dict  # JSON Schema format
    required: list[str] = None
    source: str = "local"
    server_name: str | None = None
    raw_schema: dict | None = None

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return asdict(self)


@dataclass
class ToolResult:
    """Result of tool execution."""

    tool_name: str
    success: bool
    result: Any
    error: str = None
    execution_time_ms: float = None
    source: str | None = None
    server_name: str | None = None

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return asdict(self)
