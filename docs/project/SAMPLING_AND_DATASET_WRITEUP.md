# Sampling and Dataset Construction

## Purpose

This project studies how chess players allocate limited thinking time, whether additional thinking is more useful in positions with high value of computation (VOC), and whether stronger players allocate time more selectively. The data therefore needs to support two related levels of analysis:

1. **Move- and game-level analysis**, which estimates average relationships among decision time, position difficulty, VOC, move quality, rating, and time control.
2. **Player-level analysis**, which requires repeated games and decisions from the same people in order to estimate individual differences in time allocation and meta-planning.

The project produced two samples from the same six Lichess monthly archives. The first was centered on games and established the move-level pipeline. The second was centered on active players and is the principal dataset for repeated-player research.

## Shared source population

Both samples use rated standard chess games from these six Lichess months:

- August, October, and December 2025
- January, March, and June 2026

Across those archives, the pipeline encountered **550,254,189 games**. Analysis-ready data is restricted to **Blitz, Rapid, and Classical**. Bullet and other unsupported or unknown controls are retained only in audit layers where applicable, not in the confirmatory analysis sample.

Game-level screening excludes observations that fail the study requirements, including unrated or nonstandard games, out-of-scope time controls, inadequate clock coverage, short or unfinished games, unusual terminations, and missing ratings. Move-level cleaning additionally excludes opening-period decisions, premove-like timing, malformed timing, and positions with only one legal move.

## Sample 1: game-centered sample

### Method

The first pipeline pass used a deterministic systematic sample of **50,000 games per month**, producing 300,000 sampled games across the six months. The random seed was `20260719`. Sampling occurred before complete board and timing validation, so exclusions could be audited and the full cleaning rules could be tested on a manageable cross-month sample.

### Purpose

This sample was designed to:

- establish and validate the download, parsing, timing, cleaning, and Stockfish pipeline;
- estimate population-level move relationships across many unrelated games;
- retain reproducible exclusion counts; and
- provide an initial dataset of several million engine-analyzed decisions.

It was not designed for individual-level inference. Because games were sampled rather than players, most observed accounts appeared only once or a few times, leaving insufficient repeated observations for reliable player-specific meta-planning estimates.

### Results

| Measure | Count |
|---|---:|
| Source games encountered | 550,254,189 |
| Games sampled before full cleaning | 300,000 |
| Analysis-ready games | 167,450 |
| Flagged move rows | 19,860,933 |
| Analysis-ready moves | 6,752,392 |

Analysis-ready games by time control:

| Time control | Games |
|---|---:|
| Blitz | 125,551 |
| Rapid | 40,367 |
| Classical | 1,532 |
| **Total** | **167,450** |

## Sample 2: player-centered sample

### Why the sampling strategy changed

The scientific question expanded from average move-level effects to individual differences: whether the same players repeatedly spend more time when computation is valuable, whether that sensitivity varies with rating, and whether player-level meta-planning predicts later performance.

A random game sample does not guarantee enough games per person. The player-centered workflow therefore identifies sufficiently active eligible accounts first and then samples people, rather than attempting to reach a predetermined number of moves or preferentially removing time controls to hit a target.

### Pass 1: census

The census streamed all **550,254,189 games** across the six archives. It applied inexpensive game-level screening using headers and streamed clock/ply counts, without constructing every board position.

A census-eligible game had to be rated, Standard, Blitz/Rapid/Classical, at least 30 plies, adequately clocked, completed with an accepted termination, rated for both players, and associated with registered accounts. The census found:

| Measure | Count |
|---|---:|
| Games scanned | 550,254,189 |
| Census-eligible games | 306,230,223 |
| Players with at least 50 eligible games | 1,382,593 |
| Players selected | 5,000 |
| Player selection probability | 0.3616% |
| Census runtime | 4h 50m |

The 5,000 accounts were selected deterministically using the configured seed and a stable hash ranking. Selection was random among accounts that met the 50-game activity threshold; it was not based on rating, move quality, or a desired move total.

### Pass 2: selective full cleaning

The cleaning pass scanned the six archives again and fully parsed only candidate games involving a selected account. It reconstructed boards, validated legal moves and clocks, derived decision time and position variables, and reapplied the inclusion rules. Each selected account was required to retain at least 50 fully validated games across the combined six-month period.

Only decisions made by one of the 5,000 selected players enter `moves_model`. An opponent's decision appears only when that opponent was independently selected as well. The unit of observation remains one move/decision; “player-centered” describes the sampling design, not the physical row order.

### Results

| Measure | Count |
|---|---:|
| Selected players | 5,000 |
| Valid games | 2,276,850 |
| Flagged move rows | 83,784,447 |
| Analysis-ready sampled-player decisions | 46,494,313 |
| Cleaning runtime | 9h 43m |

Games and retained decisions by time control:

