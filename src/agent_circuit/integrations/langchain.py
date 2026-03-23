"""LangChain / LangGraph integration via AgentMiddleware.

Usage:
    from agent_circuit.integrations.langchain import CircuitBreakerMiddleware

    middleware = CircuitBreakerMiddleware(max_failures=3)
    graph = create_react_agent(model, tools, middleware=[middleware])

Requires: pip install agent-circuit[langchain]
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable

from ..breaker import CircuitBreaker
from ..degradation import DegradationStrategy, SkipWithMessage

logger = logging.getLogger("agent_circuit.langchain")

try:
    from langchain.agents.middleware import AgentMiddleware
    _HAS_LANGCHAIN = True
except ImportError:
    _HAS_LANGCHAIN = False

    class AgentMiddleware:  # type: ignore[no-redef]
        pass


class CircuitBreakerMiddleware(AgentMiddleware):
    """LangChain AgentMiddleware with circuit breaking on tool calls."""

    def __init__(
        self,
        max_failures: int = 3,
        reset_timeout_s: float = 30.0,
        cost_global_limit: float | None = None,
        strategy: DegradationStrategy | None = None,
        **breaker_kwargs: Any,
    ):
        if not _HAS_LANGCHAIN:
            raise ImportError(
                "LangChain is required for LangChain integration. "
                "Install with: pip install agent-circuit[langchain]"
            )

        self._breaker = CircuitBreaker(
            max_failures=max_failures,
            reset_timeout_s=reset_timeout_s,
            cost_global_limit=cost_global_limit,
            **breaker_kwargs,
        )
        self._strategy = strategy or SkipWithMessage()

    def wrap_tool_call(self, request: Any, handler: Callable) -> Any:
        """Intercept a tool call with circuit breaker protection."""
        from langchain.messages import ToolMessage

        tool_call = request.tool_call
        tool_name = tool_call.get("name", "unknown")
        tool_call_id = tool_call.get("id", "")

        if self._breaker.is_circuit_open(tool_name):
            degraded = self._strategy.degrade(tool_name)
            logger.warning("LangChain circuit open for %s", tool_name)
            return ToolMessage(content=degraded.message, tool_call_id=tool_call_id)

        start = time.time()
        try:
            result = handler(request)
            elapsed_ms = (time.time() - start) * 1000
            self._breaker.record_call_result(tool_name, success=True, latency_ms=elapsed_ms)
            return result
        except Exception as exc:
            elapsed_ms = (time.time() - start) * 1000
            self._breaker.record_call_result(
                tool_name, success=False, latency_ms=elapsed_ms, error=str(exc),
            )
            raise

    @property
    def breaker(self) -> CircuitBreaker:
        return self._breaker
