"""Two-pass, player-centered sampling over official monthly Lichess PGNs.

The census pass performs only game-level screening and account counting.  The
clean pass then constructs boards and move records solely for games involving
the deterministically sampled accounts.
"""

from __future__ import annotations

import hashlib
import heapq
import io
import json
import logging
import re
import sqlite3
import time
import uuid
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO

import chess.pgn
import pyarrow as pa
import pyarrow.parquet as pq

from lichess_pipeline.config import ResearchConfig
from lichess_pipeline.pgn_parser import ParsedGame, parse_game
from lichess_pipeline.schemas import GAME_SCHEMA, MOVE_SCHEMA, MOVES_MODEL_SCHEMA
from lichess_pipeline.stream import open_pgn_text
from lichess_pipeline.time_controls import parse_time_control
from lichess_pipeline.writer import PartitionedParquetWriter, write_schema_metadata

HEADER_RE = re.compile(r'^\[([^ ]+) "(.*)"\]\s*$')
FINISHED_RESULTS = {"1-0", "0-1", "1/2-1/2"}
USUAL_TERMINATIONS = {"Normal", "Time forfeit", "Rules infraction"}
GROUPS = ("Blitz", "Rapid", "Classical")
LOGGER = logging.getLogger("lichess_pipeline.player_sampling")


@dataclass(frozen=True)
class LightweightGame:
    ordinal: int
    headers: dict[str, str]
    total_plies: int
    clocks_found: int


def _now() -> str:
    return datetime.now(UTC).isoformat()


def player_key(name: str | None) -> str | None:
    normalized = (name or "").strip()
    if not normalized or normalized.lower() in {"?", "-", "anonymous", "anon"}:
        return None
    return normalized.casefold()


def _integer(value: str | None) -> int | None:
    if value in {None, "", "?", "-"}:
        return None
    assert value is not None
    try:
        return int(value)
    except ValueError:
        return None


def iter_lightweight_games(stream: TextIO) -> Iterator[LightweightGame]:
    """Scan official one-mainline PGNs without constructing chess boards."""
    headers: dict[str, str] = {}
    ordinal = 0
    plies = clocks = 0
    in_game = False
    for line in stream:
        if line.startswith('[Event "'):
            if in_game:
                yield LightweightGame(ordinal, headers, plies, clocks)
            ordinal += 1
            headers = {}
            plies = clocks = 0
            in_game = True
        if not in_game:
            continue
        if line.startswith("["):
            match = HEADER_RE.match(line.rstrip("\r\n"))
            if match:
                headers[match.group(1)] = match.group(2)
        elif line.strip():
            # Official database movetext is one mainline with a numbered marker
            # before every ply and a `[%clk ...]` annotation after clocked plies.
            # C-level substring counts are materially faster than regex over 550M games.
            plies += line.count(". ")
            clocks += line.count("[%clk ")
    if in_game:
        yield LightweightGame(ordinal, headers, plies, clocks)


def game_level_eligibility(
    game: LightweightGame, cfg: ResearchConfig
) -> tuple[bool, list[str], str]:
    """Mirror the configured game-level analysis rules using stream metadata."""
    h = game.headers
    control = parse_time_control(h.get("TimeControl"))
    variant = (h.get("Variant", "Standard") or "Standard").lower()
    coverage = game.clocks_found / game.total_plies if game.total_plies else 0.0
    reasons: list[str] = []
    if cfg.filters.rated_only and "rated" not in h.get("Event", "").lower():
        reasons.append("unrated")
    if cfg.filters.standard_chess_only and variant not in {"standard", "from position"}:
        reasons.append("nonstandard_variant")
    if control.analysis_time_control_group not in cfg.filters.analysis_time_control_groups:
        reasons.append("out_of_scope_time_control")
    if game.total_plies < cfg.filters.minimum_completed_plies:
        reasons.append("short_game")
    if cfg.filters.require_clock_data and coverage < cfg.filters.minimum_clock_coverage_rate:
        reasons.append("inadequate_clock_coverage")
    if h.get("Result", "*") not in FINISHED_RESULTS:
        reasons.append("unfinished_or_abandoned")
    if h.get("Termination", "Unknown") not in USUAL_TERMINATIONS:
        reasons.append("unusual_termination")
    if _integer(h.get("WhiteElo")) is None or _integer(h.get("BlackElo")) is None:
        reasons.append("missing_elo")
    if player_key(h.get("White")) is None or player_key(h.get("Black")) is None:
        reasons.append("unregistered_player")
    return not reasons, reasons, control.analysis_time_control_group


