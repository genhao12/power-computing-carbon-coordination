# -*- coding: utf-8 -*-
"""Distributional checks for WGAN-GP scenarios."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from scipy import stats
from sklearn.metrics.pairwise import rbf_kernel

ROOT = Path(__file__).resolve().parents[1]
d = np.load(ROOT / "data_processed" / "wgan_scenarios_v4.npz")
emp, gen = d["empirical"], d["scenarios"]
channels = ["wind_mps", "ghi_system_kw_m2", "ghi_idc_kw_m2", "temp_c"]
rows = []
for j, name in enumerate(channels):
    e = emp[:, j, :].reshape(-1)
    g = gen[:, j, :].reshape(-1)
    w = stats.wasserstein_distance(e, g)
    ks = stats.ks_2samp(e, g)
    n = min(400, len(e), len(g))
    rng = np.random.default_rng(20261207)
    es = e[rng.choice(len(e), n, replace=False)].reshape(-1, 1)
    gs = g[rng.choice(len(g), n, replace=False)].reshape(-1, 1)
    k = rbf_kernel(np.vstack([es, gs]), gamma=1.0 / (2 * np.var(e) + 1e-9))
    k_ee = k[:n, :n].mean()
    k_gg = k[n:, n:].mean()
    k_eg = k[:n, n:].mean()
    mmd = float(k_ee + k_gg - 2 * k_eg)
    rows.append({"channel": name,
                 "empirical_mean": round(float(e.mean()), 4),
                 "scenario_mean": round(float(g.mean()), 4),
                 "empirical_std": round(float(e.std()), 4),
                 "scenario_std": round(float(g.std()), 4),
                 "wasserstein": round(float(w), 4),
                 "ks_stat": round(float(ks.statistic), 4),
                 "ks_p": round(float(ks.pvalue), 6),
                 "mmd_rbf": round(mmd, 6)})
out = ROOT / "data_processed" / "wgan_eval_v4.json"
out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(rows, ensure_ascii=False, indent=2))
