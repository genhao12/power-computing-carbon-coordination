# -*- coding: utf-8 -*-
"""Reserve-factor diagnostics for the WGAN-based DRO reserve layer."""
from pathlib import Path
import json
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from v70_lcc_v4.dro_reserve import factors_from_profiles, load_profiles

ROOT = Path(__file__).resolve().parents[1]
profiles = load_profiles(empirical=False)
rows = []
for alpha in (0.05, 0.10, 0.20):
    for eps in (0.0, 0.05, 0.10):
        f = factors_from_profiles(profiles, alpha, eps)
        rows.append({"alpha": alpha, "epsilon": eps,
                     "wind_mean_factor": round(float(np.mean(f["wind"])), 4),
                     "pv_mean_factor": round(float(np.mean(f["pv_system"])), 4),
                     "wind_min_factor": round(float(np.min(f["wind"])), 4),
                     "pv_min_factor": round(float(np.min(f["pv_system"])), 4)})
out = ROOT / "results" / "v70_lcc_v4" / "dro_factors"
out.mkdir(parents=True, exist_ok=True)
(out / "summary.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

fig, ax = plt.subplots(figsize=(4.6, 2.7))
for alpha, color in [(0.05, "#1b6ca8"), (0.10, "#edae49"), (0.20, "#d1495b")]:
    f = factors_from_profiles(profiles, alpha, 0.0)
    ax.plot(range(24), f["wind"], color=color, label="wind α=%.2f" % alpha)
    ax.plot(range(24), f["pv_system"], color=color, ls="--", label="PV α=%.2f" % alpha)
ax.set_xlabel("hour"); ax.set_ylabel("tightness factor")
ax.set_ylim(0, 1.05); ax.grid(alpha=.25, lw=.5)
ax.legend(fontsize=6, ncol=2, frameon=False)
fig.tight_layout()
fig.savefig(ROOT / "paper" / "figures" / "fig10_dro_factors.png", bbox_inches="tight")
print(json.dumps(rows, ensure_ascii=False, indent=2))
