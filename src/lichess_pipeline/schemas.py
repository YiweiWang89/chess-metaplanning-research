"""Stable Arrow schemas for game and move datasets."""

from __future__ import annotations

import pyarrow as pa


def _fields(spec: list[tuple[str, pa.DataType]]) -> pa.Schema:
    return pa.schema([pa.field(name, dtype, nullable=True) for name, dtype in spec])


GAME_SCHEMA = _fields(
    [
        ("sample_month", pa.string()),
        ("game_id", pa.string()),
        ("site", pa.string()),
        ("date", pa.string()),
        ("utc_date", pa.string()),
        ("utc_time", pa.string()),
        ("round", pa.string()),
        ("event", pa.string()),
        ("rated", pa.bool_()),
        ("variant", pa.string()),
        ("result", pa.string()),
        ("termination", pa.string()),
        ("opening", pa.string()),
        ("eco", pa.string()),
        ("time_control_raw", pa.string()),
        ("base_seconds", pa.int32()),
        ("increment_seconds", pa.int32()),
        ("estimated_duration_seconds", pa.int32()),
        ("speed_category_lichess", pa.string()),
        ("analysis_time_control_group", pa.string()),
        ("has_increment", pa.bool_()),
        ("white", pa.string()),
        ("black", pa.string()),
        ("white_identity_status", pa.string()),
        ("black_identity_status", pa.string()),
        ("white_elo", pa.int32()),
        ("black_elo", pa.int32()),
        ("white_rating_diff", pa.int32()),
        ("black_rating_diff", pa.int32()),
        ("total_plies", pa.int32()),
        ("total_moves", pa.int32()),
        ("clock_coverage_rate", pa.float64()),
        ("parse_warning_count", pa.int32()),
        ("source_file", pa.string()),
        ("source_month", pa.string()),
        ("sampling_stratum", pa.string()),
        ("sampling_probability", pa.float64()),
        ("sampling_weight", pa.float64()),
        ("flag_bullet", pa.bool_()),
        ("flag_correspondence", pa.bool_()),
        ("flag_unknown_time_control", pa.bool_()),
        ("flag_out_of_scope_time_control", pa.bool_()),
        ("flag_unrated", pa.bool_()),
        ("flag_nonstandard_variant", pa.bool_()),
        ("flag_missing_clock", pa.bool_()),
        ("flag_short_game", pa.bool_()),
        ("flag_unfinished_or_abandoned", pa.bool_()),
        ("flag_unusual_termination", pa.bool_()),
        ("flag_missing_elo", pa.bool_()),
        ("analysis_included", pa.bool_()),
        ("exclusion_reasons", pa.list_(pa.string())),
    ]
)


MOVE_SCHEMA = _fields(
    [
        ("sample_month", pa.string()),
        ("game_id", pa.string()),
        ("site", pa.string()),
        ("utc_date", pa.string()),
        ("utc_time", pa.string()),
        ("ply", pa.int32()),
        ("move_number", pa.int32()),
        ("color", pa.string()),
        ("player", pa.string()),
        ("opponent", pa.string()),
        ("player_identity_status", pa.string()),
        ("opponent_identity_status", pa.string()),
        ("player_elo", pa.int32()),
        ("opponent_elo", pa.int32()),
        ("elo_diff", pa.int32()),
        ("time_control_raw", pa.string()),
        ("base_seconds", pa.int32()),
        ("increment_seconds", pa.int32()),
        ("estimated_duration_seconds", pa.int32()),
        ("speed_category_lichess", pa.string()),
        ("analysis_time_control_group", pa.string()),
        ("has_increment", pa.bool_()),
        ("fen_before", pa.string()),
        ("fen_after", pa.string()),
        ("san", pa.string()),
        ("uci", pa.string()),
        ("legal_moves_count", pa.int32()),
        ("is_check_before", pa.bool_()),
        ("is_capture", pa.bool_()),
        ("is_castling", pa.bool_()),
        ("is_promotion", pa.bool_()),
        ("piece_moved", pa.string()),
        ("captured_piece", pa.string()),
        ("game_phase", pa.string()),
        ("material_balance_before", pa.int32()),
        ("clock_after_seconds", pa.float64()),
        ("prior_clock_after_seconds", pa.float64()),
        ("clock_before_estimated_seconds", pa.float64()),
        ("decision_time_seconds", pa.float64()),
        ("log_decision_time", pa.float64()),
        ("decision_time_share_of_clock", pa.float64()),
        ("premove_like", pa.bool_()),
        ("clock_anomaly", pa.bool_()),
        ("clock_anomaly_reason", pa.string()),
        ("clock_data_available", pa.bool_()),
        ("result", pa.string()),
        ("termination", pa.string()),
        ("opening", pa.string()),
        ("eco", pa.string()),
        ("source_file", pa.string()),
        ("source_month", pa.string()),
        ("sampling_stratum", pa.string()),
        ("sampling_probability", pa.float64()),
        ("sampling_weight", pa.float64()),
        ("flag_only_one_legal_move", pa.bool_()),
        ("flag_bullet", pa.bool_()),
        ("flag_out_of_scope_time_control", pa.bool_()),
        ("flag_unknown_time_control", pa.bool_()),
        ("flag_unrated", pa.bool_()),
        ("flag_short_game", pa.bool_()),
        ("flag_missing_clock", pa.bool_()),
        ("flag_premove_like", pa.bool_()),
        ("flag_malformed_timing", pa.bool_()),
        ("flag_nonstandard_variant", pa.bool_()),
        ("flag_correspondence", pa.bool_()),
        ("flag_unfinished_or_abandoned", pa.bool_()),
        ("flag_unusual_termination", pa.bool_()),
        ("flag_extreme_elo", pa.bool_()),
        ("flag_missing_elo", pa.bool_()),
        ("opening_exclusion", pa.bool_()),
        ("flag_clearly_decided_position", pa.bool_()),
        ("analysis_included", pa.bool_()),
        ("exclusion_reasons", pa.list_(pa.string())),
    ]
)


