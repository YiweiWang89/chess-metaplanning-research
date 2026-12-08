# Deferred player-level and clustered analysis

## Status and scope

Player-level clustering and hierarchical player-effect models are intentionally
deferred. The current pipeline cleans games and moves and performs Stockfish analysis
at the move level; it does not estimate player effects, cluster-robust standard errors,
player-specific slopes, or meta-planning scores.

The cleaning contract nevertheless preserves the identifiers and context required to
add those analyses later without downloading and cleaning the six source months again.

## Why retain player linkage now

Moves by the same player and moves within the same game are not statistically
independent. A future analysis may therefore need to distinguish:

- the population-average association between time allocation and move quality;
- within-player changes in quality as time use, available clock, VOC, and time control
  change;
- between-player variation in selective time allocation;
- game-level sequential effects of earlier time expenditure; and
- uncertainty clustered by game and, for registered accounts, by player.

Preserving linkage does not commit the study to one of these models. It prevents an
irreversible loss of information during cleaning.

## Fields retained by cleaning

The game layers retain one row per sampled game with:

- `game_id`;
- `white` and `black` identifiers;
- `white_identity_status` and `black_identity_status`;
- White and Black Elo and rating changes;
- UTC date and time;
- exact and grouped time control;
- result, termination, opening, total plies, and sampling metadata.

The move layers retain one row per decision with:

- `game_id + ply`, the unique move and Stockfish merge key;
- `move_number` and mover color;
- mover and opponent identifiers;
- mover and opponent identity status and Elo;
- UTC date and time;
- exact time control, base, increment, and research group;
- result;
- clock, decision-time, board-position, filtering, and sampling fields.

The narrow `moves_model` layer keeps this core identity and context alongside the
behavioral variables. `moves_model_enriched` inherits those fields when Stockfish rows
are joined, so engine output remains move-level while future models can group rows by
game or player.

## Identity rules

`registered` means the PGN supplies a name that can potentially link the account across
games. `anonymous` and `missing` identities are not valid cross-game player keys and
must never be treated as one shared person. They may remain in move- and game-level
analyses when otherwise eligible.

The `player` and `opponent` fields contain either the PGN names or deterministic salted
hashes, depending on `privacy.hash_usernames`. Before production cleaning, the research
team should choose the privacy mode. For pseudonymous linkage:

1. set `privacy.hash_usernames: true`;
2. set the environment variable named by `privacy.salt_environment_variable`;
3. use the same private salt for every month and rerun; and
4. never commit, publish, or place the salt beside the datasets.

Changing the salt between months destroys cross-month linkage. Publishing raw usernames
is not required for the statistical analysis.

## Future derived tables

Player modeling should be implemented later as derived outputs, not mixed into cleaning
or Stockfish evaluation:

- `player_games`: one row per player-side per game, containing aggregate clock use,
  early/late allocation, outcome, and move-quality summaries;
- `players_analysis`: one row per registered pseudonymous player with observed game,
  move, month, time-control, and rating coverage; and
- model-result tables containing player effects, slopes, uncertainty, and held-out
  validation results.

Model-derived player scores must not be written back into the immutable behavioral or
engine source layers.

## Future analysis safeguards

Before estimating player-specific effects, report the number of unique registered
players and the distributions of games, moves, months, and time controls per player.
Many players will have only one observed game. Those rows still inform population
models, but they cannot support reliable individualized conclusions.

Recommended future checks include:

- game-clustered uncertainty for move-level models;
- player and game two-way clustering when supported by the estimator;
- partial pooling for player-specific intercepts and slopes;
- separate population, average-game, and average-player estimands;
- held-out games for validating any meta-planning score; and
- explicit acknowledgement that observational time use does not by itself identify a
  causal effect of giving a player additional time.

No minimum-games threshold, clustering estimator, random-effects structure, or
player-level hypothesis test is currently implemented. Those decisions should be made
and documented before the player-level analysis begins.
