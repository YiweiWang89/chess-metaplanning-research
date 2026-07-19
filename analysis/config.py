"""
Shared configuration for the empirical analysis.

Central place for file paths, variable groupings, and plotting defaults so that
every analysis script (descriptive, baseline, mechanism, ...) uses the same
conventions.
"""
from pathlib import Path

# ----------------------------------------------------------------------------
# Paths
# ----------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "Dataset"

# Main engine-evaluated sample (90k rows, has Stockfish variables).
ENGINE_SAMPLE = DATA_DIR / "Normal_StockfishD1D8_EngineSample_90k.csv.gz"
# Full cleaned behavioral dataset (~8M rows, behavioral variables only).
BEHAVIORAL_FULL = DATA_DIR / "Normal_CleanBehavioral_Moves.csv.gz"

OUTPUT_DIR = PROJECT_ROOT / "analysis" / "output" / "descriptive"
FIG_DIR = OUTPUT_DIR / "figures"
TABLE_DIR = OUTPUT_DIR / "tables"

for _d in (FIG_DIR, TABLE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ----------------------------------------------------------------------------
# Variable groupings (mirrors the dataset README)
# ----------------------------------------------------------------------------
# Decision-time measures.
TIME_VARS = ["decision_time_seconds", "log_decision_time"]

# Move-quality measures. Use the CAPPED centipawn loss for stats/plots because
# the raw sf_centipawn_loss contains mate scores (values up to ~200000).
QUALITY_VARS = ["sf_best_move_match", "sf_centipawn_loss_capped"]

# Position-difficulty measures.
DIFFICULTY_VARS = ["legal_moves_count", "sf_eval_gap_cp_capped", "is_check"]

# Value-of-computation measure (capped version, same reason as CPL).
VOC_VAR = "sf_voc_cp_capped"

# Expertise.
ELO_VAR = "player_elo"

# ----------------------------------------------------------------------------
# Grouping schemes used for descriptive breakdowns
# ----------------------------------------------------------------------------
# Elo bands for figures / robustness (Elo stays continuous in the main models).
ELO_BINS = [0, 1200, 1400, 1600, 1800, 2000, 4000]
ELO_LABELS = ["<1200", "1200-1400", "1400-1600", "1600-1800", "1800-2000", "2000+"]

# ----------------------------------------------------------------------------
# Plotting defaults
# ----------------------------------------------------------------------------
FIG_DPI = 150
PALETTE = "colorblind"


def add_elo_group(df):
    """Attach a categorical Elo-band column to a dataframe (returns the df)."""
    import pandas as pd

    df["elo_group"] = pd.cut(
        df[ELO_VAR], bins=ELO_BINS, labels=ELO_LABELS, right=False
    )
    return df


def add_voc_group(df, voc_col=VOC_VAR):
    """Split positions into low / medium / high VOC by terciles (returns df).

    Also adds a binary median split (`voc_high`) for simple two-group contrasts.
    """
    import pandas as pd

    df["voc_tercile"] = pd.qcut(
        df[voc_col].rank(method="first"), q=3, labels=["low", "medium", "high"]
    )
    df["voc_high"] = (df[voc_col] > df[voc_col].median()).astype(int)
    return df
