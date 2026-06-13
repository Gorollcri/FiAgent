"""MCP Connection Manager for lifecycle management.

This module provides connection management for MCP servers, including:
- Connection pooling (optional)
- Process lifecycle management
- Graceful shutdown and cleanup
- Health monitoring integration

The connection manager ensures proper cleanup of MCP server processes
and prevents resource leaks.

Usage:
    manager = MCPConnectionManager()

    # Register a server configuration
    manager.register_server("my_server", command="python", args=["server.py"])

    # Get a client (creates connection if needed)
    client = manager.get_client("my_server")

    # Cleanup on shutdown
    manager.shutdown()
"""
from __future__ import annotations

import atexit
import threading
import weakref
from dataclasses import dataclass, field
from typing import Any

from fi_logging import get_logger

from .mcp_client import MCPToolClient


@dataclass
class ServerConfig:
    """Configuration for an MCP server."""

    name: str
    command: str
    args: list[str] = field(default_factory=list)
    env: dict[str, str] | None = None
    health_check_interval: float = 60.0
    max_retries: int = 3
    timeout_seconds: float = 90.0


@dataclass
class ConnectionStats:
    """Statistics for connection management."""

    total_connections_created: int = 0
    total_connections_reused: int = 0
    total_connections_failed: int = 0
    active_connections: int = 0
    shutdown_cleanups: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for logging."""
        return {
            "total_connections_created": self.total_connections_created,
            "total_connections_reused": self.total_connections_reused,
            "total_connections_failed": self.total_connections_failed,
            "active_connections": self.active_connections,
            "shutdown_cleanups": self.shutdown_cleanups,
        }


class MCPConnectionManager:
    """Manages MCP server connections with lifecycle support.

    Features:
        - Connection registration and retrieval
        - Automatic cleanup on shutdown
        - Health status monitoring
        - Thread-safe operations
    """

    _instance: MCPConnectionManager | None = None
    _lock = threading.Lock()

    def __new__(cls):
        """Singleton pattern for global connection management."""
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialized = False
            return cls._instance

    def __init__(self):
        """Initialize the connection manager."""
        if self._initialized:
            return

        self._clients: dict[str, MCPToolClient] = {}
        self._configs: dict[str, ServerConfig] = {}
        self._stats = ConnectionStats()
        self._lock = threading.Lock()
        self._shutdown = False
        self.logger = get_logger()

        # Register cleanup on exit
        atexit.register(self.shutdown)
        self._initialized = True

        self.logger.info("mcp_connection_manager.initialized")

    def register_server(
        self,
        name: str,
        command: str,
        args: list[str] | None = None,
        env: dict[str, str] | None = None,
        health_check_interval: float = 60.0,
        timeout_seconds: float = 90.0,
    ) -> None:
        """Register an MCP server configuration.

        Args:
            name: Server name identifier
            command: Command to start the server
            args: Command arguments
            env: Environment variables
            health_check_interval: Seconds between health checks
            timeout_seconds: Default timeout for operations
        """
        with self._lock:
            self._configs[name] = ServerConfig(
                name=name,
                command=command,
                args=args or [],
                env=env,
                health_check_interval=health_check_interval,
                timeout_seconds=timeout_seconds,
            )
            self.logger.info(
                f"mcp_connection_manager.server_registered name={name} "
                f"command={command}"
            )

    def unregister_server(self, name: str) -> None:
        """Unregister an MCP server and cleanup its connection.

        Args:
            name: Server name identifier
        """
        with self._lock:
            if name in self._configs:
                del self._configs[name]

            if name in self._clients:
                client = self._clients.pop(name)
                client.close()
                self._stats.active_connections -= 1
                self.logger.info(
                    f"mcp_connection_manager.server_unregistered name={name}"
                )

    def get_client(self, name: str) -> MCPToolClient | None:
        """Get or create an MCP client for a server.

        Args:
            name: Server name identifier

        Returns:
            MCPToolClient if server is registered, None otherwise
        """
        if self._shutdown:
            self.logger.warning(
                f"mcp_connection_manager.get_client_during_shutdown name={name}"
            )
            return None

        with self._lock:
            # Return existing client if available
            if name in self._clients:
                self._stats.total_connections_reused += 1
                return self._clients[name]

            # Create new client if config exists
            if name not in self._configs:
                self.logger.warning(
                    f"mcp_connection_manager.server_not_found name={name}"
                )
                return None

            config = self._configs[name]
            try:
                client = MCPToolClient(
                    server_name=config.name,
                    command=config.command,
                    args=config.args,
                    env=config.env,
                    health_check_interval=config.health_check_interval,
                )
                self._clients[name] = client
                self._stats.total_connections_created += 1
                self._stats.active_connections += 1
                self.logger.info(
                    f"mcp_connection_manager.client_created name={name}"
                )
                return client

            except Exception as exc:
                self._stats.total_connections_failed += 1
                self.logger.error(
                    f"mcp_connection_manager.client_creation_failed name={name} "
                    f"error={type(exc).__name__}: {exc}"
                )
                return None

    def get_all_clients(self) -> dict[str, MCPToolClient]:
        """Get all registered clients.

        Returns:
            Dictionary of server name to client
        """
        with self._lock:
            return dict(self._clients)

    def get_registered_servers(self) -> list[str]:
        """Get list of registered server names.

        Returns:
            List of server names
        """
        with self._lock:
            return list(self._configs.keys())

    def get_health_status(self) -> dict[str, dict[str, Any]]:
        """Get health status of all clients.

        Returns:
            Dictionary of server name to health status
        """
        with self._lock:
            return {
                name: client.get_health_status()
                for name, client in self._clients.items()
            }

    def get_stats(self) -> dict[str, Any]:
        """Get connection manager statistics.

        Returns:
            Dictionary with statistics
        """
        with self._lock:
            return {
                "stats": self._stats.to_dict(),
                "registered_servers": list(self._configs.keys()),
                "active_clients": list(self._clients.keys()),
            }

    def check_health(self, name: str, timeout_seconds: float = 10.0) -> bool:
        """Perform health check on a specific server.

        Args:
            name: Server name
            timeout_seconds: Health check timeout

        Returns:
            True if healthy, False otherwise
        """
        client = self.get_client(name)
        if client is None:
            return False
        return client.check_health(timeout_seconds=timeout_seconds)

    def check_all_health(self, timeout_seconds: float = 10.0) -> dict[str, bool]:
        """Perform health check on all servers.

        Args:
            timeout_seconds: Health check timeout per server

        Returns:
            Dictionary of server name to health status
        """
        results = {}
        with self._lock:
            clients = dict(self._clients)

        for name, client in clients.items():
            try:
                results[name] = client.check_health(timeout_seconds=timeout_seconds)
            except Exception:
                results[name] = False

        return results

    def shutdown(self) -> None:
        """Shutdown all connections and cleanup resources.

        This method is called automatically on process exit.
        """
        if self._shutdown:
            return

        self._shutdown = True
        self.logger.info("mcp_connection_manager.shutdown.start")

        with self._lock:
            for name, client in self._clients.items():
                try:
                    client.close()
                    self._stats.shutdown_cleanups += 1
                    self.logger.info(
                        f"mcp_connection_manager.client_closed name={name}"
                    )
                except Exception as exc:
                    self.logger.error(
                        f"mcp_connection_manager.client_close_error name={name} "
                        f"error={type(exc).__name__}: {exc}"
                    )

            self._clients.clear()
            self.logger.info(
                f"mcp_connection_manager.shutdown.done "
                f"cleanups={self._stats.shutdown_cleanups}"
            )

    def reset(self) -> None:
        """Reset the connection manager (for testing)."""
        self.shutdown()
        with self._lock:
            self._configs.clear()
            self._stats = ConnectionStats()
            self._shutdown = False
            self.logger.info("mcp_connection_manager.reset.done")


class PooledMCPConnectionManager(MCPConnectionManager):
    """Extended connection manager with connection pooling.

    This manager maintains a pool of connections per server for
    high-concurrency scenarios.

    Note: Connection pooling is most beneficial when multiple threads
    need to call MCP tools simultaneously. For single-threaded usage,
    the base MCPConnectionManager is sufficient.
    """

    def __init__(self, pool_size: int = 3):
        """Initialize pooled connection manager.

        Args:
            pool_size: Number of connections per server
        """
        super().__init__()
        self.pool_size = pool_size
        self._pools: dict[str, list[MCPToolClient]] = {}
        self._pool_lock = threading.Lock()

    def get_client(self, name: str) -> MCPToolClient | None:
        """Get a client from the pool.

        Args:
            name: Server name

        Returns:
            MCPToolClient from pool or new client
        """
        with self._pool_lock:
            # Try to get from pool
            if name in self._pools and self._pools[name]:
                client = self._pools[name].pop()
                self.logger.debug(
                    f"mcp_pool.client_reused name={name} "
                    f"pool_remaining={len(self._pools[name])}"
                )
                return client

        # Create new client if pool is empty
        return super().get_client(name)

    def return_client(self, name: str, client: MCPToolClient) -> None:
        """Return a client to the pool.

        Args:
            name: Server name
            client: Client to return
        """
        with self._pool_lock:
            if name not in self._pools:
                self._pools[name] = []

            # Only return to pool if under limit
            if len(self._pools[name]) < self.pool_size:
                self._pools[name].append(client)
                self.logger.debug(
                    f"mcp_pool.client_returned name={name} "
                    f"pool_size={len(self._pools[name])}"
                )
            else:
                # Pool is full, close the client
                client.close()

    def shutdown(self) -> None:
        """Shutdown all connections including pooled ones."""
        with self._pool_lock:
            for name, pool in self._pools.items():
                for client in pool:
                    try:
                        client.close()
                    except Exception:
                        pass
                self._pools[name].clear()

        super().shutdown()
