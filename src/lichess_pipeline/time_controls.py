"""Parse raw controls while preserving base and increment separately.

Lichess estimates duration as base + 40 * increment. Its current speed cutoffs
are encoded explicitly here so research groupings can be revised independently.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class TimeControl:
    raw: str
    base_seconds: int | None
    increment_seconds: int | None
    estimated_duration_seconds: int | None
    speed_category_lichess: str
    analysis_time_control_group: str
    has_increment: bool | None


_CLOCK_RE = re.compile(r"^(?P<base>\d+)\+(?P<increment>\d+)$")


def lichess_speed_category(estimated_seconds: int | None) -> str:
    """Classify Lichess's base+40*increment estimate.

    Thresholds: <=29 ultraBullet, <=179 bullet, <=479 blitz, <=1499 rapid,
    otherwise classical. Correspondence is represented by non-clock controls.
    These operational categories are not asserted to be optimal research bins.
    """
    if estimated_seconds is None:
        return "Unknown"
    if estimated_seconds <= 29:
        return "UltraBullet"
    if estimated_seconds <= 179:
        return "Bullet"
    if estimated_seconds <= 479:
        return "Blitz"
    if estimated_seconds <= 1499:
        return "Rapid"
    return "Classical"


def research_group(speed: str) -> str:
    if speed in {"UltraBullet", "Bullet"}:
        return "Bullet"
    if speed in {"Blitz", "Rapid", "Classical", "Correspondence"}:
        return speed
    return "Unknown"


def parse_time_control(raw: str | None) -> TimeControl:
    value = (raw or "").strip()
    if value in {"-", "?", ""}:
        return TimeControl(value, None, None, None, "Unknown", "Unknown", None)
    if "/" in value or value.lower() in {"correspondence", "unlimited"}:
        return TimeControl(value, None, None, None, "Correspondence", "Correspondence", None)
    match = _CLOCK_RE.fullmatch(value)
    if not match:
        return TimeControl(value, None, None, None, "Unknown", "Unknown", None)
    base = int(match.group("base"))
    increment = int(match.group("increment"))
    estimate = base + 40 * increment
    speed = lichess_speed_category(estimate)
    return TimeControl(
        value, base, increment, estimate, speed, research_group(speed), increment > 0
    )
