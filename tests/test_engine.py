from __future__ import annotations

from typing import Any

import chess
import chess.engine

from lichess_pipeline.engine import StockfishAnalyzer


class FakeEngine:
    def analyse(
        self,
        board: chess.Board,
        limit: chess.engine.Limit,
        *,
        multipv: int | None = None,
        root_moves: list[chess.Move] | None = None,
    ) -> Any:
        e2e4 = chess.Move.from_uci("e2e4")
        d2d4 = chess.Move.from_uci("d2d4")
        g1f3 = chess.Move.from_uci("g1f3")

        def info(move: chess.Move, score: int) -> dict[str, Any]:
            return {
                "pv": [move],
                "score": chess.engine.PovScore(chess.engine.Cp(score), board.turn),
            }

        if root_moves:
            scores = {e2e4: 40, d2d4: 25, g1f3: 10}
            return info(root_moves[0], scores[root_moves[0]])
        if multipv:
            return [info(e2e4, 40), info(d2d4, 25)]
        return info(d2d4, 20)


def test_stockfish_metrics_use_high_depth_root_evaluations(config) -> None:
    analyzer = StockfishAnalyzer(config.stockfish)
    analyzer.engine = FakeEngine()  # type: ignore[assignment]
    analyzer.version = "Stockfish 18"
    result = analyzer.analyze_move(
        {
            "game_id": "g",
            "ply": 1,
            "source_month": "2026-02",
            "fen_before": chess.STARTING_FEN,
            "uci": "g1f3",
        }
    )
    assert result["sf_low_best_move"] == "d2d4"
    assert result["sf_high_best_move"] == "e2e4"
    assert result["sf_centipawn_loss"] == 30
    assert result["sf_eval_gap_cp"] == 15
    assert result["sf_voc_cp"] == 15
    assert result["sf_error"] is None