MOVES_MODEL_SCHEMA = _fields(
    [
        ("sample_month", pa.string()),
        ("game_id", pa.string()),
        ("ply", pa.int32()),
        ("move_number", pa.int32()),
        ("color", pa.string()),
        ("player", pa.string()),
        ("opponent", pa.string()),
        ("player_identity_status", pa.string()),
        ("opponent_identity_status", pa.string()),
        ("player_elo", pa.int32()),
        ("opponent_elo", pa.int32()),
        ("elo_diff", pa.int32()),
        ("analysis_time_control_group", pa.string()),
        ("time_control_raw", pa.string()),
        ("base_seconds", pa.int32()),
        ("increment_seconds", pa.int32()),
        ("has_increment", pa.bool_()),
        ("clock_before_estimated_seconds", pa.float64()),
        ("clock_after_seconds", pa.float64()),
        ("decision_time_seconds", pa.float64()),
        ("log_decision_time", pa.float64()),
        ("decision_time_share_of_clock", pa.float64()),
        ("result", pa.string()),
        ("utc_date", pa.string()),
        ("utc_time", pa.string()),
        ("game_phase", pa.string()),
        ("legal_moves_count", pa.int32()),
        ("material_balance_before", pa.int32()),
        ("fen_before", pa.string()),
        ("uci", pa.string()),
        ("sampling_probability", pa.float64()),
        ("sampling_weight", pa.float64()),
        ("source_month", pa.string()),
    ]
)


STOCKFISH_SCHEMA = _fields(
    [
        ("game_id", pa.string()),
        ("ply", pa.int32()),
        ("source_month", pa.string()),
        ("sf_version", pa.string()),
        ("sf_low_depth", pa.int32()),
        ("sf_high_depth", pa.int32()),
        ("sf_engine_settings_json", pa.string()),
        ("sf_low_best_move", pa.string()),
        ("sf_high_best_move", pa.string()),
        ("sf_player_move_eval", pa.int32()),
        ("sf_high_best_eval", pa.int32()),
        ("sf_second_best_eval", pa.int32()),
        ("sf_best_move_match", pa.bool_()),
        ("sf_centipawn_loss", pa.int32()),
        ("sf_centipawn_loss_capped", pa.int32()),
        ("sf_eval_gap_cp", pa.int32()),
        ("sf_eval_gap_cp_capped", pa.int32()),
        ("sf_voc_cp", pa.int32()),
        ("sf_voc_cp_capped", pa.int32()),
        ("sf_error", pa.string()),
    ]
)

DISTRIBUTED_TASK_SCHEMA = _fields(
    [
        ("task_id", pa.string()),
        ("shard_id", pa.int32()),
        ("fen_before", pa.string()),
        ("uci", pa.string()),
    ]
)

PRIVATE_TASK_MAP_SCHEMA = _fields(
    [
        ("task_id", pa.string()),
        ("shard_id", pa.int32()),
        ("game_id", pa.string()),
        ("ply", pa.int32()),
        ("source_month", pa.string()),
        ("analysis_time_control_group", pa.string()),
    ]
)

DISTRIBUTED_RESULT_SCHEMA = pa.schema(
    [
        pa.field("task_id", pa.string(), nullable=False),
        pa.field("shard_id", pa.int32(), nullable=False),
        *list(STOCKFISH_SCHEMA)[3:],
    ]
)

MOVES_MODEL_ENRICHED_SCHEMA = pa.schema(list(MOVES_MODEL_SCHEMA) + list(STOCKFISH_SCHEMA)[3:])

# Backward-compatible name for callers that imported the old placeholder schema.
ENGINE_ENRICHMENT_FIELDS = STOCKFISH_SCHEMA


FIELD_DOCUMENTATION = {
    field.name: f"Stored {field.name.replace('_', ' ')} value."
    for field in list(GAME_SCHEMA)
    + list(MOVE_SCHEMA)
    + list(MOVES_MODEL_SCHEMA)
    + list(STOCKFISH_SCHEMA)
}
FIELD_DOCUMENTATION.update(
    {
        "game_id": "Lichess game identifier; primary game key.",
        "ply": "One-based half-move index; unique with game_id.",
        "player": "Raw or configured salted-hash mover identifier from the PGN.",
        "opponent": "Raw or configured salted-hash opponent identifier from the PGN.",
        "player_identity_status": (
            "Whether the mover identity is registered, anonymous, or missing; only "
            "registered identities are valid for future cross-game player linkage."
        ),
        "opponent_identity_status": (
            "Whether the opponent identity is registered, anonymous, or missing."
        ),
        "time_control_raw": "Exact PGN TimeControl retained for future reclassification.",
        "estimated_duration_seconds": "Lichess estimate: base + 40 times increment.",
        "decision_time_seconds": "Elapsed time inferred from post-increment Lichess clocks.",
        "decision_time_share_of_clock": "Decision seconds divided by estimated pre-move clock.",
        "material_balance_before": "Active player's material minus opponent using 1/3/3/5/9.",
        "game_phase": "Preliminary piece/material heuristic; not an engine assessment.",
        "flag_clearly_decided_position": "Nullable placeholder for later engine enrichment.",
        "sampling_weight": "Inverse inclusion probability within the sampling stratum.",
        "flag_out_of_scope_time_control": (
            "Research group is not one of the configured confirmatory time controls."
        ),
        "sf_voc_cp": (
            "High-depth best evaluation minus the high-depth evaluation of the low-depth "
            "best move, from the mover's perspective."
        ),
    }
)
