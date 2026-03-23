"""CLI report renderer for before/after comparison."""

from __future__ import annotations

from .models import Decision, RunReport, ToolCallRecord


def format_report(report: RunReport) -> str:
    """Render a RunReport as a human-readable CLI summary."""
    lines = [
        "",
        "=" * 50,
        "  Agent Circuit - Summary",
        "=" * 50,
        "",
        f"  Tool:             {report.tool_name}",
        "",
        "  --- WITHOUT protection ---",
        f"  Calls:            {report.unprotected_calls}",
        f"  Cost:             ${report.unprotected_cost:.2f}",
        f"  Time:             {report.unprotected_time_s:.1f}s",
        "",
        "  --- WITH agent-circuit ---",
        f"  Calls:            {report.protected_calls}",
        f"  Cost:             ${report.protected_cost:.2f}",
        f"  Time:             {report.protected_time_s:.1f}s",
        "",
        "  --- Savings ---",
        f"  Calls avoided:    {report.calls_avoided} ({report.call_reduction_pct:.1f}%)",
        f"  Cost saved:       ${report.cost_saved:.2f} ({report.cost_reduction_pct:.1f}%)",
        f"  Time saved:       {report.time_saved_s:.1f}s ({report.time_reduction_pct:.1f}%)",
        "",
    ]

    if report.loop_detected:
        lines.append("  [!] Retry storm detected and stopped")
    if report.circuit_opened:
        lines.append("  [!] Circuit breaker tripped")
    if report.degraded:
        lines.append("  [!] Graceful degradation activated")

    lines.append("")
    lines.append("=" * 50)
    return "\n".join(lines)


def format_call_log(
    records: list[ToolCallRecord],
    max_failures: int = 3,
) -> str:
    """Render a list of tool call records as a timestamped log."""
    lines = []
    for i, r in enumerate(records, 1):
        status = "OK" if r.success else "FAIL"
        icon = "+" if r.success else "X"

        if r.degraded:
            tag = " >> Degraded"
        elif not r.success and r.decision == Decision.ALLOW:
            tag = f" -> retry ({r.attempt}/{max_failures})"
        else:
            tag = ""

        error_part = ""
        if r.error and r.error != "degraded" and r.decision == Decision.ALLOW:
            error_part = f" {r.error}"

        lines.append(
            f"  Tool: {r.tool_name:<20} [CALL {i:>2}]  "
            f"{icon} {status}{error_part}{tag}"
        )
    return "\n".join(lines)
