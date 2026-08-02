"""Coordinator-side creation and reconstruction for distributed Stockfish jobs."""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import secrets
import shutil
import sqlite3
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from lichess_pipeline.checksums import sha256_file
from lichess_pipeline.config import ResearchConfig
from lichess_pipeline.engine import StockfishAnalyzer
from lichess_pipeline.manifests import git_commit
from lichess_pipeline.schemas import (
    DISTRIBUTED_RESULT_SCHEMA,
    DISTRIBUTED_TASK_SCHEMA,
    MOVES_MODEL_ENRICHED_SCHEMA,
    PRIVATE_TASK_MAP_SCHEMA,
    STOCKFISH_SCHEMA,
)
from lichess_pipeline.writer import PartitionedParquetWriter

PROTOCOL_VERSION = "1.0"
SHARDING_ALGORITHM = "canonical-parquet-order-contiguous-v1"
SOURCE_COLUMNS = (
    "game_id",
    "ply",
    "source_month",
    "analysis_time_control_group",
    "fen_before",
    "uci",
)
SF_RESULT_COLUMNS = tuple(field.name for field in list(STOCKFISH_SCHEMA)[3:])


def _canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True), encoding="utf-8")
    temporary.replace(path)


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected a JSON object: {path}")
    return value


def default_jobs_root(cfg: ResearchConfig) -> Path:
    return cfg.paths.processed.parent / "jobs"


def _engine_spec(cfg: ResearchConfig) -> dict[str, Any]:
    settings = json.loads(StockfishAnalyzer(cfg.stockfish).settings_json)
    return {
        "expected_major_version": cfg.stockfish.expected_major_version,
        "settings": settings,
        "settings_json": _canonical_json(settings),
    }


def _source_identity(model_root: Path) -> tuple[str, list[dict[str, Any]]]:
    files = sorted(model_root.rglob("*.parquet"), key=lambda path: path.as_posix())
    if not files:
        raise FileNotFoundError(f"no moves_model Parquet files found under {model_root}")
    records: list[dict[str, Any]] = []
    digest = hashlib.sha256()
    for path in files:
        relative = path.relative_to(model_root).as_posix()
        checksum = sha256_file(path)
        record = {"path": relative, "size_bytes": path.stat().st_size, "sha256": checksum}
        records.append(record)
        digest.update(_canonical_json(record).encode())
    return digest.hexdigest(), records


def _source_batches(model_root: Path) -> Iterator[pa.RecordBatch]:
    files = sorted(model_root.rglob("*.parquet"), key=lambda path: path.as_posix())
    for path in files:
        parquet = pq.ParquetFile(path)
        yield from parquet.iter_batches(batch_size=65_536, columns=list(SOURCE_COLUMNS))


