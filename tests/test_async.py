"""Tests for async support."""

import asyncio

import pytest
from agent_circuit import CircuitBreaker, CircuitDegraded, BreakerState


class AsyncFlakyError(Exception):
    pass


@pytest.mark.asyncio
async def test_async_function_works():
    breaker = CircuitBreaker(max_failures=3)

    @breaker.protect("async_tool")
    async def async_tool(x: int) -> int:
        return x * 2

    result = await async_tool(5)
    assert result == 10


@pytest.mark.asyncio
async def test_async_circuit_opens():
    breaker = CircuitBreaker(max_failures=2, reset_timeout_s=100)

    @breaker.protect("async_tool")
    async def async_tool():
        raise AsyncFlakyError("async fail")

    for _ in range(2):
        with pytest.raises(AsyncFlakyError):
            await async_tool()

    with pytest.raises(CircuitDegraded):
        await async_tool()

    assert breaker.stats["async_tool"].state == BreakerState.OPEN


@pytest.mark.asyncio
async def test_async_concurrent_calls():
    breaker = CircuitBreaker(max_failures=100)

    @breaker.protect("async_tool", cost_per_call=0.01)
    async def async_tool(x: int) -> int:
        await asyncio.sleep(0.001)
        return x

    results = await asyncio.gather(*[async_tool(i) for i in range(50)])
    assert len(results) == 50
    assert breaker.stats["async_tool"].total_calls == 50
