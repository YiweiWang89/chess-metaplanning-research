#!/usr/bin/env python3
"""Build a pilot move-level dataset from Lichess PGN .zst files.

The script keeps this first stage deliberately narrow: it extracts the fields
needed to study decision time before adding Stockfish-based quality measures.
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEPS = ROOT / ".codex_deps"
if DEPS.exists():
    sys.path.insert(0, str(DEPS))

import chess.pgn  # type: ignore  # noqa: E402
import zstandard as zstd  # type: ignore  # noqa: E402


EVAL_RE = re.compile(r"\[%eval\s+([^\]]+)\]")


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


def iter_games(path: Path):
    with path.open("rb") as fh:
        dctx = zstd.ZstdDecompressor()
        with dctx.stream_reader(fh) as reader:
            text_stream = io.TextIOWrapper(reader, encoding="utf-8", errors="replace")
            while True:
                try:
                    game = chess.pgn.read_game(text_stream)
                except zstd.ZstdError:
                    break
                if game is None:
                    break
                yield game


def build_rows(path: Path, max_games: int | None):
    games_seen = 0
    for game in iter_games(path):
        games_seen += 1
        if max_games is not None and games_seen > max_games:
            break

        headers = game.headers
        site = headers.get("Site", "")
        game_id = game_id_from_site(site)
        base_seconds, increment_seconds = parse_time_control(headers.get("TimeControl", ""))
        white_elo = clean_int(headers.get("WhiteElo", ""))
        black_elo = clean_int(headers.get("BlackElo", ""))

        board = game.board()
        previous_clock = {"white": base_seconds, "black": base_seconds}

        for ply, node in enumerate(game.mainline(), start=1):
            move = node.move
            color = "white" if board.turn == chess.WHITE else "black"
            player = headers.get("White", "") if color == "white" else headers.get("Black", "")
            opponent = headers.get("Black", "") if color == "white" else headers.get("White", "")
            player_elo = white_elo if color == "white" else black_elo
            opponent_elo = black_elo if color == "white" else white_elo
            fen_before = board.fen()
            legal_moves_count = board.legal_moves.count()
            is_check = board.is_check()
            san = board.san(move)
            uci = move.uci()
            clock_after = node.clock()
            eval_after = parse_eval(node.comment)

            decision_time = None
            prior_clock = previous_clock[color]
            if prior_clock is not None and clock_after is not None and increment_seconds is not None:
                decision_time = prior_clock + increment_seconds - clock_after

            yield {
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
                "color": color,
                "player": player,
                "opponent": opponent,
                "player_elo": player_elo,
                "opponent_elo": opponent_elo,
                "fen_before": fen_before,
                "legal_moves_count": legal_moves_count,
                "is_check": int(is_check),
                "san": san,
                "uci": uci,
                "clock_after_seconds": clock_after,
                "prior_clock_seconds": prior_clock,
                "decision_time_seconds": decision_time,
                "eval_after": eval_after,
                "opening": headers.get("Opening", ""),
                "eco": headers.get("ECO", ""),
            }

            if clock_after is not None:
                previous_clock[color] = clock_after
            board.push(move)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--max-games", type=int, default=1000)
    args = parser.parse_args()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    rows = build_rows(args.input, args.max_games)
    first = next(rows, None)
    if first is None:
        raise SystemExit("No rows extracted.")

    with args.output.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(first.keys()))
        writer.writeheader()
        writer.writerow(first)
        count = 1
        for row in rows:
            writer.writerow(row)
            count += 1

    print(f"Wrote {count:,} move rows to {args.output}")


if __name__ == "__main__":
    main()
