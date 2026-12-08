"""Safe command-line interface for planning, acquisition, cleaning, and validation."""

from __future__ import annotations

import argparse
import json
import logging
import math
import shutil
import sqlite3
import sys
import time
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pyarrow.dataset as ds

from lichess_pipeline.checksums import parse_sha256sums, sha256_file, verify_sha256
from lichess_pipeline.config import ResearchConfig, load_config, validate_month
from lichess_pipeline.distributed import (
    create_job,
    default_jobs_root,
    job_status,
    reconstruct_job,
)
from lichess_pipeline.download import download_artifact, plan_artifacts
from lichess_pipeline.engine import StockfishAnalyzer, find_stockfish_executable
from lichess_pipeline.manifests import RunManifest, configuration_hash, load_manifest
from lichess_pipeline.pgn_parser import (
    ParsedGame,
    iter_parsed_games,
    iter_systematic_parsed_games,
)
from lichess_pipeline.player_sampling import run_player_census, run_player_clean
from lichess_pipeline.quality_checks import (
    validate_move,
    validate_parquet_schema,
    write_quality_report,
)
from lichess_pipeline.sampling import Reservoir, StratifiedReservoir
from lichess_pipeline.schemas import (
    GAME_SCHEMA,
    MOVE_SCHEMA,
    MOVES_MODEL_ENRICHED_SCHEMA,
    MOVES_MODEL_SCHEMA,
    STOCKFISH_SCHEMA,
)
from lichess_pipeline.stream import open_pgn_text
from lichess_pipeline.writer import PartitionedParquetWriter, write_schema_metadata

LOGGER = logging.getLogger("lichess_pipeline")


def _dataset_unique_values(dataset: ds.Dataset, column: str, limit: int = 2) -> set[Any]:
    values: set[Any] = set()
    for batch in dataset.to_batches(columns=[column]):
        values.update(batch.column(0).to_pylist())
        if len(values) >= limit:
            break
    return values


def _months(values: list[str] | None, cfg: ResearchConfig) -> tuple[str, ...]:
    months = tuple(values or cfg.source.months)
    return tuple(validate_month(month) for month in months)


def _configure_logging(level: str, log_path: Path | None = None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if log_path:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_path, encoding="utf-8"))
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=handlers,
        force=True,
    )


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _rate(count: int, elapsed_seconds: float) -> float | None:
    return count / elapsed_seconds if elapsed_seconds > 0 else None


def _download_artifacts_with_metrics(
    cfg: ResearchConfig,
    artifacts: list[Any],
    *,
    log_level: str,
) -> Path:
    manifest = RunManifest(configuration_hash=configuration_hash(cfg.config_path))
    log_path = cfg.paths.logs / f"download-{manifest.run_id}.log"
    _configure_logging(log_level, log_path)
    for artifact in artifacts:
        started_at = _utc_now()
        started = time.monotonic()
        LOGGER.info("download started month=%s url=%s", artifact.month, artifact.url)
        download_artifact(cfg, artifact, dry_run=False)
        elapsed = time.monotonic() - started
        size_bytes = artifact.local_path.stat().st_size
        metric = {
            "stage": "download",
            "month": artifact.month,
            "started_at_utc": started_at,
            "finished_at_utc": _utc_now(),
            "elapsed_seconds": elapsed,
            "size_bytes": size_bytes,
            "average_bytes_per_second": _rate(size_bytes, elapsed),
            "average_mib_per_second": _rate(size_bytes / (1024 * 1024), elapsed),
            "source_url": artifact.url,
            "destination": str(artifact.local_path),
        }
        manifest.stage_metrics.append(metric)
        manifest.inputs.append(
            {
                "month": artifact.month,
                "filename": artifact.filename,
                "source_url": artifact.url,
                "size_bytes": size_bytes,
                "expected_size_bytes": artifact.compressed_size,
                "expected_games": artifact.expected_games,
            }
        )
        manifest.completed_months.append(artifact.month)
        LOGGER.info(
            "download completed month=%s bytes=%d elapsed_seconds=%.3f average_mib_s=%.3f",
            artifact.month,
            size_bytes,
            elapsed,
            metric["average_mib_per_second"],
        )
    manifest.counters = {
        "months_downloaded": len(artifacts),
        "bytes_downloaded": sum(int(metric["size_bytes"]) for metric in manifest.stage_metrics),
    }
    manifest.output_files = [str(artifact.local_path) for artifact in artifacts]
    manifest.finish()
    path = cfg.paths.manifests / f"download-manifest-{manifest.run_id}.json"
    manifest.write(path)
    LOGGER.info(
        "download run completed months=%d bytes=%d elapsed_seconds=%.3f manifest=%s",
        len(artifacts),
        manifest.counters["bytes_downloaded"],
        manifest.elapsed_seconds,
        path,
    )
    return path


def command_plan(args: argparse.Namespace, cfg: ResearchConfig) -> int:
    artifacts = plan_artifacts(cfg, _months(args.months, cfg))
    print("Lichess monthly database plan (no network activity)")
    for artifact in artifacts:
        print(f"- {artifact.month}: {artifact.url}")
        print(f"  torrent: {artifact.torrent_url}")
        print(f"  destination: {artifact.local_path}")
    print("Pass 1 counts month/time-control/speed/Elo/clock coverage.")
    print("Pass 2 applies deterministic exact stratified allocations.")
    print("One-pass reservoirs require memory proportional to the requested sample; two passes")
    print("double decompression/runtime but provide exact allocations and inclusion probabilities.")
    print("Current implementation uses one-pass deterministic reservoirs when a target is set,")
    print("and streaming census mode when both configured targets are null.")
    return 0


def command_download(args: argparse.Namespace, cfg: ResearchConfig) -> int:
    artifacts = plan_artifacts(cfg, _months(args.months, cfg))
    if args.dry_run:
        for artifact in artifacts:
            download_artifact(cfg, artifact, dry_run=True)
        return 0
    print(_download_artifacts_with_metrics(cfg, artifacts, log_level=args.log_level))
    return 0


