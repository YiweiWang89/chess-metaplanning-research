"""Named flags and reversible analysis exclusions."""

from __future__ import annotations

from typing import Any

from lichess_pipeline.config import FilterConfig

FLAG_FIELDS = (
    "flag_bullet",
    "flag_out_of_scope_time_control",
    "flag_unknown_time_control",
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


def game_exclusion_reasons(game: dict[str, Any], cfg: FilterConfig) -> list[str]:
    checks = [
        (cfg.rated_only and game["flag_unrated"], "unrated"),
        (bool(game["flag_short_game"]), "short_game"),
        (cfg.standard_chess_only and game["flag_nonstandard_variant"], "nonstandard_variant"),
        (bool(game["flag_out_of_scope_time_control"]), "out_of_scope_time_control"),
        (cfg.require_clock_data and game["flag_missing_clock"], "inadequate_clock_coverage"),
        (bool(game["flag_unfinished_or_abandoned"]), "unfinished_or_abandoned"),
        (bool(game["flag_unusual_termination"]), "unusual_termination"),
        (bool(game["flag_missing_elo"]), "missing_elo"),
    ]
    return [reason for excluded, reason in checks if excluded]


def game_analysis_ready(game: dict[str, Any], cfg: FilterConfig) -> tuple[bool, list[str]]:
    reasons = game_exclusion_reasons(game, cfg)
    return not reasons, reasons


def exclusion_reasons(move: dict[str, Any], cfg: FilterConfig) -> list[str]:
    reasons: list[str] = list(move.get("game_exclusion_reasons", []))
    checks = [
        (cfg.rated_only and move["flag_unrated"], "unrated"),
        (bool(move["flag_short_game"]), "short_game"),
        (cfg.standard_chess_only and move["flag_nonstandard_variant"], "nonstandard_variant"),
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
    return list(dict.fromkeys(reasons))


def analysis_ready(move: dict[str, Any], cfg: FilterConfig) -> tuple[bool, list[str]]:
    reasons = exclusion_reasons(move, cfg)
    return not reasons, reasons
