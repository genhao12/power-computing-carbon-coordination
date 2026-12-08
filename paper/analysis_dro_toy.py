# -*- coding: utf-8 -*-
"""Figure for the DRO toy validation."""
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
rows = json.loads((ROOT / "results" / "v70_lcc_v4" / "dro_toy" / "summary.json").read_text(encoding="utf-8"))
fig, ax1 = plt.subplots(figsize=(4.2, 2.6))
eps = [r["eps"] for r in rows]
ax1.plot(eps, [r["obj"] for r in rows], "o-", color="#1b6ca8", label="DRO objective")
ax1.set_xlabel("Wasserstein/L1 radius ε")
ax1.set_ylabel("Objective (CNY)")
ax2 = ax1.twinx()
ax2.plot(eps, [r["x"] for r in rows], "s--", color="#d1495b", label="first-stage x")
ax2.set_ylabel("Capacity x (MW)")
for a in (ax1, ax2):
    a.grid(alpha=.25, lw=.5)
fig.tight_layout()
fig.savefig(ROOT / "paper" / "figures" / "fig9_dro_toy.png", bbox_inches="tight")
print("wrote fig9")