def command_verify(args: argparse.Namespace, cfg: ResearchConfig) -> int:
    checksums: dict[str, str] = {}
    if args.checksums_file:
        checksums = parse_sha256sums(Path(args.checksums_file).read_text(encoding="utf-8"))
    failures = 0
    for artifact in plan_artifacts(cfg, _months(args.months, cfg)):
        if not artifact.local_path.exists():
            LOGGER.error("missing source file: %s", artifact.local_path)
            failures += 1
            continue
        expected = checksums.get(artifact.filename) or artifact.expected_sha256
        if expected:
            ok, observed = verify_sha256(artifact.local_path, expected)
            print(f"{artifact.filename}: {'OK' if ok else 'FAILED'} {observed}")
            failures += int(not ok)
        else:
            size = artifact.local_path.stat().st_size
            print(f"{artifact.filename}: exists ({size} bytes); no expected checksum supplied")
    return int(failures > 0)


def _months_fully_cleaned(cfg: ResearchConfig, months: tuple[str, ...]) -> bool:
    datasets = (
        "games_flagged",
        "games_analysis",
        "moves_flagged",
        "moves_analysis",
        "moves_model",
    )
    return all(
        any((cfg.paths.processed / dataset / f"source_month={month}").rglob("*.parquet"))
        for dataset in datasets
        for month in months
    )


def _apply_sampling_metadata(parsed: ParsedGame, probability: float, weight: float) -> None:
    parsed.game["sampling_probability"] = probability
    parsed.game["sampling_weight"] = weight
    for row in parsed.moves_flagged:
        row["sampling_probability"] = probability
        row["sampling_weight"] = weight


def _writers(root: Path, cfg: ResearchConfig, run_id: str) -> tuple[PartitionedParquetWriter, ...]:
    def build(path: Path, schema: Any, partitions: tuple[str, ...]) -> PartitionedParquetWriter:
        return PartitionedParquetWriter(
            path,
            schema,
            partitions,
            batch_rows=cfg.output.parquet_batch_rows,
            row_group_rows=cfg.output.parquet_row_group_rows,
            compression=cfg.output.compression,
            run_id=run_id,
        )

    return (
        build(root / "games_flagged", GAME_SCHEMA, ("source_month",)),
        build(root / "games_analysis", GAME_SCHEMA, ("source_month",)),
        build(
            root / "moves_flagged",
            MOVE_SCHEMA,
            ("source_month", "analysis_time_control_group"),
        ),
        build(
            root / "moves_analysis",
            MOVE_SCHEMA,
            ("source_month", "analysis_time_control_group"),
        ),
        build(
            root / "moves_model",
            MOVES_MODEL_SCHEMA,
            ("source_month", "analysis_time_control_group"),
        ),
    )


def _write_parsed(parsed: ParsedGame, writers: tuple[PartitionedParquetWriter, ...]) -> None:
    games_flagged, games_analysis, moves_flagged, moves_analysis, moves_model = writers
    games_flagged.write(parsed.game)
    if parsed.game["analysis_included"]:
        games_analysis.write(parsed.game)
    for move in parsed.moves_flagged:
        moves_flagged.write(move)
        if move["analysis_included"]:
            moves_analysis.write(move)
            moves_model.write({name: move.get(name) for name in MOVES_MODEL_SCHEMA.names})


def _publish_staging(staging: Path, processed: Path) -> list[str]:
    published: list[str] = []
    for source in staging.rglob("*.parquet"):
        relative = source.relative_to(staging)
        destination = processed / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        source.replace(destination)
        published.append(str(destination))
    return published


def _process_month(
    cfg: ResearchConfig,
    month: str,
    source: Path,
    staging: Path,
    run_id: str,
    max_games: int | None,
    expected_games: int | None = None,
) -> tuple[list[str], dict[str, int]]:
    writers = _writers(staging, cfg, run_id)
    counters: Counter[str] = Counter()
    systematic_target = (
        cfg.sampling.target_games_per_month
        if max_games is None
        and cfg.sampling.target_games_per_time_control is None
        and expected_games is not None
        else None
    )
    capacity = cfg.sampling.target_games_per_time_control or (
        None if systematic_target is not None else cfg.sampling.target_games_per_month
    )
    reservoir: StratifiedReservoir[ParsedGame] | None = None
    if capacity:

        def stratum_capacity(stratum: str) -> int:
            multiplier = 1.0
            for group, factor in cfg.sampling.oversample_groups.items():
                if f"group={group}" in stratum:
                    multiplier = factor
                    break
            return max(1, math.ceil(capacity * multiplier))

        reservoir = StratifiedReservoir(stratum_capacity, cfg.sampling.random_seed)
    dedupe_path = staging.parent / "seen-game-ids.sqlite"
    dedupe_path.parent.mkdir(parents=True, exist_ok=True)
    dedupe = sqlite3.connect(dedupe_path)
    dedupe.execute("CREATE TABLE IF NOT EXISTS game_ids (game_id TEXT PRIMARY KEY)")

    def retain(parsed: ParsedGame) -> None:
        _write_parsed(parsed, writers)
        counters["games_retained"] += 1
        counters["games_analysis_retained"] += int(parsed.game["analysis_included"])
        counters["moves_flagged_written"] += len(parsed.moves_flagged)
        counters["moves_retained"] += len(parsed.moves_analysis)
        counters[f"games_by_group:{parsed.game['analysis_time_control_group']}"] += 1
        if parsed.game["analysis_included"]:
            counters[f"games_analysis_by_group:{parsed.game['analysis_time_control_group']}"] += 1
        for reason in parsed.game["exclusion_reasons"]:
            counters[f"game_exclusions:{reason}"] += 1
        for move in parsed.moves_flagged:
            for reason in move["exclusion_reasons"]:
                counters[f"exclusions:{reason}"] += 1

    with open_pgn_text(source) as stream:
        parsed_games = (
            iter_systematic_parsed_games(
                stream,
                cfg,
                source_path=source,
                source_month=month,
                expected_games=expected_games,
                target_games=systematic_target,
            )
            if systematic_target is not None and expected_games is not None
            else iter_parsed_games(
                stream, cfg, source_path=source, source_month=month, max_games=max_games
            )
        )
        if systematic_target is not None:
            counters["games_encountered"] = expected_games or 0
        for parsed in parsed_games:
            if systematic_target is None:
                counters["games_encountered"] += 1
            counters["moves_encountered"] += len(parsed.moves_flagged)
            try:
                dedupe.execute("INSERT INTO game_ids VALUES (?)", (parsed.game["game_id"],))
            except sqlite3.IntegrityError:
                counters["duplicate_games_excluded"] += 1
                continue
            if reservoir:
                stratum = (
                    "group="
                    + parsed.game["analysis_time_control_group"]
                    + "|tc="
                    + parsed.game["time_control_raw"]
                    if cfg.sampling.target_games_per_time_control
                    else month
                )
                reservoir.consider(stratum, parsed)
            else:
                if systematic_target is not None and expected_games:
                    _apply_sampling_metadata(
                        parsed,
                        systematic_target / expected_games,
                        expected_games / systematic_target,
                    )
                retain(parsed)
    if reservoir:
        for sampled in reservoir.results():
            _apply_sampling_metadata(
                sampled.item, sampled.inclusion_probability, sampled.sampling_weight
            )
            retain(sampled.item)
    for writer in writers:
        writer.close()
    files = [str(path) for writer in writers for path in writer.files]
    dedupe.commit()
    dedupe.close()
    return files, dict(counters)


