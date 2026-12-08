# Statistical analysis

Analysis code accompanying *Decision Time, Move Quality, and Meta-Planning in Online Chess*.

**Equal-contribution authors:** Shijie Zhou, Leonardo Alejandro LeMaisonett, and Yiwei Wang.

## Inputs

The scripts read partitioned Stockfish 18 (depth 1/12) enriched Parquet data from the repository root:

- `moves_model_enriched/`: population-level sample, 6,752,392 moves across Blitz, Rapid and Classical.
- `player_moves_model_enriched/moves_model_enriched/`: separate repeated-player sample, 46,494,313 decisions before engine-error and analysis exclusions. The player-level analysis selects Blitz and Rapid and applies its own eligibility criteria.

These datasets are not committed to Git. See the [root README](../README.md) for environment setup.

## Run order

Activate the environment from the repository root, then:

```bash
cd analysis
python descriptive_analysis.py
python baseline_analysis.py
python mechanism_analysis.py
python rq5_player_mpa.py
python rq5_game_level_robustness.py
python make_paper_outputs.py
```

| Script | Purpose |
| --- | --- |
| `config.py` | Shared data paths, column mappings and plotting settings |
| `descriptive_analysis.py` | Sample composition and descriptive statistics |
| `baseline_analysis.py` | Decision time and move quality, progressive controls and time-control analyses |
| `mechanism_analysis.py` | VOC moderation and rating-related time allocation |
| `rq5_player_mpa.py` | Player-level MPA, reliability and held-out performance |
| `rq5_game_level_robustness.py` | Game-level split sensitivity analysis |
| `make_paper_outputs.py` | Generate statistical tables |

Outputs are written to `output/` (reports, figures, CSV and paper tables). Internal RQ1–RQ5 labels are retained in filenames; they are not the final manuscript's hypothesis numbering.

## Interpretation

The signed MPA slope does not significantly predict held-out performance beyond rating in the reported player-level analysis. Nonlinear and absolute-MPA specifications are exploratory. The game-level split is a robustness check. Refer to the final manuscript for the authoritative hypothesis definitions, sample exclusions and interpretation.

Existing outputs have been retained without recomputation during repository consolidation.
