from pathlib import Path

import pyarrow.dataset as ds

from lichess_pipeline.cli import _process_month
from lichess_pipeline.schemas import GAME_SCHEMA, MOVE_SCHEMA, MOVES_MODEL_SCHEMA


def test_synthetic_pipeline_writes_partitioned_parquet(
    config, fixture_dir: Path, tmp_path: Path
) -> None:
    staging = tmp_path / "staging"
    files, counters = _process_month(
        config,
        "2026-02",
        fixture_dir / "sample.pgn",
        staging,
        "test-run",
        max_games=4,
        expected_games=None,
    )
    assert files
    assert counters["games_encountered"] == 4
    games = ds.dataset(staging / "games_flagged", format="parquet", partitioning="hive")
    games_analysis = ds.dataset(staging / "games_analysis", format="parquet", partitioning="hive")
    flagged = ds.dataset(staging / "moves_flagged", format="parquet", partitioning="hive")
    analysis = ds.dataset(staging / "moves_analysis", format="parquet", partitioning="hive")
    model = ds.dataset(staging / "moves_model", format="parquet", partitioning="hive")
    assert games.count_rows() == 4
    assert games_analysis.count_rows() == 3
    assert flagged.count_rows() == 26
    assert analysis.count_rows() == 20
    assert model.count_rows() == analysis.count_rows()
    assert set(GAME_SCHEMA.names).issubset(games.schema.names)
    assert set(MOVE_SCHEMA.names).issubset(flagged.schema.names)
    assert set(MOVES_MODEL_SCHEMA.names).issubset(model.schema.names)
    assert set(
        analysis.to_table(columns=["analysis_time_control_group"]).column(0).to_pylist()
    ) <= {"Blitz", "Rapid", "Classical"}
