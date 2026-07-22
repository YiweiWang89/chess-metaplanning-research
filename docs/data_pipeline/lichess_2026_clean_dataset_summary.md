# Clean Lichess 2026 Move-Level Dataset

## Purpose

This dataset is the cleaned behavioral data layer for the paper
*Decision Time, Move Quality, and Meta-Planning in Online Chess*. It is designed
to support the first stage of analysis: decision time, clock pressure, Elo,
position structure, and game context at the move level. Stockfish-based move
quality, position difficulty, and VOC measures can be appended in the next
stage using `fen_before` and `uci`.

## Raw Data Sources

The raw data come from the official Lichess standard rated game database:

- `/Users/yiweiwang/Desktop/Research Paper/Dataset/lichess_db_standard_rated_2026-01.pgn.zst`
- `/Users/yiweiwang/Desktop/Research Paper/Dataset/lichess_db_standard_rated_2026-03.pgn.zst`
- `/Users/yiweiwang/Desktop/Research Paper/Dataset/lichess_db_standard_rated_2026-06.pgn.zst`

These files contain PGN game records with Elo ratings, time controls, full move
notation, and `%clk` clock comments.

## Main Output

Clean compressed CSV:

`data/processed/lichess_2026_01_03_06_blitz_normal_clean_moves.csv.gz`

Preview file:

`data/processed/lichess_2026_01_03_06_blitz_normal_clean_moves_preview_1000.csv`

Construction script:

`scripts/build_clean_lichess_sample.py`

## Sample Definition

The current main sample uses:

- Months: January, March, and June 2026
- Game type: `Rated Blitz game`
- Termination: `Normal`
- Target: 50,000 eligible games per month before move-level filtering
- Total eligible games parsed: 150,000
- Move-level filters:
  - remove first 10 plies to reduce opening-memory effects
  - require non-missing player and opponent Elo
  - require valid clock-derived decision time
  - remove negative decision times
  - remove decision times above 300 seconds
  - remove positions with only one legal move

## Final Dataset Size

- Clean move-level rows: 8,086,377
- Games with at least one retained move: 148,751
- Unique players: about 92,701
- Columns: 37

Rows by month:

- 2026-01: 2,676,947 move rows; 49,574 games retained after move filters
- 2026-03: 2,700,219 move rows; 49,583 games retained after move filters
- 2026-06: 2,709,211 move rows; 49,594 games retained after move filters

Rows by game phase:

- Opening/post-opening: 1,466,326
- Middlegame: 4,560,888
- Endgame: 2,059,163

Most common time controls:

- `180+0`: 3,101,219 rows
- `300+0`: 2,304,765 rows
- `180+2`: 1,651,991 rows
- `300+3`: 947,210 rows

## Quality Checks

Missing rates in the final dataset:

- `player_elo`: 0%
- `opponent_elo`: 0%
- `decision_time_seconds`: 0%
- `fen_before`: 0%
- `legal_moves_count`: 0%
- `clock_after_seconds`: 0%

Decision-time checks:

- Negative decision-time rows: 0
- Rows above 300 seconds: 0
- Premove-like rows flagged but retained: 431,476

Approximate decision-time distribution from deterministic chunk sampling:

- Mean: 5.07 seconds
- Median: 3 seconds
- 75th percentile: 6 seconds
- 90th percentile: 12 seconds
- 95th percentile: 16 seconds
- 99th percentile: 31 seconds

Approximate Elo distribution from deterministic chunk sampling:

- Mean: 1,638
- Median: 1,655
- 25th percentile: 1,386
- 75th percentile: 1,896
- 90th percentile: 2,095
- 95th percentile: 2,212
- 99th percentile: 2,444

## Field Dictionary

- `sample_month`: month of the raw Lichess file
- `game_id`: Lichess game id
- `site`: Lichess game URL
- `utc_date`, `utc_time`: game start time
- `event`: Lichess event type
- `result`: game result
- `termination`: game termination type
- `time_control`: PGN time control, such as `180+0`
- `base_seconds`: initial time on each player's clock
- `increment_seconds`: time added after each move
- `white`, `black`: player names
- `white_elo`, `black_elo`: ratings at game time
- `ply`: half-move number
- `move_number`: full move number
- `game_phase`: opening, middlegame, or endgame based on move number
- `color`: player color for this move
- `player`, `opponent`: active player and opponent
- `player_elo`, `opponent_elo`: active player and opponent ratings
- `elo_diff`: active player Elo minus opponent Elo
- `fen_before`: board position before the move
- `legal_moves_count`: number of legal moves before the move
- `is_check`: whether the player was in check before moving
- `san`: SAN move notation
- `uci`: UCI move notation
- `clock_after_seconds`: active player's remaining clock after the move
- `prior_clock_seconds`: active player's clock after their previous move
- `decision_time_seconds`: estimated time spent on this move
- `log_decision_time`: log(1 + decision time)
- `premove_like`: whether decision time is 0.5 seconds or less
- `eval_after_from_pgn`: engine evaluation if present in PGN comments
- `opening`: PGN opening name
- `eco`: ECO opening code

## Next Required Layer

This dataset is ready for the engine-evaluation stage. The next script should
append:

- Stockfish best move
- best-move match
- centipawn loss
- blunder indicator
- current position evaluation
- evaluation gap between best and second-best move
- low-depth and high-depth evaluations for VOC

These variables should be computed from `fen_before` and compared with `uci`.
