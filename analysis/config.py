"""
Shared configuration for the empirical analysis (new-schema / enriched data).
===========================================================================

This version targets the `moves_model_enriched` Parquet dataset produced by the
`lichess_pipeline` (Stockfish 18, low depth 1 / high depth 12), which now spans
SIX months and THREE time controls (Blitz / Rapid / Classical).

Key differences from the old 90k Blitz CSV pipeline
---------------------------------------------------
  - Data are partitioned Parquet (`source_month=* / analysis_time_control_group=*`),
    ~6.75M analysis-ready moves — read with pyarrow, not pandas.read_csv.
  - Premove-like moves and opening moves are ALREADY excluded by cleaning, so
    `game_phase` is only {middlegame, endgame} and no premove filter is needed.
  - `is_check` is not available; several engine columns were renamed.
  - New, useful columns: `analysis_time_control_group`, `decision_time_share_of_clock`,
    `material_balance_before`, `sampling_weight`, `player_identity_status`.

Central place for paths, the old->new column map, variable groupings, grouping
helpers, a data loader, and a publication figure style.
"""
from __future__ import annotations

from pathlib import Path

# ----------------------------------------------------------------------------
# Paths
# ----------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Engine-enriched, multi-time-control dataset (git-ignored; local only).
ENRICHED_DATA = PROJECT_ROOT / "moves_model_enriched"

# Player-focused engine-enriched dataset for the individual-level (H5) analysis:
# ~5k active players kept with all their moves (~46M rows). git-ignored.
PLAYER_ENRICHED = PROJECT_ROOT / "player_moves_model_enriched" / "moves_model_enriched"

