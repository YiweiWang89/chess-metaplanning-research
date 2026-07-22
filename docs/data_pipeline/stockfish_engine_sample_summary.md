# Stockfish Engine Evaluation Sample

## Purpose

This file documents the first engine-evaluated analysis sample for the paper.
It adds Stockfish-based move quality, evaluation gap, and value-of-computation
variables to a balanced sample drawn from the cleaned 2026 Lichess move-level
dataset.

## Input Data

Behavioral clean dataset:

`data/processed/lichess_2026_01_03_06_blitz_normal_clean_moves.csv.gz`

Balanced engine-position sample:

`data/interim/lichess_2026_01_03_06_engine_positions_sample.csv.gz`

Engine-evaluated output:

`data/processed/lichess_2026_01_03_06_stockfish_d1_d8_engine_sample.csv.gz`

Preview:

`data/processed/lichess_2026_01_03_06_stockfish_d1_d8_engine_sample_preview_1000.csv`

Scripts:

- `scripts/sample_engine_positions.py`
- `scripts/evaluate_stockfish_sample.py`

Stockfish binary:

`tools/stockfish/stockfish`

## Sample Size

The engine sample contains 90,123 move-level observations:

- 2026-01: 29,853 rows
- 2026-03: 30,053 rows
- 2026-06: 30,217 rows

All rows were evaluated successfully:

- Engine errors: 0
- Missing `sf_high_best_move`: 0
- Missing `sf_centipawn_loss`: 0
- Missing `sf_voc_cp`: 0

## Stockfish Settings

The first engine layer uses:

- Stockfish version: 18
- Low computation budget: depth 1
- High computation budget: depth 8
- Threads: 1
- Hash: 64 MB
- MultiPV: 2 for the high-depth evaluation

This setting is intended as a tractable first-pass approximation. For a more
computationally intensive robustness check, the same scripts can be rerun with
high depth 10 or 12.

## Added Engine Variables

- `sf_low_depth`: low-budget Stockfish depth
- `sf_high_depth`: high-budget Stockfish depth
- `sf_low_best_move`: best move at low depth
- `sf_low_score_cp`: low-depth score from the active player's perspective
- `sf_high_best_move`: best move at high depth
- `sf_high_score_cp`: high-depth score from the active player's perspective
- `sf_second_best_move`: second-best move from high-depth MultiPV
- `sf_second_score_cp`: high-depth score of the second-best move
- `sf_eval_gap_cp`: best score minus second-best score
- `sf_eval_gap_cp_capped`: `sf_eval_gap_cp` capped to [-1000, 1000]
- `sf_played_score_cp`: high-depth evaluation of the player's actual move
- `sf_centipawn_loss`: high-depth best score minus played move score
- `sf_centipawn_loss_capped`: centipawn loss capped to [-1000, 1000]
- `sf_best_move_match`: whether the player's move equals the high-depth best move
- `sf_low_move_high_score_cp`: high-depth value of the low-depth best move
- `sf_voc_cp`: high-depth best score minus high-depth value of the low-depth best move
- `sf_voc_cp_capped`: `sf_voc_cp` capped to [-1000, 1000]
- `sf_error`: engine or parsing error, empty when successful

## Summary Checks

Best-move match rate:

- Mean `sf_best_move_match`: 0.359

Key distributions:

- Mean decision time: 5.08 seconds
- Median decision time: 3 seconds
- Mean player Elo: 1,637
- Median player Elo: 1,654
- Mean capped centipawn loss: 79.39
- Median capped centipawn loss: 33
- Mean capped evaluation gap: 78.02
- Median capped evaluation gap: 27
- Mean capped VOC: 57.84
- Median capped VOC: 23

VOC bins using capped values:

- 0 cp: 23,889 rows
- 1-10 cp: 10,562 rows
- 11-50 cp: 27,527 rows
- 51-100 cp: 14,987 rows
- 101-250 cp: 9,998 rows
- 251-1000 cp: 3,160 rows

## Interpretation Notes

`sf_centipawn_loss_capped` is the preferred move-quality measure for the first
models because raw centipawn loss can be extremely large in mating positions.

`sf_voc_cp_capped` is the preferred first-pass VOC variable. It approximates the
value of deeper computation by comparing the high-depth value of the high-depth
best move with the high-depth value of the low-depth best move.

The sample is large enough for the first set of regressions and figures, but it
is still a sampled engine layer. If the final paper needs stronger robustness,
the next computational step is to rerun the same pipeline on a larger sample or
with high depth 10/12.
