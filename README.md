# Knowing When to Think: Decision Time, Move Quality, and Meta-Planning in Online Chess

Research project using online chess (Lichess) as an environment to study how people
allocate thinking time in complex decisions — and whether stronger players are better
at *knowing when* extra thinking is worth it (meta-planning).

## Research questions / hypotheses
- **H1** Longer decision time is associated with lower move quality.
- **H2** That relationship is not merely an artifact of position difficulty.
- **H3** The value of computation (VOC) moderates it — thinking costs less in high-VOC positions.
- **H4** Stronger players allocate time to high-VOC positions more sharply (meta-planning ∝ expertise).
- **H5** *(next)* Player-level meta-planning ability predicts move quality / blunder rate.

## Data (not tracked in this repo)
Lichess 2026 blitz (Jan/Mar/Jun): ~150k games → ~8M move-level rows → a balanced
~90k-move engine sample scored with **Stockfish 18** for move quality, position
difficulty, and VOC. Raw and processed data live under `Dataset/` locally and are
**git-ignored** (files exceed GitHub limits). See `Dataset/README_*.docx` for the
data dictionary.

## Repository layout
```
analysis/
  config.py                 shared paths, variable groups, plotting defaults
  descriptive_analysis.py   Round 1: descriptive statistics + representativeness
  baseline_analysis.py      Round 1: decision time ↔ move quality (+ controls)
  mechanism_analysis.py     Round 2: VOC moderation (RQ3) + expertise (RQ4)
  make_paper_outputs.py     paper-ready tables (md/tex/csv) + figures
  output/                   generated reports, figures, tables
```

## Setup
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# run from the analysis/ dir so `import config` resolves:
cd analysis && python descriptive_analysis.py
```

## Status
Rounds 1–2 complete (H1–H4 supported). Open work: tune Stockfish depth for VOC,
decide final sample size/months, refine figures, and run the player-level analysis (H5).
