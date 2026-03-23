"""Tests for loop/storm detection."""

from agent_circuit import LoopDetector


def test_no_loop_under_threshold():
    detector = LoopDetector(window_seconds=60.0, repeat_threshold=5)

    for _ in range(4):
        signal = detector.record("search", kwargs={"query": "test"})

    assert signal is None


def test_loop_detected_at_threshold():
    detector = LoopDetector(window_seconds=60.0, repeat_threshold=5)

    for _ in range(4):
        detector.record("search", kwargs={"query": "test"})

    signal = detector.record("search", kwargs={"query": "test"})
    assert signal is not None
    assert signal.tool_name == "search"
    assert signal.repeat_count == 5


def test_different_kwargs_no_loop():
    detector = LoopDetector(window_seconds=60.0, repeat_threshold=3)

    detector.record("search", kwargs={"query": "a"})
    detector.record("search", kwargs={"query": "b"})
    signal = detector.record("search", kwargs={"query": "c"})

    assert signal is None


def test_different_positional_args_no_loop():
    """Positional args are part of the fingerprint."""
    detector = LoopDetector(window_seconds=60.0, repeat_threshold=3)

    detector.record("search", args=("alpha",))
    detector.record("search", args=("beta",))
    signal = detector.record("search", args=("gamma",))

    assert signal is None


def test_same_positional_args_trigger_loop():
    detector = LoopDetector(window_seconds=60.0, repeat_threshold=3)

    detector.record("search", args=("same",))
    detector.record("search", args=("same",))
    signal = detector.record("search", args=("same",))

    assert signal is not None
    assert signal.repeat_count == 3


def test_mixed_args_and_kwargs():
    detector = LoopDetector(window_seconds=60.0, repeat_threshold=3)

    detector.record("tool", args=("a",), kwargs={"x": 1})
    detector.record("tool", args=("a",), kwargs={"x": 1})
    signal = detector.record("tool", args=("a",), kwargs={"x": 1})

    assert signal is not None

    detector.reset()

    detector.record("tool", args=("a",), kwargs={"x": 1})
    detector.record("tool", args=("a",), kwargs={"x": 2})
    signal = detector.record("tool", args=("a",), kwargs={"x": 3})

    assert signal is None


def test_different_tools_no_loop():
    detector = LoopDetector(window_seconds=60.0, repeat_threshold=3)

    detector.record("search", kwargs={"query": "test"})
    detector.record("fetch", kwargs={"query": "test"})
    signal = detector.record("analyze", kwargs={"query": "test"})

    assert signal is None


def test_reset_clears_history():
    detector = LoopDetector(window_seconds=60.0, repeat_threshold=3)

    detector.record("search", kwargs={"query": "test"})
    detector.record("search", kwargs={"query": "test"})

    detector.reset("search")

    signal = detector.record("search", kwargs={"query": "test"})
    assert signal is None


def test_reset_all():
    detector = LoopDetector(window_seconds=60.0, repeat_threshold=3)

    detector.record("search", kwargs={"query": "test"})
    detector.record("fetch", kwargs={"url": "test"})

    detector.reset()

    signal = detector.record("search", kwargs={"query": "test"})
    assert signal is None


def test_loop_signal_fields():
    detector = LoopDetector(window_seconds=60.0, repeat_threshold=2)

    detector.record("search", kwargs={"query": "test"})
    signal = detector.record("search", kwargs={"query": "test"})

    assert signal is not None
    assert signal.tool_name == "search"
    assert signal.repeat_count == 2
    assert signal.fingerprint  # Non-empty
    assert signal.calls_per_second > 0


def test_max_history_bounded():
    detector = LoopDetector(
        window_seconds=60.0,
        repeat_threshold=1000,
        max_history=10,
    )

    for i in range(100):
        detector.record("search", kwargs={"query": f"q{i}"})

    # Internal history should be bounded
    assert len(detector._history["search"]) <= 10


def test_non_serializable_args():
    """Args that aren't JSON-serializable should not crash."""
    detector = LoopDetector(window_seconds=60.0, repeat_threshold=3)

    class CustomObj:
        pass

    obj = CustomObj()
    signal = detector.record("tool", args=(obj,))
    assert signal is None  # Should not crash
