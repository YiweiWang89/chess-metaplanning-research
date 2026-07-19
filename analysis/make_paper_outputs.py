"""
Consolidate Rounds 1-2 into paper-ready tables and figures.
===========================================================

Produces, under analysis/output/paper/:
  tables/
    table1_descriptives.{md,tex,csv}     descriptive statistics
    table2_baseline.{md,tex}             RQ1/RQ2 regressions (match + CPL, M1-M4)
    table3_rq3_voc.{md,tex}              RQ3 VOC moderation
    table4_rq4_expertise.{md,tex}        RQ4 VOC x Elo + slope-by-Elo
  figures/
    fig1_distributions.png
    fig2_quality_by_elo.png
    fig3_quality_by_time.png             baseline speed-quality pattern
    fig4_rq3_moderation.png
    fig5_rq4_slope_by_elo.png

All models: engine sample with premove-like moves excluded, player-clustered SE.
Descriptive stats use the full engine sample (premoves included, N=90,123).

Run:  source .venv/bin/activate && cd analysis && python make_paper_outputs.py
"""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

import config as cfg

PAPER = cfg.PROJECT_ROOT / "analysis" / "output" / "paper"
FIG = PAPER / "figures"
TAB = PAPER / "tables"
for _d in (FIG, TAB):
    _d.mkdir(parents=True, exist_ok=True)

# Consistent, publication-ish style.
plt.rcParams.update({
    "figure.dpi": 160, "savefig.dpi": 200,
    "font.size": 11, "axes.titlesize": 12, "axes.labelsize": 11,
    "axes.grid": True, "grid.alpha": 0.3,
})


def stars(p: float) -> str:
    return "***" if p < 0.01 else "**" if p < 0.05 else "*" if p < 0.10 else ""


def cell(res, term, fmt="{:.3f}"):
    """Format 'coef*** \\n (se)' for a term, or '' if absent."""
    if term not in res.params.index:
        return ""
    return f"{fmt.format(res.params[term])}{stars(res.pvalues[term])} " \
           f"({res.bse[term]:.3f})"


def write_table(df: pd.DataFrame, name: str, caption: str, index=True):
    (TAB / f"{name}.md").write_text(
        f"**{caption}**\n\n" + df.to_markdown(index=index) + "\n")
    (TAB / f"{name}.tex").write_text(
        df.to_latex(index=index, escape=True, caption=caption,
                    label=f"tab:{name}"))
    print(f"  [table] {(TAB / f'{name}.md').relative_to(cfg.PROJECT_ROOT)}")


# ============================================================================
# Data
# ============================================================================
def load():
    full = pd.read_csv(cfg.ENGINE_SAMPLE)          # descriptives (with premoves)
    full = cfg.add_elo_group(full)
    full = cfg.add_voc_group(full)

    d = full[full["premove_like"] == 0].copy()      # regression sample
    d["elo_100"] = d["player_elo"] / 100.0
    d["voc_100"] = d["sf_voc_cp_capped"] / 100.0
    d["gap_100"] = d["sf_eval_gap_cp_capped"] / 100.0
    d["rem_100"] = d["prior_clock_seconds"] / 100.0
    d["legal_10"] = d["legal_moves_count"] / 10.0
    top_tc = ["180+0", "300+0", "180+2", "300+3"]
    d["tc_grp"] = np.where(d["time_control"].isin(top_tc),
                           d["time_control"], "other")
    d["game_phase"] = pd.Categorical(
        d["game_phase"], categories=["middlegame", "opening", "endgame"])
    return full, d


def fit(d, formula, kind):
    cov = dict(cov_type="cluster", cov_kwds={"groups": d["player"]})
    if kind == "logit":
        return smf.logit(formula, data=d).fit(disp=0, **cov)
    return smf.ols(formula, data=d).fit(**cov)