def _create_census_db(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("PRAGMA synchronous=NORMAL")
    connection.execute(
        "CREATE TABLE IF NOT EXISTS players ("
        "player_key TEXT PRIMARY KEY, display_name TEXT NOT NULL, eligible_games INTEGER NOT NULL, "
        "blitz_games INTEGER NOT NULL, rapid_games INTEGER NOT NULL, "
        "classical_games INTEGER NOT NULL)"
    )
    connection.execute(
        "CREATE TABLE IF NOT EXISTS player_months ("
        "player_key TEXT NOT NULL, source_month TEXT NOT NULL, eligible_games INTEGER NOT NULL, "
        "PRIMARY KEY(player_key, source_month))"
    )
    return connection


def _flush_counts(
    connection: sqlite3.Connection,
    counts: Counter[str],
    displays: dict[str, str],
    groups: Counter[tuple[str, str]],
    months: Counter[tuple[str, str]],
) -> None:
    rows = []
    for key, count in counts.items():
        rows.append(
            (
                key,
                displays[key],
                count,
                groups[(key, "Blitz")],
                groups[(key, "Rapid")],
                groups[(key, "Classical")],
            )
        )
    connection.executemany(
        "INSERT INTO players VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(player_key) DO UPDATE SET "
        "display_name=excluded.display_name, "
        "eligible_games=players.eligible_games+excluded.eligible_games, "
        "blitz_games=players.blitz_games+excluded.blitz_games, "
        "rapid_games=players.rapid_games+excluded.rapid_games, "
        "classical_games=players.classical_games+excluded.classical_games",
        rows,
    )
    connection.executemany(
        "INSERT INTO player_months VALUES (?, ?, ?) ON CONFLICT(player_key, source_month) "
        "DO UPDATE SET eligible_games=player_months.eligible_games+excluded.eligible_games",
        ((key, month, count) for (key, month), count in months.items()),
    )
    connection.commit()
    counts.clear()
    displays.clear()
    groups.clear()
    months.clear()


def _rank(seed: int, key: str) -> int:
    return int.from_bytes(hashlib.sha256(f"{seed}:{key}".encode()).digest(), "big")


def run_player_census(
    cfg: ResearchConfig,
    *,
    sources: list[tuple[str, Path]],
    minimum_games: int,
    target_players: int,
    output_root: Path,
) -> Path:
    if output_root.exists() and any(output_root.iterdir()):
        raise RuntimeError(f"player census output already exists: {output_root}")
    output_root.mkdir(parents=True, exist_ok=True)
    database = output_root / "player-census.sqlite"
    connection = _create_census_db(database)
    counts: Counter[str] = Counter()
    groups: Counter[tuple[str, str]] = Counter()
    months: Counter[tuple[str, str]] = Counter()
    displays: dict[str, str] = {}
    exclusions: Counter[str] = Counter()
    games_scanned = eligible_games = 0
    started = time.monotonic()
    try:
        for month, source in sources:
            month_started = time.monotonic()
            month_scanned = month_eligible = 0
            LOGGER.info("player census started month=%s source=%s", month, source)
            with open_pgn_text(source) as stream:
                for game in iter_lightweight_games(stream):
                    games_scanned += 1
                    month_scanned += 1
                    included, reasons, group = game_level_eligibility(game, cfg)
                    if not included:
                        exclusions.update(reasons)
                        continue
                    eligible_games += 1
                    month_eligible += 1
                    for field in ("White", "Black"):
                        display = game.headers[field].strip()
                        key = player_key(display)
                        assert key is not None
                        counts[key] += 1
                        displays[key] = display
                        groups[(key, group)] += 1
                        months[(key, month)] += 1
                    if len(counts) >= 500_000:
                        _flush_counts(connection, counts, displays, groups, months)
                    if month_scanned % 5_000_000 == 0:
                        elapsed = time.monotonic() - month_started
                        LOGGER.info(
                            "player census progress month=%s scanned=%d eligible=%d "
                            "rate=%.1f_games_s",
                            month,
                            month_scanned,
                            month_eligible,
                            month_scanned / elapsed,
                        )
            LOGGER.info(
                "player census completed month=%s scanned=%d eligible=%d elapsed_seconds=%.1f",
                month,
                month_scanned,
                month_eligible,
                time.monotonic() - month_started,
            )
        if counts:
            _flush_counts(connection, counts, displays, groups, months)

        qualified_count = connection.execute(
            "SELECT COUNT(*) FROM players WHERE eligible_games >= ?", (minimum_games,)
        ).fetchone()[0]
        if qualified_count < target_players:
            raise RuntimeError(
                f"only {qualified_count} players meet the {minimum_games}-game threshold; "
                f"cannot sample {target_players}"
            )
        count_schema = pa.schema(
            [
                ("player_key", pa.string()), ("player", pa.string()),
                ("eligible_games", pa.int64()), ("blitz_games", pa.int64()),
                ("rapid_games", pa.int64()), ("classical_games", pa.int64()),
            ]
        )
        count_writer = pq.ParquetWriter(
            output_root / "player_counts.parquet", count_schema, compression="zstd"
        )
        try:
            cursor = connection.execute(
                "SELECT player_key, display_name, eligible_games, blitz_games, rapid_games, "
                "classical_games FROM players ORDER BY player_key"
            )
            while rows := cursor.fetchmany(100_000):
                count_writer.write_table(
                    pa.Table.from_pylist(
                        [
                            {
                                "player_key": key, "player": display,
                                "eligible_games": total, "blitz_games": blitz,
                                "rapid_games": rapid, "classical_games": classical,
                            }
                            for key, display, total, blitz, rapid, classical in rows
                        ],
                        schema=count_schema,
                    )
                )
        finally:
            count_writer.close()
        # Keep the smallest deterministic random ranks without loading every player.
        heap: list[tuple[int, str, str, int, int, int, int]] = []
        cursor = connection.execute(
            "SELECT player_key, display_name, eligible_games, blitz_games, rapid_games, "
            "classical_games FROM players WHERE eligible_games >= ?",
            (minimum_games,),
        )
        for key, display, total, blitz, rapid, classical in cursor:
            rank = _rank(cfg.player_sampling.random_seed, key)
            item = (-rank, key, display, total, blitz, rapid, classical)
            if len(heap) < target_players:
                heapq.heappush(heap, item)
            elif item > heap[0]:
                heapq.heapreplace(heap, item)
        selected = sorted(heap, key=lambda row: -row[0])
        selected_schema = pa.schema(
            [
                ("player_key", pa.string()), ("player", pa.string()),
                ("eligible_games", pa.int64()), ("blitz_games", pa.int64()),
                ("rapid_games", pa.int64()), ("classical_games", pa.int64()),
                ("sample_rank", pa.int64()),
            ]
        )
        selected_rows = [
            {
                "player_key": key, "player": display, "eligible_games": total,
                "blitz_games": blitz, "rapid_games": rapid, "classical_games": classical,
                "sample_rank": index,
            }
            for index, (_, key, display, total, blitz, rapid, classical) in enumerate(selected, 1)
        ]
        pq.write_table(
            pa.Table.from_pylist(selected_rows, schema=selected_schema),
            output_root / "selected_players.parquet", compression="zstd",
        )
        manifest = {
            "version": "1.0", "created_at_utc": _now(),
            "months": [month for month, _ in sources],
            "source_files": [str(path) for _, path in sources],
            "minimum_eligible_games": minimum_games, "target_players": target_players,
            "random_seed": cfg.player_sampling.random_seed,
            "games_scanned": games_scanned, "eligible_games": eligible_games,
            "qualified_players": qualified_count, "selected_players": len(selected_rows),
            "selection_probability": target_players / qualified_count,
            "elapsed_seconds": time.monotonic() - started,
            "game_exclusions": dict(sorted(exclusions.items())),
            "eligibility_note": (
                "Game-level screening uses headers plus streamed ply/clock counts. "
                "Full board and timing validation occurs during player-clean."
            ),
        }
        manifest_path = output_root / "census-manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return manifest_path
    finally:
        connection.close()


def _selected_blocks(stream: TextIO, selected: set[str]) -> Iterator[tuple[int, str]]:
    ordinal = 0
    lines: list[str] = []
    keep = False
    headers: dict[str, str] = {}
    for line in stream:
        if line.startswith('[Event "'):
            if keep and lines:
                yield ordinal, "".join(lines)
            ordinal += 1
            lines = [line]
            headers = {}
            keep = False
            continue
        if not lines:
            continue
        if line.startswith("["):
            lines.append(line)
            match = HEADER_RE.match(line.rstrip("\r\n"))
            if match:
                headers[match.group(1)] = match.group(2)
        elif not line.strip() and not keep:
            white = player_key(headers.get("White"))
            black = player_key(headers.get("Black"))
            keep = white in selected or black in selected
            if keep:
                lines.append(line)
            else:
                lines.clear()
        elif keep:
            lines.append(line)
    if keep and lines:
        yield ordinal, "".join(lines)


def _player_writers(
    root: Path, cfg: ResearchConfig, run_id: str
) -> tuple[PartitionedParquetWriter, ...]:
    partitions = ("source_month", "analysis_time_control_group")

    def writer(
        name: str, schema: pa.Schema, partition_columns: tuple[str, ...]
    ) -> PartitionedParquetWriter:
        return PartitionedParquetWriter(
            root / name,
            schema,
            partition_columns,
            batch_rows=cfg.output.parquet_batch_rows,
            row_group_rows=cfg.output.parquet_row_group_rows,
            compression=cfg.output.compression,
            run_id=run_id,
        )

    return (
        writer("games_flagged", GAME_SCHEMA, ("source_month",)),
        writer("games_analysis", GAME_SCHEMA, partitions),
        writer("moves_flagged", MOVE_SCHEMA, partitions),
        writer("moves_analysis", MOVE_SCHEMA, partitions),
        writer("moves_model", MOVES_MODEL_SCHEMA, partitions),
    )


def run_player_clean(
    cfg: ResearchConfig,
    *,
    sources: list[tuple[str, Path]],
    census_root: Path,
    output_root: Path,
) -> Path:
    manifest = json.loads((census_root / "census-manifest.json").read_text(encoding="utf-8"))
    table = pq.read_table(census_root / "selected_players.parquet")
    selected_rows = table.to_pylist()
    selected = {row["player_key"] for row in selected_rows}
    if output_root.exists() and any(output_root.iterdir()):
        raise RuntimeError(f"player-clean output already exists: {output_root}")
    run_id = f"players-{uuid.uuid4().hex}"
    staging = output_root.parent / f".{output_root.name}.cleaning-{run_id}"
    staging.mkdir(parents=True)
    writers = _player_writers(staging, cfg, run_id)
    exact_games: Counter[str] = Counter()
    counters: Counter[str] = Counter()
    probability = float(manifest["selection_probability"])
    started = time.monotonic()
    try:
        for month, source in sources:
            month_started = time.monotonic()
            month_candidates = 0
            LOGGER.info("player clean scan started month=%s source=%s", month, source)
            with open_pgn_text(source) as stream:
                for ordinal, block in _selected_blocks(stream, selected):
                    month_candidates += 1
                    lightweight = next(iter_lightweight_games(io.StringIO(block)))
                    census_eligible, _, _ = game_level_eligibility(lightweight, cfg)
                    if not census_eligible:
                        counters["candidate_games_rejected_by_game_screen"] += 1
                        continue
                    game = chess.pgn.read_game(io.StringIO(block))
                    if game is None:
                        counters["parse_failures"] += 1
                        continue
                    parsed: ParsedGame = parse_game(
                        game, cfg, source_file=source.name, source_month=month, ordinal=ordinal
                    )
                    target_keys: set[str] = set()
                    for raw_name in (game.headers.get("White"), game.headers.get("Black")):
                        key = player_key(raw_name)
                        if key is not None and key in selected:
                            target_keys.add(key)
                    selected_colors = set()
                    if player_key(game.headers.get("White")) in selected:
                        selected_colors.add("white")
                    if player_key(game.headers.get("Black")) in selected:
                        selected_colors.add("black")
                    parsed.game["sampling_probability"] = probability
                    parsed.game["sampling_weight"] = 1.0 / probability
                    writers[0].write(parsed.game)
                    counters["games_flagged"] += 1
                    if parsed.game["analysis_included"]:
                        writers[1].write(parsed.game)
                        counters["games_analysis"] += 1
                        for key in target_keys:
                            exact_games[key] += 1
                    for move in parsed.moves_flagged:
                        if move["color"] not in selected_colors:
                            continue
                        move["sampling_probability"] = probability
                        move["sampling_weight"] = 1.0 / probability
                        writers[2].write(move)
                        counters["moves_flagged"] += 1
                        if move["analysis_included"]:
                            writers[3].write(move)
                            writers[4].write(
                                {name: move.get(name) for name in MOVES_MODEL_SCHEMA.names}
                            )
                            counters["moves_analysis"] += 1
            LOGGER.info(
                "player clean scan completed month=%s candidate_games=%d elapsed_seconds=%.1f",
                month,
                month_candidates,
                time.monotonic() - month_started,
            )
        for writer in writers:
            writer.close()
        minimum = int(manifest["minimum_eligible_games"])
        failures = sorted(key for key in selected if exact_games[key] < minimum)
        if failures:
            raise RuntimeError(
                f"{len(failures)} sampled players fell below {minimum} games after full "
                f"validation; staged output retained at {staging} for audit"
            )
        exact_schema = pa.schema([("player_key", pa.string()), ("validated_games", pa.int64())])
        pq.write_table(
            pa.Table.from_pylist(
                [
                    {"player_key": key, "validated_games": exact_games[key]}
                    for key in sorted(selected)
                ],
                schema=exact_schema,
            ),
            staging / "validated_player_counts.parquet", compression="zstd",
        )
        write_schema_metadata(staging)
        clean_manifest = {
            "version": "1.0", "completed_at_utc": _now(), "run_id": run_id,
            "census_manifest": str(census_root / "census-manifest.json"),
            "selected_players": len(selected), "minimum_validated_games": minimum,
            "elapsed_seconds": time.monotonic() - started, **dict(counters),
            "moves_scope": "Only decisions made by sampled accounts are retained.",
        }
        (staging / "player-clean-manifest.json").write_text(
            json.dumps(clean_manifest, indent=2), encoding="utf-8"
        )
        staging.replace(output_root)
        return output_root / "player-clean-manifest.json"
    except Exception:
        for writer in writers:
            writer.close()
        raise
