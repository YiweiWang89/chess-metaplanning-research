# Analysis layer

Statistical analysis for *"Knowing When to Think: Decision Time, Move Quality,
and Meta-Planning in Online Chess."* These scripts sit **downstream** of the
`lichess_pipeline` data pipeline: the pipeline produces the engine-enriched
dataset, and this folder turns it into the paper's results, figures, and tables.

## Data source

All scripts read the engine-enriched, move-level dataset produced by the
pipeline:

```
moves_model_enriched/          # partitioned Parquet (git-ignored; local only)
  source_month=YYYY-MM/
    analysis_time_control_group=Blitz|Rapid|Classical/
      part-sf18-d1-d12-*.parquet
```

~6.75M analysis-ready moves, six months (2025-08/10/12, 2026-01/03/06), three
time controls, scored with Stockfish 18 (low depth 1 / high depth 12). Openings
and premove-like moves are already excluded by cleaning. The data is **not** in
git (too large); place the `moves_model_enriched/` folder in the repository root.

## Research questions

| | Hypothesis | Status |
|---|---|---|
| RQ1 / H1 | Longer decision time → lower move quality | supported |
| RQ2 / H2 | The effect is *not* an artifact of position difficulty | supported |
| RQ3 / H3 | The time penalty is smaller when VOC is high | supported for match; difficulty-sensitive for CPL |
| RQ4 / H4 | Stronger players allocate time to high-VOC positions | supported (clearest result) |
| RQ5 / H5 | Player-level meta-planning ability predicts performance | **not supported as stated**; MPA is a reliable trait that rises with Elo but is subsumed by it (see notes below) |

## Scripts

Run each from **inside `analysis/`** so `import config` resolves:

```bash
source ../.venv/bin/activate
cd analysis && python <script>.py
```

| File | What it does | Key outputs |
|---|---|---|
| **`config.py`** | Shared configuration: loads the partitioned Parquet, maps old→new column names, defines variable groups, Elo/VOC/time-control groupings, and a publication figure style. Imported by every other script. | — (library) |
| **`descriptive_analysis.py`** | Data understanding for the "Data & Descriptive Statistics" section: sample composition, core distributions, **time-control profiles** (Blitz/Rapid/Classical), quality by Elo, and a within-time-control preview of the speed–quality pattern. | `output/DESCRIPTIVE_REPORT.md`, `output/figures/desc_*.png`, `output/tables/desc_*.csv` |
| **`baseline_analysis.py`** | RQ1/RQ2. Progressive models `move_quality ~ log_decision_time + controls` (M1–M4), for best-move match (logit) and centipawn loss (OLS), player-clustered SE. Re-estimated **within each time control**. | `output/BASELINE_REPORT.md`, `output/figures/base_*.png` |
| **`mechanism_analysis.py`** | RQ3 (VOC moderation: `quality ~ log_time × VOC`) and RQ4 (expertise: `log_time ~ VOC × Elo`, plus the VOC→time slope by Elo band, including a per-time-control view). | `output/MECHANISM_REPORT.md`, `output/figures/mech_*.png` |
| **`rq5_player_mpa.py`** | RQ5/H5. Two-stage, **held-out** design: estimate each player's meta-planning ability (VOC→time slope) on one half of their moves, measure performance on the other half, then test whether MPA predicts held-out quality/blunder rate beyond Elo. | `output/RQ5_REPORT.md`, `output/figures/rq5_*.png` |
| **`make_paper_outputs.py`** | Refits the reported models and writes the formal paper tables in **Markdown, LaTeX (booktabs), and CSV** (descriptives, baseline, by-time-control, RQ3, RQ4, RQ5). | `output/paper_tables/table*.{md,tex,csv}` |

Typical order: `descriptive → baseline → mechanism → rq5 → make_paper_outputs`.
Each script is self-contained and reloads the data, so they can also be run
individually.

## Conventions

- **Capped** engine variables (`sf_centipawn_loss_capped`, `sf_voc_cp_capped`,
  `sf_eval_gap_cp_capped`) are used throughout; raw versions contain mate scores.
- Decision time enters models as `log_decision_time`; Elo is continuous
  (`player_elo`), binned only for figures.
- Standard errors are clustered by player.
- Figures use a shared publication style (`config.set_pub_style()`), with a
  fixed colour per time control.

## Note on RQ5 (honest status)

RQ5 uses the **player-focused dataset** (`player_moves_model_enriched`, ~5,000
active players with thousands of moves each), which lets each player's MPA be
estimated reliably. Findings (held-out design, N ≈ 4,988 players):

- **MPA is a reliable individual trait** — split-half Spearman ≈ 0.37,
  Spearman–Brown ≈ 0.54; reliability grows with moves per player, which is why
  the earlier ~60-move population sample could not recover it.
- **MPA is a dimension of expertise** — it rises monotonically with Elo
  (correlation ≈ 0.46).
- **But H5 as stated is not supported** — controlling for Elo, *signed* MPA does
  not predict held-out performance; the relationship is U-shaped, and the
  residual signal is carried by the coupling *magnitude* |MPA|, not its
  direction. So meta-planning is largely subsumed by rating rather than an
  independent predictor. This is a high-powered null (the trait is reliable), not
  a measurement-noise artifact. The population-level results (RQ1–RQ4) are
  unaffected.
