# Lichess Data Collection Plan

## Data Sources

The main source is the official Lichess open database:

- Standard rated games: `https://database.lichess.org/standard/`
- Stockfish evaluation database: `https://database.lichess.org/lichess_db_eval.jsonl.zst`

Lichess releases monthly PGN files under the CC0 license. The standard rated
game files contain player ratings, time controls, moves, and clock comments.
The Lichess documentation notes that `%clk` clock comments are available from
April 2017 onward, so the decision-time analysis should use files from
`2017-04` or later.

## Current Pilot Data

For the first implementation pass, I used a partial download of:

`lichess_db_standard_rated_2017-04.pgn.zst`

The pilot file is saved as:

`data/raw/lichess/lichess_db_standard_rated_2017-04.partial80MB.pgn.zst`

The first parsing pass used 1,000 games and produced:

`data/interim/lichess_2017-04_pilot_1000_moves.csv`

This file contains 68,528 move-level rows. Each row is one move and includes:

- game id and Lichess URL
- player names and Elo ratings
- time control, base time, and increment
- ply and move number
- player color
- FEN before the move
- SAN and UCI move notation
- number of legal moves before the move
- check indicator before the move
- clock after the move
- estimated decision time in seconds

After first-pass filters, the clean pilot sample is:

`data/processed/lichess_2017-04_pilot_1000_clean_moves.csv`

This clean pilot contains 57,834 move-level rows from 971 games.

## First-Pass Filters

The current clean sample applies these filters:

- keep moves with non-missing decision time
- keep moves with non-missing player and opponent Elo
- exclude the first 10 plies to reduce opening-memory effects
- exclude positions with only one legal move
- exclude negative decision-time values
- exclude extremely long decision times above 300 seconds
- exclude correspondence games if present

These filters are provisional and should be adjusted after discussing the
final sample definition.

## Next Data Steps

1. Expand the sample beyond the first 1,000 pilot games.
2. Decide whether to use blitz only, rapid only, or multiple time controls.
3. Add Stockfish analysis for move quality:
   - best-move match
   - centipawn loss
   - blunder indicator
4. Construct position difficulty measures:
   - number of legal moves
   - evaluation gap between the best and second-best move
   - current position evaluation
   - check/capture/tactical indicators
5. Construct value of computation:
   - compare low-budget and high-budget Stockfish evaluations
   - define high-VOC positions as positions where deeper search materially
     changes the best move or improves evaluation
6. Estimate player-level meta-planning ability:
   - measure each player's sensitivity of decision time to VOC
   - relate this measure to Elo, move quality, and blunder rate
