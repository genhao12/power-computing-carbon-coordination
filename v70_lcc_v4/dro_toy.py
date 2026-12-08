# -*- coding: utf-8 -*-
"""Small two-stage DRO example with an L1/Wasserstein probability ball.

This is a method-validation toy, not the full v4 model.  For a given first-stage
capacity x, the second-stage recourse cost is computed per scenario in closed
form, and the worst-case distribution over the L1 ball is solved as an LP.
The outer one-dimensional problem is solved by a bounded scalar search.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from scipy.optimize import linprog, minimize_scalar

K = 4
R = np.array([12.0, 9.0, 6.0, 3.0])
D = np.array([10.0, 10.0, 10.0, 10.0])
CX, CG, CC, CL = 3.0, 8.0, 0.5, 20.0
P0 = np.ones(K) / K


def recourse(x):
    """Least-cost g, curtailment c, shed l for each scenario."""
    q = []
    for r, d in zip(R, D):
        # use as much renewable as possible; fill with g up to x; shed rest
        g = min(x, max(0.0, d - r))
        served = g + r
        l = max(0.0, d - served)
        c = max(0.0, r - d)  # surplus renewable curtailment
        q.append(CG * g + CC * c + CL * l)
    return np.array(q)


def worst_p(q, eps):
    """max_p sum p q, p simplex, ||p-p0||_1 <= 2 eps, via LP."""
    n = K
    # variables p[n], u[n]
    c = np.concatenate([-q, np.zeros(n)])
    A = []
    b = []
    # sum p = 1
    A.append(np.concatenate([np.ones(n), np.zeros(n)])); b.append(1.0)
    A.append(-np.concatenate([np.ones(n), np.zeros(n)])); b.append(-1.0)
    # p - p0 <= u ; p0 - p <= u
    for i in range(n):
        row = np.zeros(2 * n); row[i] = 1; row[n + i] = -1
        A.append(row); b.append(P0[i])
        row = np.zeros(2 * n); row[i] = -1; row[n + i] = -1
        A.append(row); b.append(-P0[i])
    # sum u <= 2 eps
    A.append(np.concatenate([np.zeros(n), np.ones(n)])); b.append(2 * eps)
    bounds = [(0, None)] * n + [(0, None)] * n
    res = linprog(c, A_ub=np.asarray(A), b_ub=np.asarray(b), bounds=bounds,
                  method="highs")
    if not res.success:
        raise RuntimeError(res.message)
    return float(-res.fun), res.x[:n]


def objective(x, eps):
    return CX * x + worst_p(recourse(x), eps)[0]


def solve(eps):
    r = minimize_scalar(lambda x: objective(x, eps), bounds=(0, 15), method="bounded",
                        options={"xatol": 1e-4})
    x = float(r.x)
    val, p = worst_p(recourse(x), eps)
    return {"eps": eps, "x": round(x, 4), "obj": round(float(r.fun), 4),
            "worst_cost": round(val, 4), "worst_p": np.round(p, 4).tolist()}


def main():
    rows = [solve(e) for e in (0.0, 0.05, 0.10, 0.20, 0.30)]
    out = Path("results/v70_lcc_v4/dro_toy")
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
    for r in rows:
        print("eps %.2f obj %.2f x %.2f worst_p %s" %
              (r["eps"], r["obj"], r["x"], r["worst_p"]))


if __name__ == "__main__":
    main()
