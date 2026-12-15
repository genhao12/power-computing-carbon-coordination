# -*- coding: utf-8 -*-
from pathlib import Path
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path("results/v70_lcc_v5/E7E9")
FIG = Path("paper/figures"); FIG.mkdir(exist_ok=True)
plt.rcParams.update({"font.sans-serif": ["Microsoft YaHei", "SimHei"],
                     "axes.unicode_minus": False, "font.size": 8,
                     "figure.dpi": 300, "savefig.dpi": 300})
d = pd.read_csv(ROOT / "E8_summary.csv")
fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.8))
ax = axes[0]
ax.scatter(d["B40_minus_A40"], d["B48_minus_A48"], s=12, color="#1b6ca8", alpha=.8)
lim = [-15, 25]
ax.plot(lim, lim, "--", color="#999", lw=.8)
ax.axhline(0, color="#ccc", lw=.6); ax.axvline(0, color="#ccc", lw=.6)
ax.set_xlabel("B40 − A40 (MWh)"); ax.set_ylabel("B48 − A48 (MWh)")
ax.set_title("50-day task-flexibility effect", fontsize=9)
ax.set_xlim(lim); ax.set_ylim(lim)

ax = axes[1]
w = pd.read_csv(ROOT / "E9_summary.csv")
labels = [f"{r.day[-5:]}\n{r.arm}" for _, r in w.iterrows()]
colors = ["#1b6ca8" if "A" in r.arm else "#edae49" for _, r in w.iterrows()]
ax.bar(range(len(w)), w["w2_accepted_mwh"], color=colors)
ax.set_xticks(range(len(w))); ax.set_xticklabels(labels, fontsize=5, rotation=90)
ax.set_ylabel("W2 accepted (MWh)"); ax.set_title("E7 W2 export", fontsize=9)
for a in axes:
    a.grid(alpha=.25, lw=.5)
fig.tight_layout()
fig.savefig(FIG / "fig_e7e9.png", bbox_inches="tight")
print("saved")