def command_clean(args: argparse.Namespace, cfg: ResearchConfig) -> int:
    months = _months(args.months, cfg)
    artifacts = plan_artifacts(cfg, months)
    missing = [artifact.local_path for artifact in artifacts if not artifact.local_path.exists()]
    if missing:
        message = "source files are absent:\n" + "\n".join(f"  {path}" for path in missing)
        if args.dry_run:
            print(f"DRY RUN: {message}")
            return 0
        raise FileNotFoundError(message + "\nRun the explicit download command later, then verify.")
    if args.dry_run:
        print(
            "DRY RUN: all inputs exist; would stream, parse, filter, and write partitioned Parquet"
        )
        return 0

    checkpoint = cfg.paths.manifests / "checkpoint.json"
    if args.resume:
        if not checkpoint.exists():
            raise FileNotFoundError("--resume requested but no checkpoint exists")
        manifest = load_manifest(checkpoint)
    else:
        manifest = RunManifest(
            configuration_hash=configuration_hash(cfg.config_path),
            random_seed=cfg.sampling.random_seed,
        )
    _configure_logging(args.log_level, cfg.paths.logs / f"{manifest.run_id}.log")
    completed = set(manifest.completed_months)
    for artifact in artifacts:
        if artifact.month in completed:
            LOGGER.info("resume: skipping completed month %s", artifact.month)
            continue
        existing_partitions = [
            cfg.paths.processed / dataset / f"source_month={artifact.month}"
            for dataset in (
                "games_flagged",
                "games_analysis",
                "moves_flagged",
                "moves_analysis",
                "moves_model",
            )
        ]
        if any(any(path.rglob("*.parquet")) for path in existing_partitions):
            raise RuntimeError(
                f"processed output for {artifact.month} already exists; refusing to append "
                "duplicate rows"
            )
        staging = cfg.paths.interim / manifest.run_id / artifact.month
        if staging.exists():
            shutil.rmtree(staging)
        month_started_at = _utc_now()
        month_started = time.monotonic()
        LOGGER.info(
            "clean started month=%s source=%s target_games=%s expected_games=%s",
            artifact.month,
            artifact.local_path,
            cfg.sampling.target_games_per_month,
            artifact.expected_games,
        )
        checksum_started = time.monotonic()
        observed_sha256 = sha256_file(artifact.local_path) if cfg.source.verify_sha256 else None
        checksum_elapsed = time.monotonic() - checksum_started
        if (
            observed_sha256 is not None
            and artifact.expected_sha256 is not None
            and observed_sha256.lower() != artifact.expected_sha256.lower()
        ):
            raise RuntimeError(f"SHA-256 mismatch for {artifact.filename}")
        if cfg.source.verify_sha256 and artifact.expected_sha256 is None:
            LOGGER.warning(
                "computed SHA-256 for %s but no expected value is configured",
                artifact.filename,
            )
        processing_started = time.monotonic()
        _, counters = _process_month(
            cfg,
            artifact.month,
            artifact.local_path,
            staging,
            manifest.run_id,
            args.max_games,
            artifact.expected_games,
        )
        processing_elapsed = time.monotonic() - processing_started
        publish_started = time.monotonic()
        published_files = _publish_staging(staging, cfg.paths.processed)
        publish_elapsed = time.monotonic() - publish_started
        manifest.output_files.extend(published_files)
        for key, value in counters.items():
            manifest.counters[key] = manifest.counters.get(key, 0) + value
        manifest.output_row_counts = {
            "games_flagged": manifest.counters.get("games_retained", 0),
            "games_analysis": manifest.counters.get("games_analysis_retained", 0),
            "moves_flagged": manifest.counters.get("moves_flagged_written", 0),
            "moves_analysis": manifest.counters.get("moves_retained", 0),
            "moves_model": manifest.counters.get("moves_retained", 0),
        }
        manifest.breakdowns = {
            "time_control_group": {
                key.removeprefix("games_by_group:"): value
                for key, value in manifest.counters.items()
                if key.startswith("games_by_group:")
            },
            "analysis_time_control_group": {
                key.removeprefix("games_analysis_by_group:"): value
                for key, value in manifest.counters.items()
                if key.startswith("games_analysis_by_group:")
            },
            "game_exclusions": {
                key.removeprefix("game_exclusions:"): value
                for key, value in manifest.counters.items()
                if key.startswith("game_exclusions:")
            },
            "exclusions": {
                key.removeprefix("exclusions:"): value
                for key, value in manifest.counters.items()
                if key.startswith("exclusions:")
            },
        }
        manifest.inputs.append(
            {
                "month": artifact.month,
                "filename": artifact.filename,
                "source_url": artifact.url,
                "size_bytes": artifact.local_path.stat().st_size,
                "expected_size_bytes": artifact.compressed_size,
                "expected_games": artifact.expected_games,
                "expected_sha256": artifact.expected_sha256,
                "observed_sha256": observed_sha256,
            }
        )
        month_elapsed = time.monotonic() - month_started
        sampling_method = (
            "systematic_month_sample"
            if args.max_games is None
            and cfg.sampling.target_games_per_time_control is None
            and artifact.expected_games is not None
            else "stratified_reservoir_or_census"
        )
        metric = {
            "stage": "clean_month",
            "month": artifact.month,
            "started_at_utc": month_started_at,
            "finished_at_utc": _utc_now(),
            "elapsed_seconds": month_elapsed,
            "checksum_seconds": checksum_elapsed,
            "processing_seconds": processing_elapsed,
            "publish_seconds": publish_elapsed,
            "source_size_bytes": artifact.local_path.stat().st_size,
            "sampling_method": sampling_method,
            "configured_target_games_per_month": cfg.sampling.target_games_per_month,
            "configured_target_games_per_time_control": (
                cfg.sampling.target_games_per_time_control
            ),
            "expected_source_games": artifact.expected_games,
            "games_encountered": counters.get("games_encountered", 0),
            "games_retained": counters.get("games_retained", 0),
            "games_analysis_retained": counters.get("games_analysis_retained", 0),
            "moves_flagged_written": counters.get("moves_flagged_written", 0),
            "moves_analysis_retained": counters.get("moves_retained", 0),
            "processing_games_per_second": _rate(
                counters.get("games_retained", 0), processing_elapsed
            ),
            "processing_moves_per_second": _rate(
                counters.get("moves_flagged_written", 0), processing_elapsed
            ),
            "output_file_count": len(published_files),
        }
        manifest.stage_metrics.append(metric)
        manifest.completed_months.append(artifact.month)
        manifest.write(checkpoint)
        LOGGER.info(
            "clean completed month=%s elapsed_seconds=%.3f checksum_seconds=%.3f "
            "processing_seconds=%.3f publish_seconds=%.3f games_retained=%d "
            "analysis_games=%d moves_flagged=%d analysis_moves=%d output_files=%d",
            artifact.month,
            month_elapsed,
            checksum_elapsed,
            processing_elapsed,
            publish_elapsed,
            counters.get("games_retained", 0),
            counters.get("games_analysis_retained", 0),
            counters.get("moves_flagged_written", 0),
            counters.get("moves_retained", 0),
            len(published_files),
        )
    manifest.finish()
    schema_path = write_schema_metadata(cfg.paths.processed)
    manifest.output_files.append(str(schema_path))
    final_manifest = cfg.paths.manifests / f"manifest-{manifest.run_id}.json"
    manifest.write(final_manifest)
    if checkpoint.exists():
        checkpoint.unlink()
    print(final_manifest)
    return 0


