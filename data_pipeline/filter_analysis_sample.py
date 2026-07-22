#!/usr/bin/env python3
"""Apply first-pass filters to the Lichess move-level pilot dataset."""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--min-ply", type=int, default=11)
    parser.add_argument("--min-decision-time", type=float, default=0.0)
    parser.add_argument("--max-decision-time", type=float, default=300.0)
    args = parser.parse_args()

    df = pd.read_csv(args.input)
    original_rows = len(df)

    filtered = df.copy()
    filtered = filtered[filtered["decision_time_seconds"].notna()]
    filtered = filtered[filtered["player_elo"].notna() & filtered["opponent_elo"].notna()]
    filtered = filtered[filtered["ply"] >= args.min_ply]
    filtered = filtered[filtered["legal_moves_count"] > 1]
    filtered = filtered[filtered["decision_time_seconds"] >= args.min_decision_time]
    filtered = filtered[filtered["decision_time_seconds"] <= args.max_decision_time]
    filtered = filtered[~filtered["event"].str.contains("Correspondence", na=False)]

    args.output.parent.mkdir(parents=True, exist_ok=True)
    filtered.to_csv(args.output, index=False)

    print(f"Input rows: {original_rows:,}")
    print(f"Output rows: {len(filtered):,}")
    print(f"Games retained: {filtered['game_id'].nunique():,}")
    print(f"Output: {args.output}")


if __name__ == "__main__":
    main()
