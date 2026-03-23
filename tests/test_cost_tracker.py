"""Tests for cost tracking and budget enforcement."""

import threading

import pytest
from agent_circuit import CostTracker, BudgetExceeded


def test_tracks_per_tool_cost():
    tracker = CostTracker()
    tracker.record("search", 0.05)
    tracker.record("search", 0.05)
    tracker.record("fetch", 0.10)

    costs = tracker.per_tool_costs
    assert costs["search"].total_calls == 2
    assert costs["search"].total_cost == pytest.approx(0.10)
    assert costs["fetch"].total_calls == 1
    assert costs["fetch"].total_cost == pytest.approx(0.10)


def test_tracks_global_spend():
    tracker = CostTracker()
    tracker.record("search", 0.05)
    tracker.record("fetch", 0.10)

    assert tracker.total_spent == pytest.approx(0.15)


def test_per_tool_budget_enforcement():
    tracker = CostTracker(per_tool_limit=0.10)
    tracker.record("search", 0.05)
    tracker.record("search", 0.04)

    with pytest.raises(BudgetExceeded) as exc_info:
        tracker.check_budget("search", 0.02)

    assert exc_info.value.tool_name == "search"


def test_global_budget_enforcement():
    tracker = CostTracker(global_limit=0.20)
    tracker.record("search", 0.10)
    tracker.record("fetch", 0.09)

    with pytest.raises(BudgetExceeded):
        tracker.check_budget("search", 0.02)


def test_budget_check_passes_when_within_limits():
    tracker = CostTracker(per_tool_limit=1.0, global_limit=5.0)
    tracker.record("search", 0.05)
    tracker.check_budget("search", 0.05)


def test_avg_cost_per_tool():
    tracker = CostTracker()
    tracker.record("search", 0.10)
    tracker.record("search", 0.20)
    tracker.record("search", 0.30)

    costs = tracker.per_tool_costs
    assert costs["search"].avg_cost == pytest.approx(0.20)


def test_reset():
    tracker = CostTracker()
    tracker.record("search", 0.10)

    tracker.reset()
    assert tracker.total_spent == 0.0
    assert len(tracker.per_tool_costs) == 0


def test_atomic_check_and_record():
    tracker = CostTracker(global_limit=1.0)
    tracker.check_and_record("search", 0.50)
    tracker.check_and_record("search", 0.49)

    with pytest.raises(BudgetExceeded):
        tracker.check_and_record("search", 0.02)

    assert tracker.total_spent == pytest.approx(0.99)


def test_thread_safe_budget():
    tracker = CostTracker(global_limit=100.0)
    errors = []

    def worker():
        try:
            for _ in range(100):
                tracker.record("tool", 0.01)
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=worker) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(errors) == 0
    assert tracker.total_spent == pytest.approx(10.0, abs=0.01)
