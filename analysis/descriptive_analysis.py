"""
Round 1, Part 1: Descriptive Analysis
=====================================

Goal
----
Understand the data before running any models, and produce the numbers / figures
that will go into the paper's "Data and Descriptive Statistics" section.

We look at:
  1. Sample composition (rows, games, players, months, time controls, phases).
  2. Univariate distributions of the core variables:
       - Elo (expertise)
       - decision time (raw + log)
       - move quality (best-move match, capped centipawn loss)
       - value of computation (capped VOC)
       - position difficulty (legal moves, evaluation gap)
  3. Basic breakdowns / differences across:
       - months (2026-01 / 03 / 06)  -> sanity check the balanced sample
       - Elo groups                  -> does quality rise / time change with skill?
       - high-VOC vs low-VOC         -> do players actually think longer when it matters?
  4. A representativeness check comparing the 90k engine sample against the full
     ~8M behavioral dataset on shared behavioral variables.

Outputs
-------
  analysis/output/descriptive/tables/*.csv        machine-readable tables
  analysis/output/descriptive/figures/*.png       figures
  analysis/output/descriptive/DESCRIPTIVE_REPORT.md  human-readable summary

Run
---
  source .venv/bin/activate
  python analysis/descriptive_analysis.py
"""
from __future__ import annotations

import textwrap

import matplotlib

matplotlib.use("Agg")  # headless: write figures to disk, no display needed
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

import config as C

sns.set_theme(style="whitegrid", palette=C.PALETTE)

# Collect short human-readable lines for the markdown report as we go.
REPORT: list[str] = []


def note(line: str = "") -> None:
    """Print to console and record for the markdown report."""
    print(line)
    REPORT.append(line)


def save_table(df: pd.DataFrame, name: str, index: bool = True) -> None:
    path = C.TABLE_DIR / f"{name}.csv"
    df.to_csv(path, index=index)
    print(f"  [table] {path.relative_to(C.PROJECT_ROOT)}")


def save_fig(fig, name: str) -> None:
    path = C.FIG_DIR / f"{name}.png"
    fig.savefig(path, dpi=C.FIG_DPI, bbox_inches="tight")
    plt.close(fig)
    print(f"  [figure] {path.relative_to(C.PROJECT_ROOT)}")


# ============================================================================
# 1. Load & prepare
# ============================================================================
def load_engine_sample() -> pd.DataFrame:
    note("## 1. Sample composition\n")
    df = pd.read_csv(C.ENGINE_SAMPLE)
    df = C.add_elo_group(df)
    df = C.add_voc_group(df)

    n_rows = len(df)
    n_games = df["game_id"].nunique()
    n_players = pd.unique(df[["white", "black"]].values.ravel()).size

    note(f"- Rows (move-level observations): **{n_rows:,}**")
    note(f"- Unique games: **{n_games:,}**")
    note(f"- Unique players (white or black): **{n_players:,}**")
    note(f"- Months covered: {', '.join(sorted(df['sample_month'].unique()))}")
    note(f"- premove-like moves flagged: {int(df['premove_like'].sum()):,} "
         f"({df['premove_like'].mean():.1%})")
    note("")

    # Month / phase / time-control composition tables.
    month_tab = df["sample_month"].value_counts().sort_index().rename("n")
    save_table(month_tab.to_frame(), "01_rows_by_month")

    phase_tab = (
        df["game_phase"].value_counts()
        .reindex(["opening", "middlegame", "endgame"])
        .rename("n")
    )
    save_table(phase_tab.to_frame(), "01_rows_by_phase")

    tc_tab = df["time_control"].value_counts().head(10).rename("n")
    save_table(tc_tab.to_frame(), "01_rows_by_time_control")

    note("Phase composition: "
         + ", ".join(f"{k} {v/n_rows:.0%}" for k, v in phase_tab.items()))
    note("Top time controls: "
         + ", ".join(f"{k} ({v/n_rows:.0%})" for k, v in tc_tab.head(4).items()))
    note("")
    return df