| Time control | Valid games | Analysis-ready decisions |
|---|---:|---:|
| Blitz | 1,797,966 | 36,741,049 |
| Rapid | 460,467 | 9,377,242 |
| Classical | 18,417 | 376,022 |
| **Total** | **2,276,850** | **46,494,313** |

Retained decisions by source month:

| Month | Decisions |
|---|---:|
| 2025-08 | 7,940,871 |
| 2025-10 | 7,813,695 |
| 2025-12 | 8,037,871 |
| 2026-01 | 8,008,775 |
| 2026-03 | 7,337,778 |
| 2026-06 | 7,355,323 |
| **Total** | **46,494,313** |

### Rating distribution

Yes—using each player’s median observed rating across their games, the player sample is distributed as follows:

| Median observed rating | Players | Percentage | Analysis-ready decisions |
|---|---:|---:|---:|
| Under 1200 | 1,196 | 23.9% | 4,980,795 |
| 1200–1400 | 842 | 16.8% | 5,799,766 |
| 1400–1600 | 928 | 18.6% | 8,651,690 |
| 1600–1800 | 899 | 18.0% | 10,064,800 |
| 1800–2000 | 673 | 13.5% | 10,195,513 |
| 2000+ | 462 | 9.2% | 6,801,749 |
| **Total** | **5,000** | **100%** | **46,494,313** |

Median rating assigns every player to one descriptive band even when their recorded rating changes across games. Move-level models should ordinarily use the rating observed for the specific game and retain rating as a continuous variable.

## Comparison of the two samples

| Characteristic | Game-centered sample | Player-centered sample |
|---|---:|---:|
| Sampling unit | Game | Eligible player |
| Sample rule | 50,000 games per month | 5,000 players with at least 50 eligible games |
| Valid games | 167,450 | 2,276,850 |
| Analysis-ready decisions | 6,752,392 | 46,494,313 |
| Primary purpose | Average move/game effects and pipeline validation | Repeated-player and meta-planning analysis |

The player-centered dataset contains **39,741,921 more decisions**, approximately **6.9 times** as many as the game-centered dataset. This is a **589% increase**. More importantly, the new design supplies repeated observations for every sampled player; the scientific gain is not merely the larger move count.

## Stockfish analysis and reconstruction

Every analysis-ready decision was assigned an opaque task ID and divided across **2,048 deterministic shards**. Workers received only the task ID, pre-move FEN, and played move. The private coordinator retained the `task_id -> game_id + ply` map.

The engine configuration was:

| Setting | Value |
|---|---:|
| Engine | Official Stockfish 18 |
| Low depth | 1 |
| High depth | 12 |
| MultiPV | 2 |
| Threads per engine process | 1 |
| Hash per process | 256 MB |
| Centipawn cap | 1,000 |

Returned rows were validated for task identity, shard membership, engine version, and settings before being reconstructed into:

- `moves_stockfish`: engine-only results keyed by `game_id + ply`;
- `moves_model_enriched`: behavioral, timing, player, position, and Stockfish variables in one move-level table.

The reconstruction validated all **46,494,313 task rows**. A system interruption produced **10,968 rows** with an engine error, equal to **0.0236%** of the dataset. These rows remain in the master dataset for auditability and contain their valid behavioral variables, but their engine-derived measures are null.

For any analysis using Stockfish variables, use only:

```sql
WHERE sf_error IS NULL
```

This leaves **46,483,345 successfully engine-analyzed decisions**. Error rows must not be interpreted as zero centipawn loss, zero VOC, or a successful best-move evaluation. A later targeted rerun may replace them; otherwise the exclusion count and reason should be reported in the methods.

## Statistical interpretation

The player-centered sample supports individual-level models, but 46.5 million moves are not 46.5 million independent observations. Moves are nested within games and repeatedly observed players. Analyses should account for clustering by game and, when player-level inference is implemented, repeated observations by player through multilevel effects, player-clustered uncertainty, or an appropriate crossed-effects design.

The activity threshold also defines the population of inference: these are registered players with at least 50 eligible games across the six selected months, not all Lichess users. Because active players contribute different numbers of moves, pooled move-level estimates can disproportionately reflect highly active players. Player-balanced summaries, sampling weights, player fixed/random effects, or sensitivity analyses should be considered depending on the estimand.

## Team-ready artifact

The compiled player-centered dataset is:

```text
data/player_sampling/processed/player_moves_model_enriched.zip
```

Artifact details:

| Property | Value |
|---|---|
| Validated rows | 46,494,313 |
| Successful Stockfish rows | 46,483,345 |
| Rows with `sf_error` | 10,968 |
| ZIP size | 1,868,015,814 bytes (about 1.74 GiB) |
| SHA-256 | `f76faac1d02dc17abd66dd3b6e60c39e22e9d4d46cd8d35fc0b2afa64049d971` |

The ZIP contains the partitioned `moves_model_enriched` Parquet dataset and its reconstruction manifest. Parquet is the authoritative analysis format because it preserves types, null values, compression, and partitioned querying more reliably and efficiently than a single CSV.
