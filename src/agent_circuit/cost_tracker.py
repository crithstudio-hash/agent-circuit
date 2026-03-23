"""Per-tool cost tracking and budget enforcement.

Thread-safe. All mutations protected by a lock.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass


class BudgetExceeded(Exception):
    """Raised when a tool call would exceed the budget."""

    def __init__(self, tool_name: str, spent: float, limit: float):
        self.tool_name = tool_name
        self.spent = spent
        self.limit = limit
        super().__init__(
            f"Budget exceeded for '{tool_name}': "
            f"spent ${spent:.4f} of ${limit:.4f} limit"
        )


@dataclass
class ToolCost:
    tool_name: str
    total_calls: int = 0
    total_cost: float = 0.0

    @property
    def avg_cost(self) -> float:
        if self.total_calls == 0:
            return 0.0
        return self.total_cost / self.total_calls


class CostTracker:
    """Track cost per tool and enforce per-tool and global budgets.

    Thread-safe.
    """

    def __init__(
        self,
        per_tool_limit: float | None = None,
        global_limit: float | None = None,
    ):
        self._per_tool_limit = per_tool_limit
        self._global_limit = global_limit
        self._costs: dict[str, ToolCost] = {}
        self._global_spent: float = 0.0
        self._lock = threading.Lock()

    def check_and_record(self, tool_name: str, cost: float) -> None:
        """Atomically check budget and record cost.

        Raises BudgetExceeded if the call would exceed limits.
        This is atomic — no TOCTOU race between check and record.
        """
        with self._lock:
            tool_cost = self._costs.get(tool_name)
            current_tool = tool_cost.total_cost if tool_cost else 0.0

            if self._per_tool_limit is not None:
                if current_tool + cost > self._per_tool_limit:
                    raise BudgetExceeded(tool_name, current_tool, self._per_tool_limit)

            if self._global_limit is not None:
                if self._global_spent + cost > self._global_limit:
                    raise BudgetExceeded(tool_name, self._global_spent, self._global_limit)

            # Budget OK — record atomically
            if tool_name not in self._costs:
                self._costs[tool_name] = ToolCost(tool_name=tool_name)
            self._costs[tool_name].total_calls += 1
            self._costs[tool_name].total_cost += cost
            self._global_spent += cost

    def check_budget(self, tool_name: str, estimated_cost: float = 0.0) -> None:
        """Check if calling this tool would exceed any budget (read-only).

        Raises BudgetExceeded if the call would exceed limits.
        """
        with self._lock:
            tool_cost = self._costs.get(tool_name)
            current = tool_cost.total_cost if tool_cost else 0.0

            if self._per_tool_limit is not None:
                if current + estimated_cost > self._per_tool_limit:
                    raise BudgetExceeded(tool_name, current, self._per_tool_limit)

            if self._global_limit is not None:
                if self._global_spent + estimated_cost > self._global_limit:
                    raise BudgetExceeded(tool_name, self._global_spent, self._global_limit)

    def record(self, tool_name: str, cost: float) -> None:
        """Record the cost of a completed tool call."""
        with self._lock:
            if tool_name not in self._costs:
                self._costs[tool_name] = ToolCost(tool_name=tool_name)
            self._costs[tool_name].total_calls += 1
            self._costs[tool_name].total_cost += cost
            self._global_spent += cost

    @property
    def total_spent(self) -> float:
        with self._lock:
            return self._global_spent

    @property
    def per_tool_costs(self) -> dict[str, ToolCost]:
        with self._lock:
            return dict(self._costs)

    def reset(self) -> None:
        with self._lock:
            self._costs.clear()
            self._global_spent = 0.0