# ============================================================================
# 2. Univariate descriptive statistics
# ============================================================================
def describe_core_variables(df: pd.DataFrame) -> None:
    note("## 2. Core variable distributions\n")

    core = [
        C.ELO_VAR,
        "decision_time_seconds",
        "log_decision_time",
        "legal_moves_count",
        "sf_best_move_match",
        "sf_centipawn_loss_capped",
        "sf_eval_gap_cp_capped",
        C.VOC_VAR,
        "prior_clock_seconds",
    ]
    desc = df[core].describe(percentiles=[0.05, 0.25, 0.5, 0.75, 0.95]).T
    # Add a couple of robust extras.
    desc["skew"] = df[core].skew()
    desc = desc.round(3)
    save_table(desc, "02_core_descriptives")

    note("Summary statistics (selected columns):\n")
    show = desc[["mean", "std", "5%", "50%", "95%", "skew"]]
    note("```")
    note(show.to_string())
    note("```")

    # Headline single numbers for the paper text.
    note("")
    note("Headline numbers:")
    note(f"- Best-move match rate: **{df['sf_best_move_match'].mean():.1%}**")
    note(f"- Median centipawn loss (capped): "
         f"**{df['sf_centipawn_loss_capped'].median():.0f} cp** "
         f"(mean {df['sf_centipawn_loss_capped'].mean():.0f})")
    note(f"- Median decision time: **{df['decision_time_seconds'].median():.0f}s** "
         f"(mean {df['decision_time_seconds'].mean():.1f}s, "
         f"95th pct {df['decision_time_seconds'].quantile(0.95):.0f}s)")
    note(f"- Median VOC (capped): **{df[C.VOC_VAR].median():.0f} cp** "
         f"(share with VOC=0: {(df[C.VOC_VAR] == 0).mean():.0%})")
    note(f"- Median legal moves: **{df['legal_moves_count'].median():.0f}**")
    note("")

    # --- Figure: distribution grid ---------------------------------------
    fig, axes = plt.subplots(2, 3, figsize=(15, 8))

    sns.histplot(df[C.ELO_VAR], bins=50, ax=axes[0, 0], color="steelblue")
    axes[0, 0].set_title("Elo (player_elo)")

    sns.histplot(df["decision_time_seconds"].clip(upper=40), bins=40,
                 ax=axes[0, 1], color="steelblue")
    axes[0, 1].set_title("Decision time (s, clipped at 40)")

    sns.histplot(df["log_decision_time"], bins=40, ax=axes[0, 2], color="steelblue")
    axes[0, 2].set_title("log(1 + decision time)")

    sns.histplot(df["legal_moves_count"], bins=40, ax=axes[1, 0], color="seagreen")
    axes[1, 0].set_title("Legal moves count")

    sns.histplot(df["sf_centipawn_loss_capped"].clip(upper=400), bins=40,
                 ax=axes[1, 1], color="indianred")
    axes[1, 1].set_title("Centipawn loss (capped, clipped at 400)")

    sns.histplot(df[C.VOC_VAR].clip(upper=400), bins=40, ax=axes[1, 2],
                 color="indianred")
    axes[1, 2].set_title("VOC (capped, clipped at 400)")

    fig.suptitle("Core variable distributions (90k engine sample)", fontsize=14)
    fig.tight_layout()
    save_fig(fig, "02_core_distributions")

    # --- Figure: best-move match is binary; show its base rate simply -----
    fig, ax = plt.subplots(figsize=(4, 4))
    df["sf_best_move_match"].value_counts(normalize=True).sort_index().plot.bar(
        ax=ax, color=["indianred", "seagreen"]
    )
    ax.set_xticklabels(["no match (0)", "match (1)"], rotation=0)
    ax.set_ylabel("share of moves")
    ax.set_title("Best-move match base rate")
    save_fig(fig, "02_best_move_match_rate")


