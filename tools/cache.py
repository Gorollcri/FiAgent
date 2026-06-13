"""Tool result caching with TTL (Time-To-Live) support.

This module provides caching for MCP tool results to reduce redundant calls
to external services. The cache supports:

- TTL-based expiration
- Maximum cache size with LRU eviction
- Cache key generation from tool name and arguments
- Statistics for monitoring

Usage:
    cache = ToolResultCache(ttl_seconds=60, max_size=100)

    # Try to get cached result
    cached = cache.get("tool_name", {"arg": "value"})
    if cached is not None:
        return cached

    # Execute and cache result
    result = execute_tool("tool_name", {"arg": "value"})
    cache.set("tool_name", {"arg": "value"}, result)
    return result
"""
from __future__ import annotations

import hashlib
import json
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from time import monotonic
from typing import Any

from fi_logging import get_logger


@dataclass
class CacheStats:
    """Cache statistics for monitoring."""

    hits: int = 0
    misses: int = 0
    evictions: int = 0
    sets: int = 0
    clears: int = 0

    @property
    def hit_rate(self) -> float:
        """Calculate cache hit rate."""
        total = self.hits + self.misses
        return self.hits / total if total > 0 else 0.0

    @property
    def total_requests(self) -> int:
        """Total cache requests."""
        return self.hits + self.misses

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for logging."""
        return {
            "hits": self.hits,
            "misses": self.misses,
            "evictions": self.evictions,
            "sets": self.sets,
            "clears": self.clears,
            "hit_rate": self.hit_rate,
            "total_requests": self.total_requests,
        }


@dataclass
class CacheEntry:
    """A single cache entry with expiration."""

    key: str
    value: Any
    created_at: float
    expires_at: float
    access_count: int = 0
    last_accessed: float = 0.0

    def is_expired(self) -> bool:
        """Check if this entry has expired."""
        return monotonic() >= self.expires_at

    def access(self) -> Any:
        """Access the cached value, updating access statistics."""
        self.access_count += 1
        self.last_accessed = monotonic()
        return self.value


class ToolResultCache:
    """Thread-safe tool result cache with TTL and LRU eviction.

    Args:
        ttl_seconds: Time-to-live for cache entries (default: 60)
        max_size: Maximum number of cache entries (default: 100)
        enabled: Whether caching is enabled (default: True)
    """

    def __init__(
        self,
        ttl_seconds: float = 60.0,
        max_size: int = 100,
        enabled: bool = True,
    ):
        self.ttl_seconds = ttl_seconds
        self.max_size = max_size
        self.enabled = enabled
        self.stats = CacheStats()
        self._cache: OrderedDict[str, CacheEntry] = OrderedDict()
        self._lock = threading.Lock()
        self.logger = get_logger()

    def _make_key(self, tool_name: str, arguments: dict[str, Any]) -> str:
        """Generate a cache key from tool name and arguments.

        Args:
            tool_name: Name of the tool
            arguments: Tool arguments

        Returns:
            Cache key string
        """
        # Sort arguments for consistent key generation
        args_str = json.dumps(arguments, sort_keys=True, ensure_ascii=False)
        key_data = f"{tool_name}:{args_str}"
        # Use hash for shorter keys
        return hashlib.md5(key_data.encode("utf-8")).hexdigest()

    def get(
        self,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> Any | None:
        """Get a cached tool result.

        Args:
            tool_name: Name of the tool
            arguments: Tool arguments

        Returns:
            Cached result if found and not expired, None otherwise
        """
        if not self.enabled:
            return None

        key = self._make_key(tool_name, arguments)

        with self._lock:
            entry = self._cache.get(key)

            if entry is None:
                self.stats.misses += 1
                return None

            if entry.is_expired():
                # Remove expired entry
                del self._cache[key]
                self.stats.misses += 1
                self.logger.debug(
                    f"cache.expired tool={tool_name} key={key[:8]}"
                )
                return None

            # Move to end (most recently used)
            self._cache.move_to_end(key)
            self.stats.hits += 1
            self.logger.debug(
                f"cache.hit tool={tool_name} key={key[:8]} "
                f"access_count={entry.access_count}"
            )
            return entry.access()

    def set(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        result: Any,
    ) -> None:
        """Cache a tool result.

        Args:
            tool_name: Name of the tool
            arguments: Tool arguments
            result: Tool result to cache
        """
        if not self.enabled:
            return

        key = self._make_key(tool_name, arguments)
        now = monotonic()

        with self._lock:
            # If key exists, update it
            if key in self._cache:
                self._cache[key] = CacheEntry(
                    key=key,
                    value=result,
                    created_at=now,
                    expires_at=now + self.ttl_seconds,
                    access_count=self._cache[key].access_count,
                    last_accessed=now,
                )
                self._cache.move_to_end(key)
            else:
                # Evict oldest entries if at capacity
                while len(self._cache) >= self.max_size:
                    evicted_key, _ = self._cache.popitem(last=False)
                    self.stats.evictions += 1
                    self.logger.debug(
                        f"cache.evicted key={evicted_key[:8]}"
                    )

                # Add new entry
                self._cache[key] = CacheEntry(
                    key=key,
                    value=result,
                    created_at=now,
                    expires_at=now + self.ttl_seconds,
                    last_accessed=now,
                )

            self.stats.sets += 1
            self.logger.debug(
                f"cache.set tool={tool_name} key={key[:8]} "
                f"ttl={self.ttl_seconds}s size={len(self._cache)}"
            )

    def invalidate(
        self,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> bool:
        """Invalidate a specific cache entry.

        Args:
            tool_name: Name of the tool
            arguments: Tool arguments

        Returns:
            True if entry was found and removed, False otherwise
        """
        key = self._make_key(tool_name, arguments)

        with self._lock:
            if key in self._cache:
                del self._cache[key]
                self.logger.debug(
                    f"cache.invalidated tool={tool_name} key={key[:8]}"
                )
                return True
            return False

    def clear(self) -> int:
        """Clear all cache entries.

        Returns:
            Number of entries cleared
        """
        with self._lock:
            count = len(self._cache)
            self._cache.clear()
            self.stats.clears += 1
            self.logger.info(f"cache.clear count={count}")
            return count

    def cleanup_expired(self) -> int:
        """Remove all expired entries.

        Returns:
            Number of entries removed
        """
        removed = 0
        with self._lock:
            expired_keys = [
                key for key, entry in self._cache.items()
                if entry.is_expired()
            ]
            for key in expired_keys:
                del self._cache[key]
                removed += 1

        if removed > 0:
            self.logger.debug(f"cache.cleanup_expired count={removed}")
        return removed

    def get_stats(self) -> dict[str, Any]:
        """Get cache statistics and current state."""
        with self._lock:
            return {
                "enabled": self.enabled,
                "ttl_seconds": self.ttl_seconds,
                "max_size": self.max_size,
                "current_size": len(self._cache),
                "stats": self.stats.to_dict(),
            }

    def resize(self, new_max_size: int) -> None:
        """Resize the cache, evicting entries if necessary.

        Args:
            new_max_size: New maximum cache size
        """
        with self._lock:
            self.max_size = new_max_size
            # Evict entries if over new size
            while len(self._cache) > self.max_size:
                evicted_key, _ = self._cache.popitem(last=False)
                self.stats.evictions += 1
            self.logger.info(
                f"cache.resized max_size={new_max_size} "
                f"current_size={len(self._cache)}"
            )


class ConditionalCache:
    """Cache that only stores results matching a condition.

    This is useful for caching only successful tool results.

    Usage:
        cache = ConditionalCache(
            ttl_seconds=60,
            condition=lambda r: r.success
        )
    """

    def __init__(
        self,
        ttl_seconds: float = 60.0,
        max_size: int = 100,
        enabled: bool = True,
        condition: callable = None,
    ):
        self.cache = ToolResultCache(
            ttl_seconds=ttl_seconds,
            max_size=max_size,
            enabled=enabled,
        )
        self.condition = condition or (lambda x: True)

    def get(
        self,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> Any | None:
        """Get a cached result if it meets the condition."""
        return self.cache.get(tool_name, arguments)

    def set(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        result: Any,
    ) -> None:
        """Cache result only if it meets the condition."""
        if self.condition(result):
            self.cache.set(tool_name, arguments, result)

    def get_stats(self) -> dict[str, Any]:
        """Get cache statistics."""
        return self.cache.get_stats()
