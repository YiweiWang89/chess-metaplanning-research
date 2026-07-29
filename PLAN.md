Build a production-quality Python data acquisition and cleaning pipeline for our online-chess decision-making research project.

## Execution safety

Pipeline stages must run only through explicit CLI commands. Code changes and tests
must not trigger monthly downloads, production cleaning, or Stockfish evaluation.
The active study months are August, October, and December 2025 plus January, March,
and June 2026. Per-game Lichess API retrieval is not used.

The one-command workflow is:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline run
```

It uses `config/research.yaml` for acquisition/cleaning and the referenced
`config/stockfish.yaml` for engine settings. Stockfish remains a distinct stage even
when orchestrated by `run`.

## Research objective

We are studying how players allocate limited thinking time and whether decision time predicts move quality.

The expanded project examines whether these relationships vary according to:

* time-control category;
* base clock time;
* increment;
* remaining clock time;
* player Elo;
* opponent Elo;
* game phase;
* position characteristics;
* and, in a later stage, Stockfish-derived move quality and value of computation.

The immediate goal is to create a clean behavioral move-level dataset containing multiple time controls rather than only Blitz games.

## Official data source

Use the standard rated game database at:

https://database.lichess.org/

The eventual source directory is:

https://database.lichess.org/standard/

Prepare the pipeline for these exact files:

* `lichess_db_standard_rated_2025-08.pgn.zst`
* `lichess_db_standard_rated_2025-10.pgn.zst`
* `lichess_db_standard_rated_2025-12.pgn.zst`
* `lichess_db_standard_rated_2026-01.pgn.zst`
* `lichess_db_standard_rated_2026-03.pgn.zst`
* `lichess_db_standard_rated_2026-06.pgn.zst`

The pipeline must derive the URLs programmatically from the year and month
configuration rather than hard-coding unrelated URLs.

Also support the corresponding:

* `.torrent` files;
* official `sha256sums.txt` file;
* and monthly metadata, including compressed file size and expected game count when available.

Default to direct HTTPS download, but make the download backend configurable so torrents can be used later.

## Scale requirements

These monthly files are extremely large. The program must never:

* load an entire `.pgn.zst` file into memory;
* fully decompress a monthly file onto disk unless explicitly requested;
* construct a giant in-memory list of games or moves;
* or rely on pandas to parse the raw PGN stream.

Use streaming Zstandard decompression and incremental PGN parsing.

Process one game at a time and write cleaned records incrementally.

Use libraries such as:

* Python 3.12 or newer;
* `zstandard`;
* `python-chess`;
* `pyarrow`;
* `pydantic` or dataclasses;
* `httpx` or `requests`;
* `pytest`;
* and the standard logging module.

Use pandas only for small summaries or tests, not for the raw ingestion path.

## Required project structure

Create a clean package resembling:

```text
lichess-research-pipeline/
├── pyproject.toml
├── README.md
├── config/
│   └── research.yaml
├── src/
│   └── lichess_pipeline/
│       ├── __init__.py
│       ├── cli.py
│       ├── config.py
│       ├── download.py
│       ├── checksums.py
│       ├── stream.py
│       ├── pgn_parser.py
│       ├── time_controls.py
│       ├── clock.py
│       ├── filters.py
│       ├── sampling.py
│       ├── schemas.py
│       ├── writer.py
│       ├── quality_checks.py
│       └── manifests.py
├── tests/
│   ├── fixtures/
│   ├── test_clock.py
│   ├── test_time_controls.py
│   ├── test_parser.py
│   ├── test_sampling.py
│   └── test_quality_checks.py
└── data/
    ├── raw/
    ├── interim/
    ├── processed/
    ├── manifests/
    └── logs/
