#!/usr/bin/env python3
"""Create a deterministic move-level sample for Stockfish evaluation."""

from __future__ import annotations

import argparse
import gzip
import hashlib
from pathlib import Path

import pandas as pd


DEFAULT_MONTH_ROWS = {
    "2026-01": 2_676_947,
    "2026-03": 2_700_219,
    "2026-06": 2_709_211,
}


def stable_unit_interval(value: str) -> float:
    digest = hashlib.blake2b(value.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big") / 2**64


def open_output(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".gz":
        return gzip.open(path, "wt", newline="", encoding="utf-8")
    return path.open("w", newline="", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--target-per-month", type=int, default=30_000)
    parser.add_argument("--chunksize", type=int, default=250_000)
    args = parser.parse_args()

    thresholds = {
        month: min(1.0, args.target_per_month / rows)
        for month, rows in DEFAULT_MONTH_ROWS.items()
    }
    written = 0
    counts = {month: 0 for month in DEFAULT_MONTH_ROWS}
    header = True

    with open_output(args.output) as out:
        for chunk in pd.read_csv(args.input, chunksize=args.chunksize):
            keys = (
                chunk["sample_month"].astype(str)
                + "|"
                + chunk["game_id"].astype(str)
                + "|"
                + chunk["ply"].astype(str)
            )
            keep = []
            for month, key in zip(chunk["sample_month"].astype(str), keys):
                threshold = thresholds.get(month, 0.0)
                keep.append(stable_unit_interval(key) < threshold)
            sampled = chunk.loc[keep]
            if sampled.empty:
                continue
            sampled.to_csv(out, index=False, header=header)
            header = False
            written += len(sampled)
            for month, count in sampled["sample_month"].value_counts().items():
                counts[str(month)] = counts.get(str(month), 0) + int(count)

    print(f"Wrote {written:,} sampled rows to {args.output}")
    for month in sorted(counts):
        print(f"{month}: {counts[month]:,}")


if __name__ == "__main__":
    main()