OUTPUT_DIR = PROJECT_ROOT / "analysis" / "output"
FIG_DIR = OUTPUT_DIR / "figures"
TABLE_DIR = OUTPUT_DIR / "tables"
for _d in (FIG_DIR, TABLE_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ----------------------------------------------------------------------------
# Column names (new schema). Capped engine variables are the analysis defaults
# (raw versions contain mate scores up to +/-100000).
# ----------------------------------------------------------------------------
# Old CSV name -> new enriched name, kept for reference / porting old code.
RENAMED = {
    "sf_high_score_cp": "sf_high_best_eval",
    "sf_played_score_cp": "sf_player_move_eval",
    "sf_second_score_cp": "sf_second_best_eval",
    "prior_clock_seconds": "clock_before_estimated_seconds",
    "time_control": "time_control_raw",           # + analysis_time_control_group
    # dropped in new schema: is_check, premove_like (premoves pre-excluded)
}

# Outcomes (move quality).
MATCH = "sf_best_move_match"                        # bool -> int in prepare()
CPL = "sf_centipawn_loss_capped"                    # continuous, higher = worse

# Decision time.
TIME_RAW = "decision_time_seconds"
TIME_LOG = "log_decision_time"
TIME_SHARE = "decision_time_share_of_clock"         # time as fraction of clock

# Value of computation and difficulty.
VOC = "sf_voc_cp_capped"
GAP = "sf_eval_gap_cp_capped"
LEGAL = "legal_moves_count"

# Expertise / context.
ELO = "player_elo"
TC_GROUP = "analysis_time_control_group"
PHASE = "game_phase"
CLOCK_BEFORE = "clock_before_estimated_seconds"
WEIGHT = "sampling_weight"


def player_key(name: str | None) -> str | None:
    """Return the case-insensitive player identifier used during sampling.

    Keep the display spelling in ``player`` for auditability, but use this key
    whenever repeated observations are grouped into an individual player.
    """
    normalized = (name or "").strip()
    if not normalized or normalized.lower() in {"?", "-", "anonymous", "anon"}:
        return None
    return normalized.casefold()

# Standard column set pulled for the analysis (keeps memory bounded).
ANALYSIS_COLUMNS = [
    "sample_month", "game_id", "ply", "player", "opponent",
    "player_identity_status", ELO, "opponent_elo", "elo_diff",
    TC_GROUP, "time_control_raw", "base_seconds", "increment_seconds",
    CLOCK_BEFORE, "clock_after_seconds", TIME_RAW, TIME_LOG, TIME_SHARE,
    PHASE, LEGAL, "material_balance_before", WEIGHT,
    MATCH, CPL, "sf_centipawn_loss", VOC, GAP,
    "sf_high_best_eval", "sf_player_move_eval", "sf_low_depth", "sf_high_depth",
]

# ----------------------------------------------------------------------------
# Grouping schemes
# ----------------------------------------------------------------------------
TC_ORDER = ["Blitz", "Rapid", "Classical"]          # slow -> compute budget grows
PHASE_ORDER = ["middlegame", "endgame"]             # no opening (pre-excluded)

# Elo bands (figures / robustness only; Elo stays continuous in the models).
ELO_BINS = [0, 1200, 1400, 1600, 1800, 2000, 4000]
ELO_LABELS = ["<1200", "1200-1400", "1400-1600", "1600-1800", "1800-2000", "2000+"]

# ----------------------------------------------------------------------------
# Publication figure style + palettes
# ----------------------------------------------------------------------------
FIG_DPI = 200

# Colour-blind-safe, consistent across the paper.
TC_COLORS = {"Blitz": "#3C6E9E", "Rapid": "#E1A730", "Classical": "#7B4FA3"}
VOC_COLORS = {"low": "#4C9F70", "medium": "#E1A730", "high": "#C1483A"}
OK_GREEN, BAD_RED, NEUTRAL = "#2E7D46", "#C1483A", "#555555"


def set_pub_style():
    """Apply a clean, consistent publication style to matplotlib."""
    import matplotlib.pyplot as plt

    plt.rcParams.update({
        "figure.dpi": 130, "savefig.dpi": FIG_DPI,
        "savefig.bbox": "tight",
        "font.size": 11, "axes.titlesize": 12, "axes.labelsize": 11,
        "axes.titleweight": "bold",
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "grid.alpha": 0.25, "grid.linewidth": 0.6,
        "legend.frameon": False, "figure.titleweight": "bold",
    })


# ----------------------------------------------------------------------------
# Data loading
# ----------------------------------------------------------------------------
def load_moves(columns=None, time_controls=None, sample_frac=None, seed=7):
    """Load the enriched move-level dataset into a prepared DataFrame.

    Parameters
    ----------
    columns : list[str] | None
        Columns to read; defaults to ANALYSIS_COLUMNS.
    time_controls : list[str] | None
        Restrict to these analysis_time_control_group values (e.g. ["Blitz"]).
    sample_frac : float | None
        Randomly subsample this fraction (for quick iteration / heavy models).
    """
    import pyarrow.dataset as ds

    cols = list(columns) if columns is not None else list(ANALYSIS_COLUMNS)
    dataset = ds.dataset(ENRICHED_DATA, format="parquet", partitioning="hive")
    available = set(dataset.schema.names)
    cols = [c for c in cols if c in available]

    flt = None
    if time_controls is not None:
        import pyarrow.compute as pc
        flt = pc.field(TC_GROUP).isin(list(time_controls))

    df = dataset.to_table(columns=cols, filter=flt).to_pandas()
    if sample_frac is not None and 0 < sample_frac < 1:
        df = df.sample(frac=sample_frac, random_state=seed).reset_index(drop=True)
    return prepare(df)


def load_player_moves(columns=None, time_controls=("Blitz", "Rapid")):
    """Load the PLAYER-FOCUSED enriched dataset for the H5 analysis.

    Restricted to time_controls (default Blitz+Rapid; Classical too thin), with
    engine-error rows (sf_error not null) removed, then prepared.
    """
    import pyarrow.dataset as ds
    import pyarrow.compute as pc

    cols = list(columns) if columns is not None else list(ANALYSIS_COLUMNS)
    if "sf_error" not in cols:
        cols = cols + ["sf_error"]
    dataset = ds.dataset(PLAYER_ENRICHED, format="parquet", partitioning="hive")
    available = set(dataset.schema.names)
    cols = [c for c in cols if c in available]

    flt = pc.field("sf_error").is_null()
    if time_controls is not None:
        flt = flt & pc.field(TC_GROUP).isin(list(time_controls))
    df = dataset.to_table(columns=cols, filter=flt).to_pandas()
    # Belt-and-suspenders: drop any empty-string sf_error too.
    if "sf_error" in df:
        df = df[df["sf_error"].isna() | (df["sf_error"].astype(str).str.strip() == "")]
        df = df.drop(columns=["sf_error"])
    df = prepare(df)
    if "player" in df:
        df["player_key"] = df["player"].map(player_key)
        if df["player_key"].isna().any():
            raise ValueError("player-focused data contains an invalid registered player name")
    return df


def prepare(df):
    """Add derived / rescaled columns and ordered categoricals (returns df)."""
    import numpy as np
    import pandas as pd

    # Binary outcome as int.
    if MATCH in df and df[MATCH].dtype == bool:
        df[MATCH] = df[MATCH].astype(int)

    # Rescaled regressors (readable coefficients; help logit convergence).
    if ELO in df:
        df["elo_100"] = df[ELO] / 100.0                      # per 100 Elo
    if VOC in df:
        df["voc_100"] = df[VOC] / 100.0                      # per 100 cp VOC
    if GAP in df:
        df["gap_100"] = df[GAP] / 100.0                      # per 100 cp gap
    if CLOCK_BEFORE in df:
        df["rem_100"] = df[CLOCK_BEFORE] / 100.0             # per 100 s remaining
    if LEGAL in df:
        df["legal_10"] = df[LEGAL] / 10.0                    # per 10 legal moves

    # Ordered categoricals with sensible reference levels.
    if TC_GROUP in df:
        df[TC_GROUP] = pd.Categorical(
            df[TC_GROUP], categories=TC_ORDER, ordered=True)
    if PHASE in df:
        present = [p for p in PHASE_ORDER if p in set(df[PHASE].dropna())]
        df[PHASE] = pd.Categorical(df[PHASE], categories=present or PHASE_ORDER)

    return df


def add_elo_group(df):
    """Attach a categorical Elo-band column (returns df)."""
    import pandas as pd
    df["elo_group"] = pd.cut(df[ELO], bins=ELO_BINS, labels=ELO_LABELS, right=False)
    return df


def add_voc_group(df, voc_col=VOC):
    """Add VOC terciles + a binary median split (returns df).

    VOC is heavily zero-inflated (~half of moves have VOC 0), so terciles use a
    first-tie-break rank; the labels still order low<medium<high by VOC.
    """
    import pandas as pd
    df["voc_tercile"] = pd.qcut(
        df[voc_col].rank(method="first"), q=3, labels=["low", "medium", "high"])
    df["voc_high"] = (df[voc_col] > df[voc_col].median()).astype(int)
    return df
