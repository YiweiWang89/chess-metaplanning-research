#!/usr/bin/env python3
"""Build a clean move-level sample from large Lichess monthly PGN files.

This is the main data-preparation entry point for the paper. It streams
compressed monthly PGN files, selects eligible games, converts them to
move-level rows, and applies first-pass analysis filters without loading the
full Lichess files into memory.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import re
import sys
from pathlib import Path
from typing import Iterable


ROOT = Path(__file__).resolve().parents[1]
DEPS = ROOT / ".codex_deps"
if DEPS.exists():
    sys.path.insert(0, str(DEPS))

import chess  # type: ignore  # noqa: E402
import chess.pgn  # type: ignore  # noqa: E402
import zstandard as zstd  # type: ignore  # noqa: E402


EVAL_RE = re.compile(r"\[%eval\s+([^\]]+)\]")


FIELDNAMES = [
    "sample_month",
    "game_id",
    "site",
    "utc_date",
    "utc_time",
    "event",
    "result",
    "termination",
    "time_control",
    "base_seconds",
    "increment_seconds",
    "white",
    "black",
    "white_elo",
    "black_elo",
    "ply",
    "move_number",
    "game_phase",
    "color",
    "player",
    "opponent",
    "player_elo",
    "opponent_elo",
    "elo_diff",
    "fen_before",
    "legal_moves_count",
    "is_check",
    "san",
    "uci",
    "clock_after_seconds",
    "prior_clock_seconds",
    "decision_time_seconds",
    "log_decision_time",
    "premove_like",
    "eval_after_from_pgn",
    "opening",
    "eco",
]


def parse_time_control(value: str) -> tuple[int | None, int | None]:
    if not value or value == "-":
        return None, None
    main = value.split(":")[0]
    if "+" not in main:
        return None, None
    base, inc = main.split("+", 1)
    try:
        return int(base), int(inc)
    except ValueError:
        return None, None


def game_id_from_site(site: str) -> str:
    return site.rstrip("/").split("/")[-1] if site else ""


def parse_eval(comment: str) -> str:
    match = EVAL_RE.search(comment or "")
    return match.group(1) if match else ""


def clean_int(value: str) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def infer_month(path: Path) -> str:
    match = re.search(r"(\d{4}-\d{2})", path.name)
    return match.group(1) if match else ""


def game_phase(move_number: int) -> str:
    if move_number <= 10:
        return "opening"
    if move_number <= 30:
        return "middlegame"
    return "endgame"


def iter_games(path: Path) -> Iterable[chess.pgn.Game]:
    with path.open("rb") as fh:
        dctx = zstd.ZstdDecompressor()
        with dctx.stream_reader(fh) as reader:
            text_stream = io.TextIOWrapper(reader, encoding="utf-8", errors="replace")
            while True:
                game = chess.pgn.read_game(text_stream)
                if game is None:
                    break
                yield game


def eligible_game(game: chess.pgn.Game, event: str, termination: str) -> bool:
    headers = game.headers
    if event and headers.get("Event", "") != event:
        return False
    if termination and headers.get("Termination", "") != termination:
        return False
    if clean_int(headers.get("WhiteElo", "")) is None:
        return False
    if clean_int(headers.get("BlackElo", "")) is None:
        return False
    base, inc = parse_time_control(headers.get("TimeControl", ""))
    return base is not None and inc is not None


def rows_for_game(
    game: chess.pgn.Game,
    sample_month: str,
    min_ply: int,
    max_decision_time: float,
):
    headers = game.headers
    site = headers.get("Site", "")
    game_id = game_id_from_site(site)
    base_seconds, increment_seconds = parse_time_control(headers.get("TimeControl", ""))
    white_elo = clean_int(headers.get("WhiteElo", ""))
    black_elo = clean_int(headers.get("BlackElo", ""))
    if base_seconds is None or increment_seconds is None:
        return
    if white_elo is None or black_elo is None:
        return

    board = game.board()
    previous_clock = {"white": float(base_seconds), "black": float(base_seconds)}

    for ply, node in enumerate(game.mainline(), start=1):
        move = node.move
        color = "white" if board.turn == chess.WHITE else "black"
        prior_clock = previous_clock[color]
        clock_after = node.clock()
        decision_time = None
        if prior_clock is not None and clock_after is not None:
            decision_time = prior_clock + increment_seconds - float(clock_after)

        legal_moves_count = board.legal_moves.count()
        include_row = (
            ply >= min_ply
            and legal_moves_count > 1
            and decision_time is not None
            and decision_time >= 0
            and decision_time <= max_decision_time
        )

        if include_row:
            player_elo = white_elo if color == "white" else black_elo
            opponent_elo = black_elo if color == "white" else white_elo
            fen_before = board.fen()
            san = board.san(move)
            log_decision_time = __import__("math").log1p(decision_time)

            yield {
                "sample_month": sample_month,
                "game_id": game_id,
                "site": site,
                "utc_date": headers.get("UTCDate", ""),
                "utc_time": headers.get("UTCTime", ""),
                "event": headers.get("Event", ""),
                "result": headers.get("Result", ""),
                "termination": headers.get("Termination", ""),
                "time_control": headers.get("TimeControl", ""),
                "base_seconds": base_seconds,
                "increment_seconds": increment_seconds,
                "white": headers.get("White", ""),
                "black": headers.get("Black", ""),
                "white_elo": white_elo,
                "black_elo": black_elo,
                "ply": ply,
                "move_number": board.fullmove_number,
                "game_phase": game_phase(board.fullmove_number),
                "color": color,
                "player": headers.get("White", "") if color == "white" else headers.get("Black", ""),
                "opponent": headers.get("Black", "") if color == "white" else headers.get("White", ""),
                "player_elo": player_elo,
                "opponent_elo": opponent_elo,
                "elo_diff": player_elo - opponent_elo,
                "fen_before": fen_before,
                "legal_moves_count": legal_moves_count,
                "is_check": int(board.is_check()),
                "san": san,
                "uci": move.uci(),
                "clock_after_seconds": clock_after,
                "prior_clock_seconds": prior_clock,
                "decision_time_seconds": decision_time,
                "log_decision_time": log_decision_time,
                "premove_like": int(decision_time <= 0.5),
                "eval_after_from_pgn": parse_eval(node.comment),
                "opening": headers.get("Opening", ""),
                "eco": headers.get("ECO", ""),
            }

        if clock_after is not None:
            previous_clock[color] = float(clock_after)
        board.push(move)


def open_output(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".gz":
        return gzip.open(path, "wt", newline="", encoding="utf-8")
    return path.open("w", newline="", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", required=True, nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--games-per-month", type=int, default=50_000)
    parser.add_argument("--event", default="Rated Blitz game")
    parser.add_argument("--termination", default="Normal")
    parser.add_argument("--min-ply", type=int, default=11)
    parser.add_argument("--max-decision-time", type=float, default=300.0)
    args = parser.parse_args()

    total_games = 0
    total_rows = 0
    monthly_counts: list[tuple[str, int, int]] = []

    with open_output(args.output) as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDNAMES)
        writer.writeheader()

        for input_path in args.inputs:
            month = infer_month(input_path)
            games_kept = 0
            rows_kept = 0
            for game in iter_games(input_path):
                if not eligible_game(game, args.event, args.termination):
                    continue
                games_kept += 1
                for row in rows_for_game(
                    game,
                    sample_month=month,
                    min_ply=args.min_ply,
                    max_decision_time=args.max_decision_time,
                ):
                    writer.writerow(row)
                    rows_kept += 1
                if games_kept >= args.games_per_month:
                    break

            monthly_counts.append((month, games_kept, rows_kept))
            total_games += games_kept
            total_rows += rows_kept
            print(f"{month}: kept {games_kept:,} games and {rows_kept:,} move rows")

    print(f"Total games: {total_games:,}")
    print(f"Total move rows: {total_rows:,}")
    print(f"Output: {args.output}")


if __name__ == "__main__":
    main()
