"""Incremental PGN-to-record transformation with no raw-PGN retention."""

from __future__ import annotations

import hashlib
import io
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

import chess
import chess.pgn

from lichess_pipeline.clock import ClockTracker, parse_clock_comment
from lichess_pipeline.config import ResearchConfig
from lichess_pipeline.filters import analysis_ready, game_analysis_ready
from lichess_pipeline.sampling import elo_band, sampling_stratum, systematic_ordinals
from lichess_pipeline.stream import stream_position
from lichess_pipeline.time_controls import parse_time_control

LOGGER = logging.getLogger(__name__)
PIECE_VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}
PIECE_NAMES = {
    chess.PAWN: "pawn",
    chess.KNIGHT: "knight",
    chess.BISHOP: "bishop",
    chess.ROOK: "rook",
    chess.QUEEN: "queen",
    chess.KING: "king",
}


@dataclass
class ParsedGame:
    game: dict[str, Any]
    moves_flagged: list[dict[str, Any]]
    moves_analysis: list[dict[str, Any]]


def _integer(value: str | None) -> int | None:
    if value is None or value in {"", "?", "-"}:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _game_id(site: str, fallback: str) -> str:
    match = re.search(r"/([A-Za-z0-9]{8,12})(?:[/?#]|$)", site)
    return match.group(1) if match else fallback


def _sanitize(text: str, limit: int = 160) -> str:
    return re.sub(r"\s+", " ", text).strip()[:limit]


def _privacy_value(value: str, cfg: ResearchConfig) -> str:
    if not cfg.privacy.hash_usernames:
        return value
    salt = os.environ.get(cfg.privacy.salt_environment_variable)
    if not salt:
        raise RuntimeError(
            f"privacy hashing requires {cfg.privacy.salt_environment_variable} in the environment"
        )
    return hashlib.sha256(f"{salt}:{value}".encode()).hexdigest()


def _identity_status(value: str | None) -> str:
    """Classify whether a PGN name can link one registered player across games."""
    normalized = (value or "").strip().lower()
    if normalized in {"", "?", "-"}:
        return "missing"
    if normalized in {"anonymous", "anon"}:
        return "anonymous"
    return "registered"


def material_balance(board: chess.Board, active_color: chess.Color) -> int:
    own = sum(
        len(board.pieces(piece, active_color)) * value for piece, value in PIECE_VALUES.items()
    )
    opponent = sum(
        len(board.pieces(piece, not active_color)) * value for piece, value in PIECE_VALUES.items()
    )
    return own - opponent


def classify_game_phase(board: chess.Board) -> str:
    """Transparent preliminary phase heuristic based on extant pieces.

    Endgame: total non-pawn/non-king material <= 26 points, or no queens and <=34.
    Opening: within 15 full moves while at least four minor pieces remain on their
    original back-rank squares. Everything else is middlegame. This is replaceable
    because both FENs and material features are retained.
    """
    non_pawn = sum(
        len(board.pieces(piece, color)) * PIECE_VALUES[piece]
        for color in chess.COLORS
        for piece in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
    )
    queens = len(board.pieces(chess.QUEEN, chess.WHITE) | board.pieces(chess.QUEEN, chess.BLACK))
    if non_pawn <= 26 or (queens == 0 and non_pawn <= 34):
        return "endgame"
    original_minor_squares = chess.SquareSet(
        [chess.B1, chess.C1, chess.F1, chess.G1, chess.B8, chess.C8, chess.F8, chess.G8]
    )
    minors_on_back_rank = sum(
        1
        for square in original_minor_squares
        if (piece := board.piece_at(square)) and piece.piece_type in {chess.KNIGHT, chess.BISHOP}
    )
    if board.fullmove_number <= 15 and minors_on_back_rank >= 4:
        return "opening"
    return "middlegame"


def player_decision_number(ply: int) -> int:
    """Return the one-based decision number for either color at a given ply."""
    if ply < 1:
        raise ValueError("ply must be positive")
    return (ply + 1) // 2


