"""Tests for framework integrations.

Tests import guards (graceful ImportError when framework not installed)
and persistence layer.
"""

import json
import os
import tempfile

import pytest


def test_mcp_import_without_fastmcp():
    """MCP module should import without fastmcp installed."""
    from agent_circuit.integrations import mcp
    assert hasattr(mcp, "AgentCircuitMiddleware")


def test_mcp_middleware_raises_without_fastmcp():
    """Creating middleware should raise ImportError without fastmcp."""
    from agent_circuit.integrations.mcp import AgentCircuitMiddleware, _HAS_FASTMCP
    if not _HAS_FASTMCP:
        with pytest.raises(ImportError, match="FastMCP is required"):
            AgentCircuitMiddleware()


def test_openai_import_without_sdk():
    """OpenAI module should import without openai-agents installed."""
    from agent_circuit.integrations import openai_agents
    assert hasattr(openai_agents, "protect_tools")


def test_openai_raises_without_sdk():
    """protect_tools should raise ImportError without SDK."""
    from agent_circuit.integrations.openai_agents import protect_tools, _HAS_OPENAI
    if not _HAS_OPENAI:
        with pytest.raises(ImportError, match="OpenAI Agents SDK is required"):
            protect_tools([lambda x: x])


def test_langchain_import_without_sdk():
    """LangChain module should import without langchain installed."""
    from agent_circuit.integrations import langchain
    assert hasattr(langchain, "CircuitBreakerMiddleware")


def test_langchain_raises_without_sdk():
    """Creating middleware should raise ImportError without langchain."""
    from agent_circuit.integrations.langchain import CircuitBreakerMiddleware, _HAS_LANGCHAIN
    if not _HAS_LANGCHAIN:
        with pytest.raises(ImportError, match="LangChain is required"):
            CircuitBreakerMiddleware()


def test_crewai_import_without_sdk():
    """CrewAI module should import without crewai installed."""
    from agent_circuit.integrations import crewai
    assert hasattr(crewai, "protect_tool")


def test_crewai_raises_without_sdk():
    """protect_tool should raise ImportError without crewai."""
    from agent_circuit.integrations.crewai import protect_tool, _HAS_CREWAI
    if not _HAS_CREWAI:
        with pytest.raises(ImportError, match="CrewAI is required"):
            protect_tool(object())


def test_claude_code_hook_import():
    """Claude Code module should import cleanly."""
    from agent_circuit.integrations import claude_code
    assert hasattr(claude_code, "handle_pre_tool_use")
    assert hasattr(claude_code, "install_hook")
    assert hasattr(claude_code, "show_status")


class TestPersistence:
    def test_load_empty_state(self):
        from agent_circuit._persistence import load_state
        with tempfile.TemporaryDirectory() as tmpdir:
            state = load_state(tmpdir)
            assert state == {}

    def test_record_failure_creates_state(self):
        from agent_circuit._persistence import record_failure, load_state
        with tempfile.TemporaryDirectory() as tmpdir:
            record_failure("search", "429 error", tmpdir)
            state = load_state(tmpdir)
            assert "search" in state
            assert state["search"]["failures"] == 1
            assert state["search"]["last_error"] == "429 error"

    def test_record_success_resets_failures(self):
        from agent_circuit._persistence import record_failure, record_success, load_state
        with tempfile.TemporaryDirectory() as tmpdir:
            record_failure("search", "err", tmpdir)
            record_failure("search", "err", tmpdir)
            record_success("search", tmpdir)
            state = load_state(tmpdir)
            assert state["search"]["failures"] == 0

    def test_check_circuit_allows_under_threshold(self):
        from agent_circuit._persistence import record_failure, check_circuit
        with tempfile.TemporaryDirectory() as tmpdir:
            record_failure("search", "err", tmpdir)
            allowed, reason = check_circuit("search", max_failures=3, project_dir=tmpdir)
            assert allowed is True
            assert reason is None

    def test_check_circuit_blocks_at_threshold(self):
        from agent_circuit._persistence import record_failure, check_circuit
        with tempfile.TemporaryDirectory() as tmpdir:
            for _ in range(3):
                record_failure("search", "err", tmpdir)
            allowed, reason = check_circuit("search", max_failures=3, project_dir=tmpdir)
            assert allowed is False
            assert "Circuit OPEN" in reason

    def test_install_hook_creates_settings(self):
        from agent_circuit.integrations.claude_code import install_hook
        with tempfile.TemporaryDirectory() as tmpdir:
            path = install_hook(tmpdir)
            assert os.path.exists(path)
            with open(path) as f:
                settings = json.load(f)
            assert "PreToolUse" in settings["hooks"]
            assert "PostToolUse" in settings["hooks"]