def create_job(
    cfg: ResearchConfig,
    *,
    model_root: Path,
    jobs_root: Path,
    shard_count: int,
) -> Path:
    """Create public task shards plus a private reconstruction map."""
    if shard_count <= 0:
        raise ValueError("shard_count must be positive")
    model_root = model_root.resolve()
    jobs_root = jobs_root.resolve()
    dataset = ds.dataset(model_root, format="parquet", partitioning="hive")
    missing = set(SOURCE_COLUMNS) - set(dataset.schema.names)
    if missing:
        raise ValueError(f"moves_model is missing required fields: {sorted(missing)}")
    total_tasks = dataset.count_rows()
    if total_tasks == 0:
        raise ValueError("moves_model contains no rows")
    if shard_count > total_tasks:
        raise ValueError("shard_count cannot exceed the number of tasks")

    source_fingerprint, source_files = _source_identity(model_root)
    base_identity = {
        "protocol_version": PROTOCOL_VERSION,
        "source_fingerprint": source_fingerprint,
        "total_tasks": total_tasks,
        "shard_count": shard_count,
        "sharding_algorithm": SHARDING_ALGORITHM,
        "engine": _engine_spec(cfg),
    }
    if jobs_root.exists():
        for candidate in sorted(jobs_root.glob("*/job.json")):
            existing = _read_json(candidate)
            existing_identity = dict(existing.get("identity", {}))
            existing_identity.pop("task_namespace_fingerprint", None)
            if existing_identity == base_identity:
                return candidate

    secret = secrets.token_bytes(32)
    identity = {
        **base_identity,
        "task_namespace_fingerprint": hashlib.sha256(secret).hexdigest(),
    }
    suffix = hashlib.sha256(_canonical_json(identity).encode()).hexdigest()[:16]
    job_id = (
        f"sf{cfg.stockfish.expected_major_version}-d{cfg.stockfish.low_depth}"
        f"-d{cfg.stockfish.high_depth}-{suffix}"
    )
    job_root = jobs_root / job_id
    manifest_path = job_root / "job.json"
    if manifest_path.exists():
        existing = _read_json(manifest_path)
        if existing.get("identity") != identity:
            raise RuntimeError(f"existing job ID has a different specification: {job_root}")
        return manifest_path
    if job_root.exists():
        raise RuntimeError(f"incomplete job directory already exists: {job_root}")

    staging = jobs_root / f".{job_id}.creating-{uuid.uuid4().hex}"
    public_shards = staging / "shards"
    private_root = staging / "private"
    public_shards.mkdir(parents=True)
    private_root.mkdir(parents=True)
    (private_root / "task-secret.key").write_bytes(secret)
    _write_json(
        private_root / "source-files.json",
        {"source_root": str(model_root), "files": source_files},
    )

    rows_per_shard = math.ceil(total_tasks / shard_count)
    map_writer = pq.ParquetWriter(
        private_root / "task-map.parquet", PRIVATE_TASK_MAP_SCHEMA, compression="zstd"
    )
    shard_writer: pq.ParquetWriter | None = None
    current_shard = -1
    shard_rows = [0] * shard_count
    ordinal = 0
    task_rows: list[dict[str, Any]] = []
    map_rows: list[dict[str, Any]] = []
    try:
        for batch in _source_batches(model_root):
            for row in batch.to_pylist():
                game_id = row["game_id"]
                ply = row["ply"]
                fen = row["fen_before"]
                move = row["uci"]
                if not game_id or ply is None or not fen or not move:
                    raise ValueError("moves_model contains an unusable Stockfish task row")
                shard_id = min(ordinal // rows_per_shard, shard_count - 1)
                message = f"{game_id}\0{ply}".encode()
                task_id = hmac.new(secret, message, hashlib.sha256).hexdigest()[:32]
                if current_shard != shard_id:
                    if shard_writer is not None:
                        if task_rows:
                            shard_writer.write_table(
                                pa.Table.from_pylist(task_rows, DISTRIBUTED_TASK_SCHEMA)
                            )
                            task_rows.clear()
                        shard_writer.close()
                    current_shard = shard_id
                    shard_writer = pq.ParquetWriter(
                        public_shards / f"shard-{shard_id:05d}.parquet",
                        DISTRIBUTED_TASK_SCHEMA,
                        compression="zstd",
                    )
                task_rows.append(
                    {
                        "task_id": task_id,
                        "shard_id": shard_id,
                        "fen_before": fen,
                        "uci": move,
                    }
                )
                map_rows.append(
                    {
                        "task_id": task_id,
                        "shard_id": shard_id,
                        "game_id": game_id,
                        "ply": ply,
                        "source_month": row["source_month"],
                        "analysis_time_control_group": row["analysis_time_control_group"],
                    }
                )
                shard_rows[shard_id] += 1
                ordinal += 1
                if len(task_rows) >= 65_536:
                    if shard_writer is None:
                        raise RuntimeError("failed to initialize shard writer")
                    shard_writer.write_table(
                        pa.Table.from_pylist(task_rows, DISTRIBUTED_TASK_SCHEMA)
                    )
                    task_rows.clear()
                if len(map_rows) >= 65_536:
                    map_writer.write_table(pa.Table.from_pylist(map_rows, PRIVATE_TASK_MAP_SCHEMA))
                    map_rows.clear()
        if task_rows:
            if shard_writer is None:
                raise RuntimeError("failed to initialize shard writer")
            shard_writer.write_table(pa.Table.from_pylist(task_rows, DISTRIBUTED_TASK_SCHEMA))
        if map_rows:
            map_writer.write_table(pa.Table.from_pylist(map_rows, PRIVATE_TASK_MAP_SCHEMA))
    finally:
        if shard_writer is not None:
            shard_writer.close()
        map_writer.close()
    if ordinal != total_tasks:
        raise RuntimeError(f"source row count changed during job creation: {ordinal}/{total_tasks}")

    shards: list[dict[str, Any]] = []
    for shard_id, row_count in enumerate(shard_rows):
        path = public_shards / f"shard-{shard_id:05d}.parquet"
        if row_count <= 0 or not path.exists():
            raise RuntimeError(f"empty or missing generated shard {shard_id}")
        shards.append(
            {
                "shard_id": shard_id,
                "path": f"shards/{path.name}",
                "row_count": row_count,
                "size_bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )

    public_manifest = {
        "job_id": job_id,
        "created_at_utc": datetime.now(UTC).isoformat(),
        "identity": identity,
        "worker_input_schema": str(DISTRIBUTED_TASK_SCHEMA),
        "worker_result_schema": str(DISTRIBUTED_RESULT_SCHEMA),
        "shards": shards,
    }
    _write_json(staging / "job.json", public_manifest)
    _write_json(
        private_root / "coordinator.json",
        {
            "job_id": job_id,
            "source_model_root": str(model_root),
            "task_map": "private/task-map.parquet",
            "git_commit": git_commit(),
        },
    )
    (staging / "results").mkdir()
    jobs_root.mkdir(parents=True, exist_ok=True)
    staging.replace(job_root)
    return job_root / "job.json"


def load_job(jobs_root: Path, job_id: str) -> tuple[Path, dict[str, Any]]:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{1,127}", job_id):
        raise ValueError("invalid job_id")
    root = jobs_root.resolve() / job_id
    manifest = _read_json(root / "job.json")
    if manifest.get("job_id") != job_id:
        raise ValueError("job manifest ID does not match its directory")
    return root, manifest


def job_status(jobs_root: Path, job_id: str) -> dict[str, Any]:
    root, manifest = load_job(jobs_root, job_id)
    expected = {int(item["shard_id"]): int(item["row_count"]) for item in manifest["shards"]}
    completed_rows: dict[int, int] = {}
    result_files = sorted((root / "results").rglob("*.parquet"))
    for path in result_files:
        parquet = pq.ParquetFile(path)
        if "shard_id" not in parquet.schema_arrow.names:
            continue
        shard_values = parquet.read(columns=["shard_id"]).column(0).unique().to_pylist()
        if len(shard_values) != 1:
            continue
        shard_id = int(shard_values[0])
        completed_rows[shard_id] = completed_rows.get(shard_id, 0) + parquet.metadata.num_rows
    accepted = sum(min(expected.get(shard, 0), rows) for shard, rows in completed_rows.items())
    total = int(manifest["identity"]["total_tasks"])
    completed_shards = sum(
        completed_rows.get(shard, 0) == count for shard, count in expected.items()
    )
    return {
        "job_id": job_id,
        "total_tasks": total,
        "result_rows_present": sum(completed_rows.values()),
        "provisionally_completed_tasks": accepted,
        "remaining_tasks": total - accepted,
        "completion_percent": accepted * 100 / total,
        "total_shards": len(expected),
        "provisionally_completed_shards": completed_shards,
        "result_files": len(result_files),
        "note": "Counts are provisional until reconstruct performs key and settings validation.",
    }


def _create_reconstruction_db(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=NORMAL;
        CREATE TABLE tasks (
            task_id TEXT PRIMARY KEY, shard_id INTEGER NOT NULL, game_id TEXT NOT NULL,
            ply INTEGER NOT NULL, source_month TEXT NOT NULL,
            analysis_time_control_group TEXT NOT NULL,
            UNIQUE(game_id, ply)
        );
        CREATE TABLE results (
            task_id TEXT PRIMARY KEY, shard_id INTEGER NOT NULL, sf_version TEXT,
            sf_low_depth INTEGER, sf_high_depth INTEGER, sf_engine_settings_json TEXT,
            sf_low_best_move TEXT, sf_high_best_move TEXT, sf_player_move_eval INTEGER,
            sf_high_best_eval INTEGER, sf_second_best_eval INTEGER, sf_best_move_match INTEGER,
            sf_centipawn_loss INTEGER, sf_centipawn_loss_capped INTEGER,
            sf_eval_gap_cp INTEGER, sf_eval_gap_cp_capped INTEGER, sf_voc_cp INTEGER,
            sf_voc_cp_capped INTEGER, sf_error TEXT
        );
        """
    )
    return connection


def _restore_result_types(values: tuple[Any, ...]) -> dict[str, Any]:
    result = dict(zip(SF_RESULT_COLUMNS, values, strict=True))
    if result["sf_best_move_match"] is not None:
        result["sf_best_move_match"] = bool(result["sf_best_move_match"])
    return result


def _load_tasks(connection: sqlite3.Connection, map_path: Path) -> None:
    mapping = ds.dataset(map_path, format="parquet")
    for batch in mapping.to_batches():
        connection.executemany(
            "INSERT INTO tasks VALUES (?, ?, ?, ?, ?, ?)",
            (
                (
                    row["task_id"],
                    row["shard_id"],
                    row["game_id"],
                    row["ply"],
                    row["source_month"],
                    row["analysis_time_control_group"],
                )
                for row in batch.to_pylist()
            ),
        )
    connection.commit()


def _load_results(
    connection: sqlite3.Connection, results_root: Path, manifest: dict[str, Any]
) -> int:
    files = sorted(results_root.rglob("*.parquet"))
    if not files:
        raise FileNotFoundError(f"no returned result Parquet files found under {results_root}")
    expected_settings = str(manifest["identity"]["engine"]["settings_json"])
    expected_major = int(manifest["identity"]["engine"]["expected_major_version"])
    count = 0
    for path in files:
        parquet = pq.ParquetFile(path)
        missing = set(DISTRIBUTED_RESULT_SCHEMA.names) - set(parquet.schema_arrow.names)
        if missing:
            raise ValueError(f"result file {path} is missing fields: {sorted(missing)}")
        for batch in parquet.iter_batches(columns=DISTRIBUTED_RESULT_SCHEMA.names):
            rows = batch.to_pylist()
            for row in rows:
                if row["sf_low_depth"] != manifest["identity"]["engine"]["settings"]["low_depth"]:
                    raise ValueError(f"low-depth mismatch in {path}")
                if row["sf_high_depth"] != manifest["identity"]["engine"]["settings"]["high_depth"]:
                    raise ValueError(f"high-depth mismatch in {path}")
                if row["sf_engine_settings_json"] != expected_settings:
                    raise ValueError(f"engine-settings mismatch in {path}")
                if (
                    re.search(rf"\bStockfish\s+{expected_major}\b", row["sf_version"] or "", re.I)
                    is None
                ):
                    raise ValueError(f"Stockfish version mismatch in {path}")
            try:
                connection.executemany(
                    f"INSERT INTO results VALUES ({','.join('?' for _ in range(19))})",
                    (
                        tuple(
                            int(value) if isinstance(value, bool) else value
                            for value in (
                                row["task_id"],
                                row["shard_id"],
                                *[row[name] for name in SF_RESULT_COLUMNS],
                            )
                        )
                        for row in rows
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"duplicate result task_id found in {path}") from exc
            count += len(rows)
        connection.commit()
    return count


def reconstruct_job(
    cfg: ResearchConfig,
    *,
    jobs_root: Path,
    job_id: str,
    output_root: Path | None = None,
) -> Path:
    """Validate complete returned coverage and rebuild engine-only and enriched data."""
    job_root, manifest = load_job(jobs_root, job_id)
    private = _read_json(job_root / "private" / "coordinator.json")
    model_root = Path(private["source_model_root"])
    if not model_root.exists():
        raise FileNotFoundError(f"authoritative moves_model is absent: {model_root}")
    observed_source_fingerprint, _ = _source_identity(model_root)
    expected_source_fingerprint = str(manifest["identity"]["source_fingerprint"])
    if observed_source_fingerprint != expected_source_fingerprint:
        raise RuntimeError("authoritative moves_model fingerprint changed after job creation")
    destination = (output_root or (job_root / "reconstructed")).resolve()
    if destination.exists() and any(destination.iterdir()):
        raise RuntimeError(f"reconstructed output already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = destination.parent / f".{destination.name}.reconstructing-{uuid.uuid4().hex}"
    staging.mkdir()

    database_path = job_root / "private" / f"reconstruct-{uuid.uuid4().hex}.sqlite"
    connection = _create_reconstruction_db(database_path)
    try:
        _load_tasks(connection, job_root / "private" / "task-map.parquet")
        result_count = _load_results(connection, job_root / "results", manifest)
        unknown = connection.execute(
            "SELECT COUNT(*) FROM results r LEFT JOIN tasks t USING(task_id) "
            "WHERE t.task_id IS NULL"
        ).fetchone()[0]
        wrong_shard = connection.execute(
            "SELECT COUNT(*) FROM results r JOIN tasks t USING(task_id) "
            "WHERE r.shard_id != t.shard_id"
        ).fetchone()[0]
        missing = connection.execute(
            "SELECT COUNT(*) FROM tasks t LEFT JOIN results r USING(task_id) "
            "WHERE r.task_id IS NULL"
        ).fetchone()[0]
        if unknown or wrong_shard or missing:
            raise RuntimeError(
                f"result coverage invalid: missing={missing}, unknown={unknown}, "
                f"wrong_shard={wrong_shard}"
            )
        expected = int(manifest["identity"]["total_tasks"])
        if result_count != expected:
            raise RuntimeError(
                f"result count mismatch: expected={expected}, observed={result_count}"
            )

        stockfish_writer = PartitionedParquetWriter(
            staging / "moves_stockfish",
            STOCKFISH_SCHEMA,
            ("source_month",),
            batch_rows=cfg.output.parquet_batch_rows,
            row_group_rows=cfg.output.parquet_row_group_rows,
            compression=cfg.output.compression,
            run_id=job_id,
        )
        query = (
            "SELECT t.game_id, t.ply, t.source_month, "
            + ", ".join(f"r.{name}" for name in SF_RESULT_COLUMNS)
            + " FROM tasks t JOIN results r USING(task_id) "
            "ORDER BY t.source_month, t.game_id, t.ply"
        )
        cursor = connection.execute(query)
        while rows := cursor.fetchmany(50_000):
            for values in rows:
                stockfish_writer.write(
                    {
                        "game_id": values[0],
                        "ply": values[1],
                        "source_month": values[2],
                        **_restore_result_types(values[3:]),
                    }
                )
        stockfish_writer.close()

        enriched_writer = PartitionedParquetWriter(
            staging / "moves_model_enriched",
            MOVES_MODEL_ENRICHED_SCHEMA,
            ("source_month", "analysis_time_control_group"),
            batch_rows=cfg.output.parquet_batch_rows,
            row_group_rows=cfg.output.parquet_row_group_rows,
            compression=cfg.output.compression,
            run_id=job_id,
        )
        connection.execute(
            "CREATE TEMP TABLE batch_keys (ordinal INTEGER PRIMARY KEY, game_id TEXT, ply INTEGER)"
        )
        model = ds.dataset(model_root, format="parquet", partitioning="hive")
        enriched_count = 0
        for batch in model.to_batches():
            source_rows = batch.to_pylist()
            connection.execute("DELETE FROM batch_keys")
            connection.executemany(
                "INSERT INTO batch_keys VALUES (?, ?, ?)",
                ((index, row["game_id"], row["ply"]) for index, row in enumerate(source_rows)),
            )
            result_rows = connection.execute(
                "SELECT b.ordinal, "
                + ", ".join(f"r.{name}" for name in SF_RESULT_COLUMNS)
                + " FROM batch_keys b JOIN tasks t ON t.game_id=b.game_id AND t.ply=b.ply "
                "JOIN results r USING(task_id) ORDER BY b.ordinal"
            ).fetchall()
            if len(result_rows) != len(source_rows):
                raise RuntimeError("failed to join every moves_model row during reconstruction")
            for source, result in zip(source_rows, result_rows, strict=True):
                engine_values = _restore_result_types(result[1:])
                enriched_writer.write({**source, **engine_values})
                enriched_count += 1
        enriched_writer.close()
        if enriched_count != expected:
            raise RuntimeError(
                f"enriched row count mismatch: expected={expected}, observed={enriched_count}"
            )

        reconstruction_manifest = {
            "job_id": job_id,
            "completed_at_utc": datetime.now(UTC).isoformat(),
            "validated_result_rows": result_count,
            "engine_error_rows": connection.execute(
                "SELECT COUNT(*) FROM results WHERE sf_error IS NOT NULL"
            ).fetchone()[0],
            "moves_stockfish_files": [
                str(destination / path.relative_to(staging)) for path in stockfish_writer.files
            ],
            "moves_model_enriched_files": [
                str(destination / path.relative_to(staging)) for path in enriched_writer.files
            ],
        }
        _write_json(staging / "reconstruction-manifest.json", reconstruction_manifest)
        if destination.exists():
            destination.rmdir()
        staging.replace(destination)
        return destination / "reconstruction-manifest.json"
    finally:
        connection.close()
        database_path.unlink(missing_ok=True)
        Path(f"{database_path}-wal").unlink(missing_ok=True)
        Path(f"{database_path}-shm").unlink(missing_ok=True)
        if staging.exists():
            shutil.rmtree(staging)