```

You may improve this structure when justified, but keep components modular.

## Command-line interface

Create a CLI with commands similar to:

```bash
python -m lichess_pipeline plan
python -m lichess_pipeline download --months 2025-08 2025-10 2025-12 2026-01 2026-03 2026-06
python -m lichess_pipeline verify
python -m lichess_pipeline inspect --input tests/fixtures/sample.pgn
python -m lichess_pipeline clean --months 2025-08 2025-10 2025-12 2026-01 2026-03 2026-06
python -m lichess_pipeline summarize
python -m lichess_pipeline validate
```

The default behavior must be safe:

* `plan` performs no downloads.
* `download` requires an explicit command.
* `clean` must fail clearly when the source files are absent.
* Add `--dry-run`.
* Add `--max-games` for development testing.
* Add `--resume`.
* Add configurable log levels.
* Add deterministic random seeds.

Do not execute the `download` command during this task.

## Configuration

Put research settings in a YAML or TOML configuration file.

It should include:

```yaml
source:
  base_url: "https://database.lichess.org/standard"
  months:
    - "2025-08"
    - "2025-10"
    - "2025-12"
    - "2026-01"
    - "2026-03"
    - "2026-06"
  download_backend: "https"
  verify_sha256: true

sampling:
  strategy: "stratified_reservoir"
  random_seed: 20260719
  target_games_per_month: null
  target_games_per_time_control: null

filters:
  standard_chess_only: true
  rated_only: true
  require_clock_data: true
  allow_correspondence: false
  allow_unknown_time_control: false
  minimum_completed_plies: 30
  exclude_first_player_moves: 15
  exclude_one_legal_move_positions: true
  remove_premove_like_moves: true
  premove_threshold_seconds: 0.10
  exclude_abnormal_clock_records: true
