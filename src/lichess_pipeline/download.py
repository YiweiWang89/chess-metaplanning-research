"""Official monthly database URL planning and explicit streaming downloads."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from pathlib import Path

import httpx

from lichess_pipeline.config import ResearchConfig, validate_month

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class SourceArtifact:
    month: str
    filename: str
    url: str
    torrent_url: str
    local_path: Path
    compressed_size: int | None = None
    expected_games: int | None = None
    expected_sha256: str | None = None

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["local_path"] = str(self.local_path)
        return data


def monthly_filename(month: str) -> str:
    validate_month(month)
    return f"lichess_db_standard_rated_{month}.pgn.zst"


def artifact_for_month(cfg: ResearchConfig, month: str) -> SourceArtifact:
    filename = monthly_filename(month)
    base = cfg.source.base_url.rstrip("/")
    metadata = cfg.source.monthly_metadata.get(month, {})
    compressed_size = metadata.get("compressed_size")
    expected_games = metadata.get("expected_games")
    expected_sha256 = metadata.get("expected_sha256")
    return SourceArtifact(
        month=month,
        filename=filename,
        url=f"{base}/{filename}",
        torrent_url=f"{base}/{filename}.torrent",
        local_path=cfg.paths.raw / filename,
        compressed_size=int(compressed_size) if compressed_size is not None else None,
        expected_games=int(expected_games) if expected_games is not None else None,
        expected_sha256=str(expected_sha256) if expected_sha256 is not None else None,
    )


def plan_artifacts(
    cfg: ResearchConfig, months: tuple[str, ...] | None = None
) -> list[SourceArtifact]:
    return [artifact_for_month(cfg, month) for month in (months or cfg.source.months)]


def fetch_remote_metadata(cfg: ResearchConfig, artifact: SourceArtifact) -> SourceArtifact:
    """Fetch optional HTTP size plus checksum metadata without downloading the PGN."""
    from dataclasses import replace

    from lichess_pipeline.checksums import parse_sha256sums

    timeout = cfg.source.request_timeout_seconds
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        head = client.head(artifact.url)
        head.raise_for_status()
        size_header = head.headers.get("content-length")
        sums = client.get(f"{cfg.source.base_url.rstrip('/')}/sha256sums.txt")
        sums.raise_for_status()
    expected = parse_sha256sums(sums.text).get(artifact.filename)
    return replace(
        artifact,
        compressed_size=int(size_header) if size_header and size_header.isdigit() else None,
        expected_sha256=expected,
    )


def download_https(
    artifact: SourceArtifact,
    *,
    timeout_seconds: int,
    dry_run: bool = False,
    chunk_bytes: int = 8 * 1024 * 1024,
) -> Path:
    """Stream to a partial file and atomically rename after success."""
    if dry_run:
        LOGGER.info("DRY RUN: would download %s to %s", artifact.url, artifact.local_path)
        return artifact.local_path
    artifact.local_path.parent.mkdir(parents=True, exist_ok=True)
    partial = artifact.local_path.with_suffix(artifact.local_path.suffix + ".part")
    with httpx.stream(
        "GET", artifact.url, timeout=timeout_seconds, follow_redirects=True
    ) as response:
        response.raise_for_status()
        with partial.open("wb") as output:
            for chunk in response.iter_bytes(chunk_bytes):
                output.write(chunk)
    partial.replace(artifact.local_path)
    return artifact.local_path


def download_artifact(cfg: ResearchConfig, artifact: SourceArtifact, *, dry_run: bool) -> Path:
    if cfg.source.download_backend == "torrent":
        if dry_run:
            LOGGER.info("DRY RUN: torrent URL %s", artifact.torrent_url)
            return artifact.local_path
        raise RuntimeError(
            "Torrent execution is intentionally adapter-only; download the .torrent with your "
            "approved client, then run verify."
        )
    return download_https(
        artifact, timeout_seconds=cfg.source.request_timeout_seconds, dry_run=dry_run
    )
