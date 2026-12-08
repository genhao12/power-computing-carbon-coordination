"""Coalition cost accounting, Shapley savings allocation and price signals.

Implements Section 6.4 / 7 of Song et al. (2026):

* coalition value V(S) = optimal daily cost of the microgrids in S when they
  share energy and workload only among themselves (Eq. (72)-(74));
* Shapley savings ``phi_m`` of Eq. (75) evaluated exactly over the 2^5
  coalitions of the five-microgrid test system;
* settlement bill of each microgrid, ``c({m}) - phi_m``;
* risk-aware price signals: the dual variables of the microgrid power-balance
  constraints of the centralised problem (equivalent to the converged
  consensus multipliers of the ADMM, Section 6.3 / Eq. (73)).
"""

from __future__ import annotations

from itertools import combinations
from math import factorial

import numpy as np

from . import config as C
from .model import FastModel


def coalition_cost(members: tuple[int, ...], case: C.CaseSpec, servers: dict,
                   ds: dict, quotas: np.ndarray, active_pairs: set,
                   rho: float) -> float:
    """Daily operating cost of coalition ``members`` under the given case."""
    mset = set(members)
    ap = {p for p in active_pairs
          if (p[0] == "bal" and p[1] in mset) or (p[0] == "sla" and C.DCS[p[1]].mg in mset)}
    model = FastModel(case, servers, ds, quotas, rho=rho, active_pairs=ap,
                      members=sorted(mset))
    sol = model.solve()
    return float(sol.objective)


def all_coalition_costs(case: C.CaseSpec, servers: dict, ds: dict, quotas: np.ndarray,
                        active_pairs: set, rho: float,
                        verbose: bool = True) -> dict[frozenset, float]:
    """Solve every non-empty coalition of the five microgrids."""
    n = len(C.MGS)
    costs: dict[frozenset, float] = {}
    for k in range(1, n + 1):
        for members in combinations(range(n), k):
            key = frozenset(members)
            costs[key] = coalition_cost(tuple(members), case, servers, ds, quotas,
                                        active_pairs, rho)
            if verbose:
                print(f"  V({sorted(members)}) = {costs[key]:.2f}")
    return costs


def coalition_savings(costs: dict[frozenset, float]) -> dict[frozenset, float]:
    """v(S) = sum_{m in S} c({m}) - c(S)  (Eq. 74); v(empty) = 0."""
    stand = {frozenset([m]): costs[frozenset([m])] for m in range(len(C.MGS))}
    out = {frozenset(): 0.0}
    for S, c in costs.items():
        out[S] = sum(stand[frozenset([m])] for m in S) - c
    return out


def shapley_values(savings: dict[frozenset, float],
                   n: int | None = None) -> dict[int, float]:
    """Exact Shapley value of the savings game (Eq. 75)."""
    n = len(C.MGS) if n is None else n
    phi = {m: 0.0 for m in range(n)}
    all_players = set(range(n))
    for m in range(n):
        others = all_players - {m}
        for k in range(len(others) + 1):
            for S in combinations(others, k):
                S_set = frozenset(S)
                w = factorial(len(S)) * factorial(n - len(S) - 1) / factorial(n)
                phi[m] += w * (savings[S_set | frozenset([m])] - savings[S_set])
    return phi


def allocation_table(costs: dict[frozenset, float], phi: dict[int, float]) -> list[dict]:
    """Per-microgrid settlement: stand-alone cost, Shapley saving, final bill."""
    rows = []
    for m, mg in enumerate(C.MGS):
        stand = costs[frozenset([m])]
        coop = stand - phi[m]
        rows.append(dict(name=mg.name, index=m, stand_alone=stand,
                         shapley_saving=phi[m], cooperative=coop))
    total_stand = sum(r["stand_alone"] for r in rows)
    total_coop = sum(r["cooperative"] for r in rows)
    for r in rows:
        r["saving_pct"] = 100.0 * r["shapley_saving"] / r["stand_alone"] if r["stand_alone"] else 0.0
        r["share_pct"] = 100.0 * r["cooperative"] / total_coop if total_coop else 0.0
    return rows


def price_summary(sol) -> dict:
    """Risk-aware day-ahead price statistics from the balance duals (Eq. 73)."""
    if sol.prices is None:
        return {}
    p = np.asarray(sol.prices)
    peak_hours = [t for t in range(C.HORIZON) if C.BUY_PRICE[t] >= 1500]
    valley_hours = [t for t in range(C.HORIZON) if C.BUY_PRICE[t] <= 420]
    return dict(
        mean=[round(float(x), 2) for x in p.mean(axis=1)],
        peak=[round(float(p[m, peak_hours].mean()), 2) for m in range(len(C.MGS))],
        valley=[round(float(p[m, valley_hours].mean()), 2) for m in range(len(C.MGS))],
        max=[round(float(x), 2) for x in p.max(axis=1)],
        series=[[round(float(x), 2) for x in row] for row in p],
    )
