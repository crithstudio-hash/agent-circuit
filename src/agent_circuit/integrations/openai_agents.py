"""OpenAI Agents SDK integration.

Wraps tool functions with circuit breaker protection via FunctionTool.

Usage:
    from agents import Agent
    from agent_circuit.integrations.openai_agents import protect_tools

    agent = Agent(
        name="my-agent",
        tools=protect_tools([search, fetch], max_failures=3),
    )

Requires: pip install agent-circuit[openai]
"""

from __future__ import annotations

from typing import Any, Callable

from ..breaker import CircuitBreaker, CircuitDegraded
from ..degradation import DegradationStrategy, SkipWithMessage

try:
    from agents import FunctionTool
    _HAS_OPENAI = True
except ImportError:
    _HAS_OPENAI = False


def protect_tools(
    tools: list[Callable],
    max_failures: int = 3,
    reset_timeout_s: float = 30.0,
    cost_per_call: dict[str, float] | float = 0.0,
    strategy: DegradationStrategy | None = None,
    **breaker_kwargs: Any,
) -> list[Any]:
    """Wrap a list of tool functions with circuit breaker protection.

    Args:
        tools: List of tool functions (sync or async).
        max_failures: Max consecutive failures before circuit opens.
        reset_timeout_s: Seconds before half-open probe.
        cost_per_call: Cost per call. Either a float (same for all) or
            a dict mapping function names to costs.
        strategy: Degradation strategy when circuit opens.

    Returns:
        List of FunctionTool objects with circuit breaker protection.
    """
    if not _HAS_OPENAI:
        raise ImportError(
            "OpenAI Agents SDK is required. "
            "Install with: pip install agent-circuit[openai]"
        )

    breaker = CircuitBreaker(
        max_failures=max_failures,
        reset_timeout_s=reset_timeout_s,
        **breaker_kwargs,
    )

    strat = strategy or SkipWithMessage()
    protected = []

    for func in tools:
        name = getattr(func, "__name__", str(func))
        cost = (
            cost_per_call.get(name, 0.0)
            if isinstance(cost_per_call, dict)
            else cost_per_call
        )

        @breaker.protect(name, cost_per_call=cost, strategy=strat)
        async def _wrapped(*args: Any, _original=func, **kwargs: Any) -> Any:
            import inspect
            if inspect.iscoroutinefunction(_original):
                return await _original(*args, **kwargs)
            return _original(*args, **kwargs)

        # Create FunctionTool from the protected wrapper
        protected.append(FunctionTool.from_defaults(func=_wrapped))

    return protected


def protect_tool(
    func: Callable,
    breaker: CircuitBreaker | None = None,
    cost_per_call: float = 0.0,
    strategy: DegradationStrategy | None = None,
    **breaker_kwargs: Any,
) -> Any:
    """Wrap a single tool function with circuit breaker protection.

    Args:
        func: The tool function to protect.
        breaker: Existing CircuitBreaker instance. Creates new one if None.
        cost_per_call: Cost per call.
        strategy: Degradation strategy.

    Returns:
        A FunctionTool with circuit breaker protection.
    """
    if not _HAS_OPENAI:
        raise ImportError(
            "OpenAI Agents SDK is required. "
            "Install with: pip install agent-circuit[openai]"
        )

    if breaker is None:
        breaker = CircuitBreaker(**breaker_kwargs)

    name = getattr(func, "__name__", str(func))
    strat = strategy or SkipWithMessage()

    @breaker.protect(name, cost_per_call=cost_per_call, strategy=strat)
    async def _wrapped(*args: Any, **kwargs: Any) -> Any:
        import inspect
        if inspect.iscoroutinefunction(func):
            return await func(*args, **kwargs)
        return func(*args, **kwargs)

    return FunctionTool.from_defaults(func=_wrapped)
