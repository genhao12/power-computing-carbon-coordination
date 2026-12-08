"""Centralised bi-timescale scheduling model (fast timescale).

Implements Sections 3-4 of Song et al. (2026):

* microgrid dispatch, storage, grid transactions and mutual support, Eq. (1)-(5);
* SLA-constrained data-center workload scheduling with spatial migration and
  temporal batch deferral, Eq. (6)-(13);
* carbon emission rights / TGC accounting, Eq. (14)-(16);
* scalarised operating objective, Eq. (17)-(22);
* Wasserstein-DRCC reformulation with finite-sample DR-CVaR constraints,
  Eq. (23)-(36), plus the reference-solution screening of Eq. (37)-(38).

The model is a convex QP (linear constraints + convex quadratic generation
cost) because the integer server counts are fixed before the fast-timescale
problem is solved (Eq. (39)).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

import numpy as np

try:  # gurobipy is optional at import time so that tests can skip cleanly
    import gurobipy as gp
    from gurobipy import GRB
    HAVE_GUROBI = True
except Exception:  # pragma: no cover
    gp = None
    GRB = None
    HAVE_GUROBI = False

from . import config as C


# ---------------------------------------------------------------------------
# solution container
# ---------------------------------------------------------------------------
@dataclass
class Solution:
    case: C.CaseSpec
    objective: float
    status: int
    arrays: dict[str, np.ndarray]
    costs: dict[str, float]
    metrics: dict
    solve_time: float = 0.0
    active_pairs: set | None = None
    prices: np.ndarray | None = None
    exchange: np.ndarray | None = None

    def as_record(self) -> dict:
        rec = {
            "case": self.case.label,
            "objective": self.objective,
            "status": int(self.status),
            "solve_time": self.solve_time,
        }
        rec.update({f"cost_{k}": v for k, v in self.costs.items()})
        rec.update(self.metrics)
        return rec


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def fixed_servers(fraction: float | None = None) -> dict[int, np.ndarray]:
    frac = C.FIXED_SERVER_FRAC if fraction is None else fraction
    return {d: np.full(C.HORIZON, round(frac * dc.s_max)) for d, dc in enumerate(C.DCS)}


def sac_servers(schedule: np.ndarray) -> dict[int, np.ndarray]:
    """Expand a (|D|, |T_slow|) server schedule to per-period arrays."""
    out = {}
    for d in range(len(C.DCS)):
        out[d] = np.repeat(schedule[d], C.BLOCK_LEN)
    return out


def allowed_destinations(d: int, spatial: bool) -> list[int]:
    return list(range(len(C.DCS))) if spatial else [d]


def effective_delay_windows(spatial: bool, temporal: bool) -> np.ndarray:
    """Weff_{d,t} of Eq. (6); no temporal flexibility => 0."""
    T = C.HORIZON
    W = np.zeros((len(C.DCS), T), dtype=int)
    if not temporal:
        return W
    for d in range(len(C.DCS)):
        for t in range(T):
            W[d, t] = min(C.BATCH_MAX_DELAY, T - 1 - t)
    return W


def _batch_terms(W: np.ndarray, d: int):
    """Yield (t, tau) pairs allowed for a batch job arriving at d in period t."""
    for t in range(C.HORIZON):
        for tau in range(t, t + int(W[d, t]) + 1):
            yield t, tau


# ---------------------------------------------------------------------------
# cost accounting on an already extracted solution
# ---------------------------------------------------------------------------
def _costs_from_arrays(case: C.CaseSpec, arr: dict[str, np.ndarray],
                       servers: dict[int, np.ndarray]) -> tuple[dict[str, float], dict]:
    T, n_mg, n_dc = C.HORIZON, len(C.MGS), len(C.DCS)
    Pbuy, Psell = arr["Pbuy"], arr["Psell"]
    Pg = arr["Pgen"]
    Pch, Pdis = arr["Pch"], arr["Pdis"]
    nu, q = arr["nu"], arr["q"]
    pplus, pminus = arr["p_dc_plus"], arr["p_dc_minus"]
    wd_i, wd_b = arr["wdrop_int"], arr["wdrop_bat"]
    BC, BT = arr["B_CER"], arr["B_TGC"]

    buy_cost = float(np.sum(C.BUY_PRICE[None, :] * Pbuy * C.DT))
    sell_income = float(np.sum(C.SELL_PRICE[None, :] * Psell * C.DT))
    gen_cost = 0.0
    for m, mg in enumerate(C.MGS):
        p = Pg[m]
        gen_cost += float(np.sum((mg.gen_a * p ** 2 + mg.gen_b * p + mg.gen_c) * C.DT))
    ess_cost = 0.0
    for m, mg in enumerate(C.MGS):
        ess_cost += float(np.sum(mg.c_deg * (Pch[m] + Pdis[m]) * C.DT))

    stf_power = float(np.sum(C.P_DC_PLUS * pplus - C.P_DC_MINUS * pminus) * C.DT)
    cross = np.ones_like(nu)
    for d in range(len(C.DCS)):
        cross[d, d, :] = 0.0
    q_total = sum(val for (d, dd, _t, _tau), val in q.items() if d != dd) \
        if isinstance(q, dict) else float(np.sum(q))
    mig_cost = float(C.C_MIG_INT * np.sum(nu * cross) + C.C_MIG_BAT * q_total)
    stf = stf_power + mig_cost

    sla_int = float(C.SLA_PENALTY_INT * np.sum(wd_i))
    sla_bat = float(C.SLA_PENALTY_BAT * np.sum(wd_b))
    sla = sla_int + sla_bat

    res_bal = arr.get("res_bal")
    reserve_cost = float(C.RESERVE_PRICE * np.sum(res_bal) * C.DT) if res_bal is not None else 0.0

    carbon_proc = float(C.CER_PRICE * np.sum(BC) + C.TGC_PRICE * np.sum(BT)) if case.carbon else 0.0

    econ = buy_cost - sell_income + gen_cost + ess_cost + stf + reserve_cost
    costs = dict(
        buy=buy_cost, sell=sell_income, gen=gen_cost, ess=ess_cost,
        stf=stf, stf_power=stf_power, migration=mig_cost, reserve=reserve_cost,
        sla=sla, sla_int=sla_int, sla_bat=sla_bat,
        carbon_proc=carbon_proc, econ=econ,
        objective=econ + C.W_CARBON * carbon_proc + C.W_SLA * sla,
    )

    ef_gen = np.array([[mg.ef_gen] for mg in C.MGS])
    emissions = (C.GRID_EF[None, :] * Pbuy + ef_gen * Pg) * C.DT
    em_t = emissions

    # renewable curtailment: available minus utilised
    ren_avail = np.tile(np.asarray([mg.ren_cap for mg in C.MGS])[:, None], (1, T))
    if "ren_nom" in arr:
        ren_avail = arr["ren_nom"]
    curt = float(np.sum(np.clip(ren_avail - arr["Pren"], 0.0, None)) * C.DT)

    dc_power = arr["P_DC"]
    idle_it = float(sum(np.sum(C.SERVER_P_IDLE * servers[d]) * C.DT for d in range(n_dc)))
    it_power = float(np.sum(dc_power) * C.DT)

    arrivals_int = arr["lam_int"]
    arrivals_bat = arr["lam_bat"]
    metrics = dict(
        emissions=float(np.sum(em_t)),
        emissions_mg=em_t.sum(axis=1).tolist(),
        buy_mwh=float(np.sum(Pbuy) * C.DT),
        sell_mwh=float(np.sum(Psell) * C.DT),
        gen_mwh=float(np.sum(Pg) * C.DT),
        ren_used_mwh=float(np.sum(arr["Pren"]) * C.DT),
        curtail_mwh=curt,
        mutual_in_mwh=float(np.sum(arr["Pin"]) * C.DT),
        mutual_out_mwh=float(np.sum(arr["Pout"]) * C.DT),
        processed_requests=float(np.sum(arr["Wproc"])),
        arrivals_total=float(np.sum(arrivals_int) + np.sum(arrivals_bat)),
        dropped_int=float(np.sum(wd_i)),
        dropped_bat=float(np.sum(wd_b)),
        sla_viol_rate_int=float(np.sum(wd_i) / max(np.sum(arrivals_int), 1e-9)),
        sla_viol_rate_bat=float(np.sum(wd_b) / max(np.sum(arrivals_bat), 1e-9)),
        sla_viol_rate_total=float((np.sum(wd_i) + np.sum(wd_b)) /
                                  max(np.sum(arrivals_int) + np.sum(arrivals_bat), 1e-9)),
        idle_it_mwh=idle_it,
        dc_energy_mwh=it_power,
        dc_peak_mw=float(dc_power.sum(axis=0).max()) if dc_power.size else 0.0,
        dc_power_peak_valley_range=float(dc_power.sum(axis=0).max() - dc_power.sum(axis=0).min())
        if dc_power.size else 0.0,
        dc_share=dc_power.sum(axis=1).tolist(),
    )
    return costs, metrics


# ---------------------------------------------------------------------------
# model
# ---------------------------------------------------------------------------
class FastModel:
    """Centralised fast-timescale model of one case."""

    def __init__(self, case: C.CaseSpec, servers: dict[int, np.ndarray], dataset: dict,
                 quotas: np.ndarray | None, rho: float | None = None,
                 active_pairs: Iterable[tuple] | None = None,
                 uncertainty: str | None = None, verbose: bool = False,
                 members: Iterable[int] | None = None,
                 name: str = "fast"):
        if not HAVE_GUROBI:
            raise RuntimeError("gurobipy is not available")
        self.case = case
        self.servers = servers
        self.ds = dataset
        self.quotas = quotas
        self.members = list(range(len(C.MGS))) if members is None else sorted(members)
        self.rho = C.RHO if rho is None else rho
        self.uncertainty = case.uncertainty if uncertainty is None else uncertainty
        self.active_pairs = None if active_pairs is None else set(active_pairs)
        self.W = effective_delay_windows(case.spatial, case.temporal)
        self.nom = dict(
            load=dataset["load_nom"], ren=dataset["ren_nom"],
            lam_int=dataset["arr_int_nom"], lam_bat=dataset["arr_bat_nom"],
        )
        self.std = dict(
            load=dataset["load_std"], ren=dataset["ren_std"],
            lam_int=dataset["arr_int_std"], lam_bat=dataset["arr_bat_std"],
        )
        self.verbose = verbose
        self.mdl = gp.Model(name)
        for k, v in C.GUROBI_PARAMS.items():
            try:
                setattr(self.mdl.Params, k, v)
            except Exception:
                pass
        self.mdl.Params.OutputFlag = 1 if verbose else 0
        self._build()

    # -- variable helpers ---------------------------------------------------
    def _add(self, lb, ub, name):
        return self.mdl.addVar(lb=lb, ub=ub, name=name)

    def _dests(self, d: int) -> list[int]:
        """Feasible assignment destinations of data center ``d``."""
        return [dd for dd in allowed_destinations(d, self.case.spatial)
                if C.DCS[dd].mg in self.members]

    # -- main build ---------------------------------------------------------
    def _build(self):
        T, n_mg, n_dc = C.HORIZON, len(C.MGS), len(C.DCS)
        self.Pg = {}
        self.Pren = {}
        self.Pdis = {}
        self.Pch = {}
        self.Pbuy = {}
        self.Psell = {}
        self.Pin = {}
        self.Pout = {}
        self.SOC = {}
        self.BC = {}
        self.BT = {}
        self.nu = {}
        self.q = {}
        self.wd_int = {}
        self.wd_bat = {}
        self.Wproc = {}
        self.PDC = {}
        self.pplus = {}
        self.pminus = {}
        self.res = {}
        self.res_bal = {}

        # ---- microgrid variables (Eq. (2)-(5), (15)) ----------------------
        for m in self.members:
            mg = C.MGS[m]
            for t in range(T):
                self.Pg[m, t] = self._add(0.0, mg.pgen_max, f"Pg[{m},{t}]")
                self.Pren[m, t] = self._add(0.0, float(self.nom["ren"][m, t]), f"Pr[{m},{t}]")
                self.Pdis[m, t] = self._add(0.0, mg.pdis_max, f"Pdis[{m},{t}]")
                self.Pch[m, t] = self._add(0.0, mg.pch_max, f"Pch[{m},{t}]")
                self.Pbuy[m, t] = self._add(0.0, mg.pbw_max, f"Pbuy[{m},{t}]")
                self.Psell[m, t] = self._add(0.0, mg.psl_max, f"Psell[{m},{t}]")
                self.Pin[m, t] = self._add(0.0, mg.pex_max, f"Pin[{m},{t}]")
                self.Pout[m, t] = self._add(0.0, mg.pex_max, f"Pout[{m},{t}]")
                self.SOC[m, t] = self._add(0.1, 0.9, f"SOC[{m},{t}]")
                if self.uncertainty in ("drcc", "sp"):
                    # explicit upward reserve implementing the DR-CVaR supply margin [X]
                    self.res_bal[m, t] = self._add(0.0, GRB.INFINITY, f"rb[{m},{t}]")
                if self.case.carbon:
                    self.BC[m, t] = self._add(0.0, GRB.INFINITY, f"BC[{m},{t}]")
                    self.BT[m, t] = self._add(0.0, GRB.INFINITY, f"BT[{m},{t}]")

        # ---- data-center workload variables (Eq. (7)-(13)) ----------------
        for d, dc in enumerate(C.DCS):
            if dc.mg not in self.members:
                continue
            dests = self._dests(d)
            for t in range(T):
                for dd in dests:
                    self.nu[d, dd, t] = self._add(0.0, GRB.INFINITY, f"nu[{d},{dd},{t}]")
            if self.case.temporal:
                for t, tau in _batch_terms(self.W, d):
                    for dd in dests:
                        self.q[d, dd, t, tau] = self._add(0.0, GRB.INFINITY,
                                                         f"q[{d},{dd},{t},{tau}]")
            else:
                for t in range(T):
                    for dd in dests:
                        self.q[d, dd, t, t] = self._add(0.0, GRB.INFINITY,
                                                        f"q[{d},{dd},{t},{t}]")
            for t in range(T):
                self.wd_int[d, t] = self._add(0.0, GRB.INFINITY, f"di[{d},{t}]")
                self.wd_bat[d, t] = self._add(0.0, GRB.INFINITY, f"db[{d},{t}]")
                self.Wproc[d, t] = self._add(0.0, GRB.INFINITY, f"Wp[{d},{t}]")
                self.PDC[d, t] = self._add(0.0, GRB.INFINITY, f"PDC[{d},{t}]")
                self.pplus[d, t] = self._add(0.0, GRB.INFINITY, f"pp[{d},{t}]")
                self.pminus[d, t] = self._add(0.0, GRB.INFINITY, f"pm[{d},{t}]")
                if self.uncertainty in ("drcc", "sp"):
                    # same-period interactive-service reservation [X]: keeps
                    # server capacity ready for the realised arrival (Eq. (36)
                    # applied to the reservation, see docs/02_assumptions.md)
                    self.res[d, t] = self._add(0.0, GRB.INFINITY, f"res[{d},{t}]")

        # ---- constraints ---------------------------------------------------
        for m in self.members:
            mg = C.MGS[m]
            dc_of_mg = [d for d, dc in enumerate(C.DCS) if dc.mg == m]
            # Eq. (5): SOC_m,0 = SOC0 is a given initial state, t >= 1 evolves
            self.mdl.addConstr(self.SOC[m, 0] == mg.soc0, name=f"soc0[{m}]")
            for t in range(1, T):
                self.mdl.addConstr(
                    self.SOC[m, t] * mg.eess
                    == self.SOC[m, t - 1] * mg.eess
                    + C.DT * (mg.eta_ch * self.Pch[m, t] - self.Pdis[m, t] / mg.eta_dis),
                    name=f"soc[{m},{t}]")
            for t in range(T):
                # Eq. (1) power balance
                self.mdl.addConstr(
                    self.Pg[m, t] + self.Pren[m, t] + self.Pdis[m, t] + self.Pbuy[m, t]
                    + self.Pin[m, t]
                    == float(self.nom["load"][m, t]) + self.Pch[m, t] + self.Psell[m, t]
                    + self.Pout[m, t]
                    + gp.quicksum(self.PDC[d, t] for d in dc_of_mg),
                    name=f"bal[{m},{t}]")
            # Eq. (16) carbon entitlement balance
            if self.case.carbon:
                emis = gp.quicksum(
                    (C.GRID_EF[t] * self.Pbuy[m, t] + mg.ef_gen * self.Pg[m, t]) * C.DT
                    for t in range(T))
                self.mdl.addConstr(
                    emis <= float(self.quotas[m])
                    + gp.quicksum(self.BC[m, t] for t in range(T))
                    + C.GAMMA_TGC * gp.quicksum(self.BT[m, t] for t in range(T)),
                    name=f"carbon[{m}]")

        # Eq. (4) mutual-support balance inside the coalition: total inflow
        # equals total outflow
        for t in range(T):
            self.mdl.addConstr(
                gp.quicksum(self.Pin[m, t] for m in self.members)
                == gp.quicksum(self.Pout[m, t] for m in self.members),
                name=f"mutual[{t}]")

        # ---- workload conservation / processing (Eq. (7)-(13)) ------------
        for d, dc in enumerate(C.DCS):
            if dc.mg not in self.members:
                continue
            dests = self._dests(d)
            for t in range(T):
                # Eq. (7) interactive / batch conservation at the source
                self.mdl.addConstr(
                    float(self.nom["lam_int"][d, t])
                    == gp.quicksum(self.nu[d, dd, t] for dd in dests) + self.wd_int[d, t],
                    name=f"cons_int[{d},{t}]")
                batch_out = []
                for dd in dests:
                    for tau in range(t, t + int(self.W[d, t]) + 1):
                        batch_out.append(self.q[d, dd, t, tau])
                self.mdl.addConstr(
                    float(self.nom["lam_bat"][d, t]) == gp.quicksum(batch_out) + self.wd_bat[d, t],
                    name=f"cons_bat[{d},{t}]")

                # Eq. (7) processed workload at the destination
                in_nu = gp.quicksum(self.nu[dd, d, t] for dd in dests)
                in_q = gp.quicksum(
                    self.q[dd, d, tau, t]
                    for dd in dests
                    for tau in range(max(0, t - C.BATCH_MAX_DELAY), t + 1)
                    if (dd, d, tau, t) in self.q
                )
                self.mdl.addConstr(self.Wproc[d, t] == in_nu + in_q,
                                   name=f"wproc[{d},{t}]")
                # Eq. (8) processing capacity.  The reservation `res` is a
                # service commitment, not dedicated capacity: following the
                # paper, only the processed workload is bounded here.
                cap_expr = 3600.0 * C.DT * C.SERVER_MU * float(self.servers[d][t])
                self.mdl.addConstr(self.Wproc[d, t] <= cap_expr, name=f"cap[{d},{t}]")
                # Eq. (10) power model
                self.mdl.addConstr(
                    self.PDC[d, t] == dc.pue * (
                        C.SERVER_P_IDLE * float(self.servers[d][t])
                        + C.SERVER_P_PEAK / (3600.0 * C.DT * C.SERVER_MU)
                        * self.Wproc[d, t]),
                    name=f"pdc[{d},{t}]")
                # Eq. (13) power deviation relative to the no-flexibility baseline
                self.mdl.addConstr(
                    self.pplus[d, t] - self.pminus[d, t] == dc.pue * (
                        C.SERVER_P_PEAK / (3600.0 * C.DT * C.SERVER_MU))
                    * (float(self.nom["lam_int"][d, t]) + float(self.nom["lam_bat"][d, t])
                       - self.Wproc[d, t]),
                    name=f"pdev[{d},{t}]")

            # Eq. (9) WAN capacity for cross-DC assignment
            if self.case.spatial:
                for t in range(T):
                    for dd in dests:
                        if dd == d:
                            continue
                        vol = C.INTERACTIVE_DATA_MB * self.nu[d, dd, t] / 1000.0
                        for tau in range(t, t + int(self.W[d, t]) + 1):
                            vol += C.BATCH_DATA_MB * self.q[d, dd, t, tau] / 1000.0
                        self.mdl.addConstr(
                            vol <= C.WAN_CAP_GBH[d, dd] * C.DT,
                            name=f"wan[{d},{dd},{t}]")

        # ---- objective (Eq. (17)-(22)) -------------------------------------
        obj = 0.0
        for m in self.members:
            mg = C.MGS[m]
            for t in range(T):
                obj += (C.BUY_PRICE[t] * self.Pbuy[m, t] - C.SELL_PRICE[t] * self.Psell[m, t]) * C.DT
                obj += (mg.gen_a * self.Pg[m, t] * self.Pg[m, t]
                        + mg.gen_b * self.Pg[m, t] + mg.gen_c) * C.DT
                obj += mg.c_deg * (self.Pch[m, t] + self.Pdis[m, t]) * C.DT
                if (m, t) in self.res_bal:
                    obj += C.RESERVE_PRICE * self.res_bal[m, t] * C.DT
        for d, dc in enumerate(C.DCS):
            if dc.mg not in self.members:
                continue
            for t in range(T):
                obj += (C.P_DC_PLUS * self.pplus[d, t] - C.P_DC_MINUS * self.pminus[d, t]) * C.DT
                obj += C.SLA_PENALTY_INT * self.wd_int[d, t]
                obj += C.SLA_PENALTY_BAT * self.wd_bat[d, t]
        for (d, dd, t), var in self.nu.items():
            if d != dd:
                obj += C.C_MIG_INT * var
        for (d, dd, t, tau), var in self.q.items():
            if d != dd:
                obj += C.C_MIG_BAT * var
        if self.case.carbon:
            for m in self.members:
                for t in range(T):
                    obj += C.W_CARBON * (C.CER_PRICE * self.BC[m, t]
                                         + C.TGC_PRICE * self.BT[m, t])
        self.mdl.setObjective(obj, GRB.MINIMIZE)

        # ---- uncertainty (Eq. (23)-(36)) -----------------------------------
        self.theta = {}
        self.svar = {}
        self.drcc_lhs = {}
        if self.uncertainty in ("drcc", "sp"):
            self._add_drcc()
        self.mdl.update()

    # -- DRCC ---------------------------------------------------------------
    def _sample_std(self, key, idx, t):
        v = float(self.std[key][idx, t])
        return max(v, 0.0)

    def _add_drcc(self):
        T = C.HORIZON
        rho = 0.0 if self.uncertainty == "sp" else self.rho
        pairs = self.active_pairs
        if pairs is None:
            pairs = self.all_pairs()
        self.used_pairs = sorted(pairs)
        n_mg = len(C.MGS)

        for (kind, idx, t) in self.used_pairs:
            N = C.N_TRAIN
            eps = C.EPS_BAL if kind == "bal" else C.EPS_SLA
            if kind == "bal":
                m = idx
                dc_of_mg = [d for d, dc in enumerate(C.DCS) if dc.mg == m]
                a = gp.quicksum(self.PDC[d, t] for d in dc_of_mg) - (
                    self.Pg[m, t] + self.Pdis[m, t] + self.Pbuy[m, t] + self.Pin[m, t]
                    - self.Pch[m, t] - self.Psell[m, t] - self.Pout[m, t]) - self.res_bal[m, t]
                center = float(self.nom["load"][m, t] - self.nom["ren"][m, t])
                b = {("load", m): 1.0, ("ren", m): -1.0}
            else:
                d = idx
                dests = self._dests(d)
                a = -gp.quicksum(self.nu[d, dd, t] for dd in dests) - self.res[d, t]
                center = float(self.nom["lam_int"][d, t])
                b = {("lam_int", d): 1.0}

            # standardised coefficient vector b' = b .* sigma ; infinity norm
            b_eff = {}
            for (key, j), coef in b.items():
                b_eff[(key, j)] = coef * self._sample_std(key, j, t)
            ninf = max((abs(v) for v in b_eff.values()), default=0.0)

            theta = self._add(-GRB.INFINITY, GRB.INFINITY, f"theta[{kind},{idx},{t}]")
            svars = [self._add(0.0, GRB.INFINITY, f"s[{kind},{idx},{t},{n}]")
                     for n in range(N)]
            self.theta[kind, idx, t] = theta
            self.svar[kind, idx, t] = svars

            # Eq. (32)/(34)/(36): a' + theta + sum(s)/(eps*N) + rho*ninf/eps <= 0
            self.mdl.addConstr(
                a + center + theta
                + gp.quicksum(svars) / (eps * N)
                + rho * ninf / eps <= 0,
                name=f"drcc[{kind},{idx},{t}]")

            # sample excess constraints: b'^T xi_hat_n - theta <= s_n
            for n in range(N):
                z = 0.0
                if kind == "bal":
                    m = idx
                    z = (float((self.ds["load_train"][n, m, t] - self.nom["load"][m, t])
                               / max(self.std["load"][m, t], 1e-12))
                         * b_eff[("load", m)])
                    z += (float((self.ds["ren_train"][n, m, t] - self.nom["ren"][m, t])
                                / max(self.std["ren"][m, t], 1e-12))
                          * b_eff[("ren", m)])
                else:
                    d = idx
                    z = float((self.ds["arr_int_train"][n, d, t] - self.nom["lam_int"][d, t])
                              / max(self.std["lam_int"][d, t], 1e-12)) * b_eff[("lam_int", d)]
                self.mdl.addConstr(z - theta <= svars[n],
                                   name=f"drcc_s[{kind},{idx},{t},{n}]")

    def all_pairs(self) -> list[tuple]:
        pairs = []
        for m in self.members:
            for t in range(C.HORIZON):
                pairs.append(("bal", m, t))
        for d, dc in enumerate(C.DCS):
            if dc.mg not in self.members:
                continue
            for t in range(C.HORIZON):
                pairs.append(("sla", d, t))
        return pairs

    # -- solve --------------------------------------------------------------
    def solve(self, time_limit: float | None = None, warm: bool = False) -> Solution:
        if time_limit is not None:
            self.mdl.Params.TimeLimit = time_limit
        self.mdl.optimize()
        status = self.mdl.Status
        if status not in (GRB.OPTIMAL, GRB.SUBOPTIMAL, GRB.TIME_LIMIT) or self.mdl.SolCount == 0:
            raise RuntimeError(f"model infeasible or unsolved (status={status})")
        return self.extract()

    # -- extraction ---------------------------------------------------------
    def extract(self) -> Solution:
        T, n_mg, n_dc = C.HORIZON, len(C.MGS), len(C.DCS)
        arr: dict[str, np.ndarray] = {}
        for name, store in (("Pgen", self.Pg), ("Pren", self.Pren), ("Pdis", self.Pdis),
                            ("Pch", self.Pch), ("Pbuy", self.Pbuy), ("Psell", self.Psell),
                            ("Pin", self.Pin), ("Pout", self.Pout), ("SOC", self.SOC)):
            arr[name] = np.array([[store[m, t].X if (m, t) in store else 0.0
                                   for t in range(T)] for m in range(n_mg)])
        if self.case.carbon:
            arr["B_CER"] = np.array([[self.BC[m, t].X if (m, t) in self.BC else 0.0
                                      for t in range(T)] for m in range(n_mg)])
            arr["B_TGC"] = np.array([[self.BT[m, t].X if (m, t) in self.BT else 0.0
                                      for t in range(T)] for m in range(n_mg)])
        else:
            arr["B_CER"] = np.zeros((n_mg, T))
            arr["B_TGC"] = np.zeros((n_mg, T))
        if self.res_bal:
            arr["res_bal"] = np.array([[self.res_bal[m, t].X if (m, t) in self.res_bal else 0.0
                                        for t in range(T)] for m in range(n_mg)])
        else:
            arr["res_bal"] = np.zeros((n_mg, T))
        for key, store in (("P_DC", self.PDC), ("Wproc", self.Wproc),
                           ("p_dc_plus", self.pplus), ("p_dc_minus", self.pminus),
                           ("wdrop_int", self.wd_int), ("wdrop_bat", self.wd_bat),
                           ("reserve", self.res)):
            arr[key] = np.array([[store[d, t].X if (d, t) in store else 0.0
                                  for t in range(T)] for d in range(n_dc)])
        arr["lam_int"] = self.nom["lam_int"].copy()
        arr["lam_bat"] = self.nom["lam_bat"].copy()
        arr["ren_nom"] = self.nom["ren"].copy()

        nu = np.zeros((n_dc, n_dc, T))
        for (d, dd, t), var in self.nu.items():
            nu[d, dd, t] = var.X
        arr["nu"] = nu
        q = {}
        for (d, dd, t, tau), var in self.q.items():
            q[(d, dd, t, tau)] = var.X
        arr["q"] = q

        costs, metrics = _costs_from_arrays(self.case, arr, self.servers)
        prices = np.zeros((n_mg, T))
        for m in self.members:
            for t in range(T):
                con = self.mdl.getConstrByName(f"bal[{m},{t}]")
                prices[m, t] = con.Pi if con is not None else 0.0
        exchange = np.zeros(T)
        for t in range(T):
            con = self.mdl.getConstrByName(f"mutual[{t}]")
            exchange[t] = con.Pi if con is not None else 0.0
        return Solution(
            case=self.case, objective=float(self.mdl.ObjVal), status=int(self.mdl.Status),
            arrays=arr, costs=costs, metrics=metrics,
            solve_time=float(getattr(self.mdl, "Runtime", 0.0)),
            active_pairs=self.active_pairs, prices=prices, exchange=exchange,
        )


# ---------------------------------------------------------------------------
# screening  (Eq. (37)-(38))
# ---------------------------------------------------------------------------
def screening_pairs(case: C.CaseSpec, servers, dataset, quotas, rho: float,
                    delta: float = C.SCREEN_DELTA, verbose: bool = False,
                    members: Iterable[int] | None = None) -> set:
    """Reference-solution screening + validation loop of Section 4.3.

    1. solve the deterministic counterpart to obtain Xi^(0);
    2. activate every pair whose screening indicator exceeds -delta;
    3. solve the reduced DRCC problem and re-test all omitted pairs, adding any
       pair that fails, until no pair is activated.
    """
    det_case = type(case)(case.idx, case.label, case.carbon, case.spatial, case.temporal,
                          "det", case.provisioning)
    base = FastModel(det_case, servers, dataset, quotas, rho=rho, members=members)
    sol0 = base.solve()
    active = _screen_from_solution(case, sol0, dataset, rho, delta)
    while True:
        model = FastModel(case, servers, dataset, quotas, rho=rho, active_pairs=active,
                          uncertainty="drcc", members=members)
        sol = model.solve()
        more = _screen_from_solution(case, sol, dataset, rho, delta, only_omitted=active)
        new = more - active
        if verbose:
            print(f"  screening: |active|={len(active)} -> +{len(new)}")
        if not new:
            return active
        active |= new


def _screen_from_solution(case, sol: Solution, dataset, rho, delta,
                          only_omitted: set | None = None) -> set:
    """Evaluate Eq. (37) for every pair at a given solution."""
    T = C.HORIZON
    arr = sol.arrays
    active = set()
    for m in range(len(C.MGS)):
        for t in range(T):
            if only_omitted is not None and ("bal", m, t) in only_omitted:
                continue
            a = sum(arr["P_DC"][d, t] for d, dc in enumerate(C.DCS) if dc.mg == m)
            a -= (arr["Pgen"][m, t] + arr["Pdis"][m, t] + arr["Pbuy"][m, t]
                  + arr["Pin"][m, t] - arr["Pch"][m, t] - arr["Psell"][m, t]
                  - arr["Pout"][m, t])
            if "res_bal" in arr:
                a -= arr["res_bal"][m, t]
            sig = max(dataset["load_std"][m, t], dataset["ren_std"][m, t])
            zeta = max(
                a + dataset["load_train"][n, m, t] - dataset["ren_train"][n, m, t]
                for n in range(C.N_TRAIN)) + rho * sig / C.EPS_BAL
            if zeta > -delta:
                active.add(("bal", m, t))
    for d in range(len(C.DCS)):
        for t in range(T):
            if only_omitted is not None and ("sla", d, t) in only_omitted:
                continue
            a = -arr["nu"][d, :, t].sum() - arr["reserve"][d, t]
            sig = dataset["arr_int_std"][d, t]
            zeta = max(a + dataset["arr_int_train"][n, d, t]
                       for n in range(C.N_TRAIN)) + rho * sig / C.EPS_SLA
            if zeta > -delta:
                active.add(("sla", d, t))
    return active


# ---------------------------------------------------------------------------
# out-of-sample reliability  (Fig. 12 / Fig. 14)
# ---------------------------------------------------------------------------
def out_of_sample(sol: Solution, dataset, n_samples: int | None = None,
                  servers: dict | None = None) -> dict:
    """Violation probabilities and realised SLA penalties on fresh scenarios.

    * power balance: Eq. (26) evaluated with the realised load / renewable;
    * interactive SLA: Eq. (27) with the service reservation of the plan;
    * batch SLA: realised batch arrivals not covered by the planned batch
      processing commitments (Eq. (7) planning quantities);
    * realised SLA penalty: pi * unserved workload, averaged over the test set.
    """
    T = C.HORIZON
    n = C.N_TEST if n_samples is None else n_samples
    arr = sol.arrays
    bal_viol = np.zeros(n)
    sla_viol = np.zeros(n)
    joint_hits = 0
    bal_max = np.zeros(n)
    unserved_int = np.zeros(n)
    unserved_bat = np.zeros(n)

    planned_bat = np.zeros((len(C.DCS), T))
    for (d, dd, t, tau), val in arr["q"].items():
        planned_bat[d, t] += val

    for k in range(n):
        v_bal = 0
        v_sla = 0
        for t in range(T):
            period_hit = False
            for m in range(len(C.MGS)):
                lhs = (dataset["load_test"][k, m, t] - dataset["ren_test"][k, m, t])
                lhs += sum(arr["P_DC"][d, t] for d, dc in enumerate(C.DCS) if dc.mg == m)
                lhs -= (arr["Pgen"][m, t] + arr["Pdis"][m, t] + arr["Pbuy"][m, t]
                        + arr["Pin"][m, t] - arr["Pch"][m, t] - arr["Psell"][m, t]
                        - arr["Pout"][m, t])
                if "res_bal" in arr:
                    lhs -= arr["res_bal"][m, t]
                if lhs > 1e-6:
                    v_bal += 1
                    period_hit = True
                    bal_max[k] = max(bal_max[k], lhs)
            for d in range(len(C.DCS)):
                if servers is not None:
                    cap = 3600.0 * C.DT * C.SERVER_MU * float(servers[d][t])
                    served = min(arr["nu"][d, :, t].sum() + arr["reserve"][d, t], cap)
                else:
                    served = arr["nu"][d, :, t].sum() + arr["reserve"][d, t]
                lhs = dataset["arr_int_test"][k, d, t] - served
                if lhs > 1e-6:
                    v_sla += 1
                    period_hit = True
                    unserved_int[k] += lhs
                lhs_b = dataset["arr_bat_test"][k, d, t] - planned_bat[d, t]
                if lhs_b > 1e-6:
                    unserved_bat[k] += lhs_b
            joint_hits += 1 if period_hit else 0
        bal_viol[k] = v_bal
        sla_viol[k] = v_sla
    total_bal = n * len(C.MGS) * T
    total_sla = n * len(C.DCS) * T
    pen_int = float(C.SLA_PENALTY_INT * unserved_int.mean())
    pen_bat = float(C.SLA_PENALTY_BAT * unserved_bat.mean())
    return dict(
        p_bal=float(bal_viol.sum() / total_bal),
        p_sla=float(sla_viol.sum() / total_sla),
        p_joint=float(joint_hits / (n * T)),
        max_bal_violation=float(bal_max.max()),
        unserved_int_mreq=float(unserved_int.mean() / 1e6),
        unserved_bat_mreq=float(unserved_bat.mean() / 1e6),
        sla_penalty_int=pen_int,
        sla_penalty_bat=pen_bat,
        sla_penalty=pen_int + pen_bat,
        n_test=n,
    )