def _captured_piece(board: chess.Board, move: chess.Move) -> str | None:
    square = move.to_square
    if board.is_en_passant(move):
        square = move.to_square - 8 if board.turn == chess.WHITE else move.to_square + 8
    piece = board.piece_at(square)
    return PIECE_NAMES[piece.piece_type] if piece else None


def parse_game(
    game: chess.pgn.Game,
    cfg: ResearchConfig,
    *,
    source_file: str,
    source_month: str,
    ordinal: int,
) -> ParsedGame:
    headers = game.headers
    site_original = headers.get("Site", "")
    game_id_original = _game_id(site_original, f"{source_month}-ordinal-{ordinal}")
    game_id = (
        game_id_original
        if cfg.privacy.retain_game_ids
        else hashlib.sha256(game_id_original.encode()).hexdigest()
    )
    site = site_original if cfg.privacy.retain_site_urls else ""
    white_raw = headers.get("White", "?")
    black_raw = headers.get("Black", "?")
    white = _privacy_value(white_raw, cfg)
    black = _privacy_value(black_raw, cfg)
    white_identity_status = _identity_status(white_raw)
    black_identity_status = _identity_status(black_raw)
    white_elo = _integer(headers.get("WhiteElo"))
    black_elo = _integer(headers.get("BlackElo"))
    control = parse_time_control(headers.get("TimeControl"))
    event = headers.get("Event", "")
    rated = "rated" in event.lower()
    variant = headers.get("Variant", "Standard") or "Standard"
    result = headers.get("Result", "*")
    termination = headers.get("Termination", "Unknown")
    nodes = list(game.mainline())
    total_plies = len(nodes)
    tracker = ClockTracker(
        control.base_seconds,
        control.increment_seconds,
        tolerance_seconds=cfg.filters.clock_rounding_tolerance_seconds,
        premove_threshold_seconds=cfg.filters.premove_threshold_seconds,
    )
    stratum = sampling_stratum(
        source_month,
        control.analysis_time_control_group,
        control.base_seconds,
        control.increment_seconds,
        elo_band(white_elo, black_elo, cfg.sampling.elo_bands),
    )
    base_context: dict[str, Any] = {
        "sample_month": source_month,
        "game_id": game_id,
        "site": site,
        "utc_date": headers.get("UTCDate", headers.get("Date")),
        "utc_time": headers.get("UTCTime"),
        "time_control_raw": control.raw,
        "base_seconds": control.base_seconds,
        "increment_seconds": control.increment_seconds,
        "estimated_duration_seconds": control.estimated_duration_seconds,
        "speed_category_lichess": control.speed_category_lichess,
        "analysis_time_control_group": control.analysis_time_control_group,
        "has_increment": control.has_increment,
        "result": result,
        "termination": termination,
        "opening": headers.get("Opening"),
        "eco": headers.get("ECO"),
        "source_file": source_file,
        "source_month": source_month,
        "sampling_stratum": stratum,
        "sampling_probability": 1.0,
        "sampling_weight": 1.0,
    }
    board = game.board()
    flagged: list[dict[str, Any]] = []
    clocks_found = 0
    standard = variant.lower() in {"standard", "from position"} and not board.chess960
    finished = result in {"1-0", "0-1", "1/2-1/2"}
    usual_terminations = {"Normal", "Time forfeit", "Rules infraction"}
    in_scope_time_control = (
        control.analysis_time_control_group in cfg.filters.analysis_time_control_groups
    )
    for ply, node in enumerate(nodes, start=1):
        move = node.move
        color = "white" if board.turn == chess.WHITE else "black"
        player = white if color == "white" else black
        opponent = black if color == "white" else white
        player_identity_status = (
            white_identity_status if color == "white" else black_identity_status
        )
        opponent_identity_status = (
            black_identity_status if color == "white" else white_identity_status
        )
        player_elo = white_elo if color == "white" else black_elo
        opponent_elo = black_elo if color == "white" else white_elo
        clock_after, clock_parse_error = parse_clock_comment(node.comment)
        clock = tracker.observe(color, clock_after, clock_parse_error)
        clocks_found += int(clock_after is not None)
        legal_count = board.legal_moves.count()
        moved_piece = board.piece_at(move.from_square)
        fen_before = board.fen()
        row = {
            **base_context,
            "ply": ply,
            "move_number": player_decision_number(ply),
            "color": color,
            "player": player,
            "opponent": opponent,
            "player_identity_status": player_identity_status,
            "opponent_identity_status": opponent_identity_status,
            "player_elo": player_elo,
            "opponent_elo": opponent_elo,
            "elo_diff": player_elo - opponent_elo
            if player_elo is not None and opponent_elo is not None
            else None,
            "fen_before": fen_before,
            "san": board.san(move),
            "uci": move.uci(),
            "legal_moves_count": legal_count,
            "is_check_before": board.is_check(),
            "is_capture": board.is_capture(move),
            "is_castling": board.is_castling(move),
            "is_promotion": move.promotion is not None,
            "piece_moved": PIECE_NAMES[moved_piece.piece_type] if moved_piece else None,
            "captured_piece": _captured_piece(board, move),
            "game_phase": classify_game_phase(board),
            "material_balance_before": material_balance(board, board.turn),
            **clock.__dict__,
            "flag_bullet": control.analysis_time_control_group == "Bullet",
            "flag_out_of_scope_time_control": not in_scope_time_control,
            "flag_unknown_time_control": control.analysis_time_control_group == "Unknown",
            "flag_unrated": not rated,
            "flag_short_game": total_plies < cfg.filters.minimum_completed_plies,
            "flag_only_one_legal_move": legal_count == 1,
            "flag_missing_clock": clock_after is None,
            "flag_premove_like": clock.premove_like,
            "flag_malformed_timing": clock.clock_anomaly,
            "flag_nonstandard_variant": not standard,
            "flag_correspondence": control.analysis_time_control_group == "Correspondence",
            "flag_unfinished_or_abandoned": not finished,
            "flag_unusual_termination": termination not in usual_terminations,
            "flag_extreme_elo": player_elo is not None
            and not (cfg.filters.extreme_elo_low <= player_elo <= cfg.filters.extreme_elo_high),
            "flag_missing_elo": player_elo is None or opponent_elo is None,
            "opening_exclusion": player_decision_number(ply)
            <= cfg.filters.exclude_first_player_moves,
            "flag_clearly_decided_position": None,
        }
        board.push(move)
        row["fen_after"] = board.fen()
        flagged.append(row)

    clock_coverage_rate = clocks_found / total_plies if total_plies else 0.0
    game_row = {
        **base_context,
        "date": headers.get("Date"),
        "utc_date": headers.get("UTCDate", headers.get("Date")),
        "utc_time": headers.get("UTCTime"),
        "round": headers.get("Round"),
        "event": event,
        "rated": rated,
        "variant": variant,
        "white": white,
        "black": black,
        "white_identity_status": white_identity_status,
        "black_identity_status": black_identity_status,
        "white_elo": white_elo,
        "black_elo": black_elo,
        "white_rating_diff": _integer(headers.get("WhiteRatingDiff")),
        "black_rating_diff": _integer(headers.get("BlackRatingDiff")),
        "total_plies": total_plies,
        "total_moves": (total_plies + 1) // 2,
        "clock_coverage_rate": clock_coverage_rate,
        "parse_warning_count": len(game.errors),
        "flag_bullet": control.analysis_time_control_group == "Bullet",
        "flag_correspondence": control.analysis_time_control_group == "Correspondence",
        "flag_unknown_time_control": control.analysis_time_control_group == "Unknown",
        "flag_out_of_scope_time_control": not in_scope_time_control,
        "flag_unrated": not rated,
        "flag_nonstandard_variant": not standard,
        "flag_missing_clock": clock_coverage_rate < cfg.filters.minimum_clock_coverage_rate,
        "flag_short_game": total_plies < cfg.filters.minimum_completed_plies,
        "flag_unfinished_or_abandoned": not finished,
        "flag_unusual_termination": termination not in usual_terminations,
        "flag_missing_elo": white_elo is None or black_elo is None,
    }
    game_included, game_reasons = game_analysis_ready(game_row, cfg.filters)
    game_row["analysis_included"] = game_included
    game_row["exclusion_reasons"] = game_reasons
    for row in flagged:
        evaluation_row = {**row, "game_exclusion_reasons": game_reasons}
        included, reasons = analysis_ready(evaluation_row, cfg.filters)
        row["analysis_included"] = included
        row["exclusion_reasons"] = reasons
    return ParsedGame(game_row, flagged, [row for row in flagged if row["analysis_included"]])


