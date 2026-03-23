"""CrewAI integration via BaseTool wrapper.

Usage:
    from agent_circuit.integrations.crewai import protect_tool

    protected = protect_tool(my_search_tool, max_failures=3)
    crew = Crew(agents=[agent], tasks=[task], tools=[protected])

Requires: pip install agent-circuit[crewai]
"""

from __future__ import annotations

import logging
import time
from typing import Any

from ..breaker import CircuitBreaker
from ..degradation import DegradationStrategy, SkipWithMessage

logger = logging.getLogger("agent_circuit.crewai")

try:
    from crewai.tools import BaseTool as CrewAIBaseTool
    _HAS_CREWAI = True
except ImportError:
    _HAS_CREWAI = False


def protect_tool(
    tool: Any,
    max_failures: int = 3,
    reset_timeout_s: float = 30.0,
    cost_per_call: float = 0.0,
    strategy: DegradationStrategy | None = None,
    breaker: CircuitBreaker | None = None,
    **breaker_kwargs: Any,
) -> Any:
    """Wrap a CrewAI tool with circuit breaker protection."""
    if not _HAS_CREWAI:
        raise ImportError(
            "CrewAI is required for CrewAI integration. "
            "Install with: pip install agent-circuit[crewai]"
        )

    if breaker is None:
        breaker = CircuitBreaker(
            max_failures=max_failures,
            reset_timeout_s=reset_timeout_s,
            **breaker_kwargs,
        )

    strat = strategy or SkipWithMessage()
    tool_name = getattr(tool, "name", str(type(tool).__name__))
    original_run = tool._run

    def protected_run(*args: Any, **kwargs: Any) -> Any:
        if breaker.is_circuit_open(tool_name):
            degraded = strat.degrade(tool_name)
            logger.warning("CrewAI circuit open for %s", tool_name)
            return f"[CIRCUIT OPEN] {degraded.message}"

        start = time.time()
        try:
            result = original_run(*args, **kwargs)
            elapsed_ms = (time.time() - start) * 1000
            breaker.record_call_result(tool_name, success=True, latency_ms=elapsed_ms)
            return result
        except Exception as exc:
            elapsed_ms = (time.time() - start) * 1000
            breaker.record_call_result(
                tool_name, success=False, latency_ms=elapsed_ms, error=str(exc),
            )
            raise

    tool._run = protected_run
    tool._breaker = breaker
    return tool
