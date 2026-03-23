"""Claude Code integration via PreToolUse hooks.

Runs as a shell command hook. Claude Code calls this on every tool use.
The hook reads JSON from stdin, checks circuit state, and returns a
permission decision on stdout.

Usage:
    # In .claude/settings.json:
    {
      "hooks": {
        "PreToolUse": [{
          "matcher": ".*",
          "hooks": [{
            "type": "command",
            "command": "python -m agent_circuit hook",
            "timeout": 5000
          }]
        }],
        "PostToolUse": [{
          "matcher": ".*",
          "hooks": [{
            "type": "command",
            "command": "python -m agent_circuit hook-result",
            "timeout": 5000
          }]
        }]
      }
    }

    # Or auto-install:
    agent-circuit install-hook
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from .._persistence import (
    check_circuit,
    load_state,
    record_failure,
    record_success,
    open_circuit,
)


def handle_pre_tool_use(
    max_failures: int = 3,
    reset_timeout_s: float = 60.0,
) -> None:
    """Handle a Claude Code PreToolUse hook call.

    Reads hook input from stdin, checks circuit state,
    writes permission decision to stdout.
    """
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            _allow()
            return

        data = json.loads(raw)
    except (json.JSONDecodeError, EOFError):
        _allow()
        return

    tool_name = data.get("tool_name", "unknown")

    allowed, reason = check_circuit(
        tool_name,
        max_failures=max_failures,
        reset_timeout_s=reset_timeout_s,
    )

    if allowed:
        _allow()
    else:
        _deny(reason or "Circuit open")


def handle_post_tool_use() -> None:
    """Handle a Claude Code PostToolUse hook call.

    Records success for the tool, resetting failure count.
    """
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            return

        data = json.loads(raw)
    except (json.JSONDecodeError, EOFError):
        return

    tool_name = data.get("tool_name", "unknown")
    tool_error = data.get("tool_error")

    if tool_error:
        state = record_failure(tool_name, str(tool_error))
        # Check if we should open the circuit
        max_failures = int(os.environ.get("AGENT_CIRCUIT_MAX_FAILURES", "3"))
        if state.get("failures", 0) >= max_failures:
            open_circuit(tool_name)
    else:
        record_success(tool_name)


def install_hook(project_dir: str | None = None) -> str:
    """Install Claude Code hooks into .claude/settings.json.

    Returns the path to the settings file.
    """
    base = Path(project_dir) if project_dir else Path.cwd()
    settings_dir = base / ".claude"
    settings_file = settings_dir / "settings.local.json"

    settings_dir.mkdir(parents=True, exist_ok=True)

    # Load existing settings
    settings: dict = {}
    if settings_file.exists():
        try:
            settings = json.loads(settings_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            settings = {}

    # Add hooks
    hooks = settings.setdefault("hooks", {})

    hooks["PreToolUse"] = [{
        "matcher": ".*",
        "hooks": [{
            "type": "command",
            "command": "python -m agent_circuit hook",
            "timeout": 5000,
        }],
    }]

    hooks["PostToolUse"] = [{
        "matcher": ".*",
        "hooks": [{
            "type": "command",
            "command": "python -m agent_circuit hook-result",
            "timeout": 5000,
        }],
    }]

    settings_file.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    return str(settings_file)


def show_status() -> None:
    """Print current circuit breaker state."""
    state = load_state()
    if not state:
        print("  No circuit breaker state found.")
        print("  Run 'agent-circuit install-hook' to set up Claude Code integration.")
        return

    print("\n  Agent Circuit - Status\n")
    for tool_name, tool_state in state.items():
        circuit = tool_state.get("state", "closed")
        failures = tool_state.get("failures", 0)
        error = tool_state.get("last_error", "none")
        print(f"  {tool_name:<30} {circuit:<10} failures={failures}  last_error={error}")
    print()


def _allow() -> None:
    print(json.dumps({}))


def _deny(reason: str) -> None:
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }))
