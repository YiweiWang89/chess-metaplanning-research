"""Typed configuration loading with conservative validation."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class SourceConfig:
    base_url: str
    months: tuple[str, ...]
    download_backend: str = "https"
    verify_sha256: bool = True
    request_timeout_seconds: int = 60
    monthly_metadata: dict[str, dict[str, int | str | None]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.download_backend not in {"https", "torrent"}:
            raise ValueError("source.download_backend must be 'https' or 'torrent'")
        for month in self.months:
            validate_month(month)
        configured = set(self.months)
        metadata_months = set(self.monthly_metadata)
        missing = configured - metadata_months
        extra = metadata_months - configured
        if missing or extra:
            raise ValueError(
                "source.monthly_metadata must match source.months exactly; "
                f"missing={sorted(missing)}, extra={sorted(extra)}"
            )
        for month in self.months:
            metadata = self.monthly_metadata[month]
            size = metadata.get("compressed_size")
            games = metadata.get("expected_games")
            checksum = metadata.get("expected_sha256")
            if not isinstance(size, int) or size <= 0:
                raise ValueError(f"invalid compressed_size for {month}")
            if not isinstance(games, int) or games <= 0:
                raise ValueError(f"invalid expected_games for {month}")
            if (
                not isinstance(checksum, str)
                or len(checksum) != 64
                or any(character not in "0123456789abcdefABCDEF" for character in checksum)
            ):
                raise ValueError(f"invalid expected_sha256 for {month}")


@dataclass(frozen=True)
class PathsConfig:
    raw: Path = Path("data/raw")
    interim: Path = Path("data/interim")
    processed: Path = Path("data/processed")
    manifests: Path = Path("data/manifests")
    logs: Path = Path("data/logs")


@dataclass(frozen=True)
class SamplingConfig:
    strategy: str = "stratified_reservoir"
    random_seed: int = 20260719
    target_games_per_month: int | None = None
    target_games_per_time_control: int | None = None
    allocation: str = "equal"
    elo_bands: tuple[int, ...] = (0, 1200, 1600, 2000, 10000)
    oversample_groups: dict[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.strategy not in {"stratified_reservoir", "census"}:
            raise ValueError("unsupported sampling.strategy")
        if self.allocation not in {"equal", "proportional"}:
            raise ValueError("sampling.allocation must be equal or proportional")
        targets = (self.target_games_per_month, self.target_games_per_time_control)
        if any(target is not None and target <= 0 for target in targets):
            raise ValueError("sampling targets must be positive or null")
        if len(self.elo_bands) < 2 or tuple(sorted(self.elo_bands)) != self.elo_bands:
            raise ValueError("sampling.elo_bands must contain increasing boundaries")
        if any(weight <= 0 for weight in self.oversample_groups.values()):
            raise ValueError("oversampling multipliers must be positive")


@dataclass(frozen=True)
class PlayerSamplingConfig:
    """Defaults for the optional repeated-player research design."""

    minimum_eligible_games: int = 50
    target_players: int = 1_000
    random_seed: int = 20260719
    root: Path = Path("data/player_sampling")

    def __post_init__(self) -> None:
        if self.minimum_eligible_games <= 0:
            raise ValueError("player_sampling.minimum_eligible_games must be positive")
        if self.target_players <= 0:
            raise ValueError("player_sampling.target_players must be positive")


@dataclass(frozen=True)
class FilterConfig:
    analysis_time_control_groups: tuple[str, ...] = ("Blitz", "Rapid", "Classical")
    standard_chess_only: bool = True
    rated_only: bool = True
    require_clock_data: bool = True
    allow_correspondence: bool = False
    allow_unknown_time_control: bool = False
    minimum_completed_plies: int = 30
    exclude_first_player_moves: int = 15
    exclude_one_legal_move_positions: bool = True
    remove_premove_like_moves: bool = True
    premove_threshold_seconds: float = 0.10
    exclude_abnormal_clock_records: bool = True
    clock_rounding_tolerance_seconds: float = 0.10
    extreme_elo_low: int = 400
    extreme_elo_high: int = 3500
    retain_flagged_moves: bool = True
    minimum_clock_coverage_rate: float = 1.0

    def __post_init__(self) -> None:
        if not self.analysis_time_control_groups:
            raise ValueError("filters.analysis_time_control_groups must not be empty")
        if not 0 <= self.minimum_clock_coverage_rate <= 1:
            raise ValueError("filters.minimum_clock_coverage_rate must be between 0 and 1")
        if self.minimum_completed_plies < 0 or self.exclude_first_player_moves < 0:
            raise ValueError("move-count filter thresholds must be nonnegative")
        if self.premove_threshold_seconds < 0 or self.clock_rounding_tolerance_seconds < 0:
            raise ValueError("clock thresholds must be nonnegative")


@dataclass(frozen=True)
class OutputConfig:
    parquet_batch_rows: int = 50_000
    parquet_row_group_rows: int = 100_000
    compression: str = "zstd"
    write_inspection_csv_rows: int = 0


@dataclass(frozen=True)
class PrivacyConfig:
    hash_usernames: bool = False
    salt_environment_variable: str = "LICHESS_RESEARCH_HASH_SALT"
    retain_game_ids: bool = True
    retain_site_urls: bool = True


@dataclass(frozen=True)
class StockfishConfig:
    executable: Path = Path("stockfish")
    download_url: str = (
        "https://github.com/official-stockfish/Stockfish/releases/download/"
        "sf_18/stockfish-windows-x86-64-avx2.zip"
    )
    expected_major_version: int = 18
    low_depth: int = 1
    high_depth: int = 12
    threads: int = 1
    hash_mb: int = 256
    multipv: int = 2
    mate_score_cp: int = 100_000
    cap_cp: int = 1_000

    def __post_init__(self) -> None:
        if self.low_depth <= 0 or self.high_depth <= self.low_depth:
            raise ValueError("stockfish depths must satisfy 0 < low_depth < high_depth")
        if self.threads <= 0 or self.hash_mb <= 0 or self.multipv < 2:
            raise ValueError("invalid Stockfish resource settings")
        if self.mate_score_cp <= 0 or self.cap_cp <= 0:
            raise ValueError("Stockfish score limits must be positive")


@dataclass(frozen=True)
class ResearchConfig:
    source: SourceConfig
    paths: PathsConfig = field(default_factory=PathsConfig)
    sampling: SamplingConfig = field(default_factory=SamplingConfig)
    player_sampling: PlayerSamplingConfig = field(default_factory=PlayerSamplingConfig)
    filters: FilterConfig = field(default_factory=FilterConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
    privacy: PrivacyConfig = field(default_factory=PrivacyConfig)
    stockfish: StockfishConfig = field(default_factory=StockfishConfig)
    config_path: Path | None = None
    stockfish_config_path: Path | None = None


def validate_month(month: str) -> str:
    try:
        year, number = month.split("-", maxsplit=1)
    except ValueError as exc:
        raise ValueError(f"invalid month {month!r}; expected YYYY-MM") from exc
    if len(year) != 4 or not year.isdigit() or len(number) != 2 or not number.isdigit():
        raise ValueError(f"invalid month {month!r}; expected YYYY-MM")
    if not 1 <= int(number) <= 12:
        raise ValueError(f"invalid month number in {month!r}")
    return month


def _section(data: dict[str, Any], name: str) -> dict[str, Any]:
    value = data.get(name, {})
    if not isinstance(value, dict):
        raise ValueError(f"configuration section {name!r} must be a mapping")
    return value


def _load_yaml_mapping(path: Path) -> dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"configuration root must be a mapping: {path}")
    return raw


def load_config(
    path: str | Path = "config/research.yaml",
    stockfish_path: str | Path | None = None,
) -> ResearchConfig:
    config_path = Path(path).resolve()
    raw = _load_yaml_mapping(config_path)
    root = config_path.parent.parent
    paths_data = _section(raw, "paths")
    paths = PathsConfig(**{key: (root / value).resolve() for key, value in paths_data.items()})
    source_data = _section(raw, "source")
    source_data["months"] = tuple(source_data.get("months", ()))
    sampling_data = _section(raw, "sampling")
    sampling_data["elo_bands"] = tuple(sampling_data.get("elo_bands", ()))
    player_sampling_data = _section(raw, "player_sampling")
    if "root" in player_sampling_data:
        player_sampling_data["root"] = (root / player_sampling_data["root"]).resolve()
    filters_data = _section(raw, "filters")
    if "analysis_time_control_groups" in filters_data:
        filters_data["analysis_time_control_groups"] = tuple(
            filters_data["analysis_time_control_groups"]
        )
    configured_stockfish_path = stockfish_path or raw.get("stockfish_config")
    resolved_stockfish_path: Path | None = None
    if configured_stockfish_path is not None:
        candidate = Path(configured_stockfish_path)
        resolved_stockfish_path = (
            candidate.resolve() if stockfish_path else (root / candidate).resolve()
        )
        stockfish_raw = _load_yaml_mapping(resolved_stockfish_path)
        stockfish_data = _section(stockfish_raw, "stockfish")
    else:
        # Backward compatibility for configurations that still embed this section.
        stockfish_data = _section(raw, "stockfish")
    if "executable" in stockfish_data:
        executable = Path(stockfish_data["executable"])
        stockfish_data["executable"] = (
            executable
            if executable.parent == Path(".")
            else (executable if executable.is_absolute() else (root / executable).resolve())
        )
    return ResearchConfig(
        source=SourceConfig(**source_data),
        paths=paths,
        sampling=SamplingConfig(**sampling_data),
        player_sampling=PlayerSamplingConfig(**player_sampling_data),
        filters=FilterConfig(**filters_data),
        output=OutputConfig(**_section(raw, "output")),
        privacy=PrivacyConfig(**_section(raw, "privacy")),
        stockfish=StockfishConfig(**stockfish_data),
        config_path=config_path,
        stockfish_config_path=resolved_stockfish_path,
    )