# ============================================================================
# Table 1 — Descriptive statistics
# ============================================================================
def table1_descriptives(full: pd.DataFrame):
    rows = [
        ("Expertise", "Player Elo", "player_elo"),
        ("Decision time", "Decision time (s)", "decision_time_seconds"),
        ("", "Log decision time", "log_decision_time"),
        ("", "Remaining time (s)", "prior_clock_seconds"),
        ("Move quality", "Best-move match (0/1)", "sf_best_move_match"),
        ("", "Centipawn loss (capped)", "sf_centipawn_loss_capped"),
        ("Difficulty", "Legal moves", "legal_moves_count"),
        ("", "Evaluation gap (capped, cp)", "sf_eval_gap_cp_capped"),
        ("", "In check (0/1)", "is_check"),
        ("Computation", "VOC (capped, cp)", "sf_voc_cp_capped"),
    ]
    recs = []
    for panel, label, col in rows:
        s = full[col]
        recs.append({
            "Group": panel, "Variable": label,
            "Mean": round(s.mean(), 2), "SD": round(s.std(), 2),
            "Min": round(s.min(), 1), "P25": round(s.quantile(.25), 1),
            "Median": round(s.median(), 1), "P75": round(s.quantile(.75), 1),
            "Max": round(s.max(), 1),
        })
    tab = pd.DataFrame(recs)
    tab.to_csv(TAB / "table1_descriptives.csv", index=False)
    write_table(tab, "table1_descriptives",
                f"Table 1. Descriptive statistics (engine sample, N = {len(full):,} "
                f"moves; {full['game_id'].nunique():,} games).", index=False)
    return tab


# ============================================================================
# Table 2 — Baseline: decision time and move quality
# ============================================================================
BASE_M = {
    "(1)": "log_decision_time",
    "(2)": "log_decision_time + elo_100 + C(tc_grp)",
    "(3)": "log_decision_time + elo_100 + C(tc_grp) + C(game_phase) "
           "+ is_check + legal_10 + rem_100",
    "(4)": "log_decision_time + elo_100 + C(tc_grp) + C(game_phase) "
           "+ is_check + legal_10 + rem_100 + gap_100",
}


def _reg_block(d, yvar, kind):
    fits = {c: fit(d, f"{yvar} ~ {rhs}", kind) for c, rhs in BASE_M.items()}
    r2key = "prsquared" if kind == "logit" else "rsquared"
    out = {}
    for c, res in fits.items():
        out[c] = {
            "Log decision time": cell(res, "log_decision_time"),
            "Elo (per 100)": cell(res, "elo_100"),
            "Evaluation gap (per 100cp)": cell(res, "gap_100"),
            "Time-control FE": "Yes" if "C(tc_grp)" in BASE_M[c] else "No",
            "Phase & position controls":
                "Yes" if "C(game_phase)" in BASE_M[c] else "No",
            "N": f"{int(res.nobs):,}",
            ("Pseudo R²" if kind == "logit" else "R²"):
                f"{getattr(res, r2key):.3f}",
        }
    return pd.DataFrame(out)


def table2_baseline(d):
    match = _reg_block(d, "sf_best_move_match", "logit").reset_index()
    cpl = _reg_block(d, "sf_centipawn_loss_capped", "ols").reset_index()
    # Prepend a panel label column, blanking repeats for a clean look.
    def _panel(df, name):
        df = df.rename(columns={"index": ""})
        df.insert(0, "Panel", [name] + [""] * (len(df) - 1))
        return df
    tab = pd.concat([_panel(match, "A. Best-move match (logit)"),
                     _panel(cpl, "B. Centipawn loss (OLS)")], ignore_index=True)
    write_table(tab, "table2_baseline",
                "Table 2. Decision time and move quality (player-clustered SE; "
                "premove-like moves excluded). Coefficient (SE). "
                "*** p<.01, ** p<.05, * p<.10.", index=False)
    return tab


# ============================================================================
# Table 3 — RQ3 VOC moderation
# ============================================================================
def table3_rq3(d):
    ctrl = "elo_100 + C(tc_grp) + C(game_phase) + is_check + legal_10 + rem_100"
    specs = {
        ("Match (logit)", "base"): ("sf_best_move_match", "logit", ctrl),
        ("Match (logit)", "+diff"): ("sf_best_move_match", "logit", ctrl + " + gap_100"),
        ("CPL (OLS)", "base"): ("sf_centipawn_loss_capped", "ols", ctrl),
        ("CPL (OLS)", "+diff"): ("sf_centipawn_loss_capped", "ols", ctrl + " + gap_100"),
    }
    out = {}
    for key, (yv, kind, c) in specs.items():
        res = fit(d, f"{yv} ~ log_decision_time * voc_100 + {c}", kind)
        out[" / ".join(key)] = {
            "Log decision time": cell(res, "log_decision_time"),
            "VOC (per 100cp)": cell(res, "voc_100"),
            "Log time × VOC": cell(res, "log_decision_time:voc_100"),
            "Difficulty control": "Yes" if "gap_100" in c else "No",
            "N": f"{int(res.nobs):,}",
        }
    tab = pd.DataFrame(out)
    write_table(tab, "table3_rq3_voc",
                "Table 3. VOC moderation of the time-quality relationship "
                "(RQ3). All models include Elo, time-control FE, phase, check, "
                "legal moves, remaining time. Player-clustered SE.")
    return tab


