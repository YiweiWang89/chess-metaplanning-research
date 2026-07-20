"""SHA-256 sum parsing and streaming verification."""

from __future__ import annotations

import hashlib
from pathlib import Path


def parse_sha256sums(text: str) -> dict[str, str]:
    checksums: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(maxsplit=1)
        if len(parts) != 2 or len(parts[0]) != 64:
            continue
        checksums[parts[1].lstrip("*./")] = parts[0].lower()
    return checksums


def sha256_file(path: Path, chunk_bytes: int = 8 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(chunk_bytes):
            digest.update(chunk)
    return digest.hexdigest()


def verify_sha256(path: Path, expected: str) -> tuple[bool, str]:
    observed = sha256_file(path)
    return observed.lower() == expected.lower(), observed
