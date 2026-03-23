"""agent-circuit: When tools fail, your agent degrades gracefully instead of looping.

Stop agent tool loops, enforce cost caps, and degrade gracefully -- in one decorator.

Usage:
    from agent_circuit import CircuitBreaker, CircuitDegraded, SkipWithMessage

    breaker = CircuitBreaker(max_failures=3, cost_global_limit=10.0)

    @breaker.protect("search_api", cost_per_call=0.05)
    def search(query: str) -> str:
        return api.search(query)

    try:
        result = search("hello")
    except CircuitDegraded as e:
        print(e.result.message)    # LLM-friendly degradation message
        print(e.result.suggestion) # What to do next
"""

from .breaker import CircuitBreaker, CircuitDegraded
from .cost_tracker import BudgetExceeded, CostTracker, ToolCost
from .degradation import (
    DEFAULT_STRATEGY,
    DegradationStrategy,
    EscalateToHuman,
    ReturnCached,
    SkipWithMessage,
)
from .detector import LoopDetector, LoopSignal
from .models import (
    BreakerState,
    BreakerStats,
    Decision,
    DegradedResult,
    RunReport,
    ToolCallRecord,
    ToolConfig,
)
from .report import format_call_log, format_report

__version__ = "0.2.0"

__all__ = [
    "CircuitBreaker",
    "CircuitDegraded",
    "BudgetExceeded",
    "CostTracker",
    "ToolCost",
    "DegradationStrategy",
    "DegradedResult",
    "SkipWithMessage",
    "ReturnCached",
    "EscalateToHuman",
    "DEFAULT_STRATEGY",
    "LoopDetector",
    "LoopSignal",
    "BreakerState",
    "BreakerStats",
    "Decision",
    "RunReport",
    "ToolCallRecord",
    "ToolConfig",
    "format_call_log",
    "format_report",
]
