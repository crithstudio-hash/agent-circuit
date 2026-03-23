# Changelog

## v0.2.0

- Added async support (sync and async functions auto-detected)
- Added thread safety (all state protected by locks)
- Added per-tool configuration (max_failures, reset_timeout_s per tool)
- Added exponential backoff on circuit re-opens
- Added shadow mode (log-only, no blocking)
- Added event hooks (on_circuit_open, on_degrade, on_budget_exceeded, on_loop_detected)
- Added bounded call history (configurable max_records, default 10,000)
- Added framework integrations: MCP, Claude Code, OpenAI Agents SDK, LangChain, CrewAI
- Added Claude Code CLI commands: install-hook, status, hook, hook-result
- Added file-based persistence for cross-process state (Claude Code hooks)
- Fixed: positional args now included in loop detection fingerprint
- Fixed: degradation raises CircuitDegraded exception (no mixed return types)
- Fixed: failure_rate excludes degraded calls (accurate metric)
- Fixed: removed dead BLOCK decision path
- Fixed: budget check uses atomic check_and_record (no TOCTOU race)
- Fixed: DegradationStrategy uses abc.ABC
- Fixed: DegradedResult.cached_value is a first-class field
- Added py.typed marker (PEP 561)

## v0.1.0

- Initial release
- Circuit breaker with configurable max_failures and reset_timeout
- Loop detection via tool call fingerprinting
- Per-tool and global cost budget enforcement
- Three degradation strategies: SkipWithMessage, ReturnCached, EscalateToHuman
- CLI demo: `python -m agent_circuit demo`
- Zero dependencies