# ============================================================================
# Table 4 — RQ4 expertise and time allocation
# ============================================================================
def table4_rq4(d):
    ctrl = "C(tc_grp) + C(game_phase) + is_check + legal_10 + rem_100"
    res = fit(d, f"log_decision_time ~ voc_100 * elo_100 + {ctrl}", "ols")
    panelA = pd.DataFrame({"log(decision time)": {
        "VOC (per 100cp)": cell(res, "voc_100"),
        "Elo (per 100)": cell(res, "elo_100"),
        "VOC × Elo": cell(res, "voc_100:elo_100", fmt="{:.4f}"),
        "Controls": "Yes",
        "N": f"{int(res.nobs):,}",
        "R²": f"{res.rsquared:.3f}",
    }})
    write_table(panelA, "table4_rq4_expertise",
                "Table 4. Expertise and time allocation (RQ4): "
                "log(decision time) ~ VOC × Elo + controls. "
                "Player-clustered SE.")

    # Slope-by-band (also its own small table).
    rows = []
    for grp, g in d.groupby("elo_group", observed=True):
        r = fit(g, "log_decision_time ~ voc_100 + legal_10 + rem_100 + "
                   "C(game_phase) + is_check + C(tc_grp)", "ols")
        ci = r.conf_int().loc["voc_100"]
        rows.append({"Elo band": str(grp),
                     "VOC->time slope": round(r.params["voc_100"], 4),
                     "SE": round(r.bse["voc_100"], 4),
                     "95% CI": f"[{ci[0]:.3f}, {ci[1]:.3f}]",
                     "N": f"{int(r.nobs):,}"})
    order = {lab: i for i, lab in enumerate(cfg.ELO_LABELS)}
    slopes = pd.DataFrame(rows).sort_values(
        "Elo band", key=lambda s: s.map(order)).reset_index(drop=True)
    write_table(slopes, "table4b_rq4_slope_by_elo",
                "Table 4b. VOC->decision-time slope within Elo bands (RQ4).",
                index=False)
    return panelA, slopes


# ============================================================================
# Figures
# ============================================================================
def fig1_distributions(full):
    fig, ax = plt.subplots(2, 3, figsize=(14, 7.5))
    sns_hist = lambda a, x, **k: a.hist(x, bins=k.get("bins", 40),
                                        color=k.get("c", "steelblue"),
                                        edgecolor="white", linewidth=0.3)
    sns_hist(ax[0, 0], full["player_elo"], bins=50)
    ax[0, 0].set(title="(a) Player Elo", xlabel="Elo")
    sns_hist(ax[0, 1], full["decision_time_seconds"].clip(upper=40))
    ax[0, 1].set(title="(b) Decision time (s, ≤40)", xlabel="seconds")
    sns_hist(ax[0, 2], full["log_decision_time"])
    ax[0, 2].set(title="(c) Log decision time", xlabel="log(1+s)")
    sns_hist(ax[1, 0], full["legal_moves_count"], c="seagreen")
    ax[1, 0].set(title="(d) Legal moves", xlabel="count")
    sns_hist(ax[1, 1], full["sf_centipawn_loss_capped"].clip(upper=400), c="indianred")
    ax[1, 1].set(title="(e) Centipawn loss (≤400)", xlabel="cp")
    sns_hist(ax[1, 2], full["sf_voc_cp_capped"].clip(upper=400), c="indianred")
    ax[1, 2].set(title="(f) VOC (≤400)", xlabel="cp")
    for a in ax.ravel():
        a.set_ylabel("moves")
    fig.suptitle("Figure 1. Distributions of core variables", y=1.01, fontsize=13)
    fig.tight_layout()
    fig.savefig(FIG / "fig1_distributions.png", bbox_inches="tight")
    plt.close(fig)


def fig2_quality_by_elo(full):
    agg = full.groupby("elo_group", observed=True).agg(
        match=("sf_best_move_match", "mean"),
        cpl=("sf_centipawn_loss_capped", "mean")).reindex(cfg.ELO_LABELS)
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.6))
    ax[0].bar(agg.index, agg["match"], color="seagreen")
    ax[0].set(title="(a) Best-move match rate", ylabel="rate")
    ax[1].bar(agg.index, agg["cpl"], color="indianred")
    ax[1].set(title="(b) Mean centipawn loss", ylabel="cp")
    for a in ax:
        a.tick_params(axis="x", rotation=35)
    fig.suptitle("Figure 2. Move quality increases with Elo", y=1.02, fontsize=13)
    fig.tight_layout()
    fig.savefig(FIG / "fig2_quality_by_elo.png", bbox_inches="tight")
    plt.close(fig)