def command_inspect(args: argparse.Namespace, cfg: ResearchConfig) -> int:
    source = Path(args.input).resolve()
    if not source.exists():
        raise FileNotFoundError(source)
    games: list[dict[str, Any]] = []
    moves = 0
    with open_pgn_text(source) as stream:
        for parsed in iter_parsed_games(
            stream, cfg, source_path=source, source_month=args.month, max_games=args.max_games
        ):
            games.append(parsed.game)
            moves += len(parsed.moves_flagged)
    print(json.dumps({"games": len(games), "moves": moves, "sample": games[:2]}, indent=2))
    return 0


def command_summarize(args: argparse.Namespace, cfg: ResearchConfig) -> int:
    games_path = cfg.paths.processed / "games_flagged"
    moves_path = cfg.paths.processed / "moves_flagged"
    if not games_path.exists() or not moves_path.exists():
        raise FileNotFoundError("processed game and move datasets are required")
    counters: dict[str, Counter[Any]] = {
        "games_by_month": Counter(),
        "moves_by_month": Counter(),
        "exact_time_controls": Counter(),
        "time_control_categories": Counter(),
        "analysis_time_control_categories": Counter(),
        "base_seconds": Counter(),
        "increment_seconds": Counter(),
        "terminations": Counter(),
        "game_exclusions": Counter(),
        "exclusions": Counter(),
    }
    elo_sample = Reservoir[float](100_000, cfg.sampling.random_seed)
    decision_sample = Reservoir[float](100_000, cfg.sampling.random_seed + 1)
    group_decisions: dict[str, Reservoir[float]] = {}
    move_totals: Counter[str] = Counter()
    for batch in ds.dataset(games_path, format="parquet", partitioning="hive").to_batches(
        columns=[
            "source_month",
            "time_control_raw",
            "analysis_time_control_group",
            "base_seconds",
            "increment_seconds",
            "white_elo",
            "black_elo",
            "termination",
            "parse_warning_count",
            "exclusion_reasons",
        ]
    ):
        for row in batch.to_pylist():
            counters["games_by_month"][row["source_month"]] += 1
            counters["exact_time_controls"][row["time_control_raw"]] += 1
            counters["time_control_categories"][row["analysis_time_control_group"]] += 1
            counters["base_seconds"][row["base_seconds"]] += 1
            counters["increment_seconds"][row["increment_seconds"]] += 1
            counters["terminations"][row["termination"]] += 1
            counters["game_exclusions"].update(row["exclusion_reasons"] or [])
            move_totals["parse_warnings"] += row["parse_warning_count"] or 0
            for elo in (row["white_elo"], row["black_elo"]):
                if elo is not None:
                    elo_sample.consider(float(elo))
    games_analysis_path = cfg.paths.processed / "games_analysis"
    if games_analysis_path.exists():
        for batch in ds.dataset(
            games_analysis_path, format="parquet", partitioning="hive"
        ).to_batches(columns=["analysis_time_control_group"]):
            counters["analysis_time_control_categories"].update(batch.column(0).to_pylist())
    for batch in ds.dataset(moves_path, format="parquet", partitioning="hive").to_batches(
        columns=[
            "source_month",
            "analysis_time_control_group",
            "decision_time_seconds",
            "clock_data_available",
            "clock_anomaly",
            "premove_like",
            "opening_exclusion",
            "flag_only_one_legal_move",
            "flag_extreme_elo",
            "exclusion_reasons",
        ]
    ):
        for row in batch.to_pylist():
            counters["moves_by_month"][row["source_month"]] += 1
            move_totals["moves"] += 1
            move_totals["missing_clock"] += int(not row["clock_data_available"])
            move_totals["clock_anomaly"] += int(row["clock_anomaly"])
            move_totals["premove_like"] += int(row["premove_like"])
            move_totals["opening_exclusions"] += int(row["opening_exclusion"])
            move_totals["forced_move_exclusions"] += int(row["flag_only_one_legal_move"])
            move_totals["extreme_elo_warnings"] += int(row["flag_extreme_elo"])
            counters["exclusions"].update(row["exclusion_reasons"] or [])
            decision = row["decision_time_seconds"]
            if decision is not None:
                decision_sample.consider(decision)
                group = row["analysis_time_control_group"]
                group_decisions.setdefault(
                    group,
                    Reservoir(25_000, cfg.sampling.random_seed + len(group_decisions) + 10),
                ).consider(decision)

    def quantiles(values: list[float]) -> dict[str, float | None]:
        ordered = sorted(values)
        if not ordered:
            return {name: None for name in ("p01", "p05", "p25", "p50", "p75", "p95", "p99")}
        return {
            name: ordered[round((len(ordered) - 1) * probability)]
            for name, probability in {
                "p01": 0.01,
                "p05": 0.05,
                "p25": 0.25,
                "p50": 0.50,
                "p75": 0.75,
                "p95": 0.95,
                "p99": 0.99,
            }.items()
        }

    total_moves = move_totals["moves"]
    rate_denominator = total_moves or 1
    serializable: dict[str, Any] = {
        key: {str(category): count for category, count in value.items()}
        for key, value in counters.items()
    }
    serializable.update(
        {
            "elo_quantiles_approximate": quantiles(elo_sample.items),
            "decision_time_quantiles_approximate": quantiles(decision_sample.items),
            "decision_time_quantiles_by_group_approximate": {
                group: quantiles(reservoir.items) for group, reservoir in group_decisions.items()
            },
            "missing_clock_rate": move_totals["missing_clock"] / rate_denominator,
            "clock_anomaly_rate": move_totals["clock_anomaly"] / rate_denominator,
            "premove_like_rate": move_totals["premove_like"] / rate_denominator,
            "opening_exclusions": move_totals["opening_exclusions"],
            "forced_move_exclusions": move_totals["forced_move_exclusions"],
            "extreme_elo_warnings": move_totals["extreme_elo_warnings"],
            "parse_warnings": move_totals["parse_warnings"],
            "quantile_method": "deterministic reservoir; up to 100000 overall/25000 per group",
        }
    )
    json_output = cfg.paths.manifests / "latest-summary.json"
    markdown_output = cfg.paths.manifests / "latest-summary.md"
    write_quality_report(serializable, json_output, markdown_output)
    print(json.dumps(serializable, indent=2))
    return 0


