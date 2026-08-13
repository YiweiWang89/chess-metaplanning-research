from __future__ import annotations

import io
from pathlib import Path

import pyarrow.dataset as ds
import pyarrow.parquet as pq

from lichess_pipeline.player_sampling import (
    game_level_eligibility,
    iter_lightweight_games,
    player_key,
    run_player_census,
    run_player_clean,
)


def _game(white: str, black: str, *, event: str = "Rated Blitz game") -> str:
    clocks = " ".join(
        (
            f"{number}. Nf3 {{ [%clk 0:03:00] }} "
            f"{number}... Nf6 {{ [%clk 0:03:00] }}"
            if number % 2
            else f"{number}. Ng1 {{ [%clk 0:03:00] }} "
            f"{number}... Ng8 {{ [%clk 0:03:00] }}"
        )
        for number in range(1, 16)
    )
    return (
        f'[Event "{event}"]\n[Site "https://lichess.org/abcdefgh"]\n'
        f'[White "{white}"]\n[Black "{black}"]\n[Result "1-0"]\n'
        '[WhiteElo "1500"]\n[BlackElo "1600"]\n[TimeControl "180+2"]\n'
        '[Termination "Normal"]\n\n'
        f"{clocks} 1-0\n\n"
    )


def test_lightweight_scan_and_eligibility(config) -> None:
    games = list(iter_lightweight_games(io.StringIO(_game("Alice", "Bob"))))
    assert len(games) == 1
    assert games[0].total_plies == 30
    assert games[0].clocks_found == 30
    included, reasons, group = game_level_eligibility(games[0], config)
    assert included
    assert reasons == []
    assert group == "Blitz"


def test_player_key_is_case_insensitive() -> None:
    assert player_key("Some_User") == player_key("some_user")
    assert player_key("Anonymous") is None


def test_census_counts_eligible_games_and_selects_deterministically(
    config, tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "month.pgn.zst"
    source.write_text(
        _game("Alice", "Bob")
        + _game("ALICE", "Carol")
        + _game("Alice", "Dave", event="Casual Blitz game"),
        encoding="utf-8",
    )

    # The production opener handles zstd; this fixture is intentionally plain text.
    monkeypatch.setattr(
        "lichess_pipeline.player_sampling.open_pgn_text",
        lambda path: path.open("r", encoding="utf-8"),
    )
    root = tmp_path / "census"
    run_player_census(
        config,
        sources=[("2025-08", source)],
        minimum_games=2,
        target_players=1,
        output_root=root,
    )
    rows = pq.read_table(root / "selected_players.parquet").to_pylist()
    assert rows == [
        {
            "player_key": "alice",
            "player": "ALICE",
            "eligible_games": 2,
            "blitz_games": 2,
            "rapid_games": 0,
            "classical_games": 0,
            "sample_rank": 1,
        }
    ]

    processed = tmp_path / "processed"
    run_player_clean(
        config,
        sources=[("2025-08", source)],
        census_root=root,
        output_root=processed,
    )
    games = ds.dataset(
        processed / "games_analysis", format="parquet", partitioning="hive"
    )
    flagged_moves = ds.dataset(
        processed / "moves_flagged", format="parquet", partitioning="hive"
    )
    assert games.count_rows() == 2
    # Only Alice's decisions are retained; opponents are contextual, not sampled units.
    assert flagged_moves.count_rows() == 30
    assert set(flagged_moves.to_table(columns=["player"]).column(0).to_pylist()) == {
        "Alice",
        "ALICE",
    }
