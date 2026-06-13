"""Tools module initialization."""
from .schemas import ToolSchema, ToolResult
from .registry import ToolRegistry
from .executor import ToolExecutor
from .mcp_client import MCPToolClient, MCPHealthStatus
from .mcp_registry import MCPToolRegistrar
from .circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerConfig,
    CircuitBreakerOpenError,
    CircuitBreakerRegistry,
    CircuitState,
)
from .cache import ToolResultCache, ConditionalCache
from .source_handler import (
    ToolSourceHandler,
    MCPSourceHandler,
    SourceHandlerRegistry,
)
from .connection_manager import (
    MCPConnectionManager,
    PooledMCPConnectionManager,
    ServerConfig,
)

__all__ = [
    # Core types
    "ToolSchema",
    "ToolResult",
    # Registry and execution
    "ToolRegistry",
    "ToolExecutor",
    # MCP client
    "MCPToolClient",
    "MCPHealthStatus",
    "MCPToolRegistrar",
    # Circuit breaker
    "CircuitBreaker",
    "CircuitBreakerConfig",
    "CircuitBreakerOpenError",
    "CircuitBreakerRegistry",
    "CircuitState",
    # Cache
    "ToolResultCache",
    "ConditionalCache",
    # Source handlers
    "ToolSourceHandler",
    "MCPSourceHandler",
    "SourceHandlerRegistry",
    # Connection management
    "MCPConnectionManager",
    "PooledMCPConnectionManager",
    "ServerConfig",
]