def command_validate(args: argparse.Namespace, cfg: ResearchConfig) -> int:
    errors: list[str] = []
    targets = (
        ("games_flagged", "games"),
        ("games_analysis", "games"),
        ("moves_flagged", "moves"),
        ("moves_analysis", "moves"),
        ("moves_model", "moves_model"),
    )
    optional_targets = (
        ("moves_stockfish", "moves_stockfish"),
        ("moves_model_enriched", "moves_model_enriched"),
    )
    for directory, expected in targets:
        path = cfg.paths.processed / directory
        if not path.exists():
            errors.append(f"missing_dataset:{directory}")
        else:
            errors.extend(
                f"{directory}:{error}" for error in validate_parquet_schema(path, expected)
            )
    optional_present = [
        (directory, expected)
        for directory, expected in optional_targets
        if (cfg.paths.processed / directory).exists()
    ]
    if len(optional_present) == 1:
        errors.append("incomplete_stockfish_output_pair")
    for directory, expected in optional_present:
        errors.extend(
            f"{directory}:{error}"
            for error in validate_parquet_schema(cfg.paths.processed / directory, expected)
        )
    moves_path = cfg.paths.processed / "moves_flagged"
    uniqueness_db = cfg.paths.interim / "validation-keys.sqlite"
    uniqueness_db.parent.mkdir(parents=True, exist_ok=True)
    if uniqueness_db.exists():
        uniqueness_db.unlink()
    connection = sqlite3.connect(uniqueness_db)
    connection.execute("CREATE TABLE game_keys (game_id TEXT PRIMARY KEY)")
    connection.execute(
        "CREATE TABLE move_keys (game_id TEXT, ply INTEGER, PRIMARY KEY(game_id, ply))"
    )
    games_path = cfg.paths.processed / "games_flagged"
    if games_path.exists():
        for batch in ds.dataset(games_path, format="parquet", partitioning="hive").to_batches(
            columns=["game_id"]
        ):
            for game_id in batch.column(0).to_pylist():
                try:
                    connection.execute("INSERT INTO game_keys VALUES (?)", (game_id,))
                except sqlite3.IntegrityError:
                    errors.append(f"duplicate_game_id:{game_id}")
    if moves_path.exists():
        for batch in ds.dataset(moves_path, format="parquet", partitioning="hive").to_batches():
            previous: dict[str, int] = {}
            for row in batch.to_pylist():
                game_id = row["game_id"]
                try:
                    connection.execute("INSERT INTO move_keys VALUES (?, ?)", (game_id, row["ply"]))
                except sqlite3.IntegrityError:
                    errors.append(f"duplicate_game_ply:{game_id}:{row['ply']}")
                errors.extend(
                    validate_move(
                        row,
                        previous.get(game_id),
                        set(cfg.filters.analysis_time_control_groups),
                    )
                )
                previous[game_id] = row["ply"]
                if len(errors) >= args.max_errors:
                    break
            if len(errors) >= args.max_errors:
                break
    for directory in ("games_analysis", "moves_analysis"):
        path = cfg.paths.processed / directory
        if not path.exists():
            continue
        columns = ["analysis_included", "analysis_time_control_group", "exclusion_reasons"]
        for batch in ds.dataset(path, format="parquet", partitioning="hive").to_batches(
            columns=columns
        ):
            for row in batch.to_pylist():
                if not row["analysis_included"]:
                    errors.append(f"{directory}:excluded_row_present")
                if (
                    row["analysis_time_control_group"]
                    not in cfg.filters.analysis_time_control_groups
                ):
                    errors.append(f"{directory}:out_of_scope_time_control")
                if row["exclusion_reasons"]:
                    errors.append(f"{directory}:nonempty_exclusion_reasons")
                if len(errors) >= args.max_errors:
                    break
            if len(errors) >= args.max_errors:
                break
    connection.close()
    uniqueness_db.unlink(missing_ok=True)
    report = {"valid": not errors, "errors": errors[: args.max_errors]}
    print(json.dumps(report, indent=2))
    return int(bool(errors))