```

Make all thresholds configurable rather than burying them in code.

Do not assume these defaults are final scientific decisions. Clearly label them as preliminary defaults.

## Time controls

The pipeline must retain both the original time-control string and derived fields.

Parse controls such as:

* `60+0`
* `180+0`
* `180+2`
* `300+0`
* `300+3`
* `600+0`
* `600+5`
* `900+10`
* `1800+0`

Create at least:

* `time_control_raw`
* `base_seconds`
* `increment_seconds`
* `estimated_duration_seconds`
* `speed_category_lichess`
* `analysis_time_control_group`
* `has_increment`

Use the Lichess speed estimate:

```text
estimated duration = base seconds + 40 × increment seconds
```

Create a documented function for classifying games into Lichess speed categories, but do not silently assume that these categories are ideal for the paper.

Also create a separate research grouping that can initially include:

* Bullet
* Blitz
* Rapid
* Classical
* Correspondence
* Unknown

Retain the exact raw control so categories can be changed later without reparsing the PGN files.

Do not combine base time and increment into one number and discard the original components.

## PGN parsing

Parse one game at a time.

Retain relevant PGN headers, including where available:

* Event
* Site
* Date
* UTCDate
* UTCTime
* Round
* White
* Black
* Result
* WhiteElo
* BlackElo
* WhiteRatingDiff
* BlackRatingDiff
* ECO
* Opening
* TimeControl
* Termination
* Variant

Parse embedded clock annotations such as:

```text
[%clk 0:02:57]
```

Clock comments are essential. Games without sufficient clock information should be counted and excluded from the main decision-time dataset, but their exclusion should be documented.

Handle malformed games without terminating the entire monthly job.

Log parse failures with:

* month;
* byte or stream position where possible;
* game identifier;
* reason;
* and a limited sanitized excerpt.

Do not store full malformed games in logs by default.

## Game-level output

Create a game-level Parquet dataset with one row per retained game.

Include at least:

* `sample_month`
* `game_id`
* `site`
* `utc_date`
* `utc_time`
* `event`
* `rated`
* `variant`
* `result`
* `termination`
* `opening`
* `eco`
* `time_control_raw`
* `base_seconds`
* `increment_seconds`
* `estimated_duration_seconds`
* `speed_category_lichess`
* `analysis_time_control_group`
* `has_increment`
* `white`
* `black`
* `white_elo`
* `black_elo`
* `white_rating_diff`
* `black_rating_diff`
* `total_plies`
* `total_moves`
* `clock_coverage_rate`
* `parse_warning_count`
* `source_file`
* `source_month`
* `sampling_stratum`
* `sampling_probability`
* `sampling_weight`

Do not store raw PGN text in the main table.

## Move-level output

Create a move-level Parquet dataset with one row per player decision.

Include at least:

### Identity

* `sample_month`
* `game_id`
* `site`
* `ply`
* `move_number`
* `color`
* `player`
* `opponent`

### Expertise

* `player_elo`
* `opponent_elo`
* `elo_diff`

### Time-control information

* `time_control_raw`
* `base_seconds`
* `increment_seconds`
* `estimated_duration_seconds`
* `speed_category_lichess`
* `analysis_time_control_group`
* `has_increment`

### Move and board information

* `fen_before`
* `fen_after`
* `san`
* `uci`
* `legal_moves_count`
* `is_check_before`
* `is_capture`
* `is_castling`
* `is_promotion`
* `piece_moved`
* `captured_piece`
* `game_phase`
* `material_balance_before`

### Clock and decision-time information

* `clock_after_seconds`
* `prior_clock_after_seconds`
* `clock_before_estimated_seconds`
* `decision_time_seconds`
* `log_decision_time`
* `decision_time_share_of_clock`
* `premove_like`
* `clock_anomaly`
* `clock_anomaly_reason`
* `clock_data_available`

### Game context

* `result`
* `termination`
* `opening`
* `eco`
* `source_file`
* `source_month`
* `sampling_stratum`
* `sampling_probability`
* `sampling_weight`

Use stable Arrow data types and document every field.

## Decision-time calculation

Derive decision time separately for White and Black.

For a player’s first recorded move:

```text
decision time =
starting base clock
- clock after the move
+ increment adjustment
```

For later moves by that same player, account carefully for increment timing.

Lichess clock annotations normally report the clock after the move. The implementation must explicitly document whether the increment has already been added to the displayed clock and use the appropriate formula.

Create a dedicated, heavily tested clock module.

The calculation must:

* track White’s and Black’s clocks independently;
* avoid subtracting the opponent’s previous clock;
* recognize missing clock annotations;
* allow small clock increases caused by increment;
* distinguish valid increment behavior from impossible clock jumps;
* never replace invalid values with zero;
* never silently create negative decision times;
* retain an anomaly reason;
* and support configurable tolerance for clock rounding.

Add unit tests for:

* 3+0;
* 3+2;
* 5+0;
* 10+5;
* missing clock comments;
* a malformed clock;
* the first move by each color;
* clock increases caused by increment;
* zero-second or premove-like moves;
* and impossible clock increases.

## Opening exclusion

Retain all parsed moves in an optional raw move table, but mark:

* `opening_exclusion = true` for the first configurable number of moves made by each player;
* rather than permanently deleting them during parsing.

For the main analysis-ready output, default to excluding the first 15 player decisions by each side, matching the motivation that early moves may reflect memorized opening preparation.

Ensure this means 15 moves by White and 15 moves by Black, not merely the first 15 plies total.

Make this threshold configurable.

## Position filters

Create flags before excluding observations.

Include flags for:

* only one legal move;
* missing clock;
* premove-like timing;
* malformed timing;
* nonstandard variant;
* correspondence game;
* unfinished or abandoned game;
* unusual termination;
* extreme Elo;
* missing Elo;
* opening-period move;
* clearly decided position placeholder for later engine evaluation.

Do not apply a “clearly decided position” filter yet because engine evaluations are not available. Create the schema and defer the actual flag to the Stockfish stage.

Every exclusion must have a named reason.

Produce both:

1. a minimally transformed move table with flags;
2. an analysis-ready move table after configured filters.

## Game phase

Implement a transparent preliminary phase classifier.

Do not rely solely on move number.

Use piece presence and material-based rules to classify:

* opening;
* middlegame;
* endgame.

Document the heuristic and keep enough raw board information to replace it later.

## Material balance

Calculate material balance before each move from the active player’s perspective.

Use conventional piece values only as a descriptive feature:

* pawn = 1;
* knight = 3;
* bishop = 3;
* rook = 5;
* queen = 9.

Document that this is not a Stockfish evaluation.

## Sampling

Do not attempt to process every game for exploratory development by default.

Implement deterministic, reproducible sampling suitable for a massive stream.

The design should support:

* fixed number of games per month;
* fixed number per time-control stratum;
* proportional sampling;
* equal allocation across selected time-control groups;
* configurable Elo bands;
* base-time and increment strata;
* and optional oversampling of Rapid and Classical games if they are less common.

Use reservoir sampling or another valid streaming approach.

Do not use “take the first N games,” because games may be ordered in a way that creates bias.

The default research sample should eventually be balanced across:

* month;
* time-control category;
* base-time/increment combination;
* and broad Elo band where feasible.

Preserve:

* stratum population counts;
* sampled counts;
* inclusion probabilities;
* and sampling weights.

Before real processing, provide a planning mode that explains how a two-pass strategy could work:

### Pass 1

Count games by:

* month;
* exact time control;
* speed category;
* Elo band;
* clock-data availability.

### Pass 2

Apply deterministic stratified sampling and write the retained games and moves.

Explain the disk and runtime tradeoffs of one-pass reservoir sampling versus a two-pass exact stratified sample.

## Avoid duplicate games and observations

Use Lichess game ID as the primary game key.

Add duplicate detection across months and outputs.

Create uniqueness checks for:

* one row per `game_id` in the game table;
* one row per `game_id + ply` in the move table.

Do not assume duplicate IDs can never occur.

## Output format

Write partitioned Parquet, not CSV, for the primary outputs.

Suggested partitions:

```text
data/processed/games_flagged/
  source_month=2025-08/
  source_month=2025-10/
  source_month=2025-12/
  source_month=2026-01/
  source_month=2026-03/
  source_month=2026-06/

