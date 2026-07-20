import math

import pytest

from lichess_pipeline.clock import ClockTracker, parse_clock_comment


@pytest.mark.parametrize(
    ("control", "increment", "after", "expected"),
    [(180, 0, 179, 1), (300, 0, 298, 2), (600, 5, 603, 2)],
)
def test_first_move_exact_decision(
    control: int, increment: int, after: float, expected: float
) -> None:
    result = ClockTracker(control, increment).observe("white", after)
    assert result.decision_time_seconds == expected


def test_increment_and_colors_are_tracked_independently() -> None:
    tracker = ClockTracker(180, 2)
    assert tracker.observe("white", 181).decision_time_seconds == 1
    assert tracker.observe("black", 180).decision_time_seconds == 2
    second_white = tracker.observe("white", 180)
    assert second_white.prior_clock_after_seconds == 181
    assert second_white.clock_before_estimated_seconds == 183
    assert second_white.decision_time_seconds == 3
    assert math.isclose(second_white.log_decision_time or 0, math.log(4))


def test_missing_malformed_and_impossible_increase() -> None:
    assert parse_clock_comment("no clock") == (None, "missing_clock")
    assert parse_clock_comment("[%clk nonsense]") == (None, "malformed_clock")
    missing = ClockTracker(180, 0).observe("white", None, "missing_clock")
    malformed = ClockTracker(180, 0).observe("white", None, "malformed_clock")
    assert not missing.clock_anomaly
    assert malformed.clock_anomaly
    tracker = ClockTracker(180, 0)
    tracker.observe("white", 179)
    bad = tracker.observe("white", 185)
    assert bad.decision_time_seconds is None
    assert bad.clock_anomaly_reason == "clock_increase_exceeds_increment"


def test_rounding_and_premove_are_explicit() -> None:
    rounded = ClockTracker(180, 2, tolerance_seconds=0.1).observe("white", 182.05)
    assert rounded.decision_time_seconds == 0
    assert rounded.clock_anomaly_reason == "rounded_below_zero"
    assert rounded.premove_like
