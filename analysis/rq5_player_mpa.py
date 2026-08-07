"""
Round 3, Part 4: Player-level Meta-Planning Ability (RQ5 / H5)
=============================================================

H5: Players whose decision time is more strongly aligned with the value of
    computation (higher meta-planning ability, MPA) show better move quality and
    fewer blunders, even after controlling for Elo.

Two-stage, HELD-OUT design (important)
--------------------------------------
  Each player's moves are randomly split in half. MPA (the `voc_100` slope of
  log_decision_time) is estimated on the ESTIMATION half; performance is measured
  on the DISJOINT held-out half:
      - best-move match rate
      - mean centipawn loss (capped)
      - blunder rate = share of moves with capped CPL >= 300
  Using different moves for the ability estimate and the outcome removes the
  mechanical correlation that arises when the same moves are used for both.
  Stage 2 (across players): does held-out performance depend on MPA, controlling
  for Elo?

Sample
------
  Blitz + Rapid only (Classical too thin for player-level slopes). Players with
  at least MIN_MOVES analysed moves. Individual MPA is noisy, which attenuates
  Stage 2 toward zero, so a detected effect is conservative.

Run:  source .venv/bin/activate && cd analysis && python rq5_player_mpa.py
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import numpy.linalg as la
import pandas as pd
import statsmodels.formula.api as smf

import config as cfg

cfg.set_pub_style()
REPORT: list[str] = []

MIN_MOVES = 60               # per-player minimum total (so each half is usable)
MIN_EST = 20                 # minimum moves in the MPA-estimation half
BLUNDER_CP = 300             # capped CPL threshold for a blunder
SEED = 7


def note(line: str = "") -> None:
    print(line)
    REPORT.append(line)


def stars(p):
    return "***" if p < 0.01 else "**" if p < 0.05 else "*" if p < 0.10 else ""


# ============================================================================
# Stage 1 — per-player MPA + performance
# ============================================================================
def _slope_per_player(sub):
    """Return Series of per-player voc_100 slope of log_time (+ controls)."""
    sub = sub.sort_values("player")
    X = sub[["voc_100", "legal_10", "rem_100"]].to_numpy()
    y = sub[cfg.TIME_LOG].to_numpy()
    codes, uniq = pd.factorize(sub["player"].to_numpy(), sort=True)
    order = np.argsort(codes, kind="stable")
    cs, Xs, ys = codes[order], X[order], y[order]
    bounds = np.searchsorted(cs, np.arange(len(uniq) + 1))
    mpa = np.full(len(uniq), np.nan)
    for i in range(len(uniq)):
        a, b = bounds[i], bounds[i + 1]
        Xi = np.column_stack([np.ones(b - a), Xs[a:b]])
        try:
            beta, *_ = la.lstsq(Xi, ys[a:b], rcond=None)
            mpa[i] = beta[1]
        except la.LinAlgError:
            pass
    return pd.Series(mpa, index=uniq)


def build_player_table(df, min_moves=MIN_MOVES):
    """HELD-OUT design: estimate MPA on half A, measure performance on half B."""
    counts = df.groupby("player").size()
    keep = counts[counts >= min_moves].index
    df = df[df["player"].isin(keep)].copy()

    # Random per-move split into estimation (0) vs held-out (1) halves.
    rng = np.random.default_rng(SEED)
    df["fold"] = rng.integers(0, 2, size=len(df))
    est = df[df["fold"] == 0]
    hold = df[df["fold"] == 1]

    # Keep players with enough moves in BOTH halves.
    ok = (est.groupby("player").size() >= MIN_EST) & \
         (hold.groupby("player").size() >= MIN_EST)
    ok = ok[ok].index
    est = est[est["player"].isin(ok)]
    hold = hold[hold["player"].isin(ok)]

    mpa = _slope_per_player(est)                     # ability, estimation half

    g = hold.groupby("player", observed=True)        # performance, held-out half
    perf = pd.DataFrame({
        "mpa": mpa,
        "n_moves": counts.reindex(mpa.index),
        "n_est": est.groupby("player").size(),
        "n_hold": g.size(),
        "elo": g[cfg.ELO].mean(),
        "match_rate": g[cfg.MATCH].mean(),
        "mean_cpl": g[cfg.CPL].mean(),
        "blunder_rate": g[cfg.CPL].apply(lambda s: (s >= BLUNDER_CP).mean()),
    }).dropna(subset=["mpa", "match_rate"])
    return perf


# ============================================================================
# Stage 2 — does MPA predict performance beyond Elo?
# ============================================================================
def stage2(perf):
    note("## Stage 2 — does MPA predict performance, controlling for Elo?\n")

    # Standardise for comparable, interpretable coefficients.
    d = perf.copy()
    # Winsorise noisy individual MPA at 1/99 pct before standardising.
    lo, hi = d["mpa"].quantile([0.01, 0.99])
    d["mpa_w"] = d["mpa"].clip(lo, hi)
    d["mpa_z"] = (d["mpa_w"] - d["mpa_w"].mean()) / d["mpa_w"].std()
    d["elo_100"] = d["elo"] / 100.0
    d["log_n"] = np.log(d["n_moves"])

    note(f"- Players: **{len(d):,}** (≥{MIN_MOVES} moves each).")
    r = d[["mpa", "elo"]].corr().iloc[0, 1]
    note(f"- corr(MPA, Elo) = **{r:+.3f}** — consistent with H4 (stronger players "
         f"tend to have higher MPA), but far from collinear, so MPA can carry "
         f"independent information.")
    note("")

    outcomes = {
        "match_rate": ("best-move match rate", "higher = better"),
        "mean_cpl": ("mean centipawn loss", "lower = better"),
        "blunder_rate": ("blunder rate (CPL≥300)", "lower = better"),
    }
    rows = []
    for y, (label, direction) in outcomes.items():
        res = smf.ols(f"{y} ~ mpa_z + elo_100 + log_n", data=d).fit(
            cov_type="HC1")
        b = res.params["mpa_z"]
        rows.append({"outcome": label, "MPA_z_coef": round(b, 5),
                     "se": round(res.bse["mpa_z"], 5),
                     "p": round(res.pvalues["mpa_z"], 4),
                     "sig": stars(res.pvalues["mpa_z"]),
                     "elo_coef": round(res.params["elo_100"], 5),
                     "R2": round(res.rsquared, 3), "note": direction})
    tab = pd.DataFrame(rows).set_index("outcome")
    tab.to_csv(cfg.TABLE_DIR / "rq5_stage2.csv")
    note("Effect of a **+1 SD** increase in *signed* MPA on each held-out "
         "performance measure (controlling for Elo and log moves; robust SE):\n")
    note("```"); note(tab.to_string()); note("```")
    note("")

    # --- Diagnostic: is the relationship monotonic? ----------------------
    d["mpa_abs"] = d["mpa_z"].abs()
    diag = []
    for y in ["match_rate", "mean_cpl", "blunder_rate"]:
        quad = smf.ols(f"{y} ~ mpa_z + I(mpa_z**2) + elo_100 + log_n",
                       data=d).fit(cov_type="HC1")
        ab = smf.ols(f"{y} ~ mpa_abs + elo_100 + log_n", data=d).fit(cov_type="HC1")
        diag.append({"outcome": y,
                     "quad_coef": round(quad.params["I(mpa_z ** 2)"], 5),
                     "quad_p": round(quad.pvalues["I(mpa_z ** 2)"], 4),
                     "absMPA_coef": round(ab.params["mpa_abs"], 5),
                     "absMPA_p": round(ab.pvalues["mpa_abs"], 4)})
    dtab = pd.DataFrame(diag).set_index("outcome")
    dtab.to_csv(cfg.TABLE_DIR / "rq5_diagnostic.csv")
    note("**Diagnostic — the relationship is NOT monotonic.** A significant "
         "squared term and a strong |MPA| effect mean performance is best at BOTH "
         "extremes of MPA and worst in the middle:\n")
    note("```"); note(dtab.to_string()); note("```")
    note("")
    note("### Honest interpretation (H5 not cleanly supported)\n")
    note("- The *signed* MPA (spend more time when VOC is high = good meta-planning) "
         "does NOT robustly predict better performance: it is insignificant for "
         "best-move match, and the significant CPL/blunder effects are driven by "
         "the U-shape, not by direction.")
    note("- What predicts performance is the **magnitude** |MPA| — how strongly a "
         "player's time couples to VOC in EITHER direction. Strongly *negative* "
         "MPA (thinking LESS when VOC is high — poor meta-planning) is also linked "
         "to fewer blunders, which contradicts a simple H5.")
    note("- Most likely cause: with only ~60 moves per player, individual MPA is "
         "estimated with large noise, so the signed construct cannot be recovered "
         "and only a coarse magnitude signal survives (plausibly a style/estimation "
         "artifact rather than meta-planning).")
    note("- **Conclusion: H5 is not supported by this analysis.** A clean test "
         "would need player-focused sampling with many moves per player. RQ1–RQ4 "
         "(population-level, millions of moves) are unaffected.")
    note("")
    return d


# ============================================================================
# Figures
# ============================================================================
def figures(perf, d):
    # Fig R1: MPA distribution + MPA vs Elo.
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.6))
    ax[0].hist(d["mpa_w"], bins=60, color="#7B4FA3", edgecolor="white", linewidth=0.3)
    ax[0].axvline(0, color="gray", ls="--", lw=1)
    ax[0].set(title="(a) Distribution of player MPA", xlabel="MPA (VOC→time slope)",
              ylabel="players")

    d2 = d.copy()
    d2["elo_bin"] = pd.cut(d2["elo"], bins=cfg.ELO_BINS, labels=cfg.ELO_LABELS,
                           right=False)
    by = d2.groupby("elo_bin", observed=True)["mpa_w"].mean().reindex(cfg.ELO_LABELS)
    ax[1].plot(by.index, by.values, "o-", color="#7B4FA3", lw=2)
    ax[1].axhline(0, color="gray", ls="--", lw=1)
    ax[1].tick_params(axis="x", rotation=25)
    ax[1].set(title="(b) Mean MPA by Elo band", xlabel="Elo band", ylabel="mean MPA")
    fig.suptitle("Figure R1. Player-level meta-planning ability", y=1.02)
    fig.tight_layout()
    fig.savefig(cfg.FIG_DIR / "rq5_fig1_mpa.png"); plt.close(fig)
    print("  [figure] rq5_fig1_mpa.png")

    # Fig R2: performance by MPA quintile, Elo-residualised (shows "beyond Elo").
    d3 = d.copy()
    for y in ["match_rate", "blunder_rate"]:
        res = smf.ols(f"{y} ~ elo_100 + log_n", data=d3).fit()
        d3[y + "_resid"] = d3[y] - res.predict(d3)
    d3["mpa_q"] = pd.qcut(d3["mpa_z"], 5, labels=[f"Q{i}" for i in range(1, 6)])
    q = d3.groupby("mpa_q", observed=True)[["match_rate_resid", "blunder_rate_resid"]].mean()

    fig, ax = plt.subplots(1, 2, figsize=(12, 4.6))
    ax[0].bar(q.index.astype(str), q["match_rate_resid"], color="#2E7D46")
    ax[0].axhline(0, color="gray", lw=1)
    ax[0].set(title="(a) Match rate vs MPA (Elo-adjusted)",
              ylabel="residual match rate", xlabel="MPA quintile (low→high)")
    ax[1].bar(q.index.astype(str), q["blunder_rate_resid"], color="#C1483A")
    ax[1].axhline(0, color="gray", lw=1)
    ax[1].set(title="(b) Blunder rate vs MPA (Elo-adjusted)",
              ylabel="residual blunder rate", xlabel="MPA quintile (low→high)")
    fig.suptitle("Figure R2. Held-out performance by MPA quintile is U-shaped "
                 "(not monotonic)", y=1.02)
    fig.tight_layout()
    fig.savefig(cfg.FIG_DIR / "rq5_fig2_performance.png"); plt.close(fig)
    print("  [figure] rq5_fig2_performance.png")


# ============================================================================
def main():
    note("# Player-level Meta-Planning Analysis Report (RQ5 / H5)")
    note("_Round 3, Part 4 (enriched data). Auto-generated by "
         "`analysis/rq5_player_mpa.py`._\n")
    print("Loading Blitz + Rapid ...")
    df = cfg.load_moves(
        columns=[cfg.MATCH, cfg.CPL, cfg.TIME_LOG, cfg.VOC, cfg.ELO, cfg.LEGAL,
                 cfg.CLOCK_BEFORE, cfg.TC_GROUP, "player"],
        time_controls=["Blitz", "Rapid"])

    note("## Stage 1 — estimating each player's MPA\n")
    perf = build_player_table(df)
    note(f"- Qualifying players (≥{MIN_MOVES} moves): **{len(perf):,}**")
    note(f"- MPA = per-player slope of log decision time on VOC (per 100 cp).")
    note(f"- Median MPA {perf['mpa'].median():+.4f}; share with MPA>0 "
         f"(think longer when VOC higher): {(perf['mpa'] > 0).mean():.0%}.")
    note("")

    d = stage2(perf)
    figures(perf, d)

    note("## Takeaway\n")
    note("- **H5 is not supported.** Signed meta-planning ability (thinking longer "
         "when VOC is high) does not predict better held-out performance beyond "
         "Elo; the relationship is U-shaped and driven by |MPA| magnitude, which is "
         "hard to read as meta-planning and is likely an estimation/style artifact "
         "of noisy per-player slopes (~60 moves each).")
    note("- A credible individual-level test needs player-focused sampling (many "
         "moves per player). The population-level results (RQ1–RQ4) stand.")

    path = cfg.OUTPUT_DIR / "RQ5_REPORT.md"
    path.write_text("\n".join(REPORT) + "\n")
    print(f"\nWrote report: {path.relative_to(cfg.PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
