# Knowing When to Think

This repository studies how online chess players allocate thinking time and whether
decision time predicts move quality. It now contains two layers:

- `src/lichess_pipeline/`: acquisition and behavioral-data cleaning for official
  Lichess monthly database dumps.
- `analysis/`: the earlier statistical analysis of locally prepared Blitz CSVs.

The ingestion pipeline does **not** use the per-game Lichess API. It is prepared for
the standard rated monthly files at <https://database.lichess.org/standard/>:

- `lichess_db_standard_rated_2025-08.pgn.zst`
- `lichess_db_standard_rated_2025-10.pgn.zst`
- `lichess_db_standard_rated_2025-12.pgn.zst`
- `lichess_db_standard_rated_2026-01.pgn.zst`
- `lichess_db_standard_rated_2026-03.pgn.zst`
- `lichess_db_standard_rated_2026-06.pgn.zst`

The configured study months are exactly August, October, and December 2025 plus
January, March, and June 2026. Together, their compressed archives total approximately
179.1 GB (166.8 GiB). An older February archive may remain locally, but it is not in the
active configuration and will not be processed by default.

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

## Repository layout

```text
analysis/       Historical statistical analysis and its published outputs
config/         Research and Stockfish configuration
data/           Raw, interim, processed, manifest, and log data layers
docs/           Project documents, dataset notes, and reference papers
scripts/        Small operator utilities such as the Parquet viewer
src/            Installable Lichess pipeline package
tests/          Synthetic fixtures and automated tests
```

The repository root contains only standard project entry points and configuration
metadata: `README.md`, `PLAN.md`, `pyproject.toml`, `requirements.txt`, and
`.gitignore`. See `docs/README.md` for the research-document index.

## One-command pipeline

The default configuration processes the six study months. Before running the complete
workflow, ensure the official Stockfish 18 executable is available as the `stockfish`
command:

```powershell
Get-Command stockfish
```

The default `config/stockfish.yaml` uses `executable: "stockfish"`, which resolves
through PATH. An absolute path or a project-relative path is also supported. A full run
resolves the command before acquisition or cleaning, then the engine stage verifies
that its UCI identity is Stockfish 18.

Preview every stage without writing or downloading anything:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline run --dry-run
```

Run the entire workflow:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline run
```

The equivalent explicit command is:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline run `
  --months 2025-08 2025-10 2025-12 2026-01 2026-03 2026-06
```

The `run` command performs these stages in order:

1. Use each local monthly archive, or download it when missing.
2. Verify the configured SHA-256 checksum while cleaning.
3. Create the five behavioral Parquet layers.
4. Generate the quality summary and validate behavioral outputs.
5. Run the verified Stockfish 18 executable over `moves_model`.
6. Write `moves_stockfish` and `moves_model_enriched`, then validate again.

Use `--no-download` when the command must fail rather than download a missing archive:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline run `
  --months 2025-08 2025-10 2025-12 2026-01 2026-03 2026-06 `
  --no-download
```

Resume a stopped workflow:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline run `
  --months 2025-08 2025-10 2025-12 2026-01 2026-03 2026-06 `
  --resume
```

`--resume` continues a cleaning checkpoint when one exists, skips already-complete
behavioral layers, and skips Stockfish keys already written. Existing Stockfish output
must use exactly the same engine version and settings.

To build and validate only the behavioral datasets:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline run `
  --months 2025-08 2025-10 2025-12 2026-01 2026-03 2026-06 `
  --skip-stockfish
```

Depth 12 over a full move sample is still computationally expensive. A bounded first engine
run can be made with `--max-moves 10`; a later call with `--resume` continues the
remaining moves. `--max-games` is only for development because it creates a first-N
game subset in the normal output paths.

## Individual commands

Planning and local inspection perform no monthly-file download:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline plan
.\.venv\Scripts\python.exe -m lichess_pipeline download --months 2026-01 --dry-run
.\.venv\Scripts\python.exe -m lichess_pipeline clean --months 2026-01 --dry-run
.\.venv\Scripts\python.exe -m lichess_pipeline inspect `
  --input tests/fixtures/sample.pgn `
  --max-games 10
```

