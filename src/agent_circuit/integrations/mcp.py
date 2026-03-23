"""MCP (Model Context Protocol) integration via FastMCP middleware.

Works with any MCP client: Claude Code, Cursor, Windsurf, etc.

Usage:
    from fastmcp import FastMCP
    from agent_circuit.integrations.mcp import AgentCircuitMiddleware

    mcp = FastMCP("my-server")
    mcp.add_middleware(AgentCircuitMiddleware(max_failures=3))

    @mcp.tool()
    def search(query: str) -> str:
        return api.search(query)

Requires: pip install agent-circuit[mcp]
"""

from __future__ import annotations

import logging
import time
from typing import Any

from ..breaker import CircuitBreaker
from ..degradation import DegradationStrategy, SkipWithMessage

logger = logging.getLogger("agent_circuit.mcp")

try:
    from fastmcp.server.middleware import Middleware
    _HAS_FASTMCP = True
except ImportError:
    _HAS_FASTMCP = False

    class Middleware:  # type: ignore[no-redef]
        pass


class AgentCircuitMiddleware(Middleware):
    """FastMCP middleware that adds circuit breaking to all tool calls."""

    def __init__(
        self,
        max_failures: int = 3,
        reset_timeout_s: float = 30.0,
        cost_global_limit: float | None = None,
        loop_threshold: int = 5,
        strategy: DegradationStrategy | None = None,
        **breaker_kwargs: Any,
    ):
        if not _HAS_FASTMCP:
            raise ImportError(
                "FastMCP is required for MCP integration. "
                "Install with: pip install agent-circuit[mcp]"
            )

        self._breaker = CircuitBreaker(
            max_failures=max_failures,
            reset_timeout_s=reset_timeout_s,
            cost_global_limit=cost_global_limit,
            loop_threshold=loop_threshold,
            **breaker_kwargs,
        )
        self._strategy = strategy or SkipWithMessage()

    async def on_call_tool(self, context: Any, call_next: Any) -> Any:
        """Intercept tool calls with circuit breaker protection."""
        tool_name = context.message.name if hasattr(context, "message") else "unknown"

        # Check if circuit is open (uses public API)
        if self._breaker.is_circuit_open(tool_name):
            degraded = self._strategy.degrade(tool_name)
            logger.warning("MCP circuit open for %s: %s", tool_name, degraded.message)
            try:
                from mcp import McpError
                from mcp.types import ErrorData
                raise McpError(ErrorData(code=-32000, message=degraded.message))
            except ImportError:
                raise RuntimeError(degraded.message)

        # Execute with tracking (uses public API)
        start = time.time()
        try:
            result = await call_next(context)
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
