"""Data models for agent-circuit."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable


class BreakerState(Enum):
    CLOSED = "closed"        # Normal operation — calls pass through
    OPEN = "open"            # Tripped — calls are blocked/degraded
    HALF_OPEN = "half_open"  # Testing — one probe call allowed


class Decision(Enum):
    ALLOW = "allow"
    DEGRADE = "degrade"


@dataclass
class ToolCallRecord:
    tool_name: str
    timestamp: float = field(default_factory=time.time)
    success: bool = False
    error: str | None = None
    cost: float = 0.0
    latency_ms: float = 0.0
    decision: Decision = Decision.ALLOW
    degraded: bool = False
    attempt: int = 1


@dataclass
class ToolConfig:
    """Per-tool configuration. Overrides global defaults."""
    max_failures: int | None = None
    reset_timeout_s: float | None = None
    cost_per_call: float = 0.0
    cost_limit: float | None = None


@dataclass
class BreakerStats:
    tool_name: str
    state: BreakerState = BreakerState.CLOSED
    total_calls: int = 0
    actual_calls: int = 0   # Calls that actually executed (not degraded)
    failed_calls: int = 0
    degraded_calls: int = 0
    total_cost: float = 0.0
    total_latency_ms: float = 0.0
    last_failure_time: float = 0.0
    last_error: str | None = None
    consecutive_failures: int = 0
    opened_at: float = 0.0
    open_count: int = 0     # Times circuit has opened

    @property
    def failure_rate(self) -> float:
        """Failure rate among actual execution attempts only."""
        if self.actual_calls == 0:
            return 0.0
        return self.failed_calls / self.actual_calls

    @property
    def avg_latency_ms(self) -> float:
        if self.actual_calls == 0:
            return 0.0
        return self.total_latency_ms / self.actual_calls


@dataclass
class DegradedResult:
    """Wraps a degradation response with metadata.

    This is NEVER returned directly from protected functions.
    Instead, the on_degrade callback receives it, and a
    CircuitDegraded exception is raised to the caller.
    """
    tool_name: str
    strategy: str
    message: str
    suggestion: str
    cached_value: Any = None


@dataclass
class RunReport:
    """Summary of a protected vs unprotected run."""
    tool_name: str
    unprotected_calls: int = 0
    unprotected_cost: float = 0.0
    unprotected_time_s: float = 0.0
    protected_calls: int = 0
    protected_cost: float = 0.0
    protected_time_s: float = 0.0
    calls_avoided: int = 0
    cost_saved: float = 0.0
    time_saved_s: float = 0.0
    loop_detected: bool = False
    circuit_opened: bool = False
    degraded: bool = False

    @property
    def call_reduction_pct(self) -> float:
        if self.unprotected_calls == 0:
            return 0.0
        return (self.calls_avoided / self.unprotected_calls) * 100

    @property
    def cost_reduction_pct(self) -> float:
        if self.unprotected_cost == 0.0:
            return 0.0
        return (self.cost_saved / self.unprotected_cost) * 100

    @property
    def time_reduction_pct(self) -> float:
        if self.unprotected_time_s == 0.0:
            return 0.0
        return (self.time_saved_s / self.unprotected_time_s) * 100


# Event hook type
EventCallback = Callable[..., None]