# ============================================================================
# 3a. Breakdown by month (sanity check the balanced sample)
# ============================================================================
def breakdown_by_month(df: pd.DataFrame) -> None:
    note("## 3a. Differences across months\n")
    agg = df.groupby("sample_month").agg(
        n=("game_id", "size"),
        elo=(C.ELO_VAR, "mean"),
        dec_time=("decision_time_seconds", "mean"),
        match=("sf_best_move_match", "mean"),
        cpl=("sf_centipawn_loss_capped", "mean"),
        voc=(C.VOC_VAR, "mean"),
        legal=("legal_moves_count", "mean"),
    ).round(2)
    save_table(agg, "03a_by_month")
    note("```")
    note(agg.to_string())
    note("```")
    note("Interpretation: months should look very similar — this is a balanced "
         "sample drawn across 2026-01 / 03 / 06, so large month gaps would signal "
         "a sampling problem rather than a real effect.")
    note("")


# ============================================================================
# 3b. Breakdown by Elo group
# ============================================================================
def breakdown_by_elo(df: pd.DataFrame) -> None:
    note("## 3b. Differences across Elo groups\n")
    agg = df.groupby("elo_group", observed=True).agg(
        n=("game_id", "size"),
        dec_time=("decision_time_seconds", "mean"),
        log_time=("log_decision_time", "mean"),
        match=("sf_best_move_match", "mean"),
        cpl=("sf_centipawn_loss_capped", "mean"),
        voc=(C.VOC_VAR, "mean"),
        legal=("legal_moves_count", "mean"),
    ).round(3)
    save_table(agg, "03b_by_elo_group")
    note("```")
    note(agg.to_string())
    note("```")
    note("Expected sanity pattern: higher Elo -> higher best-move match and lower "
         "centipawn loss. Decision time need not be monotonic; the interesting "
         "question (later) is *when* strong players spend their time, not whether "
         "they spend more overall.")
    note("")

    # --- Figure: quality by Elo group ------------------------------------
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.5))
    agg["match"].plot.bar(ax=axes[0], color="seagreen")
    axes[0].set_ylabel("best-move match rate")
    axes[0].set_title("Move quality (match) by Elo")
    axes[0].tick_params(axis="x", rotation=45)

    agg["cpl"].plot.bar(ax=axes[1], color="indianred")
    axes[1].set_ylabel("mean centipawn loss (capped)")
    axes[1].set_title("Move quality (CPL) by Elo")
    axes[1].tick_params(axis="x", rotation=45)
    fig.tight_layout()
    save_fig(fig, "03b_quality_by_elo")


# ============================================================================
# 3c. High-VOC vs low-VOC positions
# ============================================================================
def breakdown_by_voc(df: pd.DataFrame) -> None:
    note("## 3c. High-VOC vs low-VOC positions\n")

    # Binary median split.
    med = df[C.VOC_VAR].median()
    agg_bin = df.groupby("voc_high").agg(
        n=("game_id", "size"),
        dec_time=("decision_time_seconds", "mean"),
        log_time=("log_decision_time", "mean"),
        match=("sf_best_move_match", "mean"),
        cpl=("sf_centipawn_loss_capped", "mean"),
        legal=("legal_moves_count", "mean"),
        eval_gap=("sf_eval_gap_cp_capped", "mean"),
    ).round(3)
    agg_bin.index = [f"low VOC (<= {med:.0f})", f"high VOC (> {med:.0f})"]
    save_table(agg_bin, "03c_by_voc_median_split")
    note(f"Median split at VOC = {med:.0f} cp:")
    note("```")
    note(agg_bin.to_string())
    note("```")

    # Tercile view (more granular).
    agg_ter = df.groupby("voc_tercile", observed=True).agg(
        n=("game_id", "size"),
        voc=(C.VOC_VAR, "mean"),
        dec_time=("decision_time_seconds", "mean"),
        log_time=("log_decision_time", "mean"),
        match=("sf_best_move_match", "mean"),
        cpl=("sf_centipawn_loss_capped", "mean"),
    ).round(3)
    save_table(agg_ter, "03c_by_voc_tercile")

    note("")
    note("This is the first look at the paper's central intuition: if players "
         "allocate thinking sensibly, decision time should be *higher* in high-VOC "
         "positions. Whether move quality is higher or lower there is a separate "
         "question — high-VOC positions are also often harder.")
    note("")

    # --- Figure: decision time by VOC tercile ----------------------------
    fig, ax = plt.subplots(figsize=(6, 4.5))
    agg_ter["dec_time"].plot.bar(ax=ax, color="mediumpurple")
    ax.set_ylabel("mean decision time (s)")
    ax.set_xlabel("VOC tercile")
    ax.set_title("Do players think longer when computation is valuable?")
    ax.tick_params(axis="x", rotation=0)
    fig.tight_layout()
    save_fig(fig, "03c_dec_time_by_voc")


