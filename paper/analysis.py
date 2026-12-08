# -*- coding: utf-8 -*-
"""Publication analysis: tables, paired statistics and figures for v70_lcc_v3."""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results" / "v70_lcc_v3"
OUT = ROOT / "paper"
FIG = OUT / "figures"
TAB = OUT / "tables"
FIG.mkdir(parents=True, exist_ok=True)
TAB.mkdir(parents=True, exist_ok=True)

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.titlesize": 10,
    "axes.labelsize": 9, "legend.fontsize": 8, "xtick.labelsize": 8,
    "ytick.labelsize": 8, "figure.dpi": 300, "savefig.dpi": 300,
    "axes.spines.top": False, "axes.spines.right": False,
})
COL = {"linked": "#1b6ca8", "no_carbon_budget": "#d1495b",
       "no_line_feedback": "#edae49", "fixed_task_same_objective": "#2a9d8f"}


def read(name):
    p = RES / name / "summary.csv"
    return pd.read_csv(p) if p.exists() else None


def md_table(df, path):
    df.to_csv(path.with_suffix(".csv"), index=False, encoding="utf-8-sig")
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |",
             "|" + "|".join(["---"] * len(cols)) + "|"]
    for _, row in df.iterrows():
        vals = []
        for c in cols:
            v = row[c]
            if isinstance(v, float):
                v = "%.3f" % v
            vals.append(str(v).replace("|", "/"))
        lines.append("| " + " | ".join(vals) + " |")
    path.with_suffix(".md").write_text("\n".join(lines), encoding="utf-8")


def paired(df, left, right, metric):
    p = df.pivot_table(index="date", columns="arm", values=metric, aggfunc="first")
    if left not in p or right not in p:
        return None
    d = (p[left] - p[right]).dropna().to_numpy()
    if len(d) < 3:
        return None
    med = float(np.median(d))
    try:
        w = stats.wilcoxon(d, zero_method="wilcox")
        pval = float(w.pvalue)
    except Exception:
        pval = float("nan")
    rng = np.random.default_rng(20261207)
    boot = np.array([np.median(rng.choice(d, len(d), replace=True)) for _ in range(5000)])
    return {"left": left, "right": right, "metric": metric, "n": int(len(d)),
            "median_diff": round(med, 4), "mean_diff": round(float(d.mean()), 4),
            "ci_low": round(float(np.percentile(boot, 2.5)), 4),
            "ci_high": round(float(np.percentile(boot, 97.5)), 4),
            "wilcoxon_p": round(pval, 6),
            "wins": int((d < 0).sum()), "losses": int((d > 0).sum()),
            "ties": int((d == 0).sum())}


def table_b(df):
    rows = []
    for arm, g in df.groupby("arm"):
        rows.append({
            "arm": arm, "n": len(g),
            "curtail_mean": g.curtailment_mwh.mean(),
            "curtail_median": g.curtailment_mwh.median(),
            "curtail_sd": g.curtailment_mwh.std(),
            "emissions_mean": g.emissions_t.mean(),
            "emissions_sd": g.emissions_t.std(),
            "cost_mean": g.total_cost_cny.mean(),
            "completion_mean": g.batch_completion_rate.mean(),
            "fallback_mean": g.fallback_count.mean(),
            "cap_over_n": int((g.carbon_cap_status == "over").sum()),
        })
    return pd.DataFrame(rows).round(4)


def fig_framework():
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    ax.axis("off")
    boxes = {
        "data": (0.02, 0.62, 0.20, 0.22, "Public data\nAlibaba GPU v2020\nERA5 / Liu A2"),
        "model": (0.28, 0.60, 0.20, 0.26, "Rolling MILP\nDA + ID\nCEF carbon flow"),
        "ac": (0.54, 0.60, 0.18, 0.26, "AC check\nline feedback\nfallback"),
        "metrics": (0.78, 0.62, 0.18, 0.22, "Metrics\ncurtailment\nemissions / cost / SLA"),
    }
    for k, (x, y, w, h, t) in boxes.items():
        ax.add_patch(plt.Rectangle((x, y), w, h, facecolor="#eef4f8",
                                   edgecolor="#1b6ca8", linewidth=1.2))
        ax.text(x + w / 2, y + h / 2, t, ha="center", va="center", fontsize=8)
    arrows = [("data", "model"), ("model", "ac"), ("ac", "metrics")]
    for a, b in arrows:
        x1, y1 = boxes[a][0] + boxes[a][2], boxes[a][1] + boxes[a][3] / 2
        x2 = boxes[b][0]
        ax.annotate("", xy=(x2, y1), xytext=(x1 + 0.01, y1),
                    arrowprops=dict(arrowstyle="->", color="#333333", lw=1))
    ax.annotate("", xy=(0.63, 0.50), xytext=(0.63, 0.60),
                arrowprops=dict(arrowstyle="->", connectionstyle="arc3,rad=.3",
                                color="#d1495b", lw=1.1))
    ax.text(0.645, 0.52, "AC violations → re-dispatch", fontsize=7.5, color="#d1495b")
    ax.text(0.50, 0.12, "Four coupled levers: compute flexibility · nodal carbon signal · "
            "carbon budget · AC line feedback", ha="center", fontsize=8.5, color="#333333")
    ax.set_xlim(0, 1); ax.set_ylim(0, 1)
    fig.tight_layout()
    fig.savefig(FIG / "fig1_framework.png", bbox_inches="tight")
    plt.close(fig)


