# -*- coding: utf-8 -*-
import pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
df = pd.read_csv(ROOT / "results" / "v70_lcc_v4" / "risk_metrics" / "summary.csv")
arms = ["fixed_task_same_objective", "linked", "no_line_feedback", "no_carbon_budget"]
labels = ["fixed", "linked", "no line", "no budget"]
colors = ["#2a9d8f", "#1b6ca8", "#edae49", "#d1495b"]
fig, axes = plt.subplots(1, 2, figsize=(6.8, 2.5))
for ax, metric, title in zip(axes, ["curtailment_mwh", "emissions_t"],
                             ["Curtailment CVaR$_{95}$ (MWh)", "Emissions CVaR$_{95}$ (tCO$_2$)"]):
    sub = df[df.metric == metric].set_index("arm")
    ax.bar(range(len(arms)), [sub.loc[a, "cvar95"] for a in arms], color=colors)
    ax.set_xticks(range(len(arms))); ax.set_xticklabels(labels, fontsize=7)
    ax.set_title(title, fontsize=8)
    ax.grid(axis="y", alpha=.25, lw=.5)
fig.tight_layout()
fig.savefig(ROOT / "paper" / "figures" / "fig11_risk.png", bbox_inches="tight")
print("wrote fig11")
