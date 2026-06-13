"""Source handler registry for tool execution dispatch.

This module provides a plugin-based architecture for tool execution,
allowing different tool sources (MCP, local, HTTP, etc.) to be registered
and dispatched without modifying the core executor.

Usage:
    # Create a handler for a tool source
    class MySourceHandler(ToolSourceHandler):
        def execute(self, tool_name, args, timeout):
            # Implementation here
            pass

    # Register the handler
    registry = SourceHandlerRegistry()
    registry.register("my_source", MySourceHandler())

    # Execute through the registry
    result = registry.execute("my_source", "tool_name", args, timeout)
"""
from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from fi_logging import get_logger

from .schemas import ToolResult


class ToolSourceHandler(ABC):
    """Abstract base class for tool source handlers.

    Implement this interface to add support for a new tool source type.
    """

    @abstractmethod
    def execute(
        self,
        tool_name: str,
        args: dict[str, Any],
        timeout: float,
        **kwargs,
    ) -> ToolResult:
        """Execute a tool from this source.

        Args:
            tool_name: Name of the tool to execute
            args: Tool arguments
            timeout: Execution timeout in seconds
            **kwargs: Additional source-specific parameters

        Returns:
            ToolResult with execution result
        """
        pass

    def validate_args(
        self,
        tool_name: str,
        args: dict[str, Any],
        tool_schema: Any = None,
    ) -> tuple[bool, str]:
        """Validate tool arguments.

        Args:
            tool_name: Name of the tool
            args: Tool arguments
            tool_schema: Tool schema for validation

        Returns:
            Tuple of (is_valid, error_message)
        """
        return True, ""

    def is_available(self) -> bool:
        """Check if this source handler is available.

        Returns:
            True if handler can accept requests
        """
        return True

    def get_status(self) -> dict[str, Any]:
        """Get handler status for monitoring.

        Returns:
            Dictionary with handler status
        """
        return {"available": self.is_available()}


@dataclass
class HandlerStats:
    """Statistics for a source handler."""

    total_calls: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    total_time_ms: float = 0.0

    @property
    def success_rate(self) -> float:
        """Calculate success rate."""
        return self.successful_calls / self.total_calls if self.total_calls > 0 else 0.0

    @property
    def avg_time_ms(self) -> float:
        """Calculate average execution time."""
        return self.total_time_ms / self.total_calls if self.total_calls > 0 else 0.0

    def record_call(self, success: bool, elapsed_ms: float) -> None:
        """Record a call result."""
        self.total_calls += 1
        if success:
            self.successful_calls += 1
        else:
            self.failed_calls += 1
        self.total_time_ms += elapsed_ms

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "total_calls": self.total_calls,
            "successful_calls": self.successful_calls,
            "failed_calls": self.failed_calls,
            "success_rate": self.success_rate,
            "avg_time_ms": self.avg_time_ms,
        }


class MCPSourceHandler(ToolSourceHandler):
    """Handler for MCP (Model Context Protocol) tools.

    This handler dispatches tool calls to MCP clients.
    """

    def __init__(self):
        self._clients: dict[str, Any] = {}  # server_name -> MCPToolClient
        self._lock = threading.Lock()
        self.logger = get_logger()

    def register_client(self, server_name: str, client: Any) -> None:
        """Register an MCP client for a server.

        Args:
            server_name: Name of the MCP server
            client: MCPToolClient instance
        """
        with self._lock:
            self._clients[server_name] = client
            self.logger.info(
                f"mcp_handler.registered server={server_name}"
            )

    def unregister_client(self, server_name: str) -> None:
        """Unregister an MCP client.

        Args:
            server_name: Name of the MCP server
        """
        with self._lock:
            if server_name in self._clients:
                del self._clients[server_name]
                self.logger.info(
                    f"mcp_handler.unregistered server={server_name}"
                )

    def get_client(self, server_name: str) -> Any | None:
        """Get an MCP client by server name."""
        with self._lock:
            return self._clients.get(server_name)

    def execute(
        self,
        tool_name: str,
        args: dict[str, Any],
        timeout: float,
        server_name: str = None,
        **kwargs,
    ) -> ToolResult:
        """Execute an MCP tool.

        Args:
            tool_name: Name of the tool
            args: Tool arguments
            timeout: Execution timeout
            server_name: MCP server name (required for MCP tools)

        Returns:
            ToolResult with execution result
        """
        if not server_name:
            return ToolResult(
                tool_name=tool_name,
                success=False,
                result=None,
                error="MCP server_name is required",
                source="mcp",
            )

        client = self.get_client(server_name)
        if client is None:
            return ToolResult(
                tool_name=tool_name,
                success=False,
                result=None,
                error=f"MCP client '{server_name}' is not registered",
                source="mcp",
                server_name=server_name,
            )

        return client.call_tool(tool_name, args, timeout_seconds=timeout)

    def is_available(self) -> bool:
        """Check if any MCP clients are registered."""
        with self._lock:
            return len(self._clients) > 0

    def get_status(self) -> dict[str, Any]:
        """Get MCP handler status."""
        with self._lock:
            return {
                "available": self.is_available(),
                "registered_servers": list(self._clients.keys()),
                "server_count": len(self._clients),
            }