# ============================================================================
# 4. First glimpse of the baseline relationship (descriptive only)
# ============================================================================
def descriptive_time_vs_quality(df: pd.DataFrame) -> None:
    note("## 4. Descriptive time-vs-quality pattern\n")
    note("Not a model yet — just binning decision time to preview RQ1. Baseline "
         "regressions come in the next script.")

    # Bin decision time into deciles and look at mean quality per bin.
    df = df.copy()
    df["dt_decile"] = pd.qcut(
        df["decision_time_seconds"].rank(method="first"), q=10, labels=False
    ) + 1
    binned = df.groupby("dt_decile").agg(
        dec_time=("decision_time_seconds", "mean"),
        match=("sf_best_move_match", "mean"),
        cpl=("sf_centipawn_loss_capped", "mean"),
        voc=(C.VOC_VAR, "mean"),
        legal=("legal_moves_count", "mean"),
    ).round(3)
    save_table(binned, "04_quality_by_time_decile")
    note("```")
    note(binned.to_string())
    note("```")

    # Raw correlations (Spearman is robust to the skew / capping).
    corr_cols = ["decision_time_seconds", "log_decision_time",
                 "sf_best_move_match", "sf_centipawn_loss_capped",
                 C.VOC_VAR, "legal_moves_count", C.ELO_VAR]
    sp = df[corr_cols].corr(method="spearman").round(3)
    save_table(sp, "04_spearman_correlations")
    note("\nSpearman correlations with decision time:")
    note(f"- log decision time vs best-move match: "
         f"**{sp.loc['log_decision_time', 'sf_best_move_match']:+.3f}**")
    note(f"- log decision time vs centipawn loss (capped): "
         f"**{sp.loc['log_decision_time', 'sf_centipawn_loss_capped']:+.3f}**")
    note(f"- log decision time vs VOC: "
         f"**{sp.loc['log_decision_time', C.VOC_VAR]:+.3f}**")
    note(f"- log decision time vs legal moves: "
         f"**{sp.loc['log_decision_time', 'legal_moves_count']:+.3f}**")
    note("")
    note("Reading: a positive corr with centipawn loss (or negative with match) "
         "would be the raw 'longer thinking, worse move' pattern the paper starts "
         "from. But note the correlations with VOC / legal moves — long thinks "
         "cluster in harder, higher-VOC positions, which is exactly the confound "
         "the difficulty and VOC controls are meant to separate.")
    note("")

    # --- Figure: quality across decision-time deciles --------------------
    fig, ax1 = plt.subplots(figsize=(7, 4.5))
    ax1.plot(binned["dec_time"], binned["match"], "o-", color="seagreen",
             label="best-move match")
    ax1.set_xlabel("mean decision time within decile (s)")
    ax1.set_ylabel("best-move match rate", color="seagreen")
    ax1.set_xscale("log")
    ax2 = ax1.twinx()
    ax2.plot(binned["dec_time"], binned["cpl"], "s--", color="indianred",
             label="centipawn loss")
    ax2.set_ylabel("mean centipawn loss (capped)", color="indianred")
    ax1.set_title("Move quality across decision-time deciles")
    fig.tight_layout()
    save_fig(fig, "04_quality_by_time_decile")


