"""Explore the ambiguous readings of Eq. (26)-(28) of the paper.

The printed Eq. (26) mixes a cross-index difference for the individual jumps
(P^WT_j - P^PV_i) with a same-index difference for the combined jump.  Used
literally the bracket falls to -21, contradicting the stated [0, 1] range, so
the reproduction has to pick a consistent reading.  This script scores every
plausible variant against the two published values (0.449 for Case 1,
0.465 for Case 8).
"""
import itertools
import json
from pathlib import Path

import numpy as np

from idc_repro import config as C, profiles, twostage
from idc_repro.ieee14 import DcNetwork

OUT = Path(__file__).resolve().parents[1] / "results" / "tables"
OUT.mkdir(parents=True, exist_ok=True)

x, y = profiles.arrivals()
pv = profiles.idc_pv_availability()
exo = profiles.bus_demand_mw()
net = DcNetwork.build()

gen = {}
for cn in (1, 8):
    res = twostage.run(net, C.CASES[cn], exogenous=exo, x=x, y=y, pv_avail=pv)
    gen[cn] = res.grid.gen


def norm(p):
    p = np.asarray(p, float)
    return (p - p.min()) / (p.max() - p.min())


q_wt, q_pv = 15.0, 20.0
r_wt = q_wt / (q_wt + q_pv)
r_pv = 1.0 - r_wt
eps = 0.8
d = eps + (1 - eps) * (1 - abs(q_wt - q_pv) / max(q_wt, q_pv))
i, j = np.triu_indices(24, 1)

variants = {}
for name_jump in ("diag", "cross"):
    for name_den in ("diag", "cross", "print"):
        for norm_mode in ("mean", "sum_over_pairs"):
            key = f"{name_jump_jump if False else name_jump}|{name_den}|{norm_mode}"
            variants[key] = (name_jump, name_den, norm_mode)

rows = []
for key, (name_jump, name_den, norm_mode) in variants.items():
    vals = []
    for cn in (1, 8):
        wt = norm(gen[cn][:, 4])
        pv_ = norm(gen[cn][:, 2])
        if name_jump == "diag":
            jwt, jpv = wt[j] - wt[i], pv_[j] - pv_[i]
        else:
            jwt, jpv = wt[j] - pv_[i], pv_[j] - wt[i]
        d_comb = r_wt * (wt[j] - wt[i]) + r_pv * (pv_[j] - pv_[i])
        if name_den == "diag":
            den1 = r_wt * np.abs(wt[j] - wt[i]) + r_pv * np.abs(pv_[j] - pv_[i])
            den2 = den1
        elif name_den == "cross":
            den1 = r_wt * np.abs(jwt) + r_pv * np.abs(jpv)
            den2 = den1
        else:
            den1 = r_wt * np.abs(jwt) + r_pv * np.abs((wt[j] - wt[i]) + (pv_[j] - pv_[i]))
            den2 = r_pv * np.abs(jpv) + r_wt * np.abs((wt[j] - wt[i]) + (pv_[j] - pv_[i]))
        with np.errstate(divide="ignore", invalid="ignore"):
            s1 = 1 - np.abs(d_comb) / den1
            s2 = 1 - np.abs(d_comb) / den2
        s1 = np.nan_to_num(s1, nan=1.0, posinf=1.0, neginf=1.0)
        s2 = np.nan_to_num(s2, nan=1.0, posinf=1.0, neginf=1.0)
        npairs = len(i)
        if norm_mode == "mean":
            val = (d * s1.mean() + d * s2.mean()) / 2.0
        else:
            val = (d * s1.sum() + d * s2.sum()) / 2.0 / npairs
        vals.append(val)
    rows.append((key, vals[0], vals[1]))

print(f"{'variant':28s} {'case1':>8s} {'case8':>8s} {'paper':>14s}")
for key, v1, v8 in rows:
    print(f"{key:28s} {v1:8.4f} {v8:8.4f} {'0.449 -> 0.465':>14s}")

json.dump({k: [a, b] for k, a, b in rows},
          open(OUT / "complementarity_variants.json", "w"), indent=1)
print("wrote", OUT / "complementarity_variants.json")
