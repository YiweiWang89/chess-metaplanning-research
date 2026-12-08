# Player-centered sampling

This optional workflow supports repeated-account analyses without replacing the original
game-centered sample. Its target population is **registered Lichess accounts with at
least a configured number of eligible games in the six-month study window**.

## Why it uses two passes

The monthly archives contain roughly 550 million games. Constructing chess boards and
move-level timing records for every game would be wasteful. The first pass therefore
streams every game and applies only the study's game-level rules:

- rated game;
- Standard chess;
- Blitz, Rapid, or Classical research classification;
- minimum completed plies;
- configured clock-coverage threshold;
- completed result and accepted termination;
- both ratings present; and
- two registered account names.

The census counts move-number and `[%clk]` markers directly from the official
one-mainline PGN format. It does not calculate legal moves, FENs, decision times, or
Stockfish values. Account matching is case-insensitive because Lichess usernames are
case-insensitive.

Players meeting the minimum eligible-game count are assigned a deterministic SHA-256
random rank. The first configured number of accounts is a uniform, reproducible sample
without replacement. The second pass scans the archives again but constructs full chess
games only when White or Black is sampled.

## Commands

The defaults in `config/research.yaml` are 50 eligible games and 5,000 sampled accounts.
Run the census:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline player-sample census
```

Overrides are explicit:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline player-sample census `
  --min-games 50 --target-players 5000
```

After inspecting the census manifest and selected-player table, perform the selective
full clean:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline player-sample clean
```

Neither command downloads data, changes the original `data/processed` sample, nor runs
Stockfish.

## Outputs

```text
data/player_sampling/
├── census/
│   ├── census-manifest.json
│   ├── player-census.sqlite
│   ├── player_counts.parquet
│   └── selected_players.parquet
└── processed/
    ├── games_flagged/
    ├── games_analysis/
    ├── moves_flagged/
    ├── moves_analysis/
    ├── moves_model/
    ├── validated_player_counts.parquet
    ├── schemas.json
    └── player-clean-manifest.json
```

`player_counts.parquet` is the auditable account census. `selected_players.parquet`
freezes the random sample and its rank. The processed move tables retain only decisions
made by sampled accounts; opponent moves are not silently added to the modeling sample.
Games remain whole game-level records.

The clean pass independently requires every sampled account to retain the configured
minimum number of fully validated games. If lightweight screening and full parsing
disagree enough to put an account below the threshold, publication stops and leaves the
staging output for diagnosis. This prevents a nominal 50-game rule from quietly becoming
a smaller usable-game rule.

## Interpretation and limitations

The unit is a Lichess account, not a verified human identity. Bots and alternate accounts
require separate handling. Requiring 50 games also changes the estimand: conclusions
describe active, repeatedly observed accounts rather than all Lichess players.

Sampling metadata records the account-selection probability. Because moves are clustered
within games and accounts, later statistical models should use multilevel methods or
appropriate clustered uncertainty estimates. Stockfish should be run only after the
player-clean output size and time-control coverage have been reviewed.