def command_stockfish(args: argparse.Namespace, cfg: ResearchConfig) -> int:
    """Evaluate moves_model and append a separately reproducible engine layer."""
    model_path = cfg.paths.processed / "moves_model"
    stockfish_path = cfg.paths.processed / "moves_stockfish"
    enriched_path = cfg.paths.processed / "moves_model_enriched"
    if not model_path.exists():
        raise FileNotFoundError("moves_model is required; run clean with the new dataset layers")
    existing_outputs = [
        path for path in (stockfish_path, enriched_path) if any(path.rglob("*.parquet"))
    ]
    if len(existing_outputs) == 1:
        raise RuntimeError(
            "incomplete Stockfish output pair; moves_stockfish and moves_model_enriched "
            "must both be present or both be absent"
        )
    if existing_outputs and not args.resume:
        raise RuntimeError(
            "Stockfish output already exists; use --resume to skip completed game_id + ply keys"
        )

    for name in ("low_depth", "high_depth", "threads", "hash_mb", "max_moves"):
        value = getattr(args, name)
        if value is not None and value <= 0:
            raise ValueError(f"--{name.replace('_', '-')} must be positive")
    engine_cfg = replace(
        cfg.stockfish,
        low_depth=args.low_depth or cfg.stockfish.low_depth,
        high_depth=args.high_depth or cfg.stockfish.high_depth,
        threads=args.threads or cfg.stockfish.threads,
        hash_mb=args.hash_mb or cfg.stockfish.hash_mb,
    )
    manifest = RunManifest(configuration_hash=configuration_hash(cfg.config_path))
    stockfish_writer = PartitionedParquetWriter(
        stockfish_path,
        STOCKFISH_SCHEMA,
        ("source_month",),
        batch_rows=cfg.output.parquet_batch_rows,
        row_group_rows=cfg.output.parquet_row_group_rows,
        compression=cfg.output.compression,
        run_id=manifest.run_id,
    )
    enriched_writer = PartitionedParquetWriter(
        enriched_path,
        MOVES_MODEL_ENRICHED_SCHEMA,
        ("source_month", "analysis_time_control_group"),
        batch_rows=cfg.output.parquet_batch_rows,
        row_group_rows=cfg.output.parquet_row_group_rows,
        compression=cfg.output.compression,
        run_id=manifest.run_id,
    )

    completed_db = cfg.paths.interim / f"stockfish-completed-{manifest.run_id}.sqlite"
    completed_db.parent.mkdir(parents=True, exist_ok=True)
    completed = sqlite3.connect(completed_db)
    completed.execute(
        "CREATE TABLE completed (game_id TEXT, ply INTEGER, PRIMARY KEY(game_id, ply))"
    )
    if args.resume and stockfish_path.exists():
        existing = ds.dataset(stockfish_path, format="parquet", partitioning="hive")
        settings = _dataset_unique_values(existing, "sf_engine_settings_json")
        if settings != {StockfishAnalyzer(engine_cfg).settings_json}:
            raise RuntimeError(
                "existing Stockfish rows use different settings; start a separate output "
                "rather than mixing engine configurations"
            )
        for batch in existing.to_batches(columns=["game_id", "ply"]):
            completed.executemany(
                "INSERT OR IGNORE INTO completed VALUES (?, ?)",
                zip(batch.column(0).to_pylist(), batch.column(1).to_pylist(), strict=True),
            )
        completed.commit()

    processed = 0
    skipped = 0
    failures = 0
    dataset = ds.dataset(model_path, format="parquet", partitioning="hive")
    with StockfishAnalyzer(engine_cfg) as analyzer:
        if args.resume and stockfish_path.exists():
            versions = _dataset_unique_values(
                ds.dataset(stockfish_path, format="parquet", partitioning="hive"),
                "sf_version",
            )
            if versions != {analyzer.version}:
                raise RuntimeError(
                    "existing Stockfish rows were produced by a different engine version"
                )
        for batch in dataset.to_batches():
            for move in batch.to_pylist():
                if args.max_moves is not None and processed >= args.max_moves:
                    break
                key = (move["game_id"], move["ply"])
                if completed.execute(
                    "SELECT 1 FROM completed WHERE game_id = ? AND ply = ?", key
                ).fetchone():
                    skipped += 1
                    continue
                result = analyzer.analyze_move(move)
                stockfish_writer.write(result)
                enriched_writer.write(
                    {
                        **move,
                        **{name: result.get(name) for name in STOCKFISH_SCHEMA.names[3:]},
                    }
                )
                completed.execute("INSERT INTO completed VALUES (?, ?)", key)
                processed += 1
                failures += int(result["sf_error"] is not None)
                if processed % 1000 == 0:
                    completed.commit()
                    LOGGER.info(
                        "Stockfish progress processed=%d skipped=%d errors=%d",
                        processed,
                        skipped,
                        failures,
                    )
            if args.max_moves is not None and processed >= args.max_moves:
                break
    stockfish_writer.close()
    enriched_writer.close()
    completed.commit()
    completed.close()
    completed_db.unlink(missing_ok=True)

    manifest.inputs = [
        {
            "dataset": str(model_path),
            "stockfish_version": analyzer.version,
            "official_download_url": cfg.stockfish.download_url,
            "settings": json.loads(analyzer.settings_json),
            "stockfish_configuration_hash": configuration_hash(cfg.stockfish_config_path),
        }
    ]
    manifest.counters = {"processed": processed, "skipped": skipped, "engine_errors": failures}
    manifest.output_files = [
        *(str(path) for path in stockfish_writer.files),
        *(str(path) for path in enriched_writer.files),
    ]
    manifest.output_row_counts = {
        "moves_stockfish": processed,
        "moves_model_enriched": processed,
    }
    manifest.finish()
    manifest_path = cfg.paths.manifests / f"stockfish-manifest-{manifest.run_id}.json"
    manifest.write(manifest_path)
    write_schema_metadata(cfg.paths.processed)
    print(manifest_path)
    return 0


