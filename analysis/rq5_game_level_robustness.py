"""Game-level holdout robustness check for the existing H5 analysis.

This script does not replace or write any of the main move-level H5 outputs.
It assigns complete games to folds, repeats only the player-level held-out
performance models, and writes separately named CSV files.
"""
from __future__ import annotations

from pathlib import Path
import sys

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

ANALYSIS_DIR = Path(__file__).resolve().parent
if str(ANALYSIS_DIR) not in sys.path:
    sys.path.insert(0, str(ANALYSIS_DIR))

import config as cfg
import rq5_player_mpa as rq5


SEED = 7
MIN_FOLD = 50
BLUNDER_CP = 300
DESIGN = ["voc_100", "legal_10", "rem_100", "is_rapid"]
RESULT_PATH = cfg.TABLE_DIR / "rq5_game_level_robustness.csv"
SAMPLE_PATH = cfg.TABLE_DIR / "rq5_game_level_robustness_sample.csv"


def assign_game_folds(game_ids: pd.Series, seed: int = SEED) -> pd.Series:
    """Assign each unique game to one deterministic random binary fold."""
    if game_ids.isna().any():
        raise ValueError("game-level robustness data contain missing game_id values")
    unique_games = np.sort(game_ids.astype(str).unique())
    rng = np.random.default_rng(seed)
    mapping = pd.Series(
        rng.integers(0, 2, len(unique_games), dtype=np.int8),
        index=unique_games,
    )
    folds = game_ids.astype(str).map(mapping)
    if folds.isna().any():
        raise ValueError("one or more games were not assigned to a fold")
    return folds.astype(np.int8)


def fit_h5_models(perf: pd.DataFrame) -> pd.DataFrame:
    """Fit the signed, quadratic, and absolute-MPA held-out models."""
    rows: list[dict[str, float | int | str]] = []
    outcomes = [
        ("match", "Best-move match"),
        ("cpl", "Centipawn loss"),
        ("blunder", "Blunder rate (CPL>=300)"),
    ]
    specifications = [
        ("signed", "mpa_z", "mpa_z"),
        ("quadratic", "I(mpa_z ** 2)", "mpa_z + I(mpa_z**2)"),
        ("absolute", "mpa_abs", "mpa_abs"),
    ]
    for outcome, label in outcomes:
        for specification, term, rhs in specifications:
            model = smf.ols(
                f"{outcome} ~ {rhs} + elo_100", data=perf
            ).fit(cov_type="HC1")
            rows.append(
                {
                    "outcome": label,
                    "specification": specification,
                    "term": term,
                    "coefficient": model.params[term],
                    "std_error": model.bse[term],
                    "p_value": model.pvalues[term],
                    "n_players": int(model.nobs),
                }
            )
    return pd.DataFrame(rows)


def main() -> None:
    print("Loading existing cleaned player-focused data (Blitz + Rapid) ...")
    df = cfg.load_player_moves(
        columns=[
            cfg.MATCH,
            cfg.CPL,
            cfg.TIME_LOG,
            cfg.VOC,
            cfg.ELO,
            cfg.LEGAL,
            cfg.CLOCK_BEFORE,
            cfg.TC_GROUP,
            "player",
            "game_id",
        ]
    )
    df["is_rapid"] = (df[cfg.TC_GROUP] == "Rapid").astype(np.int8)
    df["fold"] = assign_game_folds(df["game_id"], seed=SEED)

    games_per_fold = df.groupby("fold")["game_id"].nunique()
    if df.groupby("game_id")["fold"].nunique().max() != 1:
        raise AssertionError("a game was assigned to more than one fold")

    first = df[df["fold"] == 0]
    second = df[df["fold"] == 1]
    mpa_first, n_first = rq5.per_player_slopes(
        first, DESIGN, cfg.TIME_LOG
    )
    _, n_second = rq5.per_player_slopes(second, DESIGN, cfg.TIME_LOG)
    eligible = (n_first >= MIN_FOLD) & (n_second >= MIN_FOLD)

    held_out = second.groupby(rq5.PLAYER_GROUP, observed=True)
    perf = pd.DataFrame(
        {
            "mpa": rq5.winsor(mpa_first[eligible]),
            "elo": held_out[cfg.ELO].mean(),
            "match": held_out[cfg.MATCH].mean(),
            "cpl": held_out[cfg.CPL].mean(),
            "blunder": held_out[cfg.CPL].apply(
                lambda values: (values >= BLUNDER_CP).mean()
            ),
        }
    ).dropna()
    perf["mpa_z"] = (perf["mpa"] - perf["mpa"].mean()) / perf["mpa"].std()
    perf["mpa_abs"] = perf["mpa_z"].abs()
    perf["elo_100"] = perf["elo"] / 100.0

    results = fit_h5_models(perf)
    results.to_csv(RESULT_PATH, index=False)
    pd.DataFrame(
        [
            {
                "split_unit": "game",
                "seed": SEED,
                "eligible_moves": len(df),
                "unique_games": df["game_id"].nunique(),
                "games_fold_0": int(games_per_fold.get(0, 0)),
                "games_fold_1": int(games_per_fold.get(1, 0)),
                "players_before_fold_requirement": df[rq5.PLAYER_GROUP].nunique(),
                "players_after_fold_requirement": len(perf),
                "minimum_moves_per_fold": MIN_FOLD,
                "games_crossing_folds": 0,
            }
        ]
    ).to_csv(SAMPLE_PATH, index=False)

    print(f"Eligible moves: {len(df):,}")
    print(f"Unique games: {df['game_id'].nunique():,}")
    print(f"Games by fold: {games_per_fold.to_dict()}")
    print(f"Final players: {len(perf):,}")
    print(results.to_string(index=False))
    print(f"Wrote: {Path(RESULT_PATH)}")
    print(f"Wrote: {Path(SAMPLE_PATH)}")


if __name__ == "__main__":
    main()
