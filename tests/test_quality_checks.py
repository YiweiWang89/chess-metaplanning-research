from lichess_pipeline.quality_checks import duplicate_errors, validate_move


def test_move_validation() -> None:
    row = {
        "ply": 1,
        "color": "white",
        "decision_time_seconds": 1.0,
        "clock_after_seconds": 10.0,
        "prior_clock_after_seconds": None,
        "clock_before_estimated_seconds": 11.0,
        "legal_moves_count": 20,
        "player_elo": 1600,
        "opponent_elo": 1500,
        "elo_diff": 100,
        "analysis_included": True,
        "analysis_time_control_group": "Blitz",
        "clock_data_available": True,
    }
    assert validate_move(row) == []
    row["elo_diff"] = -100
    assert "incorrect_elo_diff" in validate_move(row)


def test_duplicate_keys() -> None:
    games = [{"game_id": "x"}, {"game_id": "x"}]
    moves = [{"game_id": "x", "ply": 1}, {"game_id": "x", "ply": 1}]
    assert duplicate_errors(games, moves) == ["duplicate_game_id", "duplicate_game_ply"]