class SourceHandlerRegistry:
    """Registry for managing tool source handlers.

    This registry allows plugins to register handlers for different
    tool source types, enabling extensible tool execution.
    """

    def __init__(self):
        self._handlers: dict[str, ToolSourceHandler] = {}
        self._stats: dict[str, HandlerStats] = {}
        self._lock = threading.Lock()
        self.logger = get_logger()

    def register(self, source: str, handler: ToolSourceHandler) -> None:
        """Register a handler for a tool source.

        Args:
            source: Source identifier (e.g., "mcp", "local", "http")
            handler: Handler implementation
        """
        with self._lock:
            self._handlers[source] = handler
            self._stats[source] = HandlerStats()
            self.logger.info(
                f"source_registry.registered source={source} "
                f"handler={type(handler).__name__}"
            )

    def unregister(self, source: str) -> None:
        """Unregister a handler.

        Args:
            source: Source identifier
        """
        with self._lock:
            if source in self._handlers:
                del self._handlers[source]
                del self._stats[source]
                self.logger.info(
                    f"source_registry.unregistered source={source}"
                )

    def get_handler(self, source: str) -> ToolSourceHandler | None:
        """Get a handler by source identifier."""
        with self._lock:
            return self._handlers.get(source)

    def execute(
        self,
        source: str,
        tool_name: str,
        args: dict[str, Any],
        timeout: float,
        **kwargs,
    ) -> ToolResult:
        """Execute a tool through the appropriate handler.

        Args:
            source: Tool source identifier
            tool_name: Name of the tool
            args: Tool arguments
            timeout: Execution timeout

        Returns:
            ToolResult with execution result

        Raises:
            ValueError: If no handler registered for source
        """
        handler = self.get_handler(source)
        if handler is None:
            return ToolResult(
                tool_name=tool_name,
                success=False,
                result=None,
                error=f"No handler registered for source '{source}'",
                source=source,
            )

        if not handler.is_available():
            return ToolResult(
                tool_name=tool_name,
                success=False,
                result=None,
                error=f"Source handler '{source}' is not available",
                source=source,
            )

        # Execute with stats tracking
        from time import perf_counter
        started_at = perf_counter()

        try:
            result = handler.execute(tool_name, args, timeout, **kwargs)
            elapsed_ms = (perf_counter() - started_at) * 1000
            result.execution_time_ms = elapsed_ms

            # Record stats
            with self._lock:
                if source in self._stats:
                    self._stats[source].record_call(result.success, elapsed_ms)

            return result

        except Exception as e:
            elapsed_ms = (perf_counter() - started_at) * 1000

            # Record failure stats
            with self._lock:
                if source in self._stats:
                    self._stats[source].record_call(False, elapsed_ms)

            return ToolResult(
                tool_name=tool_name,
                success=False,
                result=None,
                error=str(e),
                execution_time_ms=elapsed_ms,
                source=source,
            )

    def get_registered_sources(self) -> list[str]:
        """Get list of registered source identifiers."""
        with self._lock:
            return list(self._handlers.keys())

    def get_handler_stats(self) -> dict[str, dict[str, Any]]:
        """Get statistics for all handlers."""
        with self._lock:
            return {
                source: stats.to_dict()
                for source, stats in self._stats.items()
            }

    def get_handler_status(self) -> dict[str, dict[str, Any]]:
        """Get status of all handlers."""
        with self._lock:
            return {
                source: handler.get_status()
                for source, handler in self._handlers.items()
            }
