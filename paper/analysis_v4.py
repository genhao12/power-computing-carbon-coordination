# -*- coding: utf-8 -*-
"""v4 WGAN-GP and robust-reserve analysis figures/tables."""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / "paper" / "figures"
TAB = ROOT / "paper" / "tables"
FIG.mkdir(exist_ok=True)
TAB.mkdir(exist_ok=True)
plt.rcParams.update({"font.size": 9, "axes.titlesize": 10, "figure.dpi": 300,
                     "savefig.dpi": 300, "axes.spines.top": False,
                     "axes.spines.right": False})


def gan_figure():
    p = ROOT / "data_processed" / "wgan_scenarios_v4.npz"
    if not p.exists():
        return
    d = np.load(p)
    emp, gen = d["empirical"], d["scenarios"]
    names = ["wind speed (m/s)", "system GHI (kW/m$^2$)",
             "IDC GHI (kW/m$^2$)", "temperature (°C)"]
    fig, axes = plt.subplots(2, 4, figsize=(7.4, 3.6))
    for j in range(4):
        e = emp[:, j, :].mean(axis=1)
        g = gen[:, j, :].mean(axis=1)
        axes[0, j].hist(e, bins=20, density=True, alpha=.55, label="Empirical",
                        color="#1b6ca8")
        axes[0, j].hist(g, bins=20, density=True, alpha=.45, label="WGAN-GP",
                        color="#d1495b")
        axes[0, j].set_title(names[j], fontsize=8)
        axes[0, j].legend(fontsize=6, frameon=False)
        axes[1, j].plot(emp[:, j, :].mean(axis=0), color="#1b6ca8", label="Empirical")
        axes[1, j].fill_between(range(24), np.quantile(emp[:, j, :], .1, axis=0),
                                np.quantile(emp[:, j, :], .9, axis=0),
                                color="#1b6ca8", alpha=.15)
        axes[1, j].plot(gen[:, j, :].mean(axis=0), color="#d1495b", label="WGAN-GP")
        axes[1, j].fill_between(range(24), np.quantile(gen[:, j, :], .1, axis=0),
                                np.quantile(gen[:, j, :], .9, axis=0),
                                color="#d1495b", alpha=.15)
        axes[1, j].set_xlabel("hour")
    axes[0, 0].set_ylabel("Density")
    axes[1, 0].set_ylabel("Value")
    fig.tight_layout()
    fig.savefig(FIG / "fig6_wgan.png", bbox_inches="tight")
    plt.close(fig)


def robust_figure():
    p = ROOT / "results" / "v70_lcc_v4" / "robust_gan" / "summary.csv"
    if not p.exists():
        return
    df = pd.read_csv(p)
    arms = ["full_linkage", "no_line_feedback", "fixed_task_same_objective",
            "no_carbon_budget"]
    settings = ["deterministic", "robust_a10_e00", "robust_a10_e05", "robust_a20_e10"]
    fig, axes = plt.subplots(1, 2, figsize=(7.4, 2.8))
    x = np.arange(len(settings)); w = .2
    colors = ["#1b6ca8", "#edae49", "#2a9d8f", "#d1495b"]
    for k, arm in enumerate(arms):
        sub = df[df.arm == arm].groupby("setting").mean(numeric_only=True)
        vals = [sub.loc[s, "curtailment_mwh"] if s in sub.index else np.nan for s in settings]
        axes[0].bar(x + (k - 1.5) * w, vals, w, label=arm.replace("_", " "), color=colors[k])
        vals = [sub.loc[s, "batch_completion_rate"] if s in sub.index else np.nan for s in settings]
        axes[1].bar(x + (k - 1.5) * w, vals, w, color=colors[k])
    axes[0].set_xticks(x); axes[0].set_xticklabels(["det", "a10", "a10+ε", "a20+ε"], fontsize=7)
    axes[1].set_xticks(x); axes[1].set_xticklabels(["det", "a10", "a10+ε", "a20+ε"], fontsize=7)
    axes[0].set_ylabel("Curtailment (MWh)")
    axes[1].set_ylabel("Completion rate")
    axes[0].set_title("(a) Robust reserve: curtailment")
    axes[1].set_title("(b) Task completion")
    axes[0].legend(fontsize=5.8, frameon=False, ncol=2)
    for a in axes:
        a.grid(axis="y", alpha=.25, lw=.5)
    fig.tight_layout()
    fig.savefig(FIG / "fig7_robust.png", bbox_inches="tight")
    plt.close(fig)
    agg = df.groupby(["setting", "arm"], as_index=False).mean(numeric_only=True)
    agg.to_csv(TAB / "table_robust_reserve.csv", index=False, encoding="utf-8-sig")


def main():
    gan_figure()
    robust_figure()
    print("v4 figures written")


if __name__ == "__main__":
    main()
