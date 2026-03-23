"""Basic usage of agent-circuit.

This example shows how to protect a tool function with
circuit breaking, loop detection, and cost limits.
"""

import random
from agent_circuit import CircuitBreaker, CircuitDegraded, SkipWithMessage, EscalateToHuman


# 1. Create a breaker with your limits
breaker = CircuitBreaker(
    max_failures=3,
    reset_timeout_s=10.0,
    cost_per_tool_limit=1.0,
    cost_global_limit=5.0,
)


# 2. Protect your tool functions with decorators
@breaker.protect(
    "web_search",
    cost_per_call=0.05,
    strategy=SkipWithMessage("Search unavailable. Use available context."),
)
def web_search(query: str) -> str:
    """Simulate a web search that sometimes fails."""
    if random.random() < 0.7:
        raise ConnectionError("503 Service Unavailable")
    return f"Results for: {query}"


@breaker.protect(
    "database_query",
    cost_per_call=0.01,
    strategy=EscalateToHuman(),
)
def database_query(sql: str) -> str:
    """Simulate a database query that always works."""
    return f"Query result for: {sql}"


# 3. Use your tools normally — circuit breaker handles the rest
def main():
    print("=== Agent Circuit — Basic Usage ===\n")

    for i in range(10):
        try:
            result = web_search(f"query {i}")
            print(f"  Search {i}: {result}")
        except CircuitDegraded as e:
            print(f"  Search {i}: DEGRADED ({e.result.message})")
            break
        except ConnectionError as e:
            print(f"  Search {i}: FAILED ({e})")

    print()

    # Database always works
    for i in range(3):
        result = database_query(f"SELECT * FROM users LIMIT {i + 1}")
        print(f"  DB {i}: {result}")

    # Show stats
    print("\n=== Stats ===")
    for name, stats in breaker.stats.items():
        print(f"  {name}: {stats.total_calls} calls, "
              f"{stats.failed_calls} failures, "
              f"state={stats.state.value}")

    print(f"\n  Total cost: ${breaker.cost_tracker.total_spent:.2f}")


if __name__ == "__main__":
    main()
