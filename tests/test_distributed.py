from __future__ import annotations

import json
from pathlib import Path

import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from lichess_pipeline.cli import _process_month
from lichess_pipeline.distributed import create_job, job_status, reconstruct_job
from lichess_pipeline.schemas import DISTRIBUTED_RESULT_SCHEMA


def _fake_result(task: dict[str, object], settings: str) -> dict[str, object]:
    return {
        "task_id": task["task_id"],
        "shard_id": task["shard_id"],
        "sf_version": "Stockfish 18",
        "sf_low_depth": 1,
        "sf_high_depth": 12,
        "sf_engine_settings_json": settings,
        "sf_low_best_move": "e2e4",
        "sf_high_best_move": "e2e4",
        "sf_player_move_eval": 20,
        "sf_high_best_eval": 30,
        "sf_second_best_eval": 15,
        "sf_best_move_match": False,
        "sf_centipawn_loss": 10,
        "sf_centipawn_loss_capped": 10,
        "sf_eval_gap_cp": 15,
        "sf_eval_gap_cp_capped": 15,
        "sf_voc_cp": 0,
        "sf_voc_cp_capped": 0,
        "sf_error": None,
    }


def test_distributed_job_round_trip(config, fixture_dir: Path, tmp_path: Path) -> None:
    staging = tmp_path / "cleaned"
    _process_month(
        config,
        "2026-02",
        fixture_dir / "sample.pgn",
        staging,
        "distributed-test",
        max_games=4,
        expected_games=None,
    )
    model_root = staging / "moves_model"
    jobs_root = tmp_path / "jobs"

    manifest_path = create_job(
        config,
        model_root=model_root,
        jobs_root=jobs_root,
        shard_count=3,
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    job_root = manifest_path.parent
    assert manifest["identity"]["total_tasks"] == 20
    assert sum(item["row_count"] for item in manifest["shards"]) == 20
    assert (
        create_job(
            config,
            model_root=model_root,
            jobs_root=jobs_root,
            shard_count=3,
        )
        == manifest_path
    )

    task_dataset = ds.dataset(job_root / "shards", format="parquet")
    assert "player" not in task_dataset.schema.names
    assert "game_id" not in task_dataset.schema.names
    settings = manifest["identity"]["engine"]["settings_json"]
    for shard in manifest["shards"]:
        shard_id = int(shard["shard_id"])
        tasks = pq.read_table(job_root / shard["path"]).to_pylist()
        result_dir = job_root / "results" / f"shard-{shard_id:05d}"
        result_dir.mkdir(parents=True)
        pq.write_table(
            pa.Table.from_pylist(
                [_fake_result(task, settings) for task in tasks],
                schema=DISTRIBUTED_RESULT_SCHEMA,
            ),
            result_dir / "result.parquet",
        )

    status = job_status(jobs_root, manifest["job_id"])
    assert status["provisionally_completed_tasks"] == 20
    assert status["remaining_tasks"] == 0

    reconstruction = reconstruct_job(
        config,
        jobs_root=jobs_root,
        job_id=manifest["job_id"],
    )
    reconstruction_data = json.loads(reconstruction.read_text(encoding="utf-8"))
    assert reconstruction_data["validated_result_rows"] == 20
    assert reconstruction_data["engine_error_rows"] == 0
    stockfish = ds.dataset(
        reconstruction.parent / "moves_stockfish", format="parquet", partitioning="hive"
    )
    enriched = ds.dataset(
        reconstruction.parent / "moves_model_enriched",
        format="parquet",
        partitioning="hive",
    )
    assert stockfish.count_rows() == 20
    assert enriched.count_rows() == 20
    assert set(enriched.to_table(columns=["sf_high_depth"]).column(0).to_pylist()) == {12}
