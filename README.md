# Knowing When to Think

This repository studies how online chess players allocate thinking time and whether
decision time predicts move quality. It now contains two layers:

- `src/lichess_pipeline/`: acquisition and behavioral-data cleaning for official
  Lichess monthly database dumps.
- `analysis/`: the earlier statistical analysis of locally prepared Blitz CSVs.

The ingestion pipeline does **not** use the per-game Lichess API. It is prepared for
the standard rated monthly files at <https://database.lichess.org/standard/>:

- `lichess_db_standard_rated_2026-02.pgn.zst`
- `lichess_db_standard_rated_2026-04.pgn.zst`
- `lichess_db_standard_rated_2026-06.pgn.zst`

These files are very large. None was downloaded while implementing this pipeline.

## Why multiple time controls?

The earlier dataset contains Blitz games. Bullet, Blitz, Rapid, and Classical games
give players very different computation budgets. Preserving raw base time, increment,
remaining clock, exact `TimeControl`, Elo, and position state permits tests of whether
players adapt their allocation strategy as resources change. Lichess's speed label is
stored separately from the research grouping so categories can be revised without
reparsing PGN.

## Installation

Python 3.12 or newer is required.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

On Unix-like systems, activate with `source .venv/bin/activate`.

## Safe command sequence

Planning and local inspection perform no monthly-file download:

```bash
python -m lichess_pipeline plan
python -m lichess_pipeline download --months 2026-02 2026-04 2026-06 --dry-run
python -m lichess_pipeline clean --months 2026-02 2026-04 2026-06 --dry-run
python -m lichess_pipeline inspect --input tests/fixtures/sample.pgn --max-games 10
```

The following future commands are documented but were **not executed** for this work:

```bash
# Explicitly download the three official compressed monthly files.
python -m lichess_pipeline download --months 2026-02 2026-04 2026-06

# Verify against an official sha256sums.txt saved locally.
python -m lichess_pipeline verify --months 2026-02 2026-04 2026-06 \
  --checksums-file data/raw/sha256sums.txt

# Development run bounded by games parsed per month.
python -m lichess_pipeline clean --months 2026-02 --max-games 1000

# Production processing, resume at a completed-month checkpoint if interrupted.
python -m lichess_pipeline clean --months 2026-02 2026-04 2026-06
python -m lichess_pipeline clean --months 2026-02 2026-04 2026-06 --resume
python -m lichess_pipeline summarize
python -m lichess_pipeline validate
```

Global options such as `--config` and `--log-level` precede the subcommand:

```bash
python -m lichess_pipeline --config config/research.yaml --log-level DEBUG plan
```

The HTTPS backend is the default. Torrent URLs are planned and recorded; actual
torrent execution is deliberately delegated to an approved external client. Put the
completed file in `data/raw/`, then run `verify`.

## Streaming architecture

The path through the package is:

```text
derived official URLs -> explicit download -> SHA-256 verification
    -> streaming Zstandard decompression -> one-game-at-a-time python-chess parsing
    -> time-control/clock/board features -> named flags and exclusions
    -> deterministic sampling -> flagged audit Parquet
    -> Blitz/Rapid/Classical analysis and model-ready Parquet
    -> optional, separate Stockfish 18 enrichment
    -> manifests, summaries, and validation
```

`zstandard` exposes a decompression stream directly to the incremental PGN parser.
Raw monthly files are never loaded into memory or fully expanded on disk. Parquet
buffers are bounded by `output.parquet_batch_rows`. The default 50,000-game monthly
sample uses official population counts to choose deterministic, evenly spread game
ordinals. The raw stream is scanned once, but expensive PGN/board reconstruction is
performed only for selected games. When sampling targets are `null`, the pipeline
operates in census mode; use `--max-games` only for local development because first-N
subsets are not research samples.

### Sampling

The production monthly sample chooses exactly 50,000 systematic ordinals from the
official monthly game count using the configured seed. This avoids first-N ordering
bias, bounds memory, and gives every ordinal the same documented inclusion
probability and inverse-probability weight. The retained sampling stratum records
month, research time-control group, exact base/increment combination, and broad
mean-Elo band for analysis and future stratified designs. Configured per-control
sampling instead uses deterministic reservoirs.

The planning output describes the preferred exact two-pass design:

1. Count month, exact control, speed, Elo band, and clock availability.
2. Choose allocations, stream again, and sample deterministically.

A one-pass reservoir halves decompression work but requires target allocations before
population counts are known. A two-pass sample doubles sequential read/decompression
time but supports exact proportional or equal allocations and better documented
inclusion probabilities. Allocation and oversampling settings in
`config/research.yaml` are preliminary scientific choices.

## Clock calculation

Lichess `[%clk H:MM:SS]` annotations report the mover's clock after the move and after
Fischer increment is credited. White and Black clocks are tracked independently.

For a player's first move:

```text
decision time = base + increment - displayed clock after move
```

For subsequent moves by the same player:

```text
decision time = player's previous displayed clock + increment
                - player's current displayed clock
```

Small negative differences within the configured rounding tolerance are marked
`rounded_below_zero` and represented as zero. Larger impossible increases remain
missing and receive `clock_increase_exceeds_increment`; invalid times are never silently
coerced to zero. Missing and malformed comments remain distinct. The table retains
the estimated clock before the move, enabling `decision_time / clock_before_move`.

## Time controls and preliminary filters

Estimated duration is `base + 40 * increment`. Lichess speed classification and the
separate analysis grouping are implemented in `time_controls.py`. The exact raw value,
base, increment, estimate, and `has_increment` are all retained.

