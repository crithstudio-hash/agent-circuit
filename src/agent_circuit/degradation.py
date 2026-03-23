"""LLM-friendly degradation strategies.

When a circuit breaker opens, the agent needs a response it can
reason about — not just an exception. These strategies produce
DegradedResult objects that are passed to callbacks and included
in CircuitDegraded exceptions.
"""

from __future__ import annotations

import abc
from typing import Any

from .models import DegradedResult


class DegradationStrategy(abc.ABC):
    """Base class for degradation strategies."""

    @abc.abstractmethod
    def degrade(self, tool_name: str, error: str | None = None) -> DegradedResult:
        ...


class SkipWithMessage(DegradationStrategy):
    """Tell the LLM the tool is unavailable and suggest alternatives."""

    def __init__(self, message: str | None = None):
        self._message = message

    def degrade(self, tool_name: str, error: str | None = None) -> DegradedResult:
        msg = self._message or (
            f"Tool '{tool_name}' is temporarily unavailable due to repeated failures."
        )
        return DegradedResult(
            tool_name=tool_name,
            strategy="skip",
            message=msg,
            suggestion=(
                f"Skip '{tool_name}' and proceed with available information. "
                f"If '{tool_name}' is essential, ask the user to retry later."
            ),
        )


class ReturnCached(DegradationStrategy):
    """Return a cached/default value when the tool fails."""

    def __init__(self, cached_value: Any = ""):
        self._cached = cached_value

    def degrade(self, tool_name: str, error: str | None = None) -> DegradedResult:
        return DegradedResult(
            tool_name=tool_name,
            strategy="cached",
            message=f"Using cached result for '{tool_name}' due to service issues.",
            suggestion="Proceed with this cached data. Note: it may be stale.",
            cached_value=self._cached,
        )


class EscalateToHuman(DegradationStrategy):
    """Tell the LLM to ask the user for help."""

    def degrade(self, tool_name: str, error: str | None = None) -> DegradedResult:
        return DegradedResult(
            tool_name=tool_name,
            strategy="escalate",
            message=f"Tool '{tool_name}' has failed repeatedly: {error or 'unknown error'}",
            suggestion=(
                f"Ask the user for guidance. '{tool_name}' may be down, "
                f"misconfigured, or rate-limited. The user may need to "
                f"check credentials, increase rate limits, or provide "
                f"the information manually."
            ),
        )


# Convenience: default strategy
DEFAULT_STRATEGY = SkipWithMessage()