def iter_parsed_games(
    stream: TextIO,
    cfg: ResearchConfig,
    *,
    source_path: Path,
    source_month: str,
    max_games: int | None = None,
) -> Any:
    ordinal = 0
    while max_games is None or ordinal < max_games:
        position = stream_position(stream)
        try:
            game = chess.pgn.read_game(stream)
        except Exception as exc:  # parser must isolate malformed games
            LOGGER.error(
                "PGN parse failure month=%s position=%s game=%s reason=%s excerpt=%s",
                source_month,
                position,
                f"ordinal-{ordinal + 1}",
                type(exc).__name__,
                _sanitize(str(exc)),
            )
            continue
        if game is None:
            break
        ordinal += 1
        try:
            yield parse_game(
                game,
                cfg,
                source_file=source_path.name,
                source_month=source_month,
                ordinal=ordinal,
            )
        except Exception as exc:
            LOGGER.error(
                "Game transform failure month=%s position=%s game=%s reason=%s excerpt=%s",
                source_month,
                position,
                game.headers.get("Site", f"ordinal-{ordinal}"),
                type(exc).__name__,
                _sanitize(str(exc)),
            )


def iter_systematic_parsed_games(
    stream: TextIO,
    cfg: ResearchConfig,
    *,
    source_path: Path,
    source_month: str,
    expected_games: int,
    target_games: int,
) -> Any:
    """Scan every official PGN game but fully parse only systematic sample ordinals.

    Official monthly standard dumps begin every game with an Event tag. Nonselected
    game lines are discarded immediately, bounding memory while avoiding first-N bias.
    """
    selected_ordinals = systematic_ordinals(expected_games, target_games, cfg.sampling.random_seed)
    ordinal = 0
    selected = False
    buffer: list[str] = []

    def transform(lines: list[str], game_ordinal: int) -> ParsedGame | None:
        try:
            game = chess.pgn.read_game(io.StringIO("".join(lines)))
            if game is None:
                return None
            return parse_game(
                game,
                cfg,
                source_file=source_path.name,
                source_month=source_month,
                ordinal=game_ordinal,
            )
        except Exception as exc:
            LOGGER.error(
                "Selected game failure month=%s game=ordinal-%s reason=%s excerpt=%s",
                source_month,
                game_ordinal,
                type(exc).__name__,
                _sanitize(str(exc)),
            )
            return None

    for line in stream:
        if line.startswith('[Event "'):
            if selected and buffer:
                parsed = transform(buffer, ordinal)
                if parsed is not None:
                    yield parsed
            ordinal += 1
            selected = ordinal in selected_ordinals
            buffer = [line] if selected else []
        elif selected:
            buffer.append(line)
    if selected and buffer:
        parsed = transform(buffer, ordinal)
        if parsed is not None:
            yield parsed
    if ordinal != expected_games:
        LOGGER.warning(
            "official count mismatch month=%s expected=%s observed=%s",
            source_month,
            expected_games,
            ordinal,
        )
