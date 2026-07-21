"""Buffered, partitioned Parquet writers with fixed schemas."""

from __future__ import annotations

import json
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from lichess_pipeline.schemas import (
    FIELD_DOCUMENTATION,
    GAME_SCHEMA,
    MOVE_SCHEMA,
    MOVES_MODEL_ENRICHED_SCHEMA,
    MOVES_MODEL_SCHEMA,
    STOCKFISH_SCHEMA,
)


class PartitionedParquetWriter:
    def __init__(
        self,
        root: Path,
        schema: pa.Schema,
        partition_columns: tuple[str, ...],
        *,
        batch_rows: int = 50_000,
        row_group_rows: int = 100_000,
        compression: str = "zstd",
        run_id: str | None = None,
    ) -> None:
        self.root = root
        self.schema = schema
        self.partition_columns = partition_columns
        self.batch_rows = batch_rows
        self.row_group_rows = row_group_rows
        self.compression = compression
        self.run_id = run_id or uuid.uuid4().hex
        self.buffers: defaultdict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
        self.part_numbers: defaultdict[tuple[str, ...], int] = defaultdict(int)
        self.files: list[Path] = []
        self.row_count = 0

    def write(self, row: dict[str, Any]) -> None:
        key = tuple(str(row[column]) for column in self.partition_columns)
        self.buffers[key].append(row)
        if len(self.buffers[key]) >= self.batch_rows:
            self._flush(key)

    def _flush(self, key: tuple[str, ...]) -> None:
        rows = self.buffers[key]
        if not rows:
            return
        directory = self.root
        for column, value in zip(self.partition_columns, key, strict=True):
            safe = value.replace("/", "_").replace("\\", "_")
            directory /= f"{column}={safe}"
        directory.mkdir(parents=True, exist_ok=True)
        part = self.part_numbers[key]
        path = directory / f"part-{self.run_id}-{part:05d}.parquet"
        table = pa.Table.from_pylist(rows, schema=self.schema)
        pq.write_table(
            table, path, compression=self.compression, row_group_size=self.row_group_rows
        )
        self.files.append(path)
        self.row_count += len(rows)
        self.part_numbers[key] += 1
        rows.clear()

    def close(self) -> None:
        for key in list(self.buffers):
            self._flush(key)


def write_schema_metadata(processed_root: Path) -> Path:
    path = processed_root / "schemas.json"
    payload = {
        "games_flagged": str(GAME_SCHEMA),
        "games_analysis": str(GAME_SCHEMA),
        "moves_flagged": str(MOVE_SCHEMA),
        "moves_analysis": str(MOVE_SCHEMA),
        "moves_model": str(MOVES_MODEL_SCHEMA),
        "moves_stockfish": str(STOCKFISH_SCHEMA),
        "moves_model_enriched": str(MOVES_MODEL_ENRICHED_SCHEMA),
        "field_documentation": FIELD_DOCUMENTATION,
        "engine_merge_key": ["game_id", "ply"],
    }
    processed_root.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return path
