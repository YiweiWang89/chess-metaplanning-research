"""Stockfish 18 move evaluation, kept separate from behavioral cleaning."""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any, Protocol, cast

import chess
import chess.engine

from lichess_pipeline.config import StockfishConfig

ENGINE_MERGE_KEY = ("game_id", "ply")


class EngineEnricher(Protocol):
    def enrich(self, moves: Iterable[dict[str, Any]]) -> Iterable[dict[str, Any]]: ...


def find_stockfish_executable(executable: Path) -> Path | None:
    """Resolve an explicit path or a command name available through PATH."""
    if executable.is_file():
        return executable.resolve()
    resolved = shutil.which(str(executable))
    return Path(resolved).resolve() if resolved else None


def _score_cp(info: dict[str, Any], turn: chess.Color, mate_score: int) -> int:
    value = info["score"].pov(turn).score(mate_score=mate_score)
    if value is None:
        raise ValueError("Stockfish returned an unscored position")
    return int(value)


def _first_move(info: dict[str, Any]) -> chess.Move:
    pv = info.get("pv") or []
    if not pv:
        raise ValueError("Stockfish returned no principal variation")
    return cast(chess.Move, pv[0])


class StockfishAnalyzer:
    """Evaluate model-ready moves with an explicitly verified Stockfish 18 binary."""

    def __init__(self, config: StockfishConfig) -> None:
        self.config = config
        self.engine: chess.engine.SimpleEngine | None = None
        self.version = ""

    def __enter__(self) -> StockfishAnalyzer:
        executable = find_stockfish_executable(self.config.executable)
        if executable is None:
            raise FileNotFoundError(
                f"Stockfish executable not found: {self.config.executable}. Download the official "
                "Stockfish 18 binary and set stockfish.executable in the configuration."
            )
        self.engine = chess.engine.SimpleEngine.popen_uci(str(executable))
        self.version = str(self.engine.id.get("name", ""))
        expected = rf"\bStockfish\s+{self.config.expected_major_version}\b"
        if re.search(expected, self.version, flags=re.IGNORECASE) is None:
            self.engine.quit()
            self.engine = None
            raise RuntimeError(
                f"expected official Stockfish {self.config.expected_major_version}, "
                f"but engine identified itself as {self.version!r}"
            )
        self.engine.configure({"Threads": self.config.threads, "Hash": self.config.hash_mb})
        return self

    def __exit__(self, *_: object) -> None:
        if self.engine is not None:
            self.engine.quit()
            self.engine = None

    @property
    def settings_json(self) -> str:
        return json.dumps(
            {
                "low_depth": self.config.low_depth,
                "high_depth": self.config.high_depth,
                "threads": self.config.threads,
                "hash_mb": self.config.hash_mb,
                "multipv": self.config.multipv,
                "mate_score_cp": self.config.mate_score_cp,
                "cap_cp": self.config.cap_cp,
            },
            sort_keys=True,
        )

    def analyze_move(self, move: dict[str, Any]) -> dict[str, Any]:
        base = {
            "game_id": move["game_id"],
            "ply": move["ply"],
            "source_month": move["source_month"],
            "sf_version": self.version,
            "sf_low_depth": self.config.low_depth,
            "sf_high_depth": self.config.high_depth,
            "sf_engine_settings_json": self.settings_json,
        }
        try:
            if self.engine is None:
                raise RuntimeError("StockfishAnalyzer must be used as a context manager")
            engine = self.engine
            board = chess.Board(move["fen_before"])
            played = chess.Move.from_uci(move["uci"])
            if played not in board.legal_moves:
                raise ValueError(f"played move {played.uci()} is not legal in fen_before")

            low = cast(
                dict[str, Any],
                engine.analyse(board, chess.engine.Limit(depth=self.config.low_depth)),
            )
            high = cast(
                list[dict[str, Any]],
                engine.analyse(
                    board,
                    chess.engine.Limit(depth=self.config.high_depth),
                    multipv=self.config.multipv,
                ),
            )
            if len(high) < 2:
                raise ValueError("Stockfish returned fewer than two high-depth variations")
            low_best = _first_move(low)
            high_best = _first_move(high[0])
            high_best_eval = _score_cp(high[0], board.turn, self.config.mate_score_cp)
            second_best_eval = _score_cp(high[1], board.turn, self.config.mate_score_cp)

            def evaluate_root(root_move: chess.Move) -> int:
                if root_move == high_best:
                    return high_best_eval
                info = cast(
                    dict[str, Any],
                    engine.analyse(
                        board,
                        chess.engine.Limit(depth=self.config.high_depth),
                        root_moves=[root_move],
                    ),
                )
                return _score_cp(info, board.turn, self.config.mate_score_cp)

            player_eval = evaluate_root(played)
            low_best_high_eval = evaluate_root(low_best)
            centipawn_loss = max(0, high_best_eval - player_eval)
            evaluation_gap = max(0, high_best_eval - second_best_eval)
            realized_voc = max(0, high_best_eval - low_best_high_eval)
            cap = self.config.cap_cp
            return {
                **base,
                "sf_low_best_move": low_best.uci(),
                "sf_high_best_move": high_best.uci(),
                "sf_player_move_eval": player_eval,
                "sf_high_best_eval": high_best_eval,
                "sf_second_best_eval": second_best_eval,
                "sf_best_move_match": played == high_best,
                "sf_centipawn_loss": centipawn_loss,
                "sf_centipawn_loss_capped": min(centipawn_loss, cap),
                "sf_eval_gap_cp": evaluation_gap,
                "sf_eval_gap_cp_capped": min(evaluation_gap, cap),
                "sf_voc_cp": realized_voc,
                "sf_voc_cp_capped": min(realized_voc, cap),
                "sf_error": None,
            }
        except (ValueError, KeyError, TypeError, chess.engine.EngineError) as exc:
            return {
                **base,
                "sf_low_best_move": None,
                "sf_high_best_move": None,
                "sf_player_move_eval": None,
                "sf_high_best_eval": None,
                "sf_second_best_eval": None,
                "sf_best_move_match": None,
                "sf_centipawn_loss": None,
                "sf_centipawn_loss_capped": None,
                "sf_eval_gap_cp": None,
                "sf_eval_gap_cp_capped": None,
                "sf_voc_cp": None,
                "sf_voc_cp_capped": None,
                "sf_error": f"{type(exc).__name__}: {str(exc)[:300]}",
            }

    def enrich(self, moves: Iterable[dict[str, Any]]) -> Iterator[dict[str, Any]]:
        for move in moves:
            result = self.analyze_move(move)
            yield {**move, **{key: value for key, value in result.items() if key not in move}}
