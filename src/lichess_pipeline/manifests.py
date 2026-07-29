"""Run manifests and month-level resumability checkpoints."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
import subprocess
import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def git_commit() -> str | None:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True, stderr=subprocess.DEVNULL
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def dependency_versions() -> dict[str, str]:
    names = ("httpx", "pyarrow", "python-chess", "PyYAML", "zstandard")
    versions: dict[str, str] = {}
    for name in names:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = "not-installed"
    return versions


def configuration_hash(path: Path | None) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path else None


@dataclass
class RunManifest:
    run_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    timestamp_utc: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    git_commit: str | None = field(default_factory=git_commit)
    configuration_hash: str | None = None
    code_version: str = "0.1.0"
    python_version: str = field(default_factory=platform.python_version)
    dependency_versions: dict[str, str] = field(default_factory=dependency_versions)
    random_seed: int = 0
    inputs: list[dict[str, Any]] = field(default_factory=list)
    counters: dict[str, int] = field(default_factory=dict)
    breakdowns: dict[str, dict[str, int]] = field(default_factory=dict)
    output_files: list[str] = field(default_factory=list)
    output_row_counts: dict[str, int] = field(default_factory=dict)
    completed_months: list[str] = field(default_factory=list)
    stage_metrics: list[dict[str, Any]] = field(default_factory=list)
    elapsed_seconds: float = 0.0
    _started: float = field(default_factory=time.monotonic, repr=False)

    def finish(self) -> None:
        self.elapsed_seconds = time.monotonic() - self._started

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        data.pop("_started", None)
        path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")


def load_manifest(path: Path) -> RunManifest:
    data = json.loads(path.read_text(encoding="utf-8"))
    allowed = {key for key in RunManifest.__dataclass_fields__ if key != "_started"}
    return RunManifest(**{key: value for key, value in data.items() if key in allowed})
