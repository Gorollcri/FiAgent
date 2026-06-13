"""Circuit Breaker pattern implementation for MCP tool calls.

This module implements the Circuit Breaker pattern to prevent cascading failures
when MCP servers are unresponsive. The circuit breaker has three states:

- CLOSED: Normal operation, requests pass through
- OPEN: Server is failing, requests are rejected immediately
- HALF_OPEN: Testing if server has recovered

State transitions:
- CLOSED -> OPEN: After `failure_threshold` consecutive failures
- OPEN -> HALF_OPEN: After `reset_timeout` seconds
- HALF_OPEN -> CLOSED: On success
- HALF_OPEN -> OPEN: On failure
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from enum import Enum
from time import monotonic
from typing import Any

from fi_logging import get_logger


class CircuitState(str, Enum):
    """Circuit breaker states."""

    CLOSED = "closed"  # Normal operation
    OPEN = "open"  # Failing, reject requests
    HALF_OPEN = "half_open"  # Testing recovery


@dataclass
class CircuitBreakerConfig:
    """Configuration for circuit breaker behavior."""

    failure_threshold: int = 5  # Failures before opening
    reset_timeout: float = 60.0  # Seconds before half-open
    half_open_max_calls: int = 1  # Max calls in half-open state
    success_threshold: int = 2  # Successes to close from half-open


@dataclass
class CircuitBreakerStats:
    """Statistics for circuit breaker monitoring."""

    total_calls: int = 0
    total_failures: int = 0
    total_successes: int = 0
    total_rejected: int = 0  # Calls rejected due to open circuit
    consecutive_failures: int = 0
    consecutive_successes: int = 0
    last_failure_time: float = 0.0
    last_success_time: float = 0.0
    state_transitions: list[tuple[float, str, str]] = field(default_factory=list)

    def record_call(self) -> None:
        self.total_calls += 1

    def record_success(self) -> None:
        self.total_successes += 1
        self.consecutive_successes += 1
        self.consecutive_failures = 0
        self.last_success_time = monotonic()

    def record_failure(self) -> None:
        self.total_failures += 1
        self.consecutive_failures += 1
        self.consecutive_successes = 0
        self.last_failure_time = monotonic()

    def record_rejected(self) -> None:
        self.total_rejected += 1

    def record_transition(self, from_state: CircuitState, to_state: CircuitState) -> None:
        self.state_transitions.append((monotonic(), from_state.value, to_state.value))

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_calls": self.total_calls,
            "total_failures": self.total_failures,
            "total_successes": self.total_successes,
            "total_rejected": self.total_rejected,
            "consecutive_failures": self.consecutive_failures,
            "consecutive_successes": self.consecutive_successes,
            "state_transitions_count": len(self.state_transitions),
        }


class CircuitBreakerOpenError(Exception):
    """Exception raised when circuit breaker is open."""

    def __init__(self, breaker_name: str, reset_timeout: float):
        self.breaker_name = breaker_name
        self.reset_timeout = reset_timeout
        super().__init__(
            f"Circuit breaker '{breaker_name}' is open. "
            f"Will retry after {reset_timeout:.1f}s."
        )


class CircuitBreaker:
    """Thread-safe circuit breaker implementation.

    Usage:
        breaker = CircuitBreaker("my_service", CircuitBreakerConfig())

        try:
            with breaker.guard():
                result = call_service()
        except CircuitBreakerOpenError:
            # Circuit is open, handle accordingly
            pass
    """

    def __init__(
        self,
        name: str,
        config: CircuitBreakerConfig | None = None,
    ):
        self.name = name
        self.config = config or CircuitBreakerConfig()
        self.stats = CircuitBreakerStats()
        self.state = CircuitState.CLOSED
        self._lock = threading.Lock()
        self._last_state_change = monotonic()
        self._half_open_calls = 0
        self.logger = get_logger()

    def _transition_to(self, new_state: CircuitState) -> None:
        """Transition to a new state with logging."""
        old_state = self.state
        if old_state == new_state:
            return

        self.state = new_state
        self._last_state_change = monotonic()
        self.stats.record_transition(old_state, new_state)

        if new_state == CircuitState.HALF_OPEN:
            self._half_open_calls = 0

        self.logger.info(
            f"circuit_breaker.transition name={self.name} "
            f"from={old_state.value} to={new_state.value}"
        )

    def _should_attempt_reset(self) -> bool:
        """Check if enough time has passed to attempt reset."""
        if self.state != CircuitState.OPEN:
            return False
        elapsed = monotonic() - self._last_state_change
        return elapsed >= self.config.reset_timeout

    def _on_success(self) -> None:
        """Handle successful call."""
        with self._lock:
            self.stats.record_success()

            if self.state == CircuitState.HALF_OPEN:
                if self.stats.consecutive_successes >= self.config.success_threshold:
                    self._transition_to(CircuitState.CLOSED)
                else:
                    self.logger.debug(
                        f"circuit_breaker.half_open_progress name={self.name} "
                        f"successes={self.stats.consecutive_successes}/"
                        f"{self.config.success_threshold}"
                    )

    def _on_failure(self) -> None:
        """Handle failed call."""
        with self._lock:
            self.stats.record_failure()

            if self.state == CircuitState.HALF_OPEN:
                # Failure in half-open -> back to open
                self._transition_to(CircuitState.OPEN)
            elif self.state == CircuitState.CLOSED:
                if self.stats.consecutive_failures >= self.config.failure_threshold:
                    self._transition_to(CircuitState.OPEN)
                    self.logger.warning(
                        f"circuit_breaker.opened name={self.name} "
                        f"consecutive_failures={self.stats.consecutive_failures} "
                        f"threshold={self.config.failure_threshold}"
                    )

    def guard(self):
        """Context manager for circuit-breaker-protected calls.

        Raises:
            CircuitBreakerOpenError: If circuit is open
        """
        return _CircuitBreakerGuard(self)

    def execute(self, func, *args, **kwargs):
        """Execute a function with circuit breaker protection.

        Args:
            func: Function to execute
            *args: Positional arguments for func
            **kwargs: Keyword arguments for func

        Returns:
            Result of func

        Raises:
            CircuitBreakerOpenError: If circuit is open
            Exception: Any exception from func
        """
        with self.guard():
            return func(*args, **kwargs)

    def _check_state(self) -> None:
        """Check current state and potentially transition.

        Raises:
            CircuitBreakerOpenError: If circuit is open
        """
        with self._lock:
            self.stats.record_call()

            if self.state == CircuitState.CLOSED:
                return  # Allow call

            if self.state == CircuitState.OPEN:
                if self._should_attempt_reset():
                    self._transition_to(CircuitState.HALF_OPEN)
                    return  # Allow call in half-open
                else:
                    self.stats.record_rejected()
                    raise CircuitBreakerOpenError(
                        self.name, self.config.reset_timeout
                    )

            if self.state == CircuitState.HALF_OPEN:
                if self._half_open_calls < self.config.half_open_max_calls:
                    self._half_open_calls += 1
                    return  # Allow limited calls
                else:
                    self.stats.record_rejected()
                    raise CircuitBreakerOpenError(
                        self.name, self.config.reset_timeout
                    )

    def get_status(self) -> dict[str, Any]:
        """Get current circuit breaker status."""
        with self._lock:
            return {
                "name": self.name,
                "state": self.state.value,
                "stats": self.stats.to_dict(),
                "config": {
                    "failure_threshold": self.config.failure_threshold,
                    "reset_timeout": self.config.reset_timeout,
                    "half_open_max_calls": self.config.half_open_max_calls,
                    "success_threshold": self.config.success_threshold,
                },
            }

    def reset(self) -> None:
        """Manually reset the circuit breaker to closed state."""
        with self._lock:
            old_state = self.state
            self._transition_to(CircuitState.CLOSED)
            self.stats.consecutive_failures = 0
            self.stats.consecutive_successes = 0
            self.logger.info(
                f"circuit_breaker.reset name={self.name} "
                f"from={old_state.value} to=closed"
            )


class _CircuitBreakerGuard:
    """Context manager for circuit breaker protection."""

    def __init__(self, breaker: CircuitBreaker):
        self.breaker = breaker

    def __enter__(self):
        self.breaker._check_state()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is None:
            # No exception - success
            self.breaker._on_success()
        elif exc_type is CircuitBreakerOpenError:
            # Circuit breaker rejected - don't count as failure
            pass
        else:
            # Exception occurred - count as failure
            self.breaker._on_failure()
        # Don't suppress exceptions
        return False


class CircuitBreakerRegistry:
    """Registry for managing multiple circuit breakers.

    Usage:
        registry = CircuitBreakerRegistry()

        # Get or create a breaker for a server
        breaker = registry.get_or_create("my_server")

        # Use the breaker
        try:
            with breaker.guard():
                result = call_tool()
        except CircuitBreakerOpenError:
            pass
    """

    def __init__(self, default_config: CircuitBreakerConfig | None = None):
        self._breakers: dict[str, CircuitBreaker] = {}
        self._default_config = default_config or CircuitBreakerConfig()
        self._lock = threading.Lock()
        self.logger = get_logger()

    def get_or_create(
        self,
        name: str,
        config: CircuitBreakerConfig | None = None,
    ) -> CircuitBreaker:
        """Get an existing circuit breaker or create a new one."""
        with self._lock:
            if name not in self._breakers:
                self._breakers[name] = CircuitBreaker(
                    name=name,
                    config=config or self._default_config,
                )
                self.logger.info(
                    f"circuit_breaker_registry.created name={name}"
                )
            return self._breakers[name]

    def get(self, name: str) -> CircuitBreaker | None:
        """Get an existing circuit breaker by name."""
        with self._lock:
            return self._breakers.get(name)

    def get_all_status(self) -> dict[str, dict[str, Any]]:
        """Get status of all registered circuit breakers."""
        with self._lock:
            return {
                name: breaker.get_status()
                for name, breaker in self._breakers.items()
            }

    def reset_all(self) -> None:
        """Reset all circuit breakers to closed state."""
        with self._lock:
            for breaker in self._breakers.values():
                breaker.reset()
            self.logger.info(
                f"circuit_breaker_registry.reset_all count={len(self._breakers)}"
            )