def command_run(args: argparse.Namespace, cfg: ResearchConfig) -> int:
    """Run acquisition, cleaning, QC, and Stockfish as one explicit workflow."""
    months = _months(args.months, cfg)
    artifacts = plan_artifacts(cfg, months)
    missing = [artifact for artifact in artifacts if not artifact.local_path.exists()]

    if args.dry_run:
        print("FULL PIPELINE DRY RUN (no files will be changed)")
        for artifact in artifacts:
            action = "use existing" if artifact.local_path.exists() else "download"
            if args.no_download and not artifact.local_path.exists():
                action = "ERROR: missing and --no-download was supplied"
            print(f"- acquire: {action} {artifact.local_path}")
        print("- verify: configured SHA-256 during cleaning")
        print(f"- clean: {', '.join(months)} -> five behavioral Parquet layers")
        print("- summarize and validate behavioral layers")
        if args.skip_stockfish:
            print("- Stockfish: skipped by --skip-stockfish")
        else:
            resolved_executable = find_stockfish_executable(cfg.stockfish.executable)
            executable_status = str(resolved_executable) if resolved_executable else "MISSING"
            print(
                "- Stockfish: "
                f"depth {cfg.stockfish.low_depth}/{cfg.stockfish.high_depth} "
                f"using {cfg.stockfish.executable} ({executable_status})"
            )
            print("- validate behavioral and Stockfish outputs")
        return int(bool(missing and args.no_download))

    if not args.skip_stockfish and find_stockfish_executable(cfg.stockfish.executable) is None:
        raise FileNotFoundError(
            f"Stockfish executable not found: {cfg.stockfish.executable}. "
            "Install official Stockfish 18 or use --skip-stockfish."
        )
    for name in ("max_games", "max_moves", "max_errors"):
        value = getattr(args, name)
        if value is not None and value <= 0:
            raise ValueError(f"--{name.replace('_', '-')} must be positive")
    if missing and args.no_download:
        paths = "\n".join(f"  {artifact.local_path}" for artifact in missing)
        raise FileNotFoundError(f"required source archives are missing:\n{paths}")
    for artifact in missing:
        LOGGER.info("full pipeline: missing source %s", artifact.filename)
    if missing:
        download_manifest = _download_artifacts_with_metrics(cfg, missing, log_level=args.log_level)
        print(download_manifest)

    checkpoint = cfg.paths.manifests / "checkpoint.json"
    already_cleaned = _months_fully_cleaned(cfg, months)
    if args.resume and already_cleaned and not checkpoint.exists():
        LOGGER.info("full pipeline: behavioral layers already complete; skipping clean")
    else:
        clean_args = argparse.Namespace(
            months=list(months),
            dry_run=False,
            max_games=args.max_games,
            resume=args.resume and checkpoint.exists(),
            log_level=args.log_level,
        )
        code = command_clean(clean_args, cfg)
        if code:
            return code

    code = command_summarize(argparse.Namespace(), cfg)
    if code:
        return code
    code = command_validate(argparse.Namespace(max_errors=args.max_errors), cfg)
    if code:
        return code

    if not args.skip_stockfish:
        stockfish_outputs_exist = all(
            any(path.rglob("*.parquet"))
            for path in (
                cfg.paths.processed / "moves_stockfish",
                cfg.paths.processed / "moves_model_enriched",
            )
        )
        stockfish_args = argparse.Namespace(
            low_depth=None,
            high_depth=None,
            threads=None,
            hash_mb=None,
            max_moves=args.max_moves,
            resume=args.resume and stockfish_outputs_exist,
        )
        code = command_stockfish(stockfish_args, cfg)
        if code:
            return code
        code = command_validate(argparse.Namespace(max_errors=args.max_errors), cfg)
        if code:
            return code

    print("Full pipeline completed successfully.")
    return 0


def command_job(args: argparse.Namespace, cfg: ResearchConfig) -> int:
    """Create, inspect, or reconstruct a distributed Stockfish coordinator job."""
    jobs_root = (
        Path(args.jobs_root).resolve() if args.jobs_root else default_jobs_root(cfg).resolve()
    )
    if args.job_command == "create":
        model_root = (
            Path(args.input).resolve()
            if args.input
            else (cfg.paths.processed / "moves_model").resolve()
        )
        print(
            create_job(
                cfg,
                model_root=model_root,
                jobs_root=jobs_root,
                shard_count=args.shards,
            )
        )
        return 0
    if args.job_command == "status":
        print(json.dumps(job_status(jobs_root, args.job_id), indent=2))
        return 0
    if args.job_command == "reconstruct":
        output = Path(args.output).resolve() if args.output else None
        print(
            reconstruct_job(
                cfg,
                jobs_root=jobs_root,
                job_id=args.job_id,
                output_root=output,
            )
        )
        return 0
    raise ValueError(f"unsupported job command: {args.job_command}")


