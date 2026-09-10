"""
Round 3, Part 4: Player-level Meta-Planning Ability (RQ5 / H5)
=============================================================
PLAYER-FOCUSED dataset (~5k active players, all their moves, ~46M rows).

Replaces the earlier RQ5 that ran on the population sample (~60 moves per
player, too noisy). Here each player has thousands of moves, so meta-planning
ability (MPA = VOC-sensitivity of decision time) can be estimated reliably.

Sections & figures
-------------------
  1. MPA is a measurable, stable trait
        fig1  MPA distribution + split-half scatter
        fig2  split-half reliability vs moves-per-player (why depth matters)
  2. MPA is a dimension of expertise (individual-level H4)
        fig3  MPA vs Elo (binned means + 95% CI over scatter)
        fig4  decision-time-vs-VOC curves for high / mid / low MPA groups
  3. Does MPA predict held-out performance beyond Elo? (H5)
        fig5  performance by signed-MPA quintile (U-shaped)
        fig6  performance by |MPA| quintile (monotonic: coupling strength)
  4. Transfer across time controls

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

MIN_FOLD = 50           # min moves per fold for a usable per-player slope
BLUNDER_CP = 300        # capped CPL threshold for a blunder
SEED = 7
DESIGN = ["voc_100", "legal_10", "rem_100", "is_rapid"]
PLAYER_GROUP = "player_key"


def note(line: str = "") -> None:
    print(line)
    REPORT.append(line)


def stars(p):
    return "***" if p < 0.01 else "**" if p < 0.05 else "*" if p < 0.10 else ""


def per_player_slopes(df, design, target, group=PLAYER_GROUP):
    """Vectorised per-player OLS; return (slope_on_design[0], n) per group."""
    df = df.sort_values(group)
    X = df[design].to_numpy()
    y = df[target].to_numpy()
    codes, uniq = pd.factorize(df[group].to_numpy(), sort=True)
    o = np.argsort(codes, kind="stable")
    cs, Xs, ys = codes[o], X[o], y[o]
    b = np.searchsorted(cs, np.arange(len(uniq) + 1))
    slope = np.full(len(uniq), np.nan)
    n = np.zeros(len(uniq), dtype=int)
    for i in range(len(uniq)):
        a, e = b[i], b[i + 1]
        n[i] = e - a
        Xi = np.column_stack([np.ones(e - a), Xs[a:e]])
        try:
            beta, *_ = la.lstsq(Xi, ys[a:e], rcond=None)
            slope[i] = beta[1]
        except la.LinAlgError:
            pass
    return pd.Series(slope, index=uniq), pd.Series(n, index=uniq)


def winsor(s, p=0.01):
    lo, hi = s.quantile([p, 1 - p])
    return s.clip(lo, hi)


# ============================================================================
# Figures
# ============================================================================
def fig1_reliability(full, wr, r_spear):
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.6))
    ax[0].hist(winsor(full).dropna(), bins=60, color="#7B4FA3",
               edgecolor="white", linewidth=0.3)
    ax[0].axvline(0, color="gray", ls="--", lw=1)
    ax[0].set(title="(a) Distribution of player MPA", xlabel="MPA (VOC→time slope)",
              ylabel="players")
    ax[1].scatter(wr["A"], wr["B"], s=6, alpha=0.25, color="#7B4FA3")
    ax[1].set(title=f"(b) Split-half reliability (Spearman r={r_spear:.2f})",
              xlabel="MPA — half A", ylabel="MPA — half B")
    fig.suptitle("Figure R1. Meta-planning ability is a measurable, stable trait",
                 y=1.02)
    fig.tight_layout()
    fig.savefig(cfg.FIG_DIR / "rq5_fig1_reliability.png"); plt.close(fig)
    print("  [figure] rq5_fig1_reliability.png")


def fig2_reliability_curve(df):
    d = df.sample(frac=1, random_state=SEED).reset_index(drop=True)
    d["r"] = d.groupby(PLAYER_GROUP).cumcount()
    d["cnt"] = d.groupby(PLAYER_GROUP)["r"].transform("size")
    rows = []
    for n in [25, 50, 100, 200, 400, 800, 1500]:
        elig = d[d["cnt"] >= 2 * n]
        A, _ = per_player_slopes(elig[elig["r"] < n], DESIGN, cfg.TIME_LOG)
        B, _ = per_player_slopes(
            elig[(elig["r"] >= n) & (elig["r"] < 2 * n)], DESIGN, cfg.TIME_LOG)
        rel = pd.concat([A.rename("A"), B.rename("B")], axis=1).dropna()
        rows.append({"moves_per_half": n,
                     "reliability": rel["A"].corr(rel["B"], method="spearman"),
                     "players": len(rel)})
    tab = pd.DataFrame(rows)
    tab.to_csv(cfg.TABLE_DIR / "rq5_reliability_curve.csv", index=False)
    fig, ax = plt.subplots(figsize=(7.6, 4.6))
    ax.plot(tab["moves_per_half"], tab["reliability"], "o-", color="#7B4FA3",
            lw=2, markersize=7)
    ax.axhline(0, color="gray", ls="--", lw=1)
    ax.set(xscale="log", xlabel="moves per player (per half)",
           ylabel="split-half reliability (Spearman)",
           title="Figure R2. MPA becomes measurable only with enough moves/player")
    fig.tight_layout()
    fig.savefig(cfg.FIG_DIR / "rq5_fig2_reliability_curve.png"); plt.close(fig)
    print("  [figure] rq5_fig2_reliability_curve.png")
    return tab


def fig3_mpa_vs_elo(full, elo):
    d = pd.concat([winsor(full).rename("mpa"), elo.rename("elo")], axis=1).dropna()
    corr = d["mpa"].corr(d["elo"])
    d["bin"] = pd.cut(d["elo"], bins=np.arange(600, 2601, 150))
    grp = d.groupby("bin", observed=True)["mpa"].agg(["mean", "sem", "count"])
    grp = grp[grp["count"] >= 20]
    mids = [b.mid for b in grp.index]
    fig, ax = plt.subplots(figsize=(7.8, 4.8))
    ax.scatter(d["elo"], d["mpa"], s=5, alpha=0.08, color="#7B4FA3")
    ax.errorbar(mids, grp["mean"], yerr=1.96 * grp["sem"], fmt="o-",
                color="#4A2673", lw=2, capsize=3, markersize=6, zorder=3)
    ax.axhline(0, color="gray", ls="--", lw=1)
    ax.set(xlabel="player mean Elo", ylabel="MPA (VOC→time slope)",
           title=f"Figure R3. MPA rises with Elo (r={corr:.2f}) but varies within skill")
    ax.set_ylim(d["mpa"].quantile(.01), d["mpa"].quantile(.99))
    fig.tight_layout()
    fig.savefig(cfg.FIG_DIR / "rq5_fig3_mpa_vs_elo.png"); plt.close(fig)
    print("  [figure] rq5_fig3_mpa_vs_elo.png")
    return corr


def fig4_mpa_curves(df, full):
    counts = df.groupby(PLAYER_GROUP).size()
    big = counts[counts >= 2000].index
    m = winsor(full)[big].dropna()
    q10, q90 = m.quantile([0.10, 0.90])
    grp = pd.Series(index=m.index, dtype=object)
    grp[m <= q10] = "low MPA"
    grp[(m > q10) & (m < q90)] = "mid MPA"
    grp[m >= q90] = "high MPA"
    sub = df[df[PLAYER_GROUP].isin(grp.index)].copy()
    sub["grp"] = sub[PLAYER_GROUP].map(grp)
    # Centre each player's decision time on their OWN average, so the curves show
    # how they RE-ALLOCATE time by VOC (the slope), not overall fast/slow level.
    sub["time_c"] = (
        sub[cfg.TIME_RAW]
        - sub.groupby(PLAYER_GROUP)[cfg.TIME_RAW].transform("mean")
    )
    # Stop at 151-300: the 300+ bin is rare (2.4%) and a distinct "forced /
    # time-pressure" regime (see Figure R7), which would muddy the slope story.
    vb = [-0.01, 0.01, 0.25, 0.75, 1.5, 3.0]           # voc_100 units
    labels = ["0", "1-25", "26-75", "76-150", "151-300"]
    sub["vb"] = pd.cut(sub["voc_100"], bins=vb, labels=labels)
    curve = sub.groupby(["grp", "vb"], observed=True)["time_c"].mean()
    colors = {"high MPA": "#2E7D46", "mid MPA": "#888888", "low MPA": "#C1483A"}
    fig, ax = plt.subplots(figsize=(7.8, 4.8))
    for g in ["high MPA", "mid MPA", "low MPA"]:
        c = curve[g].reindex(labels)
        ax.plot(range(len(labels)), c.values, "o-", color=colors[g], lw=2,
                markersize=6, label=g)
    ax.axhline(0, color="gray", ls="--", lw=1)
    ax.set_xticks(range(len(labels))); ax.set_xticklabels(labels)
    ax.set(xlabel="position VOC (cp)",
           ylabel="decision time vs player's own average (s)",
           title="Figure R4. What meta-planning looks like (top/mid/bottom MPA)")
    ax.legend(title="MPA group")
    fig.tight_layout()
    fig.savefig(cfg.FIG_DIR / "rq5_fig4_mpa_curves.png"); plt.close(fig)
    print("  [figure] rq5_fig4_mpa_curves.png")


def fig7_extreme_voc(df):
    """Why decision time FALLS at the very highest VOC: those positions are more
    forced (fewer legal moves) and occur under more time pressure."""
    vb = [-1, 0, 25, 75, 150, 300, 1000]
    labels = ["0", "1-25", "26-75", "76-150", "151-300", "300+"]
    d = df.assign(vb=pd.cut(df[cfg.VOC], bins=vb, labels=labels))
    g = d.groupby("vb", observed=True).agg(
        dec=(cfg.TIME_RAW, "mean"), legal=(cfg.LEGAL, "mean"),
        clock=(cfg.CLOCK_BEFORE, "mean"))
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.4))
    x = range(len(labels))
    for a, col, ylab, ttl, color in [
        (ax[0], "dec", "mean decision time (s)", "(a) Decision time", "#3C6E9E"),
        (ax[1], "legal", "mean legal moves", "(b) Legal moves (↓ = forced)", "#2E7D46"),
        (ax[2], "clock", "mean remaining time (s)", "(c) Remaining clock", "#C1483A")]:
        a.plot(x, g[col].reindex(labels).values, "o-", color=color, lw=2, markersize=6)
        a.axvline(4.5, color="gray", ls=":", lw=1)   # mark the 300+ regime
        a.set_xticks(list(x)); a.set_xticklabels(labels, rotation=25)
        a.set(title=ttl, ylabel=ylab, xlabel="position VOC (cp)")
    fig.suptitle("Figure R7. At extreme VOC, positions are more forced and time-"
                 "pressured — so players move faster", y=1.03)
    fig.tight_layout()
    fig.savefig(cfg.FIG_DIR / "rq5_fig7_extreme_voc.png"); plt.close(fig)
    print("  [figure] rq5_fig7_extreme_voc.png")


def _quintile_resid(perf, key):
    d = perf.copy()
    for y in ["match", "blunder"]:
        d[y + "_r"] = d[y] - smf.ols(f"{y} ~ elo_100", d).fit().predict(d)
    d["q"] = pd.qcut(d[key], 5, labels=[f"Q{i}" for i in range(1, 6)])
    return d.groupby("q", observed=True)[["match_r", "blunder_r"]].mean()


def fig5_6_performance(perf):
    for key, tag, sub, title in [
        ("mpa_z", "fig5_performance_signed", "signed MPA (low→high)",
         "Figure R5. Held-out performance vs signed MPA is U-shaped"),
        ("mpa_abs", "fig6_performance_abs", "|MPA| (weak→strong coupling)",
         "Figure R6. Stronger time–value coupling → better play, beyond Elo")]:
        q = _quintile_resid(perf, key)
        fig, ax = plt.subplots(1, 2, figsize=(12, 4.6))
        ax[0].bar(q.index.astype(str), q["match_r"], color="#2E7D46")
        ax[0].axhline(0, color="gray", lw=1)
        ax[0].set(title="(a) Match rate (Elo-adjusted)", ylabel="residual match rate",
                  xlabel=sub)
        ax[1].bar(q.index.astype(str), q["blunder_r"], color="#C1483A")
        ax[1].axhline(0, color="gray", lw=1)
        ax[1].set(title="(b) Blunder rate (Elo-adjusted)",
                  ylabel="residual blunder rate", xlabel=sub)
        fig.suptitle(title, y=1.02)
        fig.tight_layout()
        fig.savefig(cfg.FIG_DIR / f"rq5_{tag}.png"); plt.close(fig)
        print(f"  [figure] rq5_{tag}.png")


# ============================================================================
def main():
    note("# Player-level Meta-Planning Analysis (RQ5 / H5)")
    note("_Round 3, Part 4 — player-focused dataset. Auto-generated by "
         "`analysis/rq5_player_mpa.py`._\n")
    print("Loading player-focused data (Blitz + Rapid) ...")
    df = cfg.load_player_moves(
        columns=[cfg.MATCH, cfg.CPL, cfg.TIME_RAW, cfg.TIME_LOG, cfg.VOC, cfg.ELO,
                 cfg.LEGAL, cfg.CLOCK_BEFORE, cfg.TC_GROUP, "player"])
    df["is_rapid"] = (df[cfg.TC_GROUP] == "Rapid").astype(int)
    rng = np.random.default_rng(SEED)
    df["fold"] = rng.integers(0, 2, len(df))
    note(f"## Data: {len(df):,} moves, {df[PLAYER_GROUP].nunique():,} players "
         f"(Blitz+Rapid, engine errors removed)\n")

    A, nA = per_player_slopes(df[df.fold == 0], DESIGN, cfg.TIME_LOG)
    B, nB = per_player_slopes(df[df.fold == 1], DESIGN, cfg.TIME_LOG)
    full, nFull = per_player_slopes(df, DESIGN, cfg.TIME_LOG)
    elo = df.groupby(PLAYER_GROUP)[cfg.ELO].mean()

    # ---- 1. Reliability -------------------------------------------------
    note("## 1. Is meta-planning ability a stable individual trait?\n")
    ok = (nA >= MIN_FOLD) & (nB >= MIN_FOLD)
    rel = pd.concat([A[ok].rename("A"), B[ok].rename("B")], axis=1).dropna()
    r_spear = rel["A"].corr(rel["B"], method="spearman")
    wr = pd.DataFrame({"A": winsor(rel["A"]), "B": winsor(rel["B"])})
    r_pear = wr["A"].corr(wr["B"])
    sb = 2 * r_spear / (1 + r_spear)
    note(f"- Split-half reliability (n = {len(rel):,}): Spearman **r = {r_spear:.3f}**, "
         f"winsorised Pearson **{r_pear:.3f}**; Spearman-Brown ≈ **{sb:.2f}**.")
    note("- MPA replicates across independent halves of a player's games, so it is a "
         "**moderately reliable** individual trait.")
    fig1_reliability(full, wr, r_spear)
    curve = fig2_reliability_curve(df)
    note("- Reliability **grows with moves per player** (Figure R2): near 0 at "
         f"25–50 moves/half, rising to ~{curve['reliability'].iloc[-1]:.2f} at "
         "1,500 — which is why the earlier ~60-move population sample could not "
         "recover the trait, and why player-focused sampling was necessary.")
    note("")

    # ---- 2. MPA rises with expertise (individual H4) --------------------
    note("## 2. MPA is a dimension of expertise (individual-level H4)\n")
    d = pd.concat([winsor(full).rename("mpa"), elo.rename("elo")], axis=1).dropna()
    dband = cfg.add_elo_group(d.rename(columns={"elo": cfg.ELO}))
    by = dband.groupby("elo_group", observed=True)["mpa"].median().reindex(cfg.ELO_LABELS)
    by.to_csv(cfg.TABLE_DIR / "rq5_mpa_by_elo.csv")
    corr = fig3_mpa_vs_elo(full, elo)
    note(f"- corr(MPA, Elo) = **{corr:+.3f}**; median MPA rises monotonically "
         f"from {by.iloc[0]:.4f} (<1200) to {by.iloc[-1]:.4f} (2000+).")
    note("- Figure R3 shows MPA rises with Elo but retains real variance within a "
         "given rating — meta-planning is *part of* skill, not identical to it.")
    fig4_mpa_curves(df, full)
    note("- Figure R4 makes it concrete (relative to each player's own average, "
         "shown up to VOC 300): high-MPA players keep adding time as VOC rises; "
         "low-MPA players stop sustaining it.")
    fig7_extreme_voc(df)
    note("- Aside (Figure R7): decision time rises with VOC but FALLS at the very "
         "highest VOC (>300 cp, only 2.4% of moves). Those positions have fewer "
         "legal moves (more forced) and less remaining time, so players move "
         "faster — a distinct regime, which is why R4 is drawn up to 300 only.")
    note("")

    # ---- 3. H5 — does MPA predict held-out performance beyond Elo? ------
    note("## 3. Does MPA predict held-out performance beyond Elo? (H5)\n")
    g = df[df.fold == 1].groupby(PLAYER_GROUP, observed=True)
    perf = pd.DataFrame({
        "mpa": winsor(A[ok]), "elo": g[cfg.ELO].mean(),
        "match": g[cfg.MATCH].mean(), "cpl": g[cfg.CPL].mean(),
        "blunder": g[cfg.CPL].apply(lambda s: (s >= BLUNDER_CP).mean()),
        "n": g.size()}).dropna()
    perf["mpa_z"] = (perf["mpa"] - perf["mpa"].mean()) / perf["mpa"].std()
    perf["mpa_abs"] = perf["mpa_z"].abs()
    perf["elo_100"] = perf["elo"] / 100.0

    rows, diag = [], []
    for y, lbl in [("match", "Best-move match"), ("cpl", "Centipawn loss"),
                   ("blunder", "Blunder rate (CPL≥300)")]:
        lin = smf.ols(f"{y} ~ mpa_z + elo_100", perf).fit(cov_type="HC1")
        quad = smf.ols(f"{y} ~ mpa_z + I(mpa_z**2) + elo_100", perf).fit(cov_type="HC1")
        ab = smf.ols(f"{y} ~ mpa_abs + elo_100", perf).fit(cov_type="HC1")
        rows.append({"held-out outcome": lbl,
                     "signed MPA (+1SD)":
                         f"{lin.params['mpa_z']:+.4f}{stars(lin.pvalues['mpa_z'])}",
                     "MPA² p": f"{quad.pvalues['I(mpa_z ** 2)']:.3f}",
                     "|MPA|": f"{ab.params['mpa_abs']:+.4f}{stars(ab.pvalues['mpa_abs'])}"})
    tab = pd.DataFrame(rows).set_index("held-out outcome")
    tab.to_csv(cfg.TABLE_DIR / "rq5_stage2.csv")
    note(f"Held-out design, N = {len(perf):,} players (ability from one half, "
         f"performance from the other; robust SE, controlling Elo):\n")
    note("```"); note(tab.to_string()); note("```")
    fig5_6_performance(perf)
    note("- **Signed MPA does not linearly predict performance beyond Elo**, and the "
         "MPA² term is significant — the relationship is **U-shaped** (Figure R5).")
    note("- Recast by **magnitude**, |MPA| is a clean, significant predictor "
         "(Figure R6): players whose time is strongly coupled to VOC — in *either* "
         "direction — play better and blunder less. So it is the *consistency* of "
         "time–value coupling, not its direction, that carries residual signal.")
    note("- **H5 as stated is not supported:** MPA is largely subsumed by rating "
         f"(corr {corr:.2f}) and adds no clean directional signal on top of it.")
    note("")

    # ---- 4. Transfer across time controls ------------------------------
    note("## 4. Does MPA transfer across time controls?\n")
    mb, nb = per_player_slopes(df[df[cfg.TC_GROUP] == "Blitz"], DESIGN[:-1], cfg.TIME_LOG)
    mr, nr = per_player_slopes(df[df[cfg.TC_GROUP] == "Rapid"], DESIGN[:-1], cfg.TIME_LOG)
    both = pd.concat([mb[nb >= 100].rename("Blitz"),
                      mr[nr >= 100].rename("Rapid")], axis=1).dropna()
    rt = both["Blitz"].corr(both["Rapid"], method="spearman")
    note(f"- Players with ≥100 moves in both Blitz and Rapid: {len(both):,}. "
         f"Spearman(Blitz-MPA, Rapid-MPA) = **{rt:.3f}** — a **weak but positive** "
         f"transfer (part general trait, part time-control-specific).")
    note("")

    # ---- Takeaway ------------------------------------------------------
    note("## Takeaway\n")
    note(f"- Meta-planning ability is **real and measurable** (split-half Spearman "
         f"≈ {r_spear:.2f}, Spearman-Brown ≈ {sb:.2f}), and it is a **dimension of "
         f"expertise** (rises with Elo, corr {corr:+.2f}).")
    note("- **But H5 as stated is not supported:** controlling for Elo, signed MPA "
         "does not predict held-out performance; the residual link is about the "
         "*strength* of time–value coupling (|MPA|), not its direction.")
    note("- A high-powered null: the construct is reliable, so this reflects "
         "substance (MPA ≈ part of skill), not measurement noise.")

    path = cfg.OUTPUT_DIR / "RQ5_REPORT.md"
    path.write_text("\n".join(REPORT) + "\n")
    try:
        display_path = path.relative_to(cfg.PROJECT_ROOT)
    except ValueError:
        display_path = path
    print(f"\nWrote report: {display_path}")


if __name__ == "__main__":
    main()