def fig3_quality_by_time(d):
    dd = d.copy()
    dd["dec"] = pd.qcut(dd["decision_time_seconds"].rank(method="first"),
                        10, labels=False) + 1
    b = dd.groupby("dec").agg(t=("decision_time_seconds", "mean"),
                              match=("sf_best_move_match", "mean"),
                              cpl=("sf_centipawn_loss_capped", "mean"))
    fig, ax1 = plt.subplots(figsize=(7.5, 4.8))
    ax1.plot(b["t"], b["match"], "o-", color="seagreen", label="match")
    ax1.set(xscale="log", xlabel="mean decision time within decile (s)")
    ax1.set_ylabel("best-move match rate", color="seagreen")
    ax2 = ax1.twinx()
    ax2.plot(b["t"], b["cpl"], "s--", color="indianred")
    ax2.set_ylabel("mean centipawn loss (cp)", color="indianred")
    ax2.grid(False)
    fig.suptitle("Figure 3. Longer thinking is associated with worse moves",
                 fontsize=13)
    fig.tight_layout()
    fig.savefig(FIG / "fig3_quality_by_time.png", bbox_inches="tight")
    plt.close(fig)


def fig4_rq3(d):
    dd = d.copy()
    dd["dec"] = pd.qcut(dd["decision_time_seconds"].rank(method="first"),
                        10, labels=False) + 1
    g = dd.groupby(["voc_tercile", "dec"], observed=True).agg(
        t=("decision_time_seconds", "mean"),
        match=("sf_best_move_match", "mean"),
        cpl=("sf_centipawn_loss_capped", "mean")).reset_index()
    colors = {"low": "#4C9F70", "medium": "#E1A730", "high": "#C1483A"}
    fig, ax = plt.subplots(1, 2, figsize=(13, 4.8))
    for lvl, gg in g.groupby("voc_tercile", observed=True):
        ax[0].plot(gg["t"], gg["match"], "o-", color=colors[lvl], label=f"{lvl} VOC")
        ax[1].plot(gg["t"], gg["cpl"], "o-", color=colors[lvl], label=f"{lvl} VOC")
    ax[0].set(xscale="log", ylabel="best-move match rate",
              xlabel="decision time (s)", title="(a) Match")
    ax[1].set(xscale="log", ylabel="mean centipawn loss (cp)",
              xlabel="decision time (s)", title="(b) Centipawn loss")
    ax[0].legend(title="position VOC")
    fig.suptitle("Figure 4. The time penalty is smaller when VOC is high (RQ3)",
                 y=1.02, fontsize=13)
    fig.tight_layout()
    fig.savefig(FIG / "fig4_rq3_moderation.png", bbox_inches="tight")
    plt.close(fig)


def fig5_rq4(slopes):
    fig, ax = plt.subplots(figsize=(7.8, 4.8))
    lo = slopes["VOC->time slope"] - slopes["95% CI"].str.extract(
        r"\[([-.\d]+),").astype(float)[0].values
    hi = slopes["95% CI"].str.extract(r", ([-.\d]+)\]").astype(float)[0].values \
        - slopes["VOC->time slope"]
    x = range(len(slopes))
    ax.errorbar(x, slopes["VOC->time slope"], yerr=[lo, hi], fmt="o-",
                color="mediumpurple", capsize=4, lw=2, markersize=7)
    ax.axhline(0, color="gray", ls="--", lw=1)
    ax.set_xticks(list(x))
    ax.set_xticklabels(slopes["Elo band"], rotation=30, ha="right")
    ax.set(ylabel="VOC → log(time) slope (per +100 cp)", xlabel="Elo band")
    fig.suptitle("Figure 5. Stronger players allocate time to high-VOC "
                 "positions (RQ4)", fontsize=12)
    fig.tight_layout()
    fig.savefig(FIG / "fig5_rq4_slope_by_elo.png", bbox_inches="tight")
    plt.close(fig)


# ============================================================================
def main():
    full, d = load()
    print("Tables:")
    table1_descriptives(full)
    table2_baseline(d)
    table3_rq3(d)
    _, slopes = table4_rq4(d)
    print("Figures:")
    fig1_distributions(full)
    fig2_quality_by_elo(full)
    fig3_quality_by_time(d)
    fig4_rq3(d)
    fig5_rq4(slopes)
    for f in sorted(FIG.glob("*.png")):
        print(f"  [figure] {f.relative_to(cfg.PROJECT_ROOT)}")
    print(f"\nAll paper outputs in {PAPER.relative_to(cfg.PROJECT_ROOT)}/")


if __name__ == "__main__":
    main()
