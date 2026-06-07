"""Adapters for registering MCP tools in the local registry."""
from __future__ import annotations

from typing import Any

from fi_logging import get_logger

from .registry import ToolRegistry
from .schemas import ToolSchema


class MCPToolRegistrar:
    """Registers MCP-discovered tools as local ToolSchema objects."""

    def __init__(self, registry: ToolRegistry) -> None:
        self.registry = registry
        self.logger = get_logger()

    def register_tools(self, server_name: str, tools: list[Any]) -> list[ToolSchema]:
        registered: list[ToolSchema] = []
        for tool in tools:
            schema = self._to_tool_schema(server_name, tool)
            self.registry.register(schema)
            registered.append(schema)

        self.logger.info(
            f"mcp.register_tools.done server={server_name} count={len(registered)}"
        )
        return registered

    def _to_tool_schema(self, server_name: str, tool: Any) -> ToolSchema:
        input_schema = getattr(tool, "inputSchema", None) or {
            "type": "object",
            "properties": {},
        }
        required = input_schema.get("required", [])
        raw_schema = tool.model_dump() if hasattr(tool, "model_dump") else None

        return ToolSchema(
            name=tool.name,
            description=getattr(tool, "description", None) or "",
            parameters=input_schema,
            required=required,
            source="mcp",
            server_name=server_name,
            raw_schema=raw_schema,
        )
