import json
from argparse import Namespace
from dataclasses import replace
from pathlib import Path

import pyarrow.dataset as ds
import zstandard as zstd

from lichess_pipeline.cli import _process_month, command_clean
from lichess_pipeline.download import monthly_filename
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
    model_row = model.head(1).to_pylist()[0]
    assert model_row["player"]
    assert model_row["opponent"]
    assert model_row["player_identity_status"] == "registered"
    assert model_row["utc_date"]
    assert model_row["time_control_raw"]
    assert set(
        analysis.to_table(columns=["analysis_time_control_group"]).column(0).to_pylist()
    ) <= {"Blitz", "Rapid", "Classical"}


def test_clean_manifest_records_month_stage_metrics(
    config, fixture_dir: Path, tmp_path: Path
) -> None:
    paths = replace(
        config.paths,
        raw=tmp_path / "raw",
        interim=tmp_path / "interim",
        processed=tmp_path / "processed",
        manifests=tmp_path / "manifests",
        logs=tmp_path / "logs",
    )
    cfg = replace(config, paths=paths, source=replace(config.source, verify_sha256=False))
    paths.raw.mkdir()
    source = fixture_dir / "sample.pgn"
    (paths.raw / monthly_filename("2026-01")).write_bytes(zstd.compress(source.read_bytes()))
    args = Namespace(
        months=["2026-01"],
        dry_run=False,
        max_games=4,
        resume=False,
        log_level="INFO",
    )

    assert command_clean(args, cfg) == 0
    manifest_path = next(paths.manifests.glob("manifest-*.json"))
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    metric = payload["stage_metrics"][0]

    assert metric["stage"] == "clean_month"
    assert metric["month"] == "2026-01"
    assert metric["games_retained"] == 4
    assert metric["moves_flagged_written"] == 26
    assert metric["processing_seconds"] >= 0
    assert metric["processing_games_per_second"] > 0
    assert metric["output_file_count"] > 0
