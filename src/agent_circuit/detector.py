"""Tool call loop and retry storm detector.

Detects when an agent is calling the same tool repeatedly with
identical or near-identical arguments — the hallmark of a retry storm.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from dataclasses import dataclass, field


@dataclass
class LoopSignal:
    """Emitted when a tool call loop is detected."""
    tool_name: str
    fingerprint: str
    repeat_count: int
    window_seconds: float
    calls_per_second: float


@dataclass
class _CallEntry:
    fingerprint: str
    timestamp: float


class LoopDetector:
    """Detects repeated identical tool calls within a time window.

    Thread-safe. All mutations are protected by a lock.
    """

    def __init__(
        self,
        window_seconds: float = 60.0,
        repeat_threshold: int = 5,
        max_history: int = 1000,
    ):
        self._window = window_seconds
        self._threshold = repeat_threshold
        self._max_history = max_history
        self._history: dict[str, list[_CallEntry]] = {}
        self._lock = threading.Lock()

    def record(
        self,
        tool_name: str,
        args: tuple | None = None,
        kwargs: dict | None = None,
    ) -> LoopSignal | None:
        """Record a tool call. Returns a LoopSignal if a loop is detected.

        Both positional args and keyword args are included in the fingerprint.
        """
        now = time.time()
        fp = self._fingerprint(tool_name, args, kwargs)
        entry = _CallEntry(fingerprint=fp, timestamp=now)

        with self._lock:
            if tool_name not in self._history:
                self._history[tool_name] = []

            entries = self._history[tool_name]
            entries.append(entry)

            # Prune old entries outside the window
            cutoff = now - self._window
            entries[:] = [e for e in entries if e.timestamp >= cutoff]

            # Enforce max history per tool
            if len(entries) > self._max_history:
                entries[:] = entries[-self._max_history:]

            # Count matching fingerprints in window
            matching = [e for e in entries if e.fingerprint == fp]

            if len(matching) >= self._threshold:
                elapsed = matching[-1].timestamp - matching[0].timestamp
                cps = len(matching) / max(elapsed, 0.001)
                return LoopSignal(
                    tool_name=tool_name,
                    fingerprint=fp,
                    repeat_count=len(matching),
                    window_seconds=elapsed,
                    calls_per_second=cps,
                )

        return None

    def reset(self, tool_name: str | None = None) -> None:
        with self._lock:
            if tool_name is None:
                self._history.clear()
            else:
                self._history.pop(tool_name, None)

    @staticmethod
    def _fingerprint(
        tool_name: str,
        args: tuple | None = None,
        kwargs: dict | None = None,
    ) -> str:
        """Create a deterministic fingerprint from tool name + all arguments."""
        # Convert args tuple to list for JSON serialization
        args_list = list(args) if args else []
        raw = json.dumps(
            {"tool": tool_name, "args": args_list, "kwargs": kwargs or {}},
            sort_keys=True,
            default=str,  # Handle non-serializable args gracefully
        )
        return hashlib.sha256(raw.encode()).hexdigest()[:16]
