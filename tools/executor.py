"""Tool Executor - dispatches registered tool calls."""
from __future__ import annotations

from time import perf_counter

from fi_logging import get_logger

from .mcp_client import MCPToolClient
from .registry import ToolRegistry
from .schemas import ToolResult


class ToolExecutor:
    """Executes registered tools by dispatching to their source backend."""

    def __init__(
        self,
        registry: ToolRegistry,
        mcp_clients: dict[str, MCPToolClient] | None = None,
    ):
        """Initialize tool executor.

        Args:
            registry: ToolRegistry instance
            mcp_clients: MCP clients keyed by server name
        """
        self.registry = registry
        self.mcp_clients = mcp_clients or {}
        self.logger = get_logger()

    def execute(
        self,
        tool_name: str,
        args: dict | None = None,
        timeout: float = 30.0,
    ) -> ToolResult:
        """Execute a registered tool."""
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

        client = self.mcp_clients.get(server_name)
        if client is None:
            return ToolResult(
                tool_name=tool_name,
                success=False,
                result=None,
                error=f"MCP client '{server_name}' is not configured",
                source="mcp",
                server_name=server_name,
            )

        return client.call_tool(tool_name, args, timeout_seconds=timeout)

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

    def _preview(self, value, limit: int = 240) -> str:
        if value is None:
            return ""
        text = str(value).replace("\r", "\\r").replace("\n", "\\n")
        if len(text) <= limit:
            return text
        return text[:limit] + "..."