def command_player_sample(args: argparse.Namespace, cfg: ResearchConfig) -> int:
    """Run the census or selective full-clean pass for repeated-player research."""
    months = _months(args.months, cfg)
    artifacts = plan_artifacts(cfg, months)
    missing = [artifact.local_path for artifact in artifacts if not artifact.local_path.exists()]
    if missing:
        raise FileNotFoundError(
            "source files are absent:\n" + "\n".join(f"  {path}" for path in missing)
        )
    sources = [(artifact.month, artifact.local_path) for artifact in artifacts]
    root = Path(args.root).resolve() if args.root else cfg.player_sampling.root.resolve()
    if args.player_sample_command == "census":
        minimum = args.min_games or cfg.player_sampling.minimum_eligible_games
        target = args.target_players or cfg.player_sampling.target_players
        print(
            run_player_census(
                cfg,
                sources=sources,
                minimum_games=minimum,
                target_players=target,
                output_root=root / "census",
            )
        )
        return 0
    if args.player_sample_command == "clean":
        print(
            run_player_clean(
                cfg,
                sources=sources,
                census_root=root / "census",
                output_root=root / "processed",
            )
        )
        return 0
    raise ValueError(f"unsupported player-sample command: {args.player_sample_command}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lichess-pipeline")
    parser.add_argument("--config", default="config/research.yaml")
    parser.add_argument(
        "--stockfish-config",
        help="override the Stockfish YAML referenced by the research configuration",
    )
    parser.add_argument(
        "--log-level", default="INFO", choices=("DEBUG", "INFO", "WARNING", "ERROR")
    )
    sub = parser.add_subparsers(dest="command", required=True)
    command_help = {
        "plan": "show configured monthly sources without network activity",
        "download": "download explicitly selected monthly archives",
        "verify": "verify local archives and optional SHA-256 checksums",
        "clean": "create flagged, analysis-ready, and model-ready Parquet layers",
    }
    for name in ("plan", "download", "verify", "clean"):
        command = sub.add_parser(name, help=command_help[name])
        command.add_argument("--months", nargs="+")
        if name in {"download", "clean"}:
            command.add_argument("--dry-run", action="store_true")
    sub.choices["verify"].add_argument("--checksums-file")
    sub.choices["clean"].add_argument("--max-games", type=int)
    sub.choices["clean"].add_argument("--resume", action="store_true")
    inspect = sub.add_parser("inspect", help="parse and print a bounded PGN sample")
    inspect.add_argument("--input", required=True)
    inspect.add_argument("--month", default="synthetic")
    inspect.add_argument("--max-games", type=int, default=20)
    sub.add_parser("summarize", help="summarize processed flagged and analysis layers")
    validate = sub.add_parser("validate", help="validate processed schemas and invariants")
    validate.add_argument("--max-errors", type=int, default=100)
    stockfish = sub.add_parser(
        "stockfish", help="run verified Stockfish 18 enrichment over moves_model"
    )
    stockfish.add_argument("--low-depth", type=int)
    stockfish.add_argument("--high-depth", type=int)
    stockfish.add_argument("--threads", type=int)
    stockfish.add_argument("--hash-mb", type=int)
    stockfish.add_argument("--max-moves", type=int)
    stockfish.add_argument("--resume", action="store_true")
    run = sub.add_parser(
        "run",
        help="run download-if-needed, cleaning, QC, and Stockfish enrichment",
    )
    run.add_argument("--months", nargs="+")
    run.add_argument("--dry-run", action="store_true")
    run.add_argument(
        "--no-download",
        action="store_true",
        help="require local source archives instead of downloading missing months",
    )
    run.add_argument(
        "--skip-stockfish",
        action="store_true",
        help="stop after behavioral cleaning, summary, and validation",
    )
    run.add_argument("--resume", action="store_true")
    run.add_argument("--max-games", type=int)
    run.add_argument("--max-moves", type=int)
    run.add_argument("--max-errors", type=int, default=100)
    job = sub.add_parser(
        "job",
        help="create and reconstruct privacy-safe distributed Stockfish jobs",
    )
    job_commands = job.add_subparsers(dest="job_command", required=True)
    job_create = job_commands.add_parser(
        "create", help="create public task shards and the private reconstruction map"
    )
    job_create.add_argument("--input", help="moves_model dataset root")
    job_create.add_argument("--jobs-root", help="coordinator jobs directory")
    job_create.add_argument("--shards", type=int, default=1024)
    job_status_parser = job_commands.add_parser(
        "status", help="show provisional returned-result coverage"
    )
    job_status_parser.add_argument("--job-id", required=True)
    job_status_parser.add_argument("--jobs-root", help="coordinator jobs directory")
    job_reconstruct = job_commands.add_parser(
        "reconstruct", help="validate complete results and reconstruct final Parquet"
    )
    job_reconstruct.add_argument("--job-id", required=True)
    job_reconstruct.add_argument("--jobs-root", help="coordinator jobs directory")
    job_reconstruct.add_argument("--output", help="reconstructed output directory")
    player_sample = sub.add_parser(
        "player-sample",
        help="census active accounts, sample them, and selectively clean their games",
    )
    player_commands = player_sample.add_subparsers(
        dest="player_sample_command", required=True
    )
    player_census = player_commands.add_parser(
        "census", help="screen every game and deterministically sample eligible accounts"
    )
    player_census.add_argument("--months", nargs="+")
    player_census.add_argument("--min-games", type=int)
    player_census.add_argument("--target-players", type=int)
    player_census.add_argument("--root", help="player-sampling artifact directory")
    player_clean = player_commands.add_parser(
        "clean", help="fully parse only games involving the sampled accounts"
    )
    player_clean.add_argument("--months", nargs="+")
    player_clean.add_argument("--root", help="player-sampling artifact directory")
    return parser


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = load_config(args.config, args.stockfish_config)
    _configure_logging(args.log_level)
    commands = {
        "plan": command_plan,
        "download": command_download,
        "verify": command_verify,
        "clean": command_clean,
        "inspect": command_inspect,
        "summarize": command_summarize,
        "validate": command_validate,
        "stockfish": command_stockfish,
        "run": command_run,
        "job": command_job,
        "player-sample": command_player_sample,
    }
    try:
        code = commands[args.command](args, cfg)
    except (FileNotFoundError, RuntimeError, ValueError) as exc:
        LOGGER.error("%s", exc)
        code = 2
    raise SystemExit(code)


if __name__ == "__main__":
    main(sys.argv[1:])
