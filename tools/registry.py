"""Tool Registry - manages available tools."""
from __future__ import annotations

from fi_logging import get_logger

from .schemas import ToolSchema


class ToolRegistry:
    """Registry of available tools."""

    def __init__(self):
        """Initialize tool registry."""
        self.tools: dict[str, ToolSchema] = {}
        self.logger = get_logger()

    def register(self, tool: ToolSchema) -> None:
        """Register a tool.

        Args:
            tool: ToolSchema to register
        """
        self.tools[tool.name] = tool
        self.logger.info(f"Registered tool: {tool.name}")

    def unregister(self, tool_name: str) -> None:
        """Unregister a tool.

        Args:
            tool_name: Name of tool to unregister
        """
        if tool_name in self.tools:
            del self.tools[tool_name]
            self.logger.info(f"Unregistered tool: {tool_name}")

    def get_tool(self, tool_name: str) -> ToolSchema | None:
        """Get tool by name.

        Args:
            tool_name: Name of tool

        Returns:
            ToolSchema or None if not found
        """
        return self.tools.get(tool_name)

    def get_all_tools(self) -> list[ToolSchema]:
        """Get all registered tools.

        Returns:
            List of ToolSchema objects
        """
        return list(self.tools.values())

    def list_tool_names(self) -> list[str]:
        """List all tool names.

        Returns:
            List of tool names
        """
        return list(self.tools.keys())

    def has_tool(self, tool_name: str) -> bool:
        """Check if tool exists.

        Args:
            tool_name: Name of tool

        Returns:
            True if tool exists
        """
        return tool_name in self.tools

    def clear(self) -> None:
        """Clear all tools."""
        self.logger.info(f"Clearing {len(self.tools)} tools")
        self.tools.clear()
