#!/usr/bin/env python3
"""Append Stockfish move-quality and VOC measures to a move-level CSV sample."""

from __future__ import annotations

import argparse
import csv
import gzip
import math
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEPS = ROOT / ".codex_deps"
if DEPS.exists():
    sys.path.insert(0, str(DEPS))

import chess  # type: ignore  # noqa: E402
import chess.engine  # type: ignore  # noqa: E402


ENGINE_FIELDS = [
    "sf_low_depth",
    "sf_high_depth",
    "sf_low_best_move",
    "sf_low_score_cp",
    "sf_high_best_move",
    "sf_high_score_cp",
    "sf_second_best_move",
    "sf_second_score_cp",
    "sf_eval_gap_cp",
    "sf_eval_gap_cp_capped",
    "sf_played_score_cp",
    "sf_centipawn_loss",
    "sf_centipawn_loss_capped",
    "sf_best_move_match",
    "sf_low_move_high_score_cp",
    "sf_voc_cp",
    "sf_voc_cp_capped",
    "sf_error",
]


def open_input(path: Path):
    if path.suffix == ".gz":
        return gzip.open(path, "rt", newline="", encoding="utf-8")
    return path.open("r", newline="", encoding="utf-8")


def open_output(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".gz":
        return gzip.open(path, "wt", newline="", encoding="utf-8")
    return path.open("w", newline="", encoding="utf-8")


def score_cp(info: dict, board: chess.Board) -> int | None:
    score = info.get("score")
    if score is None:
        return None
    return score.pov(board.turn).score(mate_score=100_000)


def analyze_position(
    engine: chess.engine.SimpleEngine,
    board: chess.Board,
    played_move: chess.Move,
    low_depth: int,
    high_depth: int,
) -> dict[str, object]:
    result: dict[str, object] = {field: "" for field in ENGINE_FIELDS}
    result["sf_low_depth"] = low_depth
    result["sf_high_depth"] = high_depth

    def cap(value: int | None, limit: int = 1000) -> int | str:
        if value is None:
            return ""
        return max(-limit, min(limit, value))

    low_info = engine.analyse(board, chess.engine.Limit(depth=low_depth))
    low_pv = low_info.get("pv") or []
    low_best = low_pv[0] if low_pv else None
    low_score = score_cp(low_info, board)

    high_infos = engine.analyse(
        board,
        chess.engine.Limit(depth=high_depth),
        multipv=2,
    )
    if isinstance(high_infos, dict):
        high_infos = [high_infos]
    high_info = high_infos[0]
    second_info = high_infos[1] if len(high_infos) > 1 else None
    high_pv = high_info.get("pv") or []
    high_best = high_pv[0] if high_pv else None
    high_score = score_cp(high_info, board)

    second_best = None
    second_score = None
    if second_info is not None:
        second_pv = second_info.get("pv") or []
        second_best = second_pv[0] if second_pv else None
        second_score = score_cp(second_info, board)

    played_score = None
    if played_move in board.legal_moves:
        played_board = board.copy(stack=False)
        played_board.push(played_move)
        played_info = engine.analyse(played_board, chess.engine.Limit(depth=high_depth))
        played_raw = score_cp(played_info, played_board)
        if played_raw is not None:
            played_score = -played_raw

    low_move_high_score = None
    if low_best is not None and low_best in board.legal_moves:
        low_board = board.copy(stack=False)
        low_board.push(low_best)
        low_high_info = engine.analyse(low_board, chess.engine.Limit(depth=high_depth))
        low_raw = score_cp(low_high_info, low_board)
        if low_raw is not None:
            low_move_high_score = -low_raw

    eval_gap = None
    if high_score is not None and second_score is not None:
        eval_gap = high_score - second_score

    cpl = None
    if high_score is not None and played_score is not None:
        cpl = max(0, high_score - played_score)

    voc = None
    if high_score is not None and low_move_high_score is not None:
        voc = max(0, high_score - low_move_high_score)

    result.update(
        {
            "sf_low_best_move": low_best.uci() if low_best else "",
            "sf_low_score_cp": low_score if low_score is not None else "",
            "sf_high_best_move": high_best.uci() if high_best else "",
            "sf_high_score_cp": high_score if high_score is not None else "",
            "sf_second_best_move": second_best.uci() if second_best else "",
            "sf_second_score_cp": second_score if second_score is not None else "",
            "sf_eval_gap_cp": eval_gap if eval_gap is not None else "",
            "sf_eval_gap_cp_capped": cap(eval_gap),
            "sf_played_score_cp": played_score if played_score is not None else "",
            "sf_centipawn_loss": cpl if cpl is not None else "",
            "sf_centipawn_loss_capped": cap(cpl),
            "sf_best_move_match": int(played_move == high_best) if high_best else "",
            "sf_low_move_high_score_cp": low_move_high_score if low_move_high_score is not None else "",
            "sf_voc_cp": voc if voc is not None else "",
            "sf_voc_cp_capped": cap(voc),
            "sf_error": "",
        }
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--stockfish", required=True, type=Path)
    parser.add_argument("--low-depth", type=int, default=1)
    parser.add_argument("--high-depth", type=int, default=12)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--hash-mb", type=int, default=64)
    parser.add_argument("--max-rows", type=int, default=None)
    parser.add_argument("--progress-every", type=int, default=1000)
    args = parser.parse_args()

    processed = 0
    errors = 0
    with chess.engine.SimpleEngine.popen_uci(str(args.stockfish)) as engine:
        engine.configure({"Threads": args.threads, "Hash": args.hash_mb})
        with open_input(args.input) as src, open_output(args.output) as dst:
            reader = csv.DictReader(src)
            if reader.fieldnames is None:
                raise SystemExit("Input CSV has no header.")
            writer = csv.DictWriter(dst, fieldnames=reader.fieldnames + ENGINE_FIELDS)
            writer.writeheader()

            for row in reader:
                if args.max_rows is not None and processed >= args.max_rows:
                    break
                out = dict(row)
                try:
                    board = chess.Board(row["fen_before"])
                    played_move = chess.Move.from_uci(row["uci"])
                    out.update(
                        analyze_position(
                            engine,
                            board,
                            played_move,
                            low_depth=args.low_depth,
                            high_depth=args.high_depth,
                        )
                    )
                except Exception as exc:  # keep long jobs moving and auditable
                    errors += 1
                    out.update({field: "" for field in ENGINE_FIELDS})
                    out["sf_low_depth"] = args.low_depth
                    out["sf_high_depth"] = args.high_depth
                    out["sf_error"] = type(exc).__name__ + ": " + str(exc)
                writer.writerow(out)
                processed += 1
                if processed % args.progress_every == 0:
                    print(f"processed {processed:,} rows; errors {errors:,}", flush=True)

    print(f"Done. Processed {processed:,} rows with {errors:,} errors.")
    print(f"Output: {args.output}")


if __name__ == "__main__":
    main()
