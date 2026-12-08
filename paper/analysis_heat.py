# -*- coding: utf-8 -*-
"""Heat recovery trade-off figure/table from run_heat_case."""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
p = ROOT / "results" / "v70_lcc_v4" / "heat_case" / "summary.csv"
FIG = ROOT / "paper" / "figures"; TAB = ROOT / "paper" / "tables"
FIG.mkdir(exist_ok=True); TAB.mkdir(exist_ok=True)
plt.rcParams.update({"font.size": 9, "figure.dpi": 300, "savefig.dpi": 300})

df = pd.read_csv(p)
df.to_csv(TAB / "table_heat_case.csv", index=False, encoding="utf-8-sig")
fig, axes = plt.subplots(1, 2, figsize=(7.4, 2.9))
for ax, base in zip(axes, ["a2", "era5_2023-01-04"]):
    sub = df[df.base == base]
    for heat, color, label in [(False, "#1b6ca8", "heat off"), (True, "#edae49", "heat on")]:
        s = sub[sub.heat == heat]
        ax.scatter(s.emissions_t, s.curtailment_mwh, c=color, label=label, s=28, alpha=.85)
        for _, r in s.iterrows():
            short = {"fixed_task_same_objective": "F", "no_line_feedback": "N",
                     "full_linkage": "L", "no_carbon_budget": "B"}[r.arm]
            ax.annotate(short, (r.emissions_t, r.curtailment_mwh), fontsize=6,
                        xytext=(3, 2), textcoords="offset points")
    ax.set_title(base)
    ax.set_xlabel("Emissions (tCO$_2$)")
    ax.set_ylabel("Curtailment (MWh)")
    ax.grid(alpha=.25, lw=.5)
    ax.legend(fontsize=7, frameon=False)
fig.tight_layout()
fig.savefig(FIG / "fig8_heat.png", bbox_inches="tight")
print("wrote", FIG / "fig8_heat.png")
