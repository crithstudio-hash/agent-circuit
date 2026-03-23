"""Core circuit breaker with agent-aware loop detection.

Combines three protections in one decorator:
1. Circuit breaker (stop calling failing tools)
2. Loop detection (catch retry storms)
3. Cost budget (enforce spending limits)

Thread-safe. Supports both sync and async functions.
"""

from __future__ import annotations

import asyncio
import functools
import inspect
import logging
import threading
import time
from collections import deque
from typing import Any, Callable

from .cost_tracker import BudgetExceeded, CostTracker
from .degradation import DEFAULT_STRATEGY, DegradationStrategy
from .detector import LoopDetector
from .models import (
    BreakerState,
    BreakerStats,
    Decision,
    DegradedResult,
    EventCallback,
    ToolCallRecord,
    ToolConfig,
)

logger = logging.getLogger("agent_circuit")


class CircuitDegraded(Exception):
    """Raised when a call is degraded because the circuit is open.

    Contains the DegradedResult with LLM-friendly message and suggestion.
    This is the ONLY exception type raised by the circuit breaker.
    Callers catch this and decide how to use the degradation info.
    """

    def __init__(self, result: DegradedResult):
        self.result = result
        super().__init__(result.message)


class CircuitBreaker:
    """Agent-aware circuit breaker for tool calls.

    Thread-safe. Supports both sync and async functions.

    Usage:
        breaker = CircuitBreaker(max_failures=3, cost_limit=5.0)

        @breaker.protect("search_api", cost_per_call=0.05)
        def search(query: str) -> str:
            return api.search(query)

        # Async works too:
        @breaker.protect("fetch_api", cost_per_call=0.10)
        async def fetch(url: str) -> str:
            return await client.get(url)
    """

    def __init__(
        self,
        max_failures: int = 3,
        reset_timeout_s: float = 30.0,
        backoff_multiplier: float = 2.0,
        max_reset_timeout_s: float = 300.0,
        loop_window_s: float = 60.0,
        loop_threshold: int = 5,
        cost_per_tool_limit: float | None = None,
        cost_global_limit: float | None = None,
        max_records: int = 10000,
        shadow_mode: bool = False,
        default_strategy: DegradationStrategy | None = None,
        on_circuit_open: EventCallback | None = None,
        on_degrade: EventCallback | None = None,
        on_budget_exceeded: EventCallback | None = None,
        on_loop_detected: EventCallback | None = None,
    ):
        self._max_failures = max_failures
        self._reset_timeout = reset_timeout_s
        self._backoff_multiplier = backoff_multiplier
        self._max_reset_timeout = max_reset_timeout_s
        self._shadow_mode = shadow_mode
        self._default_strategy = default_strategy or DEFAULT_STRATEGY
        self._tool_configs: dict[str, ToolConfig] = {}
        self._stats: dict[str, BreakerStats] = {}
        self._records: deque[ToolCallRecord] = deque(maxlen=max_records)
        self._lock = threading.Lock()
        self._detector = LoopDetector(
            window_seconds=loop_window_s,
            repeat_threshold=loop_threshold,
        )
        self._cost_tracker = CostTracker(
            per_tool_limit=cost_per_tool_limit,
            global_limit=cost_global_limit,
        )
        # Event hooks
        self._on_circuit_open = on_circuit_open
        self._on_degrade = on_degrade
        self._on_budget_exceeded = on_budget_exceeded
        self._on_loop_detected = on_loop_detected

    def protect(
        self,
        tool_name: str,
        cost_per_call: float = 0.0,
        strategy: DegradationStrategy | None = None,
        max_failures: int | None = None,
        reset_timeout_s: float | None = None,
    ) -> Callable:
        """Decorator to protect a tool function with circuit breaking.

        Works with both sync and async functions.

        Args:
            tool_name: Unique identifier for this tool.
            cost_per_call: Estimated cost per call (for budget tracking).
            strategy: Degradation strategy when circuit opens.
            max_failures: Per-tool override for max consecutive failures.
            reset_timeout_s: Per-tool override for reset timeout.
        """
        # Store per-tool config
        self._tool_configs[tool_name] = ToolConfig(
            max_failures=max_failures,
            reset_timeout_s=reset_timeout_s,
            cost_per_call=cost_per_call,
        )

        def decorator(func: Callable) -> Callable:
            if inspect.iscoroutinefunction(func):
                @functools.wraps(func)
                async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                    return await self._execute_async(
                        tool_name=tool_name,
                        func=func,
                        args=args,
                        kwargs=kwargs,
                        cost_per_call=cost_per_call,
                        strategy=strategy or self._default_strategy,
                    )
                return async_wrapper
            else:
                @functools.wraps(func)
                def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
                    return self._execute(
                        tool_name=tool_name,
                        func=func,
                        args=args,
                        kwargs=kwargs,
                        cost_per_call=cost_per_call,
                        strategy=strategy or self._default_strategy,
                    )
                return sync_wrapper

        return decorator

    def _execute(
        self,
        tool_name: str,
        func: Callable,
        args: tuple,
        kwargs: dict,
        cost_per_call: float,
        strategy: DegradationStrategy,
    ) -> Any:
        decision, stats = self._pre_call(tool_name, args, kwargs, cost_per_call)

        if decision == Decision.DEGRADE:
            return self._handle_degradation(tool_name, stats, strategy)

        # Execute the actual call
        return self._do_call(tool_name, func, args, kwargs, cost_per_call, stats)

    async def _execute_async(
        self,
        tool_name: str,
        func: Callable,
        args: tuple,
        kwargs: dict,
        cost_per_call: float,
        strategy: DegradationStrategy,
    ) -> Any:
        decision, stats = self._pre_call(tool_name, args, kwargs, cost_per_call)

        if decision == Decision.DEGRADE:
            return self._handle_degradation(tool_name, stats, strategy)

        # Execute the actual async call
        return await self._do_call_async(tool_name, func, args, kwargs, cost_per_call, stats)

    def _pre_call(
        self,
        tool_name: str,
        args: tuple,
        kwargs: dict,
        cost_per_call: float,
    ) -> tuple[Decision, BreakerStats]:
        """Pre-call checks: loop detection, budget, circuit state.

        Thread-safe. Returns (decision, stats).
        """
        with self._lock:
            stats = self._get_stats(tool_name)
            stats.total_calls += 1

        # Check loop detection (has its own lock)
        signal = self._detector.record(tool_name, args=args, kwargs=kwargs)
        if signal is not None:
            logger.warning(
                "Loop detected: %s called %d times in %.1fs",
                tool_name, signal.repeat_count, signal.window_seconds,
            )
            if self._on_loop_detected:
                self._on_loop_detected(tool_name, signal)
            if not self._shadow_mode:
                with self._lock:
                    stats.state = BreakerState.OPEN
                    stats.opened_at = time.time()
                    stats.open_count += 1
                return Decision.DEGRADE, stats

        # Check and reserve budget atomically (prevents TOCTOU race)
        try:
            self._cost_tracker.check_and_record(tool_name, cost_per_call)
        except BudgetExceeded as exc:
            logger.warning("Budget exceeded: %s", exc)
            if self._on_budget_exceeded:
                self._on_budget_exceeded(tool_name, exc)
            if not self._shadow_mode:
                return Decision.DEGRADE, stats

        # Check circuit state
        with self._lock:
            if stats.state == BreakerState.OPEN:
                if self._shadow_mode:
                    return Decision.ALLOW, stats
                effective_timeout = self._effective_reset_timeout(tool_name, stats)
                if time.time() - stats.opened_at >= effective_timeout:
                    stats.state = BreakerState.HALF_OPEN
                    logger.info("Circuit half-open for %s (probing)", tool_name)
                    return Decision.ALLOW, stats
                return Decision.DEGRADE, stats

            return Decision.ALLOW, stats

    def _do_call(
        self,
        tool_name: str,
        func: Callable,
        args: tuple,
        kwargs: dict,
        cost_per_call: float,
        stats: BreakerStats,
    ) -> Any:
        start = time.time()
        try:
            result = func(*args, **kwargs)
            self._post_call_success(tool_name, stats, cost_per_call, start)
            return result
        except Exception as exc:
            self._post_call_failure(tool_name, stats, cost_per_call, start, exc)
            raise

    async def _do_call_async(
        self,
        tool_name: str,
        func: Callable,
        args: tuple,
        kwargs: dict,
        cost_per_call: float,
        stats: BreakerStats,
    ) -> Any:
        start = time.time()
        try:
            result = await func(*args, **kwargs)
            self._post_call_success(tool_name, stats, cost_per_call, start)
            return result
        except Exception as exc:
            self._post_call_failure(tool_name, stats, cost_per_call, start, exc)
            raise

    def _post_call_success(
        self,
        tool_name: str,
        stats: BreakerStats,
        cost_per_call: float,
        start: float,
    ) -> None:
        elapsed = (time.time() - start) * 1000
        # Cost already recorded atomically in _pre_call via check_and_record

        with self._lock:
            stats.actual_calls += 1
            stats.total_latency_ms += elapsed
            stats.consecutive_failures = 0
            if stats.state == BreakerState.HALF_OPEN:
                stats.state = BreakerState.CLOSED
                logger.info("Circuit closed for %s (probe succeeded)", tool_name)

            self._records.append(ToolCallRecord(
                tool_name=tool_name,
                success=True,
                cost=cost_per_call,
                latency_ms=elapsed,
                decision=Decision.ALLOW,
            ))

    def _post_call_failure(
        self,
        tool_name: str,
        stats: BreakerStats,
        cost_per_call: float,
        start: float,
        exc: Exception,
    ) -> None:
        elapsed = (time.time() - start) * 1000
        # Cost already recorded atomically in _pre_call via check_and_record

        with self._lock:
            stats.actual_calls += 1
            stats.total_latency_ms += elapsed
            stats.failed_calls += 1
            stats.consecutive_failures += 1
            stats.last_failure_time = time.time()
            stats.last_error = str(exc)

            effective_max = self._effective_max_failures(tool_name)
            if stats.consecutive_failures >= effective_max:
                stats.state = BreakerState.OPEN
                stats.opened_at = time.time()
                stats.open_count += 1
                logger.warning(
                    "Circuit OPEN for %s after %d consecutive failures",
                    tool_name, stats.consecutive_failures,
                )
                if self._on_circuit_open:
                    self._on_circuit_open(tool_name, stats)

            self._records.append(ToolCallRecord(
                tool_name=tool_name,
                success=False,
                error=str(exc),
                cost=cost_per_call,
                latency_ms=elapsed,
                decision=Decision.ALLOW,
                attempt=stats.consecutive_failures,
            ))

    def _handle_degradation(
        self,
        tool_name: str,
        stats: BreakerStats,
        strategy: DegradationStrategy,
    ) -> Any:
        degraded = strategy.degrade(tool_name, stats.last_error)
        logger.info("Degrading %s: %s", tool_name, degraded.message)

        with self._lock:
            stats.degraded_calls += 1
            self._records.append(ToolCallRecord(
                tool_name=tool_name,
                success=False,
                decision=Decision.DEGRADE,
                degraded=True,
                error="degraded",
            ))

        if self._on_degrade:
            self._on_degrade(tool_name, degraded)

        raise CircuitDegraded(degraded)

    def _effective_max_failures(self, tool_name: str) -> int:
        cfg = self._tool_configs.get(tool_name)
        if cfg and cfg.max_failures is not None:
            return cfg.max_failures
        return self._max_failures

    def _effective_reset_timeout(self, tool_name: str, stats: BreakerStats) -> float:
        cfg = self._tool_configs.get(tool_name)
        base = (cfg.reset_timeout_s if cfg and cfg.reset_timeout_s is not None
                else self._reset_timeout)
        # Exponential backoff: multiply by backoff_multiplier for each re-open
        reopens = max(0, stats.open_count - 1)
        timeout = base * (self._backoff_multiplier ** reopens)
        return min(timeout, self._max_reset_timeout)

    def _get_stats(self, tool_name: str) -> BreakerStats:
        if tool_name not in self._stats:
            self._stats[tool_name] = BreakerStats(tool_name=tool_name)
        return self._stats[tool_name]

    @property
    def records(self) -> list[ToolCallRecord]:
        with self._lock:
            return list(self._records)

    @property
    def stats(self) -> dict[str, BreakerStats]:
        with self._lock:
            return dict(self._stats)

    @property
    def cost_tracker(self) -> CostTracker:
        return self._cost_tracker

    @property
    def shadow_mode(self) -> bool:
        return self._shadow_mode

    @shadow_mode.setter
    def shadow_mode(self, value: bool) -> None:
        self._shadow_mode = value

    def record_call_result(
        self,
        tool_name: str,
        success: bool,
        latency_ms: float = 0.0,
        error: str | None = None,
    ) -> None:
        """Public API for integrations to record a tool call result.

        Use this instead of accessing private _lock/_get_stats directly.
        """
        with self._lock:
            s = self._get_stats(tool_name)
            s.total_calls += 1
            s.actual_calls += 1
            s.total_latency_ms += latency_ms

            if success:
                s.consecutive_failures = 0
                if s.state == BreakerState.HALF_OPEN:
                    s.state = BreakerState.CLOSED
                    logger.info("Circuit closed for %s (probe succeeded)", tool_name)
            else:
                s.failed_calls += 1
                s.consecutive_failures += 1
                s.last_failure_time = time.time()
                s.last_error = error

                effective_max = self._effective_max_failures(tool_name)
                if s.consecutive_failures >= effective_max:
                    s.state = BreakerState.OPEN
                    s.opened_at = time.time()
                    s.open_count += 1
                    logger.warning(
                        "Circuit OPEN for %s after %d failures",
                        tool_name, s.consecutive_failures,
                    )

    def is_circuit_open(self, tool_name: str) -> bool:
        """Check if a tool's circuit is currently open. Public API."""
        with self._lock:
            s = self._stats.get(tool_name)
            if s is None:
                return False
            if s.state != BreakerState.OPEN:
                return False
            effective_timeout = self._effective_reset_timeout(tool_name, s)
            if time.time() - s.opened_at >= effective_timeout:
                s.state = BreakerState.HALF_OPEN
                return False
            return True

    def reset(self, tool_name: str | None = None) -> None:
        with self._lock:
            if tool_name is None:
                self._stats.clear()
                self._records.clear()
                self._detector.reset()
                self._cost_tracker.reset()
            else:
                self._stats.pop(tool_name, None)
                self._records = deque(
                    (r for r in self._records if r.tool_name != tool_name),
                    maxlen=self._records.maxlen,
                )
                self._detector.reset(tool_name)