data/processed/games_analysis/
  source_month=2025-08/
  source_month=2025-10/
  source_month=2025-12/
  source_month=2026-01/
  source_month=2026-03/
  source_month=2026-06/

data/processed/moves_flagged/
  source_month=.../
  analysis_time_control_group=.../

data/processed/moves_analysis/
  source_month=.../
  analysis_time_control_group=.../

data/processed/moves_model/
  source_month=.../
  analysis_time_control_group=.../

data/processed/moves_stockfish/
  source_month=.../

data/processed/moves_model_enriched/
  source_month=.../
  analysis_time_control_group=.../
```

Use buffered writes and appropriately sized row groups.

Optionally generate small compressed CSV samples for manual inspection, but not full CSV datasets.

Write schemas and metadata alongside the outputs.

## Manifests and reproducibility

For each run, produce a manifest containing:

* run ID;
* timestamp;
* Git commit when available;
* configuration hash;
* code version;
* Python version;
* dependency versions;
* input filenames;
* source URLs;
* expected SHA-256;
* observed SHA-256;
* source file sizes;
* games encountered;
* games retained;
* moves encountered;
* moves retained;
* exclusion counts;
* parse-error counts;
* counts by month;
* counts by time control;
* counts by Elo band;
* random seed;
* output files;
* output row counts;
* and elapsed processing time.

Support resumable processing through checkpoints.

A resumed run must not duplicate previously written observations.

## Quality-control reports

Produce machine-readable JSON and human-readable Markdown summaries.

Include:

* number of games by month;
* number of moves by month;
* exact time-control frequency table;
* category frequency table;
* base-time distribution;
* increment distribution;
* Elo distributions;
* missing-clock rate;
* clock anomaly rate;
* decision-time quantiles;
* decision-time quantiles by time-control group;
* premove-like rate by time-control group;
* opening exclusions;
* forced-move exclusions;
* terminations;
* parse failures;
* duplicate checks;
* schema checks;
* and extreme-value checks.

Add assertions such as:

* `decision_time_seconds >= 0` for valid observations;
* clock values are finite and nonnegative;
* `legal_moves_count >= 1`;
* ply numbers increase within each game;
* player colors alternate correctly;
* Elo differences are calculated correctly;
* and all analysis rows have recognized time controls and usable clock data.

Do not automatically drop observations merely because they trigger an extreme-value warning. Flag and report them first.

## Stockfish enrichment

Run official Stockfish 18 only through a separate explicit command. Keep engine results
separate from behavioral data before producing a joined model-ready output. The engine
pipeline adds:

* Stockfish version;
* engine settings;
* low-depth best move;
* high-depth best move;
* best-move match;
* player-move evaluation;
* centipawn loss;
* evaluation gap between best and second-best;
* realized value of computation;
* expected value-of-computation proxy;
* engine error status.

Use `game_id + ply` as the engine-merge key.

Use configurable low/high depths, record exact settings and version, write row-level
errors, support resumability without mixing settings, and preserve the original
`moves_model` dataset.

The current research defaults are low depth 1 and high depth 22. They are stored in
`config/stockfish.yaml`, not hard-coded into the engine loop.

## Time-control research requirements

The cleaning pipeline must preserve enough information to test questions such as:

1. Does the relationship between decision time and move quality vary across Blitz, Rapid, and Classical chess? Bullet remains available in the flagged audit layer for exploratory checks.
2. Do players allocate more time to high-value positions when more time is available?
3. Does increment change time-allocation behavior?
4. Does the same player adapt their allocation strategy across different time controls?
5. Does excess time spent on earlier low-value positions predict later time pressure?
6. Does normalized time expenditure predict quality differently from raw seconds?
7. Does meta-planning predict performance beyond Elo?

Therefore, retain the raw data needed to calculate later:

```text
decision_time / clock_before_move
```

and potentially:

```text
remaining_time / expected_moves_remaining
```

Do not calculate expected moves remaining yet unless implementing it as a clearly documented experimental feature.

## Player privacy and research hygiene

Usernames are public in the source data, but create a configurable option to replace usernames with deterministic salted hashes.

Do not place the salt in source control.

Retain game IDs and URLs only when configured.

Document privacy considerations and avoid publishing unnecessary personally identifying information.

## Tests and synthetic fixtures

Create realistic synthetic PGNs covering all important edge cases.

At minimum, fixtures should include:

* a standard rated 3+0 game with complete clocks;
* a 3+2 game;
* a 5+0 game;
* a 10+5 game;
* a Classical game;
* missing Elo;
* missing clocks;
* malformed clock comments;
* one legal move;
* early termination;
* time forfeit;
* resignation;
* draw;
* nonstandard variant;
* malformed PGN;
* duplicate game;
* promotion;
* castling;
* en passant;
* and clock anomalies.

Tests must verify exact expected decision times, not merely that parsing succeeds.

## README

Write a detailed README explaining:

* the scientific purpose;
* why multiple time controls are necessary;
* the official data source;
* the three selected months;
* estimated source scale;
* installation;
* all CLI commands;
* dry-run behavior;
* future download commands;
* streaming design;
* sampling design;
* clock-time calculations;
* filtering decisions;
* output schemas;
* validation;
* resuming failed jobs;
* and future Stockfish enrichment.

Include the exact commands that a researcher would later run, but explicitly mark them as not executed.

## Required output from you now

Complete the following in this coding task:

1. Inspect the current repository before changing anything.
2. Briefly summarize any existing relevant code and data schemas.
3. Write the modular pipeline.
4. Add configuration.
5. Add synthetic fixtures.
6. Add comprehensive unit tests.
7. Run formatting, type checking, and tests locally.
8. Fix all failures.
9. Run only local dry-run and synthetic-fixture commands.
10. Do not download any Lichess monthly file.
11. Do not run a full Stockfish analysis.
12. Provide a final summary containing:

* files created or changed;
* architecture;
* assumptions;
* test results;
* commands for future download and processing;
* unresolved scientific choices;
* and warnings about storage and computational requirements.

Before coding, identify any ambiguity and resolve it conservatively in configuration rather than hard-coding an irreversible scientific choice.
