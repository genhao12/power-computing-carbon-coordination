"""IEEE 14-bus test system and the DC optimal power flow used on the grid side.

The electrical data are the standard MATPOWER `case14` values (data/case14.m,
case14 bus / branch matrices).  The paper replaces the original generating
units with the five units of its Table 1 and caps *every* branch at 13 MW;
that cap is what creates congestion and therefore renewable curtailment, so it
is essential for reproducing Table 7.

Grid model: lossless DC OPF, solved hour by hour (there are no inter-temporal
grid constraints, so a 24 h horizon decouples exactly into 24 single-hour LPs).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import linprog

from .config import FUEL_COST, GENERATORS, LINE_RATING_MW

# ---------------------------------------------------------------------------
# MATPOWER case14 data
# ---------------------------------------------------------------------------
N_BUS = 14

# (fbus, tbus, x [pu], tap)   -- tap = 0 in case14 means 1.0
BRANCHES = [
    (1, 2, 0.05917, 0.0),
    (1, 5, 0.22304, 0.0),
    (2, 3, 0.19797, 0.0),
    (2, 4, 0.17632, 0.0),
    (2, 5, 0.17388, 0.0),
    (3, 4, 0.17103, 0.0),
    (4, 5, 0.04211, 0.0),
    (4, 7, 0.20912, 0.978),
    (4, 9, 0.55618, 0.969),
    (5, 6, 0.25202, 0.932),
    (6, 11, 0.19890, 0.0),
    (6, 12, 0.25581, 0.0),
    (6, 13, 0.13027, 0.0),
    (7, 8, 0.17615, 0.0),
    (7, 9, 0.11001, 0.0),
    (9, 10, 0.08450, 0.0),
    (9, 14, 0.27038, 0.0),
    (10, 11, 0.19207, 0.0),
    (12, 13, 0.19988, 0.0),
    (13, 14, 0.34802, 0.0),
]
N_BRANCH = len(BRANCHES)
SLACK = 1                      # angle reference


def _susceptance(x: float, tap: float) -> float:
    tau = tap if tap else 1.0
    return 1.0 / (x * tau)     # MATPOWER makeBdc convention


@dataclass
class DcNetwork:
    """Pre-computed PTDF / generation-shift matrices."""

    ptdf: np.ndarray           # (n_branch, n_bus), flow = PTDF @ (Pgen - Pload)
    ptdf_gen: np.ndarray       # (n_branch, n_gen)
    ramp_gen: np.ndarray       # (n_bus, n_gen)  bus <- gen incidence
    fbus: np.ndarray
    tbus: np.ndarray

    @classmethod
    def build(cls) -> "DcNetwork":
        b = np.array([_susceptance(x, tap) for _, _, x, tap in BRANCHES])
        f = np.array([fb for fb, _, _, _ in BRANCHES]) - 1
        t = np.array([tb for _, tb, _, _ in BRANCHES]) - 1

        Bbus = np.zeros((N_BUS, N_BUS))
        for k in range(N_BRANCH):
            Bbus[f[k], f[k]] += b[k]
            Bbus[t[k], t[k]] += b[k]
            Bbus[f[k], t[k]] -= b[k]
            Bbus[t[k], f[k]] -= b[k]
        # drop the reference bus -> reduced system
        keep = [i for i in range(N_BUS) if i != SLACK - 1]
        Bred = Bbus[np.ix_(keep, keep)]
        Bf = np.zeros((N_BRANCH, N_BUS))
        for k in range(N_BRANCH):
            Bf[k, f[k]] = b[k]
            Bf[k, t[k]] = -b[k]
        # angle response to injections (zero at the reference bus)
        H = np.linalg.solve(Bred, np.eye(len(keep)))
        Hfull = np.zeros((N_BUS, N_BUS))
        Hfull[np.ix_(keep, keep)] = H
        ptdf = Bf @ Hfull

        gens = sorted(GENERATORS)
        gen_bus = np.array([g - 1 for g in gens])
        ramp = np.zeros((N_BUS, len(gens)))
        ramp[gen_bus, np.arange(len(gens))] = 1.0
        return cls(ptdf=ptdf, ptdf_gen=ptdf @ ramp, ramp_gen=ramp,
                   fbus=f, tbus=t)


# ---------------------------------------------------------------------------
@dataclass
class OpfResult:
    p_gen: np.ndarray          # (n_gen,) MW dispatched
    p_avail: np.ndarray        # (n_gen,) MW available before curtailment
    flow: np.ndarray           # (n_branch,) MW, positive fbus -> tbus
    curtailed: np.ndarray      # (n_gen,) MW of renewable spilled
    cost: float


def solve_dc_opf(net: DcNetwork, load_mw: np.ndarray, avail_mw: np.ndarray,
                 line_rating: float = LINE_RATING_MW) -> OpfResult:
    """Single-hour lossless DC OPF.

    Parameters
    ----------
    load_mw   : (14,) bus demand, MW.
    avail_mw  : (5,)  available output per generating unit (sorted bus order);
                       for the dispatchable units this is the capacity.
    """
    gens = sorted(GENERATORS)
    ng = len(gens)
    cap = np.array([GENERATORS[g]["cap"] for g in gens])
    kind = [GENERATORS[g]["kind"] for g in gens]
    cost = np.array([FUEL_COST[k] for k in kind])
    ub = np.array([min(cap[i], avail_mw[i]) for i in range(ng)])
    is_re = np.array([k in ("pv", "wind") for k in kind])

    #     flow = ptdf_gen @ Pgen - shift,   shift = ptdf @ load
    shift = net.ptdf @ load_mw
    A_ub = np.vstack([net.ptdf_gen, -net.ptdf_gen])
    b_ub = np.concatenate([line_rating + shift, line_rating - shift])
    #     power balance: sum_g Pgen = sum_load
    A_eq = np.ones((1, ng))
    b_eq = np.array([load_mw.sum()])
    bounds = [(0.0, float(ub[i])) for i in range(ng)]

    res = linprog(cost, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq,
                  bounds=bounds, method="highs")
    if not res.success:
        raise RuntimeError(f"DC OPF infeasible: {res.message}")
    p = res.x
    flow = net.ptdf_gen @ p - shift
    curt = np.where(is_re, ub - p, 0.0)
    return OpfResult(p_gen=p, p_avail=ub, flow=flow, curtailed=curt,
                     cost=float(res.fun))
