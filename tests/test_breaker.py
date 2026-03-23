"""Tests for the core circuit breaker."""

import time
import threading

import pytest
from agent_circuit import (
    CircuitBreaker, CircuitDegraded, BreakerState,
    SkipWithMessage, ReturnCached, EscalateToHuman,
)


class FlakyError(Exception):
    pass


def test_closed_circuit_allows_calls():
    breaker = CircuitBreaker(max_failures=3)
    calls = []

    @breaker.protect("test_tool")
    def tool():
        calls.append(1)
        return "ok"

    assert tool() == "ok"
    assert len(calls) == 1


def test_circuit_opens_after_max_failures():
    breaker = CircuitBreaker(max_failures=3, reset_timeout_s=100)

    @breaker.protect("test_tool")
    def tool():
        raise FlakyError("fail")

    for _ in range(3):
        with pytest.raises(FlakyError):
            tool()

    # 4th call should raise CircuitDegraded (not FlakyError)
    with pytest.raises(CircuitDegraded) as exc_info:
        tool()

    assert exc_info.value.result.tool_name == "test_tool"
    stats = breaker.stats["test_tool"]
    assert stats.state == BreakerState.OPEN


def test_circuit_half_open_after_timeout():
    breaker = CircuitBreaker(max_failures=2, reset_timeout_s=0.01)

    @breaker.protect("test_tool")
    def tool():
        raise FlakyError("fail")

    for _ in range(2):
        with pytest.raises(FlakyError):
            tool()

    time.sleep(0.02)

    # Probe allowed in half-open — but fails, so re-opens
    with pytest.raises(FlakyError):
        tool()

    stats = breaker.stats["test_tool"]
    assert stats.state == BreakerState.OPEN


def test_circuit_closes_on_success_after_half_open():
    breaker = CircuitBreaker(max_failures=2, reset_timeout_s=0.01)
    fail = True

    @breaker.protect("test_tool")
    def tool():
        if fail:
            raise FlakyError("fail")
        return "ok"

    for _ in range(2):
        with pytest.raises(FlakyError):
            tool()

    time.sleep(0.02)

    fail = False
    assert tool() == "ok"
    assert breaker.stats["test_tool"].state == BreakerState.CLOSED


def test_degradation_raises_circuit_degraded():
    breaker = CircuitBreaker(max_failures=1, reset_timeout_s=100)

    @breaker.protect("test_tool", strategy=SkipWithMessage("custom msg"))
    def tool():
        raise FlakyError("fail")

    with pytest.raises(FlakyError):
        tool()

    with pytest.raises(CircuitDegraded) as exc_info:
        tool()

    result = exc_info.value.result
    assert result.tool_name == "test_tool"
    assert "custom msg" in result.message


def test_return_cached_strategy():
    breaker = CircuitBreaker(max_failures=1, reset_timeout_s=100)

    @breaker.protect("test_tool", strategy=ReturnCached({"data": "cached"}))
    def tool():
        raise FlakyError("fail")

    with pytest.raises(FlakyError):
        tool()

    with pytest.raises(CircuitDegraded) as exc_info:
        tool()

    assert exc_info.value.result.cached_value == {"data": "cached"}


def test_escalate_to_human_strategy():
    breaker = CircuitBreaker(max_failures=1, reset_timeout_s=100)

    @breaker.protect("test_tool", strategy=EscalateToHuman())
    def tool():
        raise FlakyError("fail")

    with pytest.raises(FlakyError):
        tool()

    with pytest.raises(CircuitDegraded) as exc_info:
        tool()

    assert exc_info.value.result.strategy == "escalate"
    assert "user" in exc_info.value.result.suggestion.lower()


def test_records_are_tracked():
    breaker = CircuitBreaker(max_failures=5)

    @breaker.protect("test_tool", cost_per_call=0.10)
    def tool():
        return "ok"

    tool()
    tool()
    tool()

    assert len(breaker.records) == 3
    assert all(r.success for r in breaker.records)
    assert all(r.cost == 0.10 for r in breaker.records)


def test_reset_clears_state():
    breaker = CircuitBreaker(max_failures=5)

    @breaker.protect("test_tool")
    def tool():
        return "ok"

    tool()
    assert len(breaker.records) == 1

    breaker.reset()
    assert len(breaker.records) == 0
    assert len(breaker.stats) == 0


