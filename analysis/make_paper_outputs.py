"""
Consolidate Round 3 results into paper-ready tables (enriched, new schema).
===========================================================================

Refits the reported models on the full ~6.75M-move enriched dataset and writes
formal tables in Markdown, LaTeX (booktabs), and CSV under
analysis/output/paper_tables/:

  table1_descriptives            descriptive statistics (overall + by time control)
  table2_baseline                RQ1/RQ2 progressive regressions (match + CPL)
  table3_baseline_by_tc          decision-time coefficient within each time control
  table4_rq3_voc                 RQ3 VOC moderation
  table5_rq4_expertise           RQ4 VOC x Elo + slope by Elo band
  table6_rq5_player              RQ5 held-out player-level result (H5, honest)

Run:  source .venv/bin/activate && cd analysis && python make_paper_outputs.py
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf

import config as cfg
import rq5_player_mpa as rq5

PAPER = cfg.OUTPUT_DIR / "paper_tables"
PAPER.mkdir(parents=True, exist_ok=True)


def stars(p):
    return "***" if p < 0.01 else "**" if p < 0.05 else "*" if p < 0.10 else ""


def cell(res, term, fmt="{:.3f}"):
    if term not in res.params.index:
        return ""
    return f"{fmt.format(res.params[term])}{stars(res.pvalues[term])} " \
           f"({res.bse[term]:.3f})"


def write(df, name, caption, index=True):
    (PAPER / f"{name}.md").write_text(
        f"**{caption}**\n\n" + df.to_markdown(index=index) + "\n")
    (PAPER / f"{name}.tex").write_text(
        df.to_latex(index=index, escape=True, caption=caption, label=f"tab:{name}"))
    df.to_csv(PAPER / f"{name}.csv", index=index)
    path = PAPER / f"{name}.md"
    try:
        display_path = path.relative_to(cfg.PROJECT_ROOT)
    except ValueError:
        display_path = path
    print(f"  [table] {display_path}")


def fit(df, formula, kind):
    cov = dict(cov_type="cluster", cov_kwds={"groups": df["player"]})
    if kind == "logit":
        return smf.logit(formula, data=df).fit(disp=0, **cov)
    return smf.ols(formula, data=df).fit(**cov)


# ============================================================================
# Table 1 — descriptive statistics
# ============================================================================
def table1(df):
    rows = [
        ("Expertise", "Player Elo", cfg.ELO),
        ("Decision time", "Decision time (s)", cfg.TIME_RAW),
        ("", "Log decision time", cfg.TIME_LOG),
        ("", "Time as share of clock", cfg.TIME_SHARE),
        ("", "Remaining time (s)", cfg.CLOCK_BEFORE),
        ("Move quality", "Best-move match (0/1)", cfg.MATCH),
        ("", "Centipawn loss (capped)", cfg.CPL),
        ("Difficulty", "Legal moves", cfg.LEGAL),
        ("", "Evaluation gap (capped, cp)", cfg.GAP),
        ("Computation", "VOC (capped, cp)", cfg.VOC),
    ]
    recs = []
    for panel, label, col in rows:
        s = df[col]
        recs.append({"Group": panel, "Variable": label,
                     "Mean": round(s.mean(), 2), "SD": round(s.std(), 2),
                     "Median": round(s.median(), 1),
                     "P5": round(s.quantile(.05), 1),
                     "P95": round(s.quantile(.95), 1)})
    tab = pd.DataFrame(recs)
    write(tab, "table1_descriptives",
          f"Table 1. Descriptive statistics (N = {len(df):,} moves, "
          f"{df['game_id'].nunique():,} games, six months).", index=False)

    # By time control (key metrics).
    by = df.groupby(cfg.TC_GROUP, observed=True).agg(
        Moves=("game_id", "size"),
        **{"Median Elo": (cfg.ELO, "median"),
           "Median dec. time (s)": (cfg.TIME_RAW, "median"),
           "Match rate": (cfg.MATCH, "mean"),
           "Median CPL": (cfg.CPL, "median")}).round(3).reindex(cfg.TC_ORDER)
    write(by, "table1b_by_time_control",
          "Table 1b. Key metrics by time control.")


# ============================================================================
# Table 2 — baseline progressive models
# ============================================================================
TC = "C(analysis_time_control_group)"
BASE_M = {
    "(1)": "log_decision_time",
    "(2)": f"log_decision_time + elo_100 + {TC}",
    "(3)": f"log_decision_time + elo_100 + {TC} + C(game_phase) + legal_10 + rem_100",
    "(4)": f"log_decision_time + elo_100 + {TC} + C(game_phase) + legal_10 + rem_100 + gap_100",
}


def _reg_block(df, yvar, kind):
    out = {}
    for c, rhs in BASE_M.items():
        res = fit(df, f"{yvar} ~ {rhs}", kind)
        r2 = res.prsquared if kind == "logit" else res.rsquared
        out[c] = {
            "Log decision time": cell(res, "log_decision_time"),
            "Elo (per 100)": cell(res, "elo_100"),
            "Evaluation gap (per 100cp)": cell(res, "gap_100"),
            "Time-control FE": "Yes" if TC in BASE_M[c] else "No",
            "Phase & position controls":
                "Yes" if "C(game_phase)" in BASE_M[c] else "No",
            "N": f"{int(res.nobs):,}",
            ("Pseudo R²" if kind == "logit" else "R²"): f"{r2:.3f}",
        }
    return pd.DataFrame(out).reset_index().rename(columns={"index": ""})


def table2(df):
    match = _reg_block(df, cfg.MATCH, "logit")
    cpl = _reg_block(df, cfg.CPL, "ols")
    for d, name in [(match, "A. Best-move match (logit)"),
                    (cpl, "B. Centipawn loss (OLS)")]:
        d.insert(0, "Panel", [name] + [""] * (len(d) - 1))
    tab = pd.concat([match, cpl], ignore_index=True)
    write(tab, "table2_baseline",
          "Table 2. Decision time and move quality (player-clustered SE). "
          "Coefficient (SE). *** p<.01, ** p<.05, * p<.10.", index=False)


# ============================================================================
# Table 3 — decision-time coefficient within each time control
# ============================================================================
def table3(df):
    rhs = "log_decision_time + elo_100 + C(game_phase) + legal_10 + rem_100 + gap_100"
    rows = []
    for tc in cfg.TC_ORDER:
        sub = df[df[cfg.TC_GROUP] == tc]
        m = fit(sub, f"{cfg.MATCH} ~ {rhs}", "logit")
        c = fit(sub, f"{cfg.CPL} ~ {rhs}", "ols")
        rows.append({"Time control": tc,
                     "Match: log(time)": cell(m, "log_decision_time"),
                     "CPL: log(time)": cell(c, "log_decision_time"),
                     "N": f"{int(m.nobs):,}"})
    tab = pd.DataFrame(rows).set_index("Time control")
    write(tab, "table3_baseline_by_tc",
          "Table 3. Decision-time coefficient within each time control "
          "(full controls, player-clustered SE).")


# ============================================================================
# Table 4 — RQ3 VOC moderation
# ============================================================================
def table4(df):
    base = f"elo_100 + {TC} + C(game_phase) + legal_10 + rem_100"
    specs = {
        "Match / base": (cfg.MATCH, "logit", base),
        "Match / +diff": (cfg.MATCH, "logit", base + " + gap_100"),
        "CPL / base": (cfg.CPL, "ols", base),
        "CPL / +diff": (cfg.CPL, "ols", base + " + gap_100"),
    }
    out = {}
    for key, (yv, kind, ctrl) in specs.items():
        res = fit(df, f"{yv} ~ log_decision_time * voc_100 + {ctrl}", kind)
        out[key] = {
            "Log decision time": cell(res, "log_decision_time"),
            "VOC (per 100cp)": cell(res, "voc_100"),
            "Log time × VOC": cell(res, "log_decision_time:voc_100"),
            "Difficulty control": "Yes" if "gap_100" in ctrl else "No",
            "N": f"{int(res.nobs):,}"}
    tab = pd.DataFrame(out)
    write(tab, "table4_rq3_voc",
          "Table 4. VOC moderation of the time-quality relationship (RQ3). "
          "All models include Elo, time-control FE, phase, legal moves, "
          "remaining time. Player-clustered SE.")


# ============================================================================
# Table 5 — RQ4 expertise
# ============================================================================
def table5(df):
    res = fit(df, "log_decision_time ~ voc_100 * elo_100 + "
                  f"{TC} + C(game_phase) + legal_10 + rem_100", "ols")
    panelA = pd.DataFrame({"log(decision time)": {
        "VOC (per 100cp)": cell(res, "voc_100"),
        "Elo (per 100)": cell(res, "elo_100"),
        "VOC × Elo": cell(res, "voc_100:elo_100", fmt="{:.4f}"),
        "Controls": "Yes", "N": f"{int(res.nobs):,}", "R²": f"{res.rsquared:.3f}"}})
    write(panelA, "table5_rq4_expertise",
          "Table 5. Expertise and time allocation (RQ4): "
          "log(decision time) ~ VOC × Elo + controls. Player-clustered SE.")

    df = cfg.add_elo_group(df)
    rows = []
    for grp, sub in df.groupby("elo_group", observed=True):
        r = fit(sub, "log_decision_time ~ voc_100 + legal_10 + rem_100 + "
                     "C(game_phase)", "ols")
        ci = r.conf_int().loc["voc_100"]
        rows.append({"Elo band": str(grp),
                     "VOC→time slope": round(r.params["voc_100"], 4),
                     "SE": round(r.bse["voc_100"], 4),
                     "95% CI": f"[{ci[0]:.3f}, {ci[1]:.3f}]",
                     "N": f"{int(r.nobs):,}"})
    order = {lab: i for i, lab in enumerate(cfg.ELO_LABELS)}
    slopes = pd.DataFrame(rows).sort_values(
        "Elo band", key=lambda s: s.map(order)).reset_index(drop=True)
    write(slopes, "table5b_rq4_slope_by_elo",
          "Table 5b. VOC→decision-time slope within Elo bands (RQ4).", index=False)


# ============================================================================
# Table 6 — RQ5 held-out player-level (honest)
# ============================================================================
def table6():
    # Player-focused dataset (~5k active players, thousands of moves each).
    df = cfg.load_player_moves(
        columns=[cfg.MATCH, cfg.CPL, cfg.TIME_LOG, cfg.VOC, cfg.ELO, cfg.LEGAL,
                 cfg.CLOCK_BEFORE, cfg.TC_GROUP, "player"])
    df["is_rapid"] = (df[cfg.TC_GROUP] == "Rapid").astype(int)
    rng = np.random.default_rng(7)
    df["fold"] = rng.integers(0, 2, len(df))
    design = ["voc_100", "legal_10", "rem_100", "is_rapid"]
    A, nA = rq5.per_player_slopes(df[df.fold == 0], design, cfg.TIME_LOG)
    B, nB = rq5.per_player_slopes(df[df.fold == 1], design, cfg.TIME_LOG)
    ok = (nA >= 50) & (nB >= 50)
    g = df[df.fold == 1].groupby(rq5.PLAYER_GROUP, observed=True)  # held-out half
    d = pd.DataFrame({
        "mpa": rq5.winsor(A[ok]), "elo": g[cfg.ELO].mean(),
        "match": g[cfg.MATCH].mean(), "cpl": g[cfg.CPL].mean(),
        "blunder": g[cfg.CPL].apply(lambda s: (s >= 300).mean()),
    }).dropna()
    d["mpa_z"] = (d["mpa"] - d["mpa"].mean()) / d["mpa"].std()
    d["mpa_abs"] = d["mpa_z"].abs()
    d["elo_100"] = d["elo"] / 100.0
    rows = []
    for y, lbl in [("match", "Best-move match"), ("cpl", "Centipawn loss"),
                   ("blunder", "Blunder rate (CPL≥300)")]:
        lin = smf.ols(f"{y} ~ mpa_z + elo_100", data=d).fit(cov_type="HC1")
        quad = smf.ols(f"{y} ~ mpa_z + I(mpa_z**2) + elo_100", data=d).fit(cov_type="HC1")
        ab = smf.ols(f"{y} ~ mpa_abs + elo_100", data=d).fit(cov_type="HC1")
        rows.append({"Held-out outcome": lbl,
                     "Signed MPA (+1SD)":
                         f"{lin.params['mpa_z']:+.4f}{stars(lin.pvalues['mpa_z'])}",
                     "MPA² (U-shape) p": f"{quad.pvalues['I(mpa_z ** 2)']:.3f}",
                     "|MPA| (+1SD)":
                         f"{ab.params['mpa_abs']:+.4f}{stars(ab.pvalues['mpa_abs'])}"})
    tab = pd.DataFrame(rows).set_index("Held-out outcome")
    write(tab, "table6_rq5_player",
          f"Table 6. Player-level meta-planning (RQ5, player-focused data, held-out "
          f"design, N = {len(d):,} players). Signed MPA does not predict held-out "
          f"performance beyond Elo (U-shape: significant MPA-squared term); the "
          f"coupling magnitude |MPA| does. H5 not supported as stated.")


# ============================================================================
def main():
    print("Loading enriched dataset ...")
    df = cfg.load_moves(columns=[cfg.MATCH, cfg.CPL, cfg.TIME_RAW, cfg.TIME_LOG,
                                 cfg.TIME_SHARE, cfg.ELO, cfg.VOC, cfg.GAP, cfg.LEGAL,
                                 cfg.CLOCK_BEFORE, cfg.PHASE, cfg.TC_GROUP,
                                 "player", "game_id"])
    print(f"  {len(df):,} rows.\nWriting tables ...")
    table1(df)
    table2(df)
    table3(df)
    table4(df)
    table5(df)
    table6()
    print(f"\nAll paper tables in {PAPER.relative_to(cfg.PROJECT_ROOT)}/")


if __name__ == "__main__":
    main()
