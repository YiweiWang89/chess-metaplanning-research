"""Bounded-memory text streams for plain and Zstandard-compressed PGN."""

from __future__ import annotations

import contextlib
import io
from collections.abc import Iterator
from pathlib import Path
from typing import TextIO

import zstandard


@contextlib.contextmanager
def open_pgn_text(path: Path) -> Iterator[TextIO]:
    """Open a PGN without materializing decompressed data on disk."""
    if path.suffix != ".zst":
        with path.open("r", encoding="utf-8", errors="replace", newline="") as stream:
            yield stream
        return
    with path.open("rb") as compressed:
        decompressor = zstandard.ZstdDecompressor()
        with (
            decompressor.stream_reader(compressed) as reader,
            io.TextIOWrapper(reader, encoding="utf-8", errors="replace", newline="") as text,
        ):
            yield text


def stream_position(stream: TextIO) -> int | None:
    try:
        return stream.tell()
    except (OSError, io.UnsupportedOperation):
        return None