def test_per_tool_max_failures():
    breaker = CircuitBreaker(max_failures=5)

    @breaker.protect("strict_tool", max_failures=1)
    def strict():
        raise FlakyError("fail")

    @breaker.protect("lenient_tool")
    def lenient():
        raise FlakyError("fail")

    # strict_tool opens after 1 failure
    with pytest.raises(FlakyError):
        strict()
    with pytest.raises(CircuitDegraded):
        strict()

    # lenient_tool still open after 1 failure (needs 5)
    with pytest.raises(FlakyError):
        lenient()
    with pytest.raises(FlakyError):
        lenient()


def test_failure_rate_excludes_degraded_calls():
    breaker = CircuitBreaker(max_failures=2, reset_timeout_s=100)

    @breaker.protect("test_tool")
    def tool():
        raise FlakyError("fail")

    # 2 actual failures
    for _ in range(2):
        with pytest.raises(FlakyError):
            tool()

    # 10 degraded calls
    for _ in range(10):
        with pytest.raises(CircuitDegraded):
            tool()

    stats = breaker.stats["test_tool"]
    # failure_rate should be 100% (2/2 actual calls failed), not 2/12
    assert stats.failure_rate == pytest.approx(1.0)
    assert stats.actual_calls == 2
    assert stats.degraded_calls == 10


def test_event_hooks_fire():
    events = []

    breaker = CircuitBreaker(
        max_failures=1,
        on_circuit_open=lambda name, stats: events.append(("open", name)),
        on_degrade=lambda name, result: events.append(("degrade", name)),
    )

    @breaker.protect("test_tool")
    def tool():
        raise FlakyError("fail")

    with pytest.raises(FlakyError):
        tool()

    with pytest.raises(CircuitDegraded):
        tool()

    assert ("open", "test_tool") in events
    assert ("degrade", "test_tool") in events


def test_shadow_mode_allows_all_calls():
    breaker = CircuitBreaker(
        max_failures=1, shadow_mode=True,
        loop_threshold=100,  # Disable loop detection for this test
    )

    @breaker.protect("test_tool")
    def tool():
        raise FlakyError("fail")

    # In shadow mode, circuit never blocks
    for _ in range(10):
        with pytest.raises(FlakyError):
            tool()

    stats = breaker.stats["test_tool"]
    assert stats.degraded_calls == 0  # No degradation in shadow mode


def test_bounded_records():
    breaker = CircuitBreaker(max_failures=100, max_records=5, loop_threshold=100)

    @breaker.protect("test_tool")
    def tool(x: int) -> str:
        return f"ok {x}"

    for i in range(20):
        tool(i)  # Different args to avoid loop detection

    assert len(breaker.records) == 5  # Bounded


def test_exponential_backoff():
    breaker = CircuitBreaker(
        max_failures=1,
        reset_timeout_s=0.01,
        backoff_multiplier=2.0,
    )

    @breaker.protect("test_tool")
    def tool():
        raise FlakyError("fail")

    # Open circuit (1st time)
    with pytest.raises(FlakyError):
        tool()

    time.sleep(0.02)

    # Half-open probe, fails, re-opens (2nd time, timeout doubles)
    with pytest.raises(FlakyError):
        tool()

    # Wait original timeout — should still be closed (needs 2x now)
    time.sleep(0.015)
    with pytest.raises(CircuitDegraded):
        tool()

    # Wait for doubled timeout
    time.sleep(0.03)
    # Should be half-open again
    with pytest.raises(FlakyError):
        tool()


def test_thread_safety():
    breaker = CircuitBreaker(max_failures=100, loop_threshold=10000)
    counter = {"n": 0}

    @breaker.protect("test_tool")
    def tool(x: int) -> str:
        return f"ok {x}"

    errors = []

    def worker(thread_id: int):
        try:
            for i in range(100):
                # Unique args per call to avoid loop detection
                tool(thread_id * 1000 + i)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(t,)) for t in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(errors) == 0
    stats = breaker.stats["test_tool"]
    assert stats.total_calls == 1000
    assert stats.actual_calls == 1000


def test_positional_args_fingerprinted_correctly():
    """Regression test: positional args must affect loop detection fingerprint."""
    breaker = CircuitBreaker(
        max_failures=100,
        loop_threshold=3,
        loop_window_s=60.0,
    )

    @breaker.protect("search")
    def search(query: str) -> str:
        return f"result for {query}"

    # Different positional args should NOT trigger loop
    search("alpha")
    search("beta")
    search("gamma")
    search("delta")
    search("epsilon")

    stats = breaker.stats["search"]
    assert stats.state == BreakerState.CLOSED  # No false positive
