"""Clock annotation parsing and independent per-color decision-time tracking.

Lichess ``[%clk]`` annotations are the player's clock *after* the move and after
Fischer increment has been credited. Therefore elapsed thinking time is:

    previous_after + increment - current_after

For a player's first move, ``previous_after`` is the configured starting base.
Small negative values within the configured clock precision tolerance are treated
as rounded zero and explicitly flagged; impossible increases remain missing.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

_CLK_RE = re.compile(r"\[%clk\s+(?:(?P<h>\d+):)?(?P<m>\d{1,2}):(?P<s>\d{1,2}(?:\.\d+)?)\]")


def parse_clock_comment(comment: str | None) -> tuple[float | None, str | None]:
    if not comment or "[%clk" not in comment:
        return None, "missing_clock"
    match = _CLK_RE.search(comment)
    if not match:
        return None, "malformed_clock"
    hours = int(match.group("h") or 0)
    minutes = int(match.group("m"))
    seconds = float(match.group("s"))
    if minutes >= 60 or seconds >= 60:
        return None, "malformed_clock"
    return hours * 3600 + minutes * 60 + seconds, None


@dataclass(frozen=True)
class ClockResult:
    clock_after_seconds: float | None
    prior_clock_after_seconds: float | None
    clock_before_estimated_seconds: float | None
    decision_time_seconds: float | None
    log_decision_time: float | None
    decision_time_share_of_clock: float | None
    premove_like: bool
    clock_anomaly: bool
    clock_anomaly_reason: str | None
    clock_data_available: bool


class ClockTracker:
    """Maintain White and Black clock histories independently."""

    def __init__(
        self,
        base_seconds: int | None,
        increment_seconds: int | None,
        *,
        tolerance_seconds: float = 0.10,
        premove_threshold_seconds: float = 0.10,
    ) -> None:
        self.base = base_seconds
        self.increment = increment_seconds or 0
        self.tolerance = tolerance_seconds
        self.premove_threshold = premove_threshold_seconds
        self._previous: dict[str, float | None] = {"white": None, "black": None}

    def observe(
        self, color: str, clock_after: float | None, parse_error: str | None = None
    ) -> ClockResult:
        previous = self._previous[color]
        if clock_after is None:
            anomaly = parse_error not in {None, "missing_clock"}
            return ClockResult(
                None,
                previous,
                None,
                None,
                None,
                None,
                False,
                anomaly,
                parse_error,
                False,
            )
        if not math.isfinite(clock_after) or clock_after < 0:
            return ClockResult(
                clock_after,
                previous,
                None,
                None,
                None,
                None,
                False,
                True,
                "invalid_clock_value",
                False,
            )

        reference = float(self.base) if previous is None and self.base is not None else previous
        if reference is None:
            self._previous[color] = clock_after
            return ClockResult(
                clock_after,
                None,
                None,
                None,
                None,
                None,
                False,
                True,
                "unknown_starting_clock",
                False,
            )

        clock_before = reference + self.increment
        elapsed = clock_before - clock_after
        anomaly = False
        reason = None
        if elapsed < -self.tolerance:
            anomaly = True
            reason = "clock_increase_exceeds_increment"
            decision = None
        elif elapsed < 0:
            reason = "rounded_below_zero"
            decision = 0.0
        else:
            decision = elapsed
        self._previous[color] = clock_after
        log_time = math.log1p(decision) if decision is not None else None
        share = decision / clock_before if decision is not None and clock_before > 0 else None
        return ClockResult(
            clock_after,
            previous,
            clock_before,
            decision,
            log_time,
            share,
            decision is not None and decision <= self.premove_threshold,
            anomaly,
            reason,
            decision is not None,
        )
