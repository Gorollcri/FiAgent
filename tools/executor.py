"""Tool Executor - dispatches registered tool calls."""
from __future__ import annotations

from time import perf_counter

from fi_logging import get_logger

from .cache import ToolResultCache
from .circuit_breaker import CircuitBreakerConfig, CircuitBreakerOpenError, CircuitBreakerRegistry
from .mcp_client import MCPToolClient
from .registry import ToolRegistry
from .schemas import ToolResult
from .source_handler import MCPSourceHandler, SourceHandlerRegistry


class ToolExecutor:
    """Executes registered tools by dispatching to their source backend.

    Features:
        - Circuit breaker protection for MCP calls
        - Health check integration
        - Result caching with TTL
        - Extensible source handler registry (plugin architecture)
    """

    def __init__(
        self,
        registry: ToolRegistry,
        mcp_clients: dict[str, MCPToolClient] | None = None,
        circuit_breaker_config: CircuitBreakerConfig | None = None,
        cache_enabled: bool = True,
        cache_ttl_seconds: float = 60.0,
        cache_max_size: int = 100,
    ):
        """Initialize tool executor.

        Args:
            registry: ToolRegistry instance
            mcp_clients: MCP clients keyed by server name
            circuit_breaker_config: Configuration for circuit breakers
            cache_enabled: Whether to enable result caching
            cache_ttl_seconds: Cache TTL in seconds
            cache_max_size: Maximum cache entries
        """
        self.registry = registry
        self.mcp_clients = mcp_clients or {}
        self.logger = get_logger()

        # Circuit breaker registry for MCP servers
        self.circuit_breakers = CircuitBreakerRegistry(
            default_config=circuit_breaker_config or CircuitBreakerConfig()
        )

        # Create circuit breakers for each MCP client
        for server_name in self.mcp_clients:
            self.circuit_breakers.get_or_create(f"mcp.{server_name}")

        # Result cache - only cache successful results
        self.cache = ToolResultCache(
            ttl_seconds=cache_ttl_seconds,
            max_size=cache_max_size,
            enabled=cache_enabled,
        )

        # Source handler registry for extensible dispatch
        self.source_handlers = SourceHandlerRegistry()

        # Register MCP source handler
        mcp_handler = MCPSourceHandler()
        for server_name, client in self.mcp_clients.items():
            mcp_handler.register_client(server_name, client)
        self.source_handlers.register("mcp", mcp_handler)

    def execute(
        self,
        tool_name: str,
        args: dict | None = None,
        timeout: float = 30.0,
        use_cache: bool = True,
    ) -> ToolResult:
        """Execute a registered tool.

        Args:
            tool_name: Name of the tool to execute
            args: Tool arguments
            timeout: Execution timeout in seconds
            use_cache: Whether to use cache for this call

        Returns:
            ToolResult with execution result
        """
        args = args or {}
        started_at = perf_counter()
        self.logger.info(
            f"tool.execute.start tool={tool_name} timeout_seconds={timeout:.1f} "
            f"args={args}"
        )

        try:
            tool = self.registry.get_tool(tool_name)
            if not tool:
                return ToolResult(
                    tool_name=tool_name,
                    success=False,
                    result=None,
                    error=f"Tool '{tool_name}' not found",
                    execution_time_ms=(perf_counter() - started_at) * 1000,
                )

            # Check cache for MCP tools
            if use_cache and tool.source == "mcp":
                cached = self.cache.get(tool_name, args)
                if cached is not None:
                    elapsed_ms = (perf_counter() - started_at) * 1000
                    self.logger.info(
                        f"tool.execute.cache_hit tool={tool_name} "
                        f"elapsed_ms={elapsed_ms:.2f}"
                    )
                    cached.execution_time_ms = elapsed_ms
                    return cached

            valid, error = self.validate_args(tool_name, args)
            if not valid:
                return ToolResult(
                    tool_name=tool_name,
                    success=False,
                    result=None,
                    error=error,
                    execution_time_ms=(perf_counter() - started_at) * 1000,
                    source=tool.source,
                    server_name=tool.server_name,
                )

            if tool.source == "mcp":
                result = self._execute_mcp(tool_name, args, timeout)
            else:
                result = ToolResult(
                    tool_name=tool_name,
                    success=False,
                    result=None,
                    error=f"Unsupported tool source: {tool.source}",
                    source=tool.source,
                    server_name=tool.server_name,
                )

            result.execution_time_ms = (perf_counter() - started_at) * 1000
            result_size = len(str(result.result)) if result.result else 0
            self.logger.info(
                f"tool.execute.done tool={tool_name} "
                f"success={result.success} "
                f"source={result.source} "
                f"server={result.server_name} "
                f"elapsed_ms={result.execution_time_ms:.2f} "
                f"result_chars={result_size} "
                f"result_preview={self._preview(result.result)} "
                f"error_preview={self._preview(result.error)}"
            )

            # Cache successful results for MCP tools
            if use_cache and tool.source == "mcp" and result.success:
                self.cache.set(tool_name, args, result)

            return result

        except Exception as e:
            elapsed_ms = (perf_counter() - started_at) * 1000
            self.logger.error(
                f"tool.execute.error tool={tool_name} elapsed_ms={elapsed_ms:.2f} error={str(e)}"
            )
            return ToolResult(
                tool_name=tool_name,
                success=False,
                result=None,
                error=str(e),
                execution_time_ms=elapsed_ms,
            )

    def _execute_mcp(
        self,
        tool_name: str,
        args: dict,
        timeout: float,
    ) -> ToolResult:
        tool = self.registry.get_tool(tool_name)
        server_name = tool.server_name if tool else None
        if not server_name:
            return ToolResult(
                tool_name=tool_name,
                success=False,
                result=None,
                error=f"MCP tool '{tool_name}' has no server_name",
                source="mcp",
            )

        # Get or create circuit breaker for this server
        breaker = self.circuit_breakers.get_or_create(f"mcp.{server_name}")

        try:
            # Execute with circuit breaker protection
            with breaker.guard():
                # Use source handler registry for dispatch
                result = self.source_handlers.execute(
                    source="mcp",
                    tool_name=tool_name,
                    args=args,
                    timeout=timeout,
                    server_name=server_name,
                )
                return result
        except CircuitBreakerOpenError as exc:
            self.logger.warning(
                f"tool.circuit_breaker.rejected tool={tool_name} "
                f"server={server_name} error={exc}"
            )
            return ToolResult(
                tool_name=tool_name,
                success=False,
                result=None,
                error=(
                    f"Circuit breaker is open for MCP server '{server_name}'. "
                    f"Server is temporarily unavailable. {exc}"
                ),
                source="mcp",
                server_name=server_name,
            )

    def validate_args(self, tool_name: str, args: dict) -> tuple[bool, str]:
        """Validate tool arguments against the registered JSON schema subset."""
        tool = self.registry.get_tool(tool_name)
        if not tool:
            return False, f"Tool '{tool_name}' not found"

        required = tool.required or []
        missing = [p for p in required if p not in args]
        if missing:
            return False, f"Missing required parameters: {missing}"

        return True, ""

    def get_circuit_breaker_status(self) -> dict[str, dict]:
        """Get status of all circuit breakers for monitoring."""
        return self.circuit_breakers.get_all_status()

    def get_health_status(self) -> dict[str, dict]:
        """Get health status of all MCP clients."""
        return {
            server_name: client.get_health_status()
            for server_name, client in self.mcp_clients.items()
        }

    def get_cache_stats(self) -> dict[str, any]:
        """Get cache statistics for monitoring."""
        return self.cache.get_stats()

    def clear_cache(self) -> int:
        """Clear the tool result cache."""
        return self.cache.clear()

    def _preview(self, value, limit: int = 240) -> str:
        if value is None:
            return ""
        text = str(value).replace("\r", "\\r").replace("\n", "\\n")
        if len(text) <= limit:
            return text
        return text[:limit] + "..."
