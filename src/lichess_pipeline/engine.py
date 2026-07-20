"""Compatibility contract for future Stockfish enrichment; performs no evaluation."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, Protocol

ENGINE_MERGE_KEY = ("game_id", "ply")


class EngineEnricher(Protocol):
    def enrich(self, moves: Iterable[dict[str, Any]]) -> Iterable[dict[str, Any]]: ...


def stockfish_not_implemented() -> None:
    raise NotImplementedError(
        "Stockfish evaluation is intentionally outside the behavioral ingestion pipeline."
    )
