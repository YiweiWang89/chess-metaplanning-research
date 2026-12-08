"""Record-level assertions and dataset quality summaries."""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import pyarrow.dataset as ds

from lichess_pipeline.schemas import (
    GAME_SCHEMA,
    MOVE_SCHEMA,
    MOVES_MODEL_ENRICHED_SCHEMA,
    MOVES_MODEL_SCHEMA,
    STOCKFISH_SCHEMA,
)


def validate_move(
    row: dict[str, Any],
    previous_ply: int | None = None,
    valid_time_controls: set[str] | None = None,
) -> list[str]:
    errors: list[str] = []
    decision = row.get("decision_time_seconds")
    if decision is not None and (not math.isfinite(decision) or decision < 0):
        errors.append("invalid_decision_time")
    for name in (
        "clock_after_seconds",
        "prior_clock_after_seconds",
        "clock_before_estimated_seconds",
    ):
        value = row.get(name)
        if value is not None and (not math.isfinite(value) or value < 0):
            errors.append(f"invalid_{name}")
    if row.get("legal_moves_count", 0) < 1:
        errors.append("no_legal_moves")
    if previous_ply is not None and row.get("ply") != previous_ply + 1:
        errors.append("nonconsecutive_ply")
    expected_color = "white" if row.get("ply", 0) % 2 == 1 else "black"
    if row.get("color") != expected_color:
        errors.append("color_does_not_alternate")
    player_elo, opponent_elo = row.get("player_elo"), row.get("opponent_elo")
    if (
        player_elo is not None
        and opponent_elo is not None
        and row.get("elo_diff") != player_elo - opponent_elo
    ):
        errors.append("incorrect_elo_diff")
    if row.get("analysis_included"):
        valid_groups = valid_time_controls or {"Blitz", "Rapid", "Classical"}
        if row.get("analysis_time_control_group") not in valid_groups:
            errors.append("analysis_out_of_scope_time_control")
        if not row.get("clock_data_available"):
            errors.append("analysis_missing_clock")
    return errors


def duplicate_errors(games: list[dict[str, Any]], moves: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    game_ids = [row["game_id"] for row in games]
    if len(game_ids) != len(set(game_ids)):
        errors.append("duplicate_game_id")
    move_ids = [(row["game_id"], row["ply"]) for row in moves]
    if len(move_ids) != len(set(move_ids)):
        errors.append("duplicate_game_ply")
    return errors


def validate_parquet_schema(path: Path, expected: str) -> list[str]:
    schema = ds.dataset(path, format="parquet", partitioning="hive").schema
    target = {
        "games": GAME_SCHEMA,
        "moves": MOVE_SCHEMA,
        "moves_model": MOVES_MODEL_SCHEMA,
        "moves_stockfish": STOCKFISH_SCHEMA,
        "moves_model_enriched": MOVES_MODEL_ENRICHED_SCHEMA,
    }[expected]
    missing = [field.name for field in target if field.name not in schema.names]
    return [f"missing_field:{name}" for name in missing]


def summarize_records(games: list[dict[str, Any]], moves: list[dict[str, Any]]) -> dict[str, Any]:
    by_month = Counter(row["source_month"] for row in games)
    move_month = Counter(row["source_month"] for row in moves)
    time_controls = Counter(row["time_control_raw"] for row in games)
    categories = Counter(row["analysis_time_control_group"] for row in games)
    terminations = Counter(row["termination"] for row in games)
    exclusions = Counter(reason for row in moves for reason in row.get("exclusion_reasons", []))
    decision_by_group: defaultdict[str, list[float]] = defaultdict(list)
    for row in moves:
        if row.get("decision_time_seconds") is not None:
            decision_by_group[row["analysis_time_control_group"]].append(
                row["decision_time_seconds"]
            )
    return {
        "games_by_month": dict(by_month),
        "moves_by_month": dict(move_month),
        "exact_time_controls": dict(time_controls),
        "time_control_categories": dict(categories),
        "terminations": dict(terminations),
        "exclusions": dict(exclusions),
        "missing_clock_rate": sum(not row["clock_data_available"] for row in moves) / len(moves)
        if moves
        else 0,
        "clock_anomaly_rate": sum(row["clock_anomaly"] for row in moves) / len(moves)
        if moves
        else 0,
        "premove_rate_by_group": {
            group: sum(value <= 0.10 for value in values) / len(values)
            for group, values in decision_by_group.items()
        },
        "duplicate_checks": duplicate_errors(games, moves),
    }


def write_quality_report(summary: dict[str, Any], json_path: Path, markdown_path: Path) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(summary, indent=2, sort_keys=True), encoding="utf-8")
    lines = ["# Lichess pipeline quality report", ""]
    for heading, value in summary.items():
        lines.extend(
            [
                f"## {heading.replace('_', ' ').title()}",
                "",
                "```json",
                json.dumps(value, indent=2, sort_keys=True),
                "```",
                "",
            ]
        )
    markdown_path.write_text("\n".join(lines), encoding="utf-8")