Every scientific threshold is in `config/research.yaml`. Defaults are preliminary,
not final paper decisions. Parsing creates flags before filtering, including missing
clock, premove-like time, malformed time, forced move, nonstandard variant,
correspondence, unfinished game, unusual termination, missing/extreme Elo, and opening
period. The clearly-decided flag is an empty Stockfish-stage placeholder. The
confirmatory research groups are configured as Blitz, Rapid, and Classical. Bullet,
Correspondence, and unknown controls remain in the flagged audit datasets with
`flag_out_of_scope_time_control=true`; they never silently disappear.

The opening default excludes the first 15 decisions **by each color** from the
analysis-ready table. Those moves remain in `moves_flagged`. Phase classification is
a replaceable material/piece-presence heuristic rather than move number alone.
Material balance uses pawn=1, knight=3, bishop=3, rook=5, queen=9 from the active
player's perspective; it is descriptive and is not an engine evaluation.

## Outputs and schemas

Primary outputs are stable-schema, Zstandard-compressed Parquet:

```text
data/processed/games_flagged/source_month=YYYY-MM/
data/processed/games_analysis/source_month=YYYY-MM/
data/processed/moves_flagged/source_month=YYYY-MM/analysis_time_control_group=.../
data/processed/moves_analysis/source_month=YYYY-MM/analysis_time_control_group=.../
data/processed/moves_model/source_month=YYYY-MM/analysis_time_control_group=.../
```

`games_flagged` and `moves_flagged` retain all successfully parsed sampled observations
and their exclusion reasons. `games_analysis` and `moves_analysis` contain only rows
passing the configured criteria, including the Blitz/Rapid/Classical scope.
`moves_model` is a narrower behavioral/position table for modeling and engine input.
The analysis move table keeps the full flagged schema during development. `schemas.json`
records the Arrow contracts and selected field definitions. `game_id + ply` is unique
within move outputs and is the engine-enrichment key.

Run manifests record code/config/runtime identity, input names and URLs, source sizes,
counters, completed months, outputs, and elapsed time. Staging occurs under
`data/interim/<run-id>/<month>`; only a completed month is published. `--resume`
restarts an incomplete month from its compressed source and skips completed months,
preventing resumed runs from appending the same partial output.

## Validation and quality control

`validate` checks Arrow fields and record invariants: finite nonnegative valid times,
nonnegative clocks, legal move count, ply progression, alternating color, Elo
difference, and usable clock/control fields in analysis rows. `summarize` scans
Parquet in Arrow batches rather than pandas and writes a machine-readable summary.
Parser errors are isolated to a game and logged with month, approximate stream
position when available, game identity, reason, and a short sanitized message.

Synthetic PGNs under `tests/fixtures/` cover 3+0, 3+2, 5+0, 10+5, Classical,
increment behavior, exact decision times, missing/malformed clocks, impossible clock
increases, missing Elo, time forfeit, draw, abandonment, Chess960, duplicates,
castling, en passant, promotion, a forced move, and malformed movetext.

## Visual data viewer

After installing the optional `duckdb` Python package, launch a local browser-based
viewer for all partitioned Parquet files with:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[viewer]"
.\.venv\Scripts\python.exe scripts\view_parquet.py
```

Keep the terminal open while using the viewer and press Enter there to stop it. Use
`scripts\view_parquet.py --check` to verify the three views and print row counts
without opening the UI.

```bash
python -m ruff format --check src tests
python -m ruff check src tests
python -m mypy src
python -m pytest
```

## Privacy

Public usernames can be replaced with deterministic salted hashes by setting
`privacy.hash_usernames: true` and placing the salt only in the environment variable
named by `privacy.salt_environment_variable`. The salt must never be committed.
Game IDs and URLs can be disabled independently. Researchers should publish only the
minimum identifiers necessary for reproducibility and follow their ethics/privacy
review requirements.

## Stockfish 18 enrichment

Stockfish is a separate, explicit stage. Cleaning never starts an engine and the
`stockfish` command never downloads one. Download the official Stockfish 18 build from
<https://stockfishchess.org/download/>, place the executable at the path configured by
`stockfish.executable`, and check the command on a tiny bounded sample first:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline stockfish --max-moves 10
```

The command refuses binaries whose UCI name does not identify as the configured major
version (18). Low/high depths, threads, hash size, mate conversion, and caps live under
`stockfish:` in `config/research.yaml`; common resource values also have CLI overrides:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline stockfish `
  --low-depth 8 --high-depth 18 --threads 1 --hash-mb 256
```

It writes engine-only results to `data/processed/moves_stockfish/` and a joined copy to
`data/processed/moves_model_enriched/`. It never overwrites `moves_model`. Both outputs
are keyed by `game_id + ply`, include the exact engine identity/settings, and record
row-level failures in `sf_error`. `--resume` skips keys already written, but refuses to
mix different depth/resource settings or engine versions in one dataset.

The high-depth best and second-best lines define the evaluation gap. Centipawn loss is
the high-depth best evaluation minus the played move's high-depth root evaluation.
Realized VOC is the high-depth best evaluation minus the high-depth root evaluation of
the move preferred at low depth. All scores use the mover's perspective; mate scores
use the configured centipawn conversion. Raw and capped forms are retained.

## Existing analysis

The earlier scripts expect locally held, git-ignored files:

- `Dataset/Normal_StockfishD1D8_EngineSample_90k.csv.gz`
- `Dataset/Normal_CleanBehavioral_Moves.csv.gz`

They produce the existing tables and figures under `analysis/output/`. The new Parquet
pipeline does not fabricate or overwrite those historical inputs.

## Storage and runtime warning

Each official month is many gigabytes compressed and much larger as parsed records.
Three months require substantial download time, local storage for source plus Parquet,
long sequential decompression, and potentially days of processing. Check current
official metadata, free disk space, sampling targets, checksum availability, and
institutional compute limits before executing the future production commands.
