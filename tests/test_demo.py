"""Test the demo runs without errors."""

from agent_circuit.cli import run_unprotected, run_protected


def test_unprotected_run():
    calls, cost, elapsed = run_unprotected(fail_count=10, max_attempts=15)
    assert calls > 0
    assert cost > 0
    assert elapsed > 0


def test_protected_run():
    calls, cost, elapsed, records, circuit_opened, degraded = run_protected(fail_count=100)
    assert calls > 0
    assert len(records) > 0
    assert circuit_opened or degraded


def test_protected_saves_vs_unprotected():
    u_calls, u_cost, u_time = run_unprotected(fail_count=20, max_attempts=25)
    p_calls, p_cost, p_time, _, _, _ = run_protected(fail_count=20)

    assert p_calls < u_calls
    assert p_cost < u_cost
