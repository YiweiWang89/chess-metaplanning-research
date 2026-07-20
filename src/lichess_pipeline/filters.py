"""Named flags and reversible analysis exclusions."""

from __future__ import annotations

from typing import Any

from lichess_pipeline.config import FilterConfig

FLAG_FIELDS = (
    "flag_unrated",
    "flag_short_game",
    "flag_only_one_legal_move",
    "flag_missing_clock",
    "flag_premove_like",
    "flag_malformed_timing",
    "flag_nonstandard_variant",
    "flag_correspondence",
    "flag_unfinished_or_abandoned",
    "flag_unusual_termination",
    "flag_extreme_elo",
    "flag_missing_elo",
    "opening_exclusion",
    "flag_clearly_decided_position",
)


def exclusion_reasons(move: dict[str, Any], cfg: FilterConfig) -> list[str]:
    reasons: list[str] = []
    checks = [
        (cfg.rated_only and move["flag_unrated"], "unrated"),
        (bool(move["flag_short_game"]), "short_game"),
        (cfg.standard_chess_only and move["flag_nonstandard_variant"], "nonstandard_variant"),
        (not cfg.allow_correspondence and move["flag_correspondence"], "correspondence"),
        (cfg.require_clock_data and move["flag_missing_clock"], "missing_clock"),
        (cfg.remove_premove_like_moves and move["flag_premove_like"], "premove_like"),
        (cfg.exclude_abnormal_clock_records and move["flag_malformed_timing"], "malformed_timing"),
        (
            cfg.exclude_one_legal_move_positions and move["flag_only_one_legal_move"],
            "one_legal_move",
        ),
        (bool(move["opening_exclusion"]), "opening_period"),
    ]
    for excluded, reason in checks:
        if excluded:
            reasons.append(reason)
    if not cfg.allow_unknown_time_control and move["analysis_time_control_group"] == "Unknown":
        reasons.append("unknown_time_control")
    return reasons


def analysis_ready(move: dict[str, Any], cfg: FilterConfig) -> tuple[bool, list[str]]:
    reasons = exclusion_reasons(move, cfg)
    return not reasons, reasons
