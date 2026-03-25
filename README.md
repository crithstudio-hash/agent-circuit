# agent-circuit

[![PyPI](https://img.shields.io/pypi/v/agent-circuit)](https://pypi.org/project/agent-circuit/)
[![Python](https://img.shields.io/pypi/pyversions/agent-circuit)](https://pypi.org/project/agent-circuit/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-59%20passing-brightgreen)]()
[![Zero Dependencies](https://img.shields.io/badge/dependencies-zero-orange)]()

**When tools fail, your agent degrades gracefully instead of looping.**

Stop agent tool loops, enforce cost caps, and degrade gracefully. One decorator. Zero dependencies. Works with Claude Code, MCP, OpenAI Agents SDK, LangChain, and CrewAI.

## The Problem

Your agent calls a failing API. It retries 47 times. That burns $12, wastes 90 seconds, and your user stares at a spinner.

## The Fix

```python
from agent_circuit import CircuitBreaker, CircuitDegraded

breaker = CircuitBreaker(max_failures=3, cost_global_limit=5.0)

@breaker.protect("search_api", cost_per_call=0.26)
def search(query: str) -> str:
    return api.search(query)

try:
    result = search("latest news")
except CircuitDegraded as e:
    print(e.result.message)     # "Search API unavailable"
    print(e.result.suggestion)  # "Skip and proceed with available info"
```

**Result: 48 calls reduced to 4. $11.70 saved. 85 seconds saved.**

## Install

```bash
pip install agent-circuit
```

## Demo

```bash
python -m agent_circuit demo
```

No API keys needed. Shows before/after comparison with simulated failures.

## Framework Integrations

### Claude Code

One command setup. Protects all tool calls automatically:

```bash
agent-circuit install-hook
```

This adds `PreToolUse` and `PostToolUse` hooks to `.claude/settings.local.json`. Restart Claude Code to activate.

Check status:

```bash
agent-circuit status
```

### MCP (works with Claude Code, Cursor, Windsurf)

Add circuit breaking to any MCP server:

```python
from fastmcp import FastMCP
from agent_circuit.integrations.mcp import AgentCircuitMiddleware

mcp = FastMCP("my-server")
mcp.add_middleware(AgentCircuitMiddleware(max_failures=3))

@mcp.tool()
def search(query: str) -> str:
    return api.search(query)
```

Install: `pip install agent-circuit[mcp]`

### OpenAI Agents SDK

```python
from agents import Agent
from agent_circuit.integrations.openai_agents import protect_tools

agent = Agent(
    name="my-agent",
    tools=protect_tools([search, fetch], max_failures=3),
)
```

Install: `pip install agent-circuit[openai]`

### LangChain / LangGraph

```python
from agent_circuit.integrations.langchain import CircuitBreakerMiddleware

middleware = CircuitBreakerMiddleware(max_failures=3)
graph = create_react_agent(model, tools, middleware=[middleware])
```

Install: `pip install agent-circuit[langchain]`

### CrewAI

```python
from agent_circuit.integrations.crewai import protect_tool

protected_search = protect_tool(search_tool, max_failures=3)
crew = Crew(agents=[agent], tasks=[task], tools=[protected_search])
```

Install: `pip install agent-circuit[crewai]`

### Python (any framework)

```python
from agent_circuit import CircuitBreaker, CircuitDegraded

breaker = CircuitBreaker(max_failures=3)

@breaker.protect("my_tool", cost_per_call=0.05)
def my_tool(arg: str) -> str:
    return call_api(arg)

@breaker.protect("async_tool", cost_per_call=0.10)
async def async_tool(arg: str) -> str:
    return await call_api(arg)
```

## Three Protections, One Decorator

| Protection | What it does |
|------------|-------------|
| **Circuit Breaker** | Stops calling after N failures. Auto-probes with exponential backoff. |
| **Loop Detection** | Fingerprints all args. Catches retry storms with identical calls. |
| **Cost Budget** | Per-tool and global limits. Atomic check-and-record (no race conditions). |

## Degradation Strategies

When a circuit opens, your agent gets an error with instructions:

```python
from agent_circuit import SkipWithMessage, ReturnCached, EscalateToHuman

@breaker.protect("search", strategy=SkipWithMessage("Search is down."))
@breaker.protect("pricing", strategy=ReturnCached({"price": 9.99}))
@breaker.protect("deploy", strategy=EscalateToHuman())
```

Access cached value: `except CircuitDegraded as e: e.result.cached_value`

## Per-Tool Configuration

```python
@breaker.protect("cheap_tool", max_failures=5, reset_timeout_s=10.0)
@breaker.protect("expensive_tool", max_failures=1, reset_timeout_s=300.0)
```

## Shadow Mode

Test before enforcing:

```python
breaker = CircuitBreaker(shadow_mode=True)  # Logs only, never blocks
breaker.shadow_mode = False                  # Now enforce
```

## Event Hooks

```python
breaker = CircuitBreaker(
    on_circuit_open=lambda name, stats: alert(f"Circuit opened: {name}"),
    on_degrade=lambda name, result: metrics.inc("degraded", tool=name),
    on_budget_exceeded=lambda name, exc: log.warn(f"Budget: {exc}"),
    on_loop_detected=lambda name, signal: log.warn(f"Loop: {name}"),
)
```

## Full Configuration

```python
breaker = CircuitBreaker(
    max_failures=3,            # Open after N consecutive failures
    reset_timeout_s=30.0,      # Probe interval (exponential backoff)
    backoff_multiplier=2.0,    # Double timeout on each re-open
    max_reset_timeout_s=300.0, # Cap on backoff
    loop_window_s=60.0,        # Loop detection time window
    loop_threshold=5,          # Trigger after N identical calls
    cost_per_tool_limit=2.0,   # Max $ per tool
    cost_global_limit=10.0,    # Max $ total
    max_records=10000,         # Bounded history (no memory leaks)
    shadow_mode=False,         # Log-only mode
)
```

## Inspect State

```python
stats = breaker.stats["search_api"]
stats.state               # BreakerState.OPEN
stats.failure_rate         # 1.0 (actual calls only)
stats.actual_calls         # 3
stats.degraded_calls       # 47
stats.open_count           # 2

breaker.cost_tracker.total_spent  # 0.78
breaker.is_circuit_open("search_api")  # True/False
```

## Logging

```python
import logging
logging.getLogger("agent_circuit").setLevel(logging.DEBUG)
```

## CLI Commands

```
agent-circuit demo          Run before/after demo
agent-circuit install-hook  Install Claude Code hooks
agent-circuit status        Show circuit breaker state
agent-circuit help          Show help
```

## Part of the Agent Toolkit

agent-circuit is part of a suite of zero-dependency Python tools for the AI agent era:

| Tool | What it does |
|------|-------------|
| **[ghostlines](https://github.com/crithstudio-hash/ghostlines)** | Find code your team merged but never understood |
| **[agent-guard](https://github.com/crithstudio-hash/agent-guard)** | Block prompt injection and path traversal at the tool boundary |
| **[agent-bill](https://github.com/crithstudio-hash/agent-bill)** | Track LLM costs with itemized receipts |
| **[crowdllm](https://github.com/crithstudio-hash/crowdllm)** | Multi-model voting for better answers |
| **[vcr-llm](https://github.com/crithstudio-hash/vcr-llm)** | Record and replay LLM conversations for testing |
| **[singleflight-agents](https://github.com/crithstudio-hash/singleflight-agents)** | Deduplicate parallel agent tool calls |

## License

MIT