The stages can still be run separately:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline verify --months 2026-01
.\.venv\Scripts\python.exe -m lichess_pipeline clean --months 2026-01
.\.venv\Scripts\python.exe -m lichess_pipeline summarize
.\.venv\Scripts\python.exe -m lichess_pipeline validate
.\.venv\Scripts\python.exe -m lichess_pipeline stockfish
```

Global options precede the subcommand:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline `
  --config config/research.yaml `
  --stockfish-config config/stockfish.yaml `
  --log-level DEBUG `
  run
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
It retains mover/opponent linkage, identity status, UTC game time, exact time control,
and game context for a possible later multilevel analysis; that deferred design is
documented in `docs/project/PLAYER_LEVEL_ANALYSIS.md`.
The analysis move table keeps the full flagged schema during development. `schemas.json`
records the Arrow contracts and selected field definitions. `game_id + ply` is unique
within move outputs and is the engine-enrichment key.

Run manifests record code/config/runtime identity, input names and URLs, source sizes,
counters, completed months, outputs, and elapsed time. They also contain structured
`stage_metrics` entries:

- `download-manifest-<run-id>.json` records each month's byte count, wall-clock
  download duration, and average bytes/MiB per second.
- `manifest-<run-id>.json` records each month's checksum, parsing/cleaning, publishing,
  and total duration; sampled/analysis game and move counts; processing rates; sampling
  method; configured target; source population; and output-file count.
- `stockfish-manifest-<run-id>.json` records the engine settings, processed/skipped/error
  counts, outputs, and total engine runtime.

The corresponding readable execution logs are in `data/logs/`. Download logs use
`download-<run-id>.log`; cleaning logs use `<run-id>.log`. These are measurements from
the actual machine and run, rather than estimates. Dry runs create neither performance
manifests nor log files because no work was performed.

Staging occurs under `data/interim/<run-id>/<month>`; only a completed month is
published. `--resume` restarts an incomplete month from its compressed source and skips
completed months, preventing resumed runs from appending the same partial output.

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

## Optional repeated-player sample

The original `clean` command remains a representative game-centered sample. For
player-level metaplanning estimates, use the separate two-pass workflow:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline player-sample census `
  --min-games 50 --target-players 5000
.\.venv\Scripts\python.exe -m lichess_pipeline player-sample clean
```

The census streams all configured archives, applies game-level eligibility rules, counts
eligible games per registered account, and deterministically samples accounts. The clean
pass then fully parses only their games and retains only decisions made by sampled
accounts. Outputs are isolated under `data/player_sampling/`; the existing datasets are
not overwritten and Stockfish is not started automatically. See
[`docs/project/PLAYER_CENTERED_SAMPLING.md`](docs/project/PLAYER_CENTERED_SAMPLING.md) for
the design, artifacts, interpretation, and limitations.

## Stockfish 18 enrichment

Stockfish is a separate, explicit stage. Cleaning never starts an engine and the
`stockfish` command never downloads one. Download the official Stockfish 18 build from
<https://stockfishchess.org/download/>, make the executable available through PATH (or
set an explicit path in `stockfish.executable`), and check the command on a tiny
bounded sample first:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline stockfish --max-moves 10
```

The command refuses binaries whose UCI name does not identify as the configured major
version (18). Stockfish settings live in the dedicated
`config/stockfish.yaml`, referenced by `stockfish_config` in
`config/research.yaml`. The current defaults are:

```yaml
stockfish:
  low_depth: 1
  high_depth: 12
  threads: 1
  hash_mb: 256
  multipv: 2
  mate_score_cp: 100000
  cap_cp: 1000
```

Low and high depth mean separate UCI searches for each position. Depth 1 is the
low-computation baseline; depth 12 supplies the current move-quality evaluation. Resource
values and depths can also be overridden for a single standalone engine run:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline stockfish `
  --low-depth 1 --high-depth 12 --threads 1 --hash-mb 256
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

## Distributed Stockfish coordinator

This repository owns the authoritative coordinator side of future distributed engine
work. It can create privacy-safe tasks from `moves_model`, track returned Parquet rows,
validate complete coverage, and reconstruct the engine-only and enriched datasets. It
does not yet contain the separate cross-platform worker application.

Create a job with a chosen number of deterministic shards:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline job create --shards 1024
```

The command writes Git-ignored coordinator state under `data/jobs/<job-id>/`. Only
`job.json` and assigned files under `shards/` are public worker inputs. The `private/`
directory and the complete `moves_model` must not be shared.

After worker result Parquet is placed under the job's `results/` directory:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline job status --job-id <job-id>
.\.venv\Scripts\python.exe -m lichess_pipeline job reconstruct --job-id <job-id>
```

Reconstruction requires every expected task exactly once with matching Stockfish
version and settings. It writes atomically to the job's isolated `reconstructed/`
directory and never overwrites the behavioral source data. The complete coordinator
and future-worker boundary is documented in
`docs/project/DISTRIBUTED_STOCKFISH_COORDINATOR.md`.

## Existing analysis

The earlier scripts expect locally held, git-ignored files:

- `Dataset/Normal_StockfishD1D8_EngineSample_90k.csv.gz`
- `Dataset/Normal_CleanBehavioral_Moves.csv.gz`

They produce the existing tables and figures under `analysis/output/`. The new Parquet
pipeline does not fabricate or overwrite those historical inputs.

## Storage and runtime warning

Each official month is many gigabytes compressed and much larger as parsed records.
Six months require substantial download time, local storage for source plus Parquet,
long sequential decompression, and potentially days of processing. Check current
official metadata, free disk space, sampling targets, checksum availability, and
institutional compute limits before executing the future production commands.
