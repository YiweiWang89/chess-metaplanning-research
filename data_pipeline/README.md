# Data Cleaning and Stockfish Evaluation Pipeline

This folder contains the reproducible data-preparation scripts for the chess
meta-planning project. The large raw and processed data files are kept locally
and are intentionally excluded from GitHub.

## Pipeline Overview

1. `build_clean_lichess_sample.py`
   - Reads large Lichess monthly `.pgn.zst` files.
   - Filters to rated blitz games with normal termination.
   - Builds the clean move-level behavioral dataset.
   - Computes move-level variables such as decision time, Elo, game phase,
     `fen_before`, legal move count, and clock information.

2. `sample_engine_positions.py`
   - Draws a balanced sample of positions from the clean behavioral dataset.
   - This creates the smaller engine-evaluation sample used for Stockfish,
     because running Stockfish on the full move-level dataset is computationally
     expensive.

3. `evaluate_stockfish_sample.py`
   - Calls the local Stockfish engine on each sampled position.
   - Constructs Stockfish-based variables including best-move match,
     centipawn loss, evaluation gap, and value of computation (VOC).

4. `filter_analysis_sample.py`
   - Provides additional filtering utilities for analysis-ready samples.

5. `build_lichess_move_dataset.py`
   - Earlier pilot script for building a smaller Lichess move-level dataset.

## Documentation

Detailed data notes are stored in `docs/data_pipeline/`:

- `lichess_2026_clean_dataset_summary.md`
- `stockfish_engine_sample_summary.md`
- `lichess_data_plan.md`

## Data Policy

The repository tracks code and documentation only. Raw Lichess files, cleaned
CSV files, compressed datasets, and Stockfish binaries are not committed because
they are large local artifacts.
