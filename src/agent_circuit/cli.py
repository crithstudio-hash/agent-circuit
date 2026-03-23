"""CLI entrypoint for agent-circuit demo."""

from __future__ import annotations

import sys
import time

from .breaker import CircuitBreaker, CircuitDegraded
from .degradation import SkipWithMessage
from .models import RunReport
from .report import format_call_log, format_report


class SimulatedAPIError(Exception):
    """Simulates a 429 Too Many Requests error."""
    pass


def _make_flaky_tool(fail_count: int = 100):
    """Create a tool that fails `fail_count` times then succeeds."""
    calls = {"n": 0}

    def flaky_search(query: str = "test") -> str:
        calls["n"] += 1
        time.sleep(0.02)  # Simulate network latency
        if calls["n"] <= fail_count:
            raise SimulatedAPIError("429 Too Many Requests")
        return f"Result for '{query}'"

    return flaky_search


def run_unprotected(fail_count: int = 47, max_attempts: int = 50) -> tuple[int, float, float]:
    """Run without circuit breaker protection."""
    tool = _make_flaky_tool(fail_count)
    total_calls = 0
    cost_per_call = 0.26
    total_cost = 0.0
    start = time.time()

    for _ in range(max_attempts):
        total_calls += 1
        total_cost += cost_per_call
        try:
            tool()
            break
        except SimulatedAPIError:
            pass

    elapsed = time.time() - start
    return total_calls, total_cost, elapsed


def run_protected(fail_count: int = 47) -> tuple[int, float, float, list, bool, bool]:
    """Run with circuit breaker protection."""
    breaker = CircuitBreaker(
        max_failures=3,
        reset_timeout_s=5.0,
        loop_window_s=60.0,
        loop_threshold=50,  # High threshold so circuit breaker fires first
        cost_global_limit=50.0,
    )

    tool_fn = _make_flaky_tool(fail_count)
    cost_per_call = 0.26

    @breaker.protect("search_api", cost_per_call=cost_per_call, strategy=SkipWithMessage(
        "Search API is rate-limited. Proceeding with available context."
    ))
    def search(query: str = "test") -> str:
        return tool_fn(query)

    start = time.time()
    circuit_opened = False
    degraded = False

    for _ in range(50):
        try:
            search()
            break  # Success
        except CircuitDegraded:
            degraded = True
            circuit_opened = True
            break
        except SimulatedAPIError:
            pass  # Will be caught by breaker on next iteration

    elapsed = time.time() - start
    stats = breaker.stats.get("search_api")
    total_calls = stats.total_calls if stats else 0
    total_cost = breaker.cost_tracker.total_spent

    return total_calls, total_cost, elapsed, breaker.records, circuit_opened, degraded


def demo() -> None:
    """Run the full before/after demo."""
    import logging
    logging.getLogger("agent_circuit").setLevel(logging.CRITICAL)
    print("\n" + "=" * 56)
    print("  Agent Circuit Demo")
    print("  Stop retry storms. Enforce cost caps. Degrade gracefully.")
    print("=" * 56)

    # --- Unprotected run ---
    print("\n  --- WITHOUT protection ---\n")
    fail_count = 47
    u_calls, u_cost, u_time = run_unprotected(fail_count=fail_count, max_attempts=50)

    for i in range(1, min(u_calls + 1, 6)):
        print(f"  Tool: search_api           [CALL {i:>2}]  X 429 Too Many Requests")
    if u_calls > 5:
        print(f"  ... ({u_calls - 5} more failed calls)")
    print(f"\n  Result: TIMEOUT after {u_time:.1f}s | Cost: ${u_cost:.2f} | Calls: {u_calls}")

    # --- Protected run ---
    print("\n  --- WITH agent-circuit protection ---\n")
    p_calls, p_cost, p_time, records, circuit_opened, degraded = run_protected(fail_count=fail_count)

    print(format_call_log(records, max_failures=3))

    status = "DEGRADED" if degraded else ("CIRCUIT OPEN" if circuit_opened else "COMPLETED")
    print(f"\n  Result: {status} in {p_time:.1f}s | Cost: ${p_cost:.2f} | Calls: {p_calls}")

    # --- Summary ---
    report = RunReport(
        tool_name="search_api",
        unprotected_calls=u_calls,
        unprotected_cost=u_cost,
        unprotected_time_s=u_time,
        protected_calls=p_calls,
        protected_cost=p_cost,
        protected_time_s=p_time,
        calls_avoided=u_calls - p_calls,
        cost_saved=u_cost - p_cost,
        time_saved_s=u_time - p_time,
        loop_detected=False,
        circuit_opened=circuit_opened,
        degraded=degraded,
    )
    print(format_report(report))


def main() -> None:
    args = sys.argv[1:]
    cmd = args[0] if args else "demo"

    if cmd == "demo":
        demo()
    elif cmd == "hook":
        from .integrations.claude_code import handle_pre_tool_use
        handle_pre_tool_use()
    elif cmd == "hook-result":
        from .integrations.claude_code import handle_post_tool_use
        handle_post_tool_use()
    elif cmd == "install-hook":
        from .integrations.claude_code import install_hook
        path = install_hook()
        print(f"  Hooks installed to {path}")
        print("  Restart Claude Code to activate.")
    elif cmd == "status":
        from .integrations.claude_code import show_status
        show_status()
    elif cmd == "help":
        print("Usage: agent-circuit <command>")
        print()
        print("Commands:")
        print("  demo          Run the before/after demo (default)")
        print("  install-hook  Install Claude Code hooks")
        print("  status        Show circuit breaker state")
        print("  hook          Claude Code PreToolUse handler (stdin/stdout)")
        print("  hook-result   Claude Code PostToolUse handler (stdin/stdout)")
        print("  help          Show this help message")
    else:
        print(f"Unknown command: {cmd}")
        print("Run 'agent-circuit help' for usage.")
        sys.exit(1)


if __name__ == "__main__":
    main()
