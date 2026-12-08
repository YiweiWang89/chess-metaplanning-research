# Decision Time, Move Quality, and Meta-Planning in Online Chess

Research code and statistical outputs accompanying the manuscript of the same title.

**Equal-contribution authors:** Shijie Zhou, Leonardo Alejandro LeMaisonett, and Yiwei Wang.

## Overview

The study examines decision time, move quality, value of computation (VOC), and individual differences in meta-planning in rated online chess. The population-level analysis (H1–H2) and repeated-player analysis (H3) use separate samples. Earlier internal research-question labels RQ1–RQ5 are retained in script and output filenames.

## Repository structure

| Path | Contents |
| --- | --- |
| `src/lichess_pipeline/` | Download, sampling, cleaning, clock reconstruction, Stockfish evaluation, distributed coordinator |
| `config/` | Research and engine configurations |
| `analysis/` | Statistical analysis, MPA estimation, game-level robustness |
| `analysis/output/` | Existing statistical tables, figures and reports |
| `tests/` | Synthetic PGN fixtures and automated tests |
| `docs/` | Detailed pipeline documentation and historical research materials |

## Data

Raw rated standard PGN archives are available from the [Lichess Open Database](https://database.lichess.org/standard/). The configured study months are 2025-08, 2025-10, 2025-12, 2026-01, 2026-03 and 2026-06.

The population-level dataset contains 6,752,392 engine-enriched moves. The separate player-centered sample contains 46,494,313 decisions before exclusion of engine errors and subsequent analysis filters. Stockfish 18 uses depths 1 and 12.

Large source and processed datasets are not tracked by Git. The analysis expects the following partitioned Parquet datasets relative to the repository root:

- `moves_model_enriched/`
- `player_moves_model_enriched/moves_model_enriched/`

Access to the exact processed datasets must be arranged separately; this repository does not currently provide public download links for them.

## Setup

Python 3.12 or later is required. From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pip install -r requirements.txt
python -m pytest
```

On Windows, activate with `.venv\Scripts\Activate.ps1`. Install [Stockfish 18](https://stockfishchess.org/download/) separately and configure its executable in `config/stockfish.yaml`.

## Workflow

See the [data pipeline guide](docs/pipeline.md) and [player-centered sampling guide](docs/project/PLAYER_CENTERED_SAMPLING.md) for the acquisition and engine stages. The distributed worker application used in the original run is separate from this repository; the coordinator and reconstruction code are included. Full engine evaluation requires substantial compute and storage.

With both enriched datasets available, run the analysis scripts from the `analysis/` directory as described in the [analysis guide](analysis/README.md). Existing outputs are included for inspection. Script execution overwrites corresponding generated outputs; retain a copy if needed.

## Version history

The default branch consolidates the statistical code from `analysis/new-schema` and the player-centered pipeline from `rewrite/data-cleaner-and-sf`. Original development branches and historical commits remain available. Historical documentation is not the authoritative manuscript or final data specification.

This consolidation preserves the existing analysis algorithms and stored outputs. End-to-end reproduction against the full datasets has not yet been independently verified.