def fig_b(df):
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.6))
    arms = ["linked", "no_carbon_budget", "no_line_feedback", "fixed_task_same_objective"]
    data = [df[df.arm == a].curtailment_mwh.dropna().to_numpy() for a in arms]
    axes[0].boxplot(data, labels=["L", "N", "F", "S"], widths=.6, showfliers=False)
    axes[0].set_ylabel("Curtailment (MWh)")
    axes[0].set_title("(a) Daily curtailment")
    data = [df[df.arm == a].emissions_t.dropna().to_numpy() for a in arms]
    axes[1].boxplot(data, labels=["L", "N", "F", "S"], widths=.6, showfliers=False)
    axes[1].set_ylabel("Emissions (tCO$_2$)")
    axes[1].set_title("(b) Daily emissions")
    p = df.pivot_table(index="date", columns="arm", values="curtailment_mwh")
    d = (p["linked"] - p["no_carbon_budget"]).dropna()
    axes[2].axhline(0, color="grey", lw=.8)
    axes[2].plot(range(len(d)), d.values, marker="o", ms=2.5, lw=.8, color=COL["linked"])
    axes[2].set_xlabel("Frozen day index")
    axes[2].set_ylabel("Δ curtailment (MWh)")
    axes[2].set_title("(c) Linked − no-budget")
    for a in axes:
        a.grid(axis="y", alpha=.25, lw=.5)
    fig.tight_layout()
    fig.savefig(FIG / "fig2_batch_b.png", bbox_inches="tight")
    plt.close(fig)


def fig_c(df):
    bases = [b for b in df.base.unique()]
    fig, axes = plt.subplots(2, 2, figsize=(7.2, 4.4), sharex=True)
    for j, base in enumerate(bases[:2]):
        sub = df[df.base == base]
        for arm in ["linked", "no_line_feedback", "fixed_task_same_objective"]:
            g = sub[sub.arm == arm].sort_values("line_scale")
            if g.empty: continue
            axes[0, j].plot(g.line_scale, g.curtailment_mwh, marker="o",
                            label=arm.replace("_", " "), color=COL.get(arm, "grey"))
            axes[1, j].plot(g.line_scale, g.emissions_t, marker="o",
                            color=COL.get(arm, "grey"))
        axes[0, j].set_title(base)
        axes[0, j].set_ylabel("Curtailment (MWh)")
        axes[1, j].set_ylabel("Emissions (tCO$_2$)")
        axes[1, j].set_xlabel("Line rating scale")
        axes[0, j].invert_xaxis()
        axes[1, j].invert_xaxis()
    axes[0, 0].legend(frameon=False, fontsize=7)
    for a in axes.ravel(): a.grid(alpha=.25, lw=.5)
    fig.tight_layout()
    fig.savefig(FIG / "fig3_congestion.png", bbox_inches="tight")
    plt.close(fig)


def fig_d(df):
    cases = ["zero", "grid", "compute", "both"]
    arms = ["linked", "no_carbon_budget", "no_line_feedback", "fixed_task_same_objective"]
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.8))
    x = np.arange(len(cases)); w = .2
    for i, arm in enumerate(arms):
        vals = [df[(df.case == c) & (df.arm == arm)].curtailment_mwh.mean() for c in cases]
        axes[0].bar(x + (i - 1.5) * w, vals, w, label=arm.replace("_", " "),
                    color=COL.get(arm, "grey"))
        vals = [df[(df.case == c) & (df.arm == arm)].batch_completion_rate.mean() for c in cases]
        axes[1].bar(x + (i - 1.5) * w, vals, w, color=COL.get(arm, "grey"))
    axes[0].set_xticks(x); axes[0].set_xticklabels(cases)
    axes[1].set_xticks(x); axes[1].set_xticklabels(cases)
    axes[0].set_ylabel("Curtailment (MWh)"); axes[1].set_ylabel("Completion rate")
    axes[0].set_title("(a) Deviation cases"); axes[1].set_title("(b) Task completion")
    axes[1].set_ylim(0, 1.05)
    axes[0].legend(frameon=False, fontsize=6.5, ncol=2)
    for a in axes: a.grid(axis="y", alpha=.25, lw=.5)
    fig.tight_layout()
    fig.savefig(FIG / "fig4_deviation.png", bbox_inches="tight")
    plt.close(fig)


