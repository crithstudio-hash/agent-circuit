"""File-based state persistence for cross-process circuit breaker state.

Used by CLI hooks (e.g., Claude Code PreToolUse) where the circuit breaker
runs as a separate process on each tool call and needs shared state.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path


_DEFAULT_DIR = ".agent-circuit"
_STATE_FILE = "state.json"
_STALE_THRESHOLD_S = 3600  # 1 hour


def _state_path(project_dir: str | None = None) -> Path:
    base = Path(project_dir) if project_dir else Path.cwd()
    return base / _DEFAULT_DIR / _STATE_FILE


def load_state(project_dir: str | None = None) -> dict:
    """Load circuit breaker state from disk. Returns empty dict if no state."""
    path = _state_path(project_dir)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        # Prune stale entries
        now = time.time()
        pruned = {}
        for tool_name, tool_state in data.items():
            last_update = tool_state.get("updated_at", 0)
            if now - last_update < _STALE_THRESHOLD_S:
                pruned[tool_name] = tool_state
        return pruned
    except (json.JSONDecodeError, OSError):
        return {}


def save_state(state: dict, project_dir: str | None = None) -> None:
    """Save circuit breaker state to disk."""
    path = _state_path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2), encoding="utf-8")


def record_failure(tool_name: str, error: str, project_dir: str | None = None) -> dict:
    """Record a tool failure and return updated state for that tool."""
    state = load_state(project_dir)
    now = time.time()

    if tool_name not in state:
        state[tool_name] = {
            "failures": 0,
            "state": "closed",
            "last_error": None,
            "opened_at": None,
            "updated_at": now,
        }

    tool = state[tool_name]
    tool["failures"] = tool.get("failures", 0) + 1
    tool["last_error"] = error
    tool["updated_at"] = now

    save_state(state, project_dir)
    return tool


def record_success(tool_name: str, project_dir: str | None = None) -> None:
    """Record a tool success — reset failure count."""
    state = load_state(project_dir)
    if tool_name in state:
        state[tool_name]["failures"] = 0
        state[tool_name]["state"] = "closed"
        state[tool_name]["updated_at"] = time.time()
        save_state(state, project_dir)


def open_circuit(tool_name: str, project_dir: str | None = None) -> None:
    """Mark a tool's circuit as open."""
    state = load_state(project_dir)
    now = time.time()
    if tool_name not in state:
        state[tool_name] = {"failures": 0, "updated_at": now}
    state[tool_name]["state"] = "open"
    state[tool_name]["opened_at"] = now
    state[tool_name]["updated_at"] = now
    save_state(state, project_dir)


def check_circuit(
    tool_name: str,
    max_failures: int = 3,
    reset_timeout_s: float = 60.0,
    project_dir: str | None = None,
) -> tuple[bool, str | None]:
    """Check if a tool call should be allowed.

    Returns (allowed: bool, reason: str | None).
    """
    state = load_state(project_dir)
    tool = state.get(tool_name)

    if tool is None:
        return True, None

    if tool.get("state") == "open":
        opened_at = tool.get("opened_at", 0)
        if time.time() - opened_at >= reset_timeout_s:
            # Half-open: allow one probe
            tool["state"] = "half_open"
            tool["updated_at"] = time.time()
            save_state(state, project_dir)
            return True, None
        return False, f"Circuit OPEN for '{tool_name}': {tool.get('failures', 0)} failures"

    if tool.get("failures", 0) >= max_failures:
        open_circuit(tool_name, project_dir)
        return False, f"Circuit OPEN for '{tool_name}': {tool['failures']} failures"

    return True, None
