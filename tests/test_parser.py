from __future__ import annotations

from pathlib import Path

from lichess_pipeline.pgn_parser import (
    _identity_status,
    iter_parsed_games,
    iter_systematic_parsed_games,
    player_decision_number,
)
from lichess_pipeline.stream import open_pgn_text


def parse(path: Path, config):
    with open_pgn_text(path) as stream:
        return list(
            iter_parsed_games(
                stream, config, source_path=path, source_month="2026-02", max_games=100
            )
        )


def test_opening_threshold_counts_moves_by_each_player() -> None:
    assert player_decision_number(29) == 15
    assert player_decision_number(30) == 15
    assert player_decision_number(31) == 16
    assert player_decision_number(32) == 16


def test_identity_status_prevents_false_anonymous_player_linkage() -> None:
    assert _identity_status("RegisteredPlayer") == "registered"
    assert _identity_status("Anonymous") == "anonymous"
    assert _identity_status("?") == "missing"


def test_systematic_stream_only_parses_selected_games(config, fixture_dir: Path) -> None:
    path = fixture_dir / "sample.pgn"
    with open_pgn_text(path) as stream:
        games = list(
            iter_systematic_parsed_games(
                stream,
                config,
                source_path=path,
                source_month="2026-02",
                expected_games=4,
                target_games=2,
            )
        )
    assert len(games) == 2
    assert len({game.game["game_id"] for game in games}) == 2


def test_parser_extracts_exact_clocks_and_board_features(config, fixture_dir: Path) -> None:
    games = parse(fixture_dir / "sample.pgn", config)
    assert len(games) == 4
    first = games[0]
    assert first.game["game_id"] == "3plus0AA"
    assert first.game["white_identity_status"] == "registered"
    assert first.moves_flagged[0]["player_identity_status"] == "registered"
    assert first.moves_flagged[0]["opponent"] == "Beta"
    assert first.moves_flagged[0]["utc_date"] == "2026.02.01"
    assert first.game["clock_coverage_rate"] == 1
    assert [row["decision_time_seconds"] for row in first.moves_flagged[:4]] == [1, 2, 3, 3]
    castle = next(row for row in first.moves_flagged if row["san"] == "O-O")
    assert castle["is_castling"]
    assert castle["fen_before"] != castle["fen_after"]
    assert castle["piece_moved"] == "king"


def test_parser_handles_increment_missing_elo_and_en_passant(config, fixture_dir: Path) -> None:
    games = parse(fixture_dir / "sample.pgn", config)
    increment_game = games[1]
    assert [row["decision_time_seconds"] for row in increment_game.moves_flagged[:3]] == [1, 2, 3]
    en_passant = next(row for row in games[2].moves_flagged if row["san"].startswith("exd6"))
    assert en_passant["is_capture"]
    assert en_passant["captured_piece"] == "pawn"
    assert games[2].moves_flagged[0]["flag_missing_elo"]
    assert not games[2].game["analysis_included"]
    assert "missing_elo" in games[2].game["exclusion_reasons"]


def test_edge_flags_duplicates_promotion_and_malformed_input(config, fixture_dir: Path) -> None:
    games = parse(fixture_dir / "edge_cases.pgn", config)
    missing = next(game for game in games if game.game["game_id"] == "missing1")
    assert missing.moves_flagged[0]["flag_missing_clock"]
    assert missing.moves_flagged[1]["clock_anomaly_reason"] == "malformed_clock"
    anomaly = next(game for game in games if game.game["game_id"] == "anomaly1")
    assert anomaly.moves_flagged[2]["clock_anomaly"]
    variant = next(game for game in games if game.game["game_id"] == "variant1")
    assert all(row["flag_nonstandard_variant"] for row in variant.moves_flagged)
    assert sum(game.game["game_id"] == "duplicate" for game in games) == 2
    promotion = next(game for game in games if game.game["game_id"] == "promotion")
    assert promotion.moves_flagged[0]["is_promotion"]
    forced = next(game for game in games if game.game["game_id"] == "forced01")
    assert forced.moves_flagged[0]["legal_moves_count"] == 1
    assert forced.moves_flagged[0]["flag_only_one_legal_move"]
    assert parse(fixture_dir / "malformed.pgn", config)  # failure is isolated, not fatal