def fig_e(df):
    df = df.copy()
    df["wait_h"] = df["wait_h"].astype(int)
    df["budget_pct"] = (df["budget_reduction"] * 100).round().astype(int)
    fig, ax = plt.subplots(figsize=(5.2, 3.0))
    for _, r in df.iterrows():
        if r["failed"]:
            ax.scatter(r["wait_h"], r["budget_pct"], marker="x", s=70, color="#d1495b")
        else:
            color = "#2a9d8f" if r.get("carbon_cap_status") == "within" else "#edae49"
            ax.scatter(r["wait_h"], r["budget_pct"], s=60, color=color)
    ax.set_xticks([0, 1, 2, 4]); ax.set_yticks([0, 3, 6])
    ax.set_xlabel("Allowed waiting time (h)"); ax.set_ylabel("Carbon-budget reduction (%)")
    ax.set_title("Feasibility / cap status (× = DA infeasible)")
    from matplotlib.lines import Line2D
    ax.legend(handles=[Line2D([], [], marker="o", color="w", markerfacecolor="#2a9d8f",
                             markersize=7, label="within cap"),
                       Line2D([], [], marker="o", color="w", markerfacecolor="#edae49",
                              markersize=7, label="over cap"),
                       Line2D([], [], marker="x", color="#d1495b", linestyle="",
                              markersize=7, label="infeasible")],
              frameon=False, loc="center left", bbox_to_anchor=(1.02, 0.5), fontsize=7)
    ax.grid(alpha=.25, lw=.5)
    fig.tight_layout()
    fig.savefig(FIG / "fig5_flexibility.png", bbox_inches="tight")
    plt.close(fig)


def main():
    A, B, C, D, E = read("batch_a"), read("batch_b"), read("batch_c"), read("batch_d"), read("batch_e")
    md_table(A[["scenario", "arm", "curtailment_mwh", "emissions_t",
                "batch_completion_rate", "ac_feasible"]], TAB / "table_a_interface")
    tb = table_b(B); md_table(tb, TAB / "table_b_main")
    pairs = []
    for left, right in [("linked", "no_carbon_budget"),
                        ("fixed_task_same_objective", "linked"),
                        ("no_line_feedback", "linked")]:
        for metric in ["curtailment_mwh", "emissions_t", "total_cost_cny",
                       "batch_completion_rate"]:
            p = paired(B, left, right, metric)
            if p: pairs.append(p)
    pd.DataFrame(pairs).to_csv(TAB / "table_b_paired.csv", index=False, encoding="utf-8-sig")
    md_table(pd.DataFrame(pairs), TAB / "table_b_paired")
    md_table(C[["case", "base", "line_scale", "arm", "curtailment_mwh",
                "emissions_t", "batch_completion_rate", "ac_feasible"]],
             TAB / "table_c_congestion")
    md_table(D[["date", "case", "arm", "curtailment_mwh", "emissions_t",
                "batch_completion_rate", "ac_feasible"]].groupby(
                    ["case", "arm"], as_index=False).mean(numeric_only=True),
             TAB / "table_d_deviation")
    md_table(E, TAB / "table_e_flexibility")
    fig_framework(); fig_b(B); fig_c(C); fig_d(D); fig_e(E)
    summary = {
        "batch_rows": {k: len(v) for k, v in
                       {"A": A, "B": B, "C": C, "D": D, "E": E}.items()},
        "batch_b_failed": int(B.failed.sum()),
        "batch_c_failed": int(C.failed.sum()),
        "batch_d_failed": int(D.failed.sum()),
        "batch_e_failed": int(E.failed.sum()),
        "paired": pairs,
    }
    (OUT / "analysis_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, default=bool), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ["batch_rows", "batch_e_failed"]},
                     ensure_ascii=False))
    print("figures", len(list(FIG.glob("*.png"))), "tables", len(list(TAB.glob("*.md"))))


if __name__ == "__main__":
    main()