# ============================================================================
# 5. Representativeness check vs full behavioral dataset
# ============================================================================
def representativeness_check(df_sample: pd.DataFrame) -> None:
    note("## 5. Representativeness vs full ~8M behavioral dataset\n")
    note("Reads only the behavioral columns from the full file in chunks to keep "
         "memory bounded, then compares distributions against the 90k sample.")

    cols = ["sample_month", "player_elo", "decision_time_seconds",
            "log_decision_time", "legal_moves_count", "game_phase",
            "premove_like"]

    # Streaming accumulation of summary stats over the full file.
    n_full = 0
    sums = {c: 0.0 for c in ["player_elo", "decision_time_seconds",
                             "log_decision_time", "legal_moves_count"]}
    sq = {c: 0.0 for c in sums}
    phase_counts: dict[str, int] = {}
    # Reservoir-ish: keep decision_time values from first chunks for quantiles.
    dt_samples: list[np.ndarray] = []

    reader = pd.read_csv(C.BEHAVIORAL_FULL, usecols=cols, chunksize=500_000)
    for chunk in reader:
        n_full += len(chunk)
        for c in sums:
            sums[c] += chunk[c].sum()
            sq[c] += (chunk[c] ** 2).sum()
        for k, v in chunk["game_phase"].value_counts().items():
            phase_counts[k] = phase_counts.get(k, 0) + int(v)
        if len(dt_samples) < 20:  # cap memory: ~10M values max
            dt_samples.append(chunk["decision_time_seconds"].to_numpy())

    full_mean = {c: sums[c] / n_full for c in sums}
    full_std = {c: np.sqrt(sq[c] / n_full - full_mean[c] ** 2) for c in sums}
    dt_all = np.concatenate(dt_samples)

    rows = []
    for c in sums:
        rows.append({
            "variable": c,
            "full_mean": round(full_mean[c], 3),
            "sample_mean": round(df_sample[c].mean(), 3),
            "full_std": round(full_std[c], 3),
            "sample_std": round(df_sample[c].std(), 3),
        })
    comp = pd.DataFrame(rows).set_index("variable")
    save_table(comp, "05_representativeness_means")
    note(f"Full dataset rows: **{n_full:,}**  |  sample rows: {len(df_sample):,}")
    note("```")
    note(comp.to_string())
    note("```")

    # Phase shares comparison.
    full_phase = pd.Series(phase_counts) / n_full
    samp_phase = df_sample["game_phase"].value_counts(normalize=True)
    phase_cmp = pd.DataFrame({
        "full_share": full_phase, "sample_share": samp_phase
    }).round(3).reindex(["opening", "middlegame", "endgame"])
    save_table(phase_cmp, "05_representativeness_phase")
    note("\nGame-phase shares:")
    note("```")
    note(phase_cmp.to_string())
    note("```")
    note("If sample and full means/shares are close, the 90k engine sample is a "
         "fair stand-in for behavioral distributions and results should generalize.")
    note("")

    # --- Figure: decision-time distribution, full vs sample --------------
    fig, ax = plt.subplots(figsize=(7, 4.5))
    bins = np.linspace(0, 40, 41)
    ax.hist(np.clip(dt_all, 0, 40), bins=bins, density=True, alpha=0.5,
            label=f"full (~{n_full/1e6:.1f}M)", color="gray")
    ax.hist(np.clip(df_sample["decision_time_seconds"], 0, 40), bins=bins,
            density=True, alpha=0.5, label="90k sample", color="steelblue")
    ax.set_xlabel("decision time (s, clipped at 40)")
    ax.set_ylabel("density")
    ax.set_title("Decision time: full dataset vs engine sample")
    ax.legend()
    fig.tight_layout()
    save_fig(fig, "05_representativeness_dec_time")


# ============================================================================
# Main
# ============================================================================
def main() -> None:
    note("# Descriptive Analysis Report")
    note("_Round 1, Part 1. Auto-generated by "
         "`analysis/descriptive_analysis.py`._\n")

    df = load_engine_sample()
    describe_core_variables(df)
    breakdown_by_month(df)
    breakdown_by_elo(df)
    breakdown_by_voc(df)
    descriptive_time_vs_quality(df)
    representativeness_check(df)

    # Write the markdown report.
    report_path = C.OUTPUT_DIR / "DESCRIPTIVE_REPORT.md"
    report_path.write_text("\n".join(REPORT) + "\n")
    print(f"\nWrote report: {report_path.relative_to(C.PROJECT_ROOT)}")
    print(f"Tables:  {C.TABLE_DIR.relative_to(C.PROJECT_ROOT)}/")
    print(f"Figures: {C.FIG_DIR.relative_to(C.PROJECT_ROOT)}/")


if __name__ == "__main__":
    main()
