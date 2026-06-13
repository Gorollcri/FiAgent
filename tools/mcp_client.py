"""MCP client wrapper used by the local tool executor."""
from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter, monotonic
from typing import Any

from fi_logging import get_logger

from .schemas import ToolResult


def _run_async(coro, timeout: float = None):
    """Run an async coroutine safely, even if an event loop is already running.

    This handles the Windows-specific issue where asyncio.run() fails
    if called from within an existing event loop.
    """
    try:
        # Try to get the current running loop
        loop = asyncio.get_running_loop()
    except RuntimeError:
        loop = None

    if loop is not None:
        # We're inside a running loop - use a new thread
        import concurrent.futures
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(asyncio.run, coro)
            return future.result(timeout=timeout)
    else:
        # No running loop - safe to use asyncio.run()
        if timeout is not None:
            return asyncio.run(asyncio.wait_for(coro, timeout=timeout))
        return asyncio.run(coro)


@dataclass
class MCPHealthStatus:
    """Health status tracking for an MCP server."""

    is_healthy: bool = True
    last_check_time: float = 0.0
    last_success_time: float = 0.0
    consecutive_failures: int = 0
    total_checks: int = 0
    total_failures: int = 0

    def record_success(self) -> None:
        """Record a successful health check."""
        self.is_healthy = True
        self.last_success_time = monotonic()
        self.last_check_time = monotonic()
        self.consecutive_failures = 0
        self.total_checks += 1

    def record_failure(self) -> None:
        """Record a failed health check."""
        self.consecutive_failures += 1
        self.total_failures += 1
        self.total_checks += 1
        self.last_check_time = monotonic()
        # Mark unhealthy after 3 consecutive failures
        if self.consecutive_failures >= 3:
            self.is_healthy = False

    def should_check(self, interval_seconds: float = 60.0) -> bool:
        """Determine if a health check is needed."""
        if self.last_check_time == 0.0:
            return True
        return (monotonic() - self.last_check_time) >= interval_seconds

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for logging."""
        return {
            "is_healthy": self.is_healthy,
            "consecutive_failures": self.consecutive_failures,
            "total_checks": self.total_checks,
            "total_failures": self.total_failures,
            "last_check_age_seconds": (
                monotonic() - self.last_check_time if self.last_check_time > 0 else None
            ),
        }


@dataclass
class MCPToolClient:
    """Synchronous wrapper around the MCP stdio client.

    This implementation opens a short-lived MCP session for each operation.
    It is intentionally conservative on Windows, where creating stdio
    subprocess pipes from a background event loop can fail with WinError 5.

    Features:
        - Health check with configurable interval
        - Consecutive failure tracking
        - Automatic unhealthy state after repeated failures
    """

    server_name: str
    command: str
    args: list[str] = field(default_factory=list)
    env: dict[str, str] | None = None
    health_check_interval: float = 60.0  # seconds between health checks
    health_status: MCPHealthStatus = field(default_factory=MCPHealthStatus)

    def __post_init__(self) -> None:
        self.logger = get_logger()
        if self.env is None:
            self.env = self._build_server_env()

    def _build_server_env(self) -> dict[str, str]:
        env = dict(os.environ)
        cleared = []
        for key in (
            "HTTP_PROXY",
            "HTTPS_PROXY",
            "ALL_PROXY",
            "http_proxy",
            "https_proxy",
            "all_proxy",
        ):
            if key in env:
                cleared.append(key)
                env.pop(key, None)

        # Force bypass system proxy (including Windows registry proxy)
        # This is critical - without this, requests may still use the
        # system proxy even after clearing env vars
        env["NO_PROXY"] = "*"
        env["no_proxy"] = "*"

        env.setdefault(
            "MCP_SERVER_LOG_FILE",
            str((Path.cwd() / "logs" / "mcp_server.log").resolve()),
        )
        self.logger.info(
            f"mcp.server_env.prepared server={self.server_name} "
            f"cleared_proxy_keys={cleared}"
        )
        return env

    def is_healthy(self) -> bool:
        """Check if the MCP server is considered healthy.

        Returns the cached health status. Use check_health() to perform
        an actual connectivity test.
        """
        return self.health_status.is_healthy

    def check_health(self, timeout_seconds: float = 10.0) -> bool:
        """Perform an actual health check by listing tools.

        This is an expensive operation that spawns a subprocess.
        Use is_healthy() for quick status checks.

        Args:
            timeout_seconds: Timeout for the health check

        Returns:
            True if server is responsive, False otherwise
        """
        self.logger.info(
            f"mcp.health_check.start server={self.server_name}"
        )
        started_at = perf_counter()
        try:
            # 直接调用协程，避免通过list_tools形成循环
            tools = _run_async(
                self._list_tools(),
                timeout=timeout_seconds,
            )
            elapsed_ms = (perf_counter() - started_at) * 1000
            self.health_status.record_success()
            self.logger.info(
                f"mcp.health_check.done server={self.server_name} "
                f"elapsed_ms={elapsed_ms:.2f} healthy=true tool_count={len(tools)}"
            )
            return True
        except Exception as exc:
            elapsed_ms = (perf_counter() - started_at) * 1000
            self.health_status.record_failure()
            self.logger.warning(
                f"mcp.health_check.done server={self.server_name} "
                f"elapsed_ms={elapsed_ms:.2f} healthy=false "
                f"error={type(exc).__name__}: {exc} "
                f"consecutive_failures={self.health_status.consecutive_failures}"
            )
            return False

    def get_health_status(self) -> dict[str, Any]:
        """Get detailed health status for logging/monitoring."""
        return {
            "server_name": self.server_name,
            **self.health_status.to_dict(),
        }

    def list_tools(self, timeout_seconds: float = 90.0) -> list[Any]:
        """Return raw MCP tools from the configured server.

        Performs a health check if needed (based on interval).
        """
        # Periodic health check
        if self.health_status.should_check(self.health_check_interval):
            self.check_health(timeout_seconds=min(timeout_seconds, 10.0))

        # If server is known unhealthy, fail fast
        if not self.health_status.is_healthy:
            self.logger.warning(
                f"mcp.server_unhealthy server={self.server_name} "
                f"consecutive_failures={self.health_status.consecutive_failures}"
            )
            raise ConnectionError(
                f"MCP server '{self.server_name}' is unhealthy "
                f"(consecutive failures: {self.health_status.consecutive_failures})"
            )

        self.logger.info(
            f"mcp.session.start server={self.server_name} operation=list_tools"
        )
        session_started = perf_counter()
        try:
            result = _run_async(
                self._list_tools(),
                timeout=timeout_seconds,
            )
            elapsed_ms = (perf_counter() - session_started) * 1000
            self.health_status.record_success()
            self.logger.info(
                f"mcp.session.done server={self.server_name} operation=list_tools "
                f"elapsed_ms={elapsed_ms:.2f} tool_count={len(result)}"
            )
            return result
        except Exception as exc:
            elapsed_ms = (perf_counter() - session_started) * 1000
            self.health_status.record_failure()
            self.logger.error(
                f"mcp.session.error server={self.server_name} operation=list_tools "
                f"elapsed_ms={elapsed_ms:.2f} error={type(exc).__name__}: {exc}"
            )
            raise

    def call_tool(
        self,
        tool_name: str,
        arguments: dict | None = None,
        timeout_seconds: float = 90.0,
    ) -> ToolResult:
        """Call a tool on the configured MCP server.

        Fails fast if server is known unhealthy.
        """
        # If server is known unhealthy, fail fast
        if not self.health_status.is_healthy:
            self.logger.warning(
                f"mcp.server_unhealthy server={self.server_name} "
                f"tool={tool_name} "
                f"consecutive_failures={self.health_status.consecutive_failures}"
            )
            return ToolResult(
                tool_name=tool_name,
                success=False,
                result=None,
                error=(
                    f"MCP server '{self.server_name}' is unhealthy "
                    f"(consecutive failures: {self.health_status.consecutive_failures}). "
                    f"Check server logs for details."
                ),
                source="mcp",
                server_name=self.server_name,
            )

        started_at = perf_counter()
        self.logger.info(
            f"mcp.session.start server={self.server_name} "
            f"operation=call_tool tool={tool_name}"
        )
        try:
            result = _run_async(
                self._call_tool(tool_name, arguments or {}),
                timeout=timeout_seconds,
            )
            elapsed_ms = (perf_counter() - started_at) * 1000
            self.health_status.record_success()
            self.logger.info(
                f"mcp.session.done server={self.server_name} "
                f"operation=call_tool tool={tool_name} "
                f"elapsed_ms={elapsed_ms:.2f} success={result.success}"
            )
            return result
        except (asyncio.TimeoutError, TimeoutError) as exc:
            elapsed_ms = (perf_counter() - started_at) * 1000
            self.health_status.record_failure()
            error = (
                f"MCP tool call timed out after {timeout_seconds:.1f}s "
                f"(server={self.server_name}, tool={tool_name}, "
                f"exception={type(exc).__name__})"
            )
            self.logger.error(
                f"mcp.session.error server={self.server_name} "
                f"operation=call_tool tool={tool_name} "
                f"elapsed_ms={elapsed_ms:.2f} error=TimeoutError"
            )
            return ToolResult(
                tool_name=tool_name,
                success=False,
                result=None,
                error=error,
                execution_time_ms=elapsed_ms,
                source="mcp",
                server_name=self.server_name,
            )
        except BaseException as exc:
            elapsed_ms = (perf_counter() - started_at) * 1000
            self.health_status.record_failure()
            error = (
                f"MCP tool call failed "
                f"(server={self.server_name}, tool={tool_name}, "
                f"exception={type(exc).__name__}: {exc})"
            )
            self.logger.exception(
                f"mcp.session.error server={self.server_name} "
                f"operation=call_tool tool={tool_name} "
                f"elapsed_ms={elapsed_ms:.2f} error={type(exc).__name__}: {exc}"
            )
            return ToolResult(
                tool_name=tool_name,
                success=False,
                result=None,
                error=error,
                execution_time_ms=elapsed_ms,
                source="mcp",
                server_name=self.server_name,
            )

    async def _list_tools(self) -> list[Any]:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        server = StdioServerParameters(
            command=self.command,
            args=self.args,
            env=self.env,
        )
        self.logger.info(
            f"mcp.list_tools.start server={self.server_name} command={self.command}"
        )

        async with stdio_client(server) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.list_tools()
                tools = list(result.tools)

        self.logger.info(
            f"mcp.list_tools.done server={self.server_name} count={len(tools)}"
        )
        return tools

    async def _call_tool(self, tool_name: str, arguments: dict) -> ToolResult:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        server = StdioServerParameters(
            command=self.command,
            args=self.args,
            env=self.env,
        )
        self.logger.info(
            f"mcp.call_tool.start server={self.server_name} tool={tool_name} "
            f"args={arguments}"
        )

        async with stdio_client(server) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool(tool_name, arguments)

        is_error = bool(getattr(result, "isError", False))
        content = self._extract_content(result)
        self.logger.info(
            f"mcp.call_tool.done server={self.server_name} "
            f"tool={tool_name} error={is_error}"
        )

        return ToolResult(
            tool_name=tool_name,
            success=not is_error,
            result=content,
            error=content if is_error else None,
            source="mcp",
            server_name=self.server_name,
        )

    def close(self) -> None:
        """Compatibility no-op for short-lived sessions."""
        return None

    def _extract_content(self, result: Any) -> str:
        structured = getattr(result, "structuredContent", None)
        if structured is not None:
            return str(structured)

        content_items = getattr(result, "content", []) or []
        parts: list[str] = []
        for item in content_items:
            text = getattr(item, "text", None)
            if text is not None:
                parts.append(text)
            else:
                parts.append(str(item))
        return "\n".join(parts)
