"""Proximal adaptive ADMM for the distributed fast-timescale problem.

Implements Section 6.1-6.3 of Song et al. (2026):

* local microgrid subproblems Eq. (58)-(62) with the finite-dimensional
  DR-CVaR constraints held locally;
* consensus form Eq. (64): boundary vector u_m(Xi_m) = v_m with
  v in the consensus set C enforcing mutual-support balance and cross-MG
  workload consistency;
* proximal adaptive ADMM updates Eq. (65)-(71) (scaled-dual form) with the
  residual-balancing penalty rule Eq. (70);
* converged mutual-support dual components as risk-aware price signals.

The consensus set is a Cartesian product: for every period t the mutual-support
injections sum to zero, and for every cross-microgrid workload assignment the
source-side and destination-side local representations must coincide.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import scipy.sparse as sp

try:
    import gurobipy as gp
    from gurobipy import GRB
    HAVE_GUROBI = True
except Exception:  # pragma: no cover
    gp = None
    GRB = None
    HAVE_GUROBI = False

from . import config as C
from .model import (Solution, _batch_terms, allowed_destinations,
                    effective_delay_windows, fixed_servers, _costs_from_arrays)

# residual normalisation so that power (MW) and workload (requests) can be
# combined in the same L2 residuals
SCALE_U = 1.0
SCALE_NU = 1.0e6
SCALE_Q = 1.0e6


@dataclass
class ConsensusVar:
    group: tuple
    var: object
    index: int
    scale: float = 1.0


class LocalModel:
    """One microgrid subproblem of the decomposed problem."""

    def __init__(self, m: int, case: C.CaseSpec, servers: dict, ds: dict,
                 quotas: np.ndarray, active_pairs: set, rho: float,
                 eta: float, beta: float | None = None, name: str = "local"):
        if not HAVE_GUROBI:
            raise RuntimeError("gurobipy is not available")
        self.m = m
        self.case = case
        self.servers = servers
        self.ds = ds
        self.quotas = quotas
        self.rho = rho
        self.eta = eta
        self.beta0 = C.ADMM_BETA0 if beta is None else beta
        self._gen_quad = []
        self.W = effective_delay_windows(case.spatial, case.temporal)
        self.nom = dict(
            load=ds["load_nom"], ren=ds["ren_nom"],
            lam_int=ds["arr_int_nom"], lam_bat=ds["arr_bat_nom"],
        )
        self.std = dict(
            load=ds["load_std"], ren=ds["ren_std"],
            lam_int=ds["arr_int_std"], lam_bat=ds["arr_bat_std"],
        )
        self.active_pairs = sorted(active_pairs)
        self.mdl = gp.Model(name)
        for k, v in C.GUROBI_PARAMS.items():
            try:
                setattr(self.mdl.Params, k, v)
            except Exception:
                pass
        self.mdl.Params.OutputFlag = 0
        self.consensus: list[ConsensusVar] = []
        self._build()

    # ------------------------------------------------------------------
    def _add(self, lb, ub, name):
        return self.mdl.addVar(lb=lb, ub=ub, name=name)

    def _own_dcs(self):
        return [d for d, dc in enumerate(C.DCS) if dc.mg == self.m]

    # ------------------------------------------------------------------
    def _build(self):
        T = C.HORIZON
        m = self.m
        mg = C.MGS[m]
        dc_list = self._own_dcs()
        self.dc_list = dc_list

        # ---- microgrid variables ---------------------------------------
        self.Pg, self.Pren, self.Pdis, self.Pch = {}, {}, {}, {}
        self.Pbuy, self.Psell, self.Pin, self.Pout = {}, {}, {}, {}
        self.SOC, self.BC, self.BT = {}, {}, {}
        self.rbal, self.u = {}, {}
        for t in range(T):
            self.Pg[t] = self._add(0.0, mg.pgen_max, f"Pg[{m},{t}]")
            self.Pren[t] = self._add(0.0, float(self.nom["ren"][m, t]), f"Pr[{m},{t}]")
            self.Pdis[t] = self._add(0.0, mg.pdis_max, f"Pdis[{m},{t}]")
            self.Pch[t] = self._add(0.0, mg.pch_max, f"Pch[{m},{t}]")
            self.Pbuy[t] = self._add(0.0, mg.pbw_max, f"Pbuy[{m},{t}]")
            self.Psell[t] = self._add(0.0, mg.psl_max, f"Psell[{m},{t}]")
            self.Pin[t] = self._add(0.0, mg.pex_max, f"Pin[{m},{t}]")
            self.Pout[t] = self._add(0.0, mg.pex_max, f"Pout[{m},{t}]")
            self.SOC[t] = self._add(0.1, 0.9, f"SOC[{m},{t}]")
            self.rbal[t] = self._add(0.0, GRB.INFINITY, f"rb[{m},{t}]")
            self.u[t] = self._add(-GRB.INFINITY, GRB.INFINITY, f"u[{m},{t}]")
            if self.case.carbon:
                self.BC[t] = self._add(0.0, GRB.INFINITY, f"BC[{m},{t}]")
                self.BT[t] = self._add(0.0, GRB.INFINITY, f"BT[{m},{t}]")

        # u_m,t = Pout - Pin   (Eq. 63)
        for t in range(T):
            self.mdl.addConstr(self.u[t] == self.Pout[t] - self.Pin[t], name=f"u[{m},{t}]")

        # ---- DC variables ----------------------------------------------
        self.nu = {}          # local assignments, both ends inside the microgrid
        self.nu_out = {}      # source-side copy of a cross-MG assignment
        self.nu_in = {}       # destination-side copy of a cross-MG assignment
        self.q, self.q_out, self.q_in = {}, {}, {}
        self.wd_int, self.wd_bat, self.Wproc = {}, {}, {}
        self.PDC, self.pplus, self.pminus, self.res = {}, {}, {}, {}

        for d in dc_list:
            dests = allowed_destinations(d, self.case.spatial)
            for t in range(T):
                for dd in dests:
                    if C.DCS[dd].mg == m:
                        self.nu[d, dd, t] = self._add(0.0, GRB.INFINITY, f"nu[{d},{dd},{t}]")
                    else:
                        self.nu_out[d, dd, t] = self._add(0.0, GRB.INFINITY,
                                                          f"nuo[{d},{dd},{t}]")
                if self.case.temporal:
                    qkeys = list(_batch_terms(self.W, d))
                else:
                    qkeys = [(t, t)]
                for (t0, tau) in qkeys:
                    for dd in dests:
                        if C.DCS[dd].mg == m:
                            self.q[d, dd, t0, tau] = self._add(0.0, GRB.INFINITY,
                                                              f"q[{d},{dd},{t0},{tau}]")
                        else:
                            self.q_out[d, dd, t0, tau] = self._add(
                                0.0, GRB.INFINITY, f"qo[{d},{dd},{t0},{tau}]")
            # destination-side copies of assignments coming from other MGs
            for dd in range(len(C.DCS)):
                if dd in dc_list or C.DCS[dd].mg == m:
                    continue
                for t in range(T):
                    self.nu_in[dd, d, t] = self._add(0.0, GRB.INFINITY,
                                                     f"nui[{dd},{d},{t}]")
                for t0 in range(T):
                    for tau in range(t0, t0 + int(self.W[dd, t0]) + 1):
                        self.q_in[dd, d, t0, tau] = self._add(
                            0.0, GRB.INFINITY, f"qin[{dd},{d},{t0},{tau}]")

            for t in range(T):
                self.wd_int[d, t] = self._add(0.0, GRB.INFINITY, f"di[{d},{t}]")
                self.wd_bat[d, t] = self._add(0.0, GRB.INFINITY, f"db[{d},{t}]")
                self.Wproc[d, t] = self._add(0.0, GRB.INFINITY, f"Wp[{d},{t}]")
                self.PDC[d, t] = self._add(0.0, GRB.INFINITY, f"PDC[{d},{t}]")
                self.pplus[d, t] = self._add(0.0, GRB.INFINITY, f"pp[{d},{t}]")
                self.pminus[d, t] = self._add(0.0, GRB.INFINITY, f"pm[{d},{t}]")
                self.res[d, t] = self._add(0.0, GRB.INFINITY, f"res[{d},{t}]")

        # ---- constraints ------------------------------------------------
        self.mdl.addConstr(self.SOC[0] == mg.soc0, name=f"soc0[{m}]")
        for t in range(1, T):
            self.mdl.addConstr(
                self.SOC[t] * mg.eess == self.SOC[t - 1] * mg.eess
                + C.DT * (mg.eta_ch * self.Pch[t] - self.Pdis[t] / mg.eta_dis),
                name=f"soc[{m},{t}]")
        for t in range(T):
            self.mdl.addConstr(
                self.Pg[t] + self.Pren[t] + self.Pdis[t] + self.Pbuy[t] + self.Pin[t]
                == float(self.nom["load"][m, t]) + self.Pch[t] + self.Psell[t]
                + self.Pout[t] + gp.quicksum(self.PDC[d, t] for d in dc_list),
                name=f"bal[{m},{t}]")
            if self.case.carbon:
                pass
        if self.case.carbon:
            emis = gp.quicksum(
                (C.GRID_EF[t] * self.Pbuy[t] + mg.ef_gen * self.Pg[t]) * C.DT
                for t in range(T))
            self.mdl.addConstr(
                emis <= float(self.quotas[m])
                + gp.quicksum(self.BC[t] for t in range(T))
                + C.GAMMA_TGC * gp.quicksum(self.BT[t] for t in range(T)),
                name=f"carbon[{m}]")
        for t in range(T):
            if self.case.carbon:
                pass

        # ---- DC constraints --------------------------------------------
        for d in dc_list:
            dc = C.DCS[d]
            dests = allowed_destinations(d, self.case.spatial)
            for t in range(T):
                out_terms = [self.nu[d, dd, t] for dd in dests if C.DCS[dd].mg == m]
                out_terms += [self.nu_out[d, dd, t] for dd in dests if C.DCS[dd].mg != m]
                self.mdl.addConstr(
                    float(self.nom["lam_int"][d, t]) == gp.quicksum(out_terms) + self.wd_int[d, t],
                    name=f"cons_int[{d},{t}]")
                bt_terms = []
                for dd in dests:
                    for tau in range(t, t + int(self.W[d, t]) + 1):
                        if C.DCS[dd].mg == m:
                            bt_terms.append(self.q[d, dd, t, tau])
                        else:
                            bt_terms.append(self.q_out[d, dd, t, tau])
                self.mdl.addConstr(
                    float(self.nom["lam_bat"][d, t]) == gp.quicksum(bt_terms) + self.wd_bat[d, t],
                    name=f"cons_bat[{d},{t}]")

                in_nu = gp.quicksum(self.nu[dd, d, t] for dd in dests if C.DCS[dd].mg == m)
                in_nu += gp.quicksum(self.nu_in[dd, d, t] for dd in dests
                                     if C.DCS[dd].mg != m)
                in_q_terms = []
                for dd in dests:
                    for tau in range(max(0, t - C.BATCH_MAX_DELAY), t + 1):
                        if (dd, d, tau, t) in self.q:
                            in_q_terms.append(self.q[dd, d, tau, t])
                        elif (dd, d, tau, t) in self.q_in:
                            in_q_terms.append(self.q_in[dd, d, tau, t])
                self.mdl.addConstr(self.Wproc[d, t] == in_nu + gp.quicksum(in_q_terms),
                                   name=f"wproc[{d},{t}]")
                self.mdl.addConstr(
                    self.Wproc[d, t]
                    <= 3600.0 * C.DT * C.SERVER_MU * float(self.servers[d][t]),
                    name=f"cap[{d},{t}]")
                self.mdl.addConstr(
                    self.PDC[d, t] == dc.pue * (
                        C.SERVER_P_IDLE * float(self.servers[d][t])
                        + C.SERVER_P_PEAK / (3600.0 * C.DT * C.SERVER_MU) * self.Wproc[d, t]),
                    name=f"pdc[{d},{t}]")
                self.mdl.addConstr(
                    self.pplus[d, t] - self.pminus[d, t] == dc.pue * (
                        C.SERVER_P_PEAK / (3600.0 * C.DT * C.SERVER_MU))
                    * (float(self.nom["lam_int"][d, t]) + float(self.nom["lam_bat"][d, t])
                       - self.Wproc[d, t]),
                    name=f"pdev[{d},{t}]")
                if self.case.spatial:
                    for dd in dests:
                        if dd == d:
                            continue
                        vol = C.INTERACTIVE_DATA_MB * self._out_nu(d, dd, t) / 1000.0
                        for tau in range(t, t + int(self.W[d, t]) + 1):
                            vol += C.BATCH_DATA_MB * self._out_q(d, dd, t, tau) / 1000.0
                        self.mdl.addConstr(vol <= C.WAN_CAP_GBH[d, dd] * C.DT,
                                           name=f"wan[{d},{dd},{t}]")

        # ---- DR-CVaR constraints (local pairs) --------------------------
        self._add_drcc(dc_list)

        # ---- objective --------------------------------------------------
        obj = 0.0
        for t in range(T):
            obj += (C.BUY_PRICE[t] * self.Pbuy[t] - C.SELL_PRICE[t] * self.Psell[t]) * C.DT
            obj += (mg.gen_b * self.Pg[t] + mg.gen_c) * C.DT
            self._gen_quad.append((self.Pg[t], mg.gen_a * C.DT))
            obj += mg.c_deg * (self.Pch[t] + self.Pdis[t]) * C.DT
            obj += C.RESERVE_PRICE * self.rbal[t] * C.DT
            if self.case.carbon:
                obj += C.W_CARBON * (C.CER_PRICE * self.BC[t] + C.TGC_PRICE * self.BT[t])
        for d in dc_list:
            for t in range(T):
                obj += (C.P_DC_PLUS * self.pplus[d, t] - C.P_DC_MINUS * self.pminus[d, t]) * C.DT
                obj += C.SLA_PENALTY_INT * self.wd_int[d, t]
                obj += C.SLA_PENALTY_BAT * self.wd_bat[d, t]
        for (d, dd, t), var in self.nu_out.items():
            obj += C.C_MIG_INT * var
        for (d, dd, t0, tau), var in self.q_out.items():
            obj += C.C_MIG_BAT * var
        self.mdl.setObjective(obj, GRB.MINIMIZE)

        # ---- consensus variables ----------------------------------------
        self.consensus = []
        for t in range(T):
            self.consensus.append(ConsensusVar(("u", t), self.u[t], t, SCALE_U))
        for (d, dd, t), var in self.nu_out.items():
            self.consensus.append(ConsensusVar(("nu", d, dd, t), var, t, SCALE_NU))
        for (d, dd, t0, tau), var in self.q_out.items():
            self.consensus.append(ConsensusVar(("q", d, dd, t0, tau), var, tau, SCALE_Q))

        self._lin_obj = obj
        self.mdl.update()
        self._apply_beta(self.beta0)
        self._make_index()

    # ------------------------------------------------------------------
    def _apply_beta(self, beta: float):
        """(Re)build the quadratic objective for the current ADMM penalty.

        Gurobi's Python API has no direct Q-objective setter in this version,
        so the quadratic part (generation cost + augmented-Lagrangian penalty +
        proximal term) is attached once through ``setObjective``; only the
        linear coefficients are refreshed at every ADMM iteration.
        """
        q = gp.QuadExpr(self._lin_obj)
        for var, coeff in self._gen_quad:
            q += coeff * var * var
        for cv in self.consensus:
            q += 0.5 * beta / (cv.scale ** 2) * cv.var * cv.var
        if self.eta:
            for var in self.mdl.getVars():
                q += 0.5 * self.eta * var * var
        self.mdl.setObjective(q, GRB.MINIMIZE)
        self.mdl.update()
        self.beta_current = beta

    # ------------------------------------------------------------------
    def _out_nu(self, d, dd, t):
        return self.nu_out[d, dd, t] if (d, dd, t) in self.nu_out else self.nu[d, dd, t]

    def _out_q(self, d, dd, t0, tau):
        return self.q_out[d, dd, t0, tau] if (d, dd, t0, tau) in self.q_out \
            else self.q[d, dd, t0, tau]

    # ------------------------------------------------------------------
    def _add_drcc(self, dc_list):
        T = C.HORIZON
        rho = 0.0 if self.case.uncertainty == "sp" else self.rho
        self.theta, self.svar = {}, {}

        def std(key, idx, t):
            return max(float(self.std[key][idx, t]), 0.0)

        for (kind, idx, t) in self.active_pairs:
            if kind == "bal" and idx != self.m:
                continue
            if kind == "sla" and idx not in dc_list:
                continue
            N = C.N_TRAIN
            eps = C.EPS_BAL if kind == "bal" else C.EPS_SLA
            if kind == "bal":
                a = gp.quicksum(self.PDC[d, t] for d in dc_list) - (
                    self.Pg[t] + self.Pdis[t] + self.Pbuy[t] + self.Pin[t]
                    - self.Pch[t] - self.Psell[t] - self.Pout[t]) - self.rbal[t]
                center = float(self.nom["load"][self.m, t] - self.nom["ren"][self.m, t])
                ninf = max(std("load", self.m, t), std("ren", self.m, t))
                b_eff = {("load", self.m): std("load", self.m, t),
                         ("ren", self.m): -std("ren", self.m, t)}
            else:
                d = idx
                dests = allowed_destinations(d, self.case.spatial)
                a = -gp.quicksum(self._out_nu(d, dd, t) for dd in dests) - self.res[d, t]
                center = float(self.nom["lam_int"][d, t])
                ninf = std("lam_int", d, t)
                b_eff = {("lam_int", d): std("lam_int", d, t)}

            theta = self._add(-GRB.INFINITY, GRB.INFINITY, f"th[{kind},{idx},{t}]")
            svars = [self._add(0.0, GRB.INFINITY, f"s[{kind},{idx},{t},{n}]")
                     for n in range(N)]
            self.theta[kind, idx, t] = theta
            self.svar[kind, idx, t] = svars
            self.mdl.addConstr(
                a + center + theta + gp.quicksum(svars) / (eps * N)
                + rho * ninf / eps <= 0, name=f"drcc[{kind},{idx},{t}]")
            for n in range(N):
                if kind == "bal":
                    z = (float((self.ds["load_train"][n, self.m, t] - self.nom["load"][self.m, t])
                               / max(self.std["load"][self.m, t], 1e-12)) * b_eff[("load", self.m)])
                    z += (float((self.ds["ren_train"][n, self.m, t] - self.nom["ren"][self.m, t])
                                / max(self.std["ren"][self.m, t], 1e-12)) * b_eff[("ren", self.m)])
                else:
                    d = idx
                    z = float((self.ds["arr_int_train"][n, d, t] - self.nom["lam_int"][d, t])
                              / max(self.std["lam_int"][d, t], 1e-12)) * b_eff[("lam_int", d)]
                self.mdl.addConstr(z - theta <= svars[n], name=f"drs[{kind},{idx},{t},{n}]")

    # ------------------------------------------------------------------
    def _make_index(self):
        self.var_list = self.mdl.getVars()
        self.base_obj = np.array([v.Obj for v in self.var_list])
        pos = {v: i for i, v in enumerate(self.var_list)}
        self.pos = pos
        self.u_pos = np.array([pos[self.u[t]] for t in range(C.HORIZON)])
        self.cons_pos = np.array([pos[cv.var] for cv in self.consensus])

    # ------------------------------------------------------------------
    def solve_step(self, v_vals: dict, lam_vals: dict, x_prev: np.ndarray):
        obj = self.base_obj.copy()
        for cv in self.consensus:
            i = self.pos[cv.var]
            g = cv.group
            obj[i] -= self.beta_current / cv.scale * (v_vals[g] - lam_vals[g])
        eta = self.eta
        if eta:
            obj -= eta * x_prev
        self.mdl.setAttr("Obj", self.var_list, obj.tolist())
        self.mdl.optimize()
        if self.mdl.SolCount == 0:
            raise RuntimeError(f"local problem {self.m} infeasible (status={self.mdl.Status})")
        x = np.array([v.X for v in self.var_list])
        u_vals = {("u", t): self.u[t].X / SCALE_U for t in range(C.HORIZON)}
        for cv in self.consensus:
            if cv.group[0] != "u":
                u_vals[cv.group] = cv.var.X / cv.scale
        return x, u_vals, float(self.mdl.ObjVal)

    # ------------------------------------------------------------------
    def extract_local(self):
        T = C.HORIZON
        m = self.m
        out = {
            "Pgen": [self.Pg[t].X for t in range(T)],
            "Pren": [self.Pren[t].X for t in range(T)],
            "Pdis": [self.Pdis[t].X for t in range(T)],
            "Pch": [self.Pch[t].X for t in range(T)],
            "Pbuy": [self.Pbuy[t].X for t in range(T)],
            "Psell": [self.Psell[t].X for t in range(T)],
            "Pin": [self.Pin[t].X for t in range(T)],
            "Pout": [self.Pout[t].X for t in range(T)],
            "SOC": [self.SOC[t].X for t in range(T)],
            "BC": [self.BC[t].X if self.BC else 0.0 for t in range(T)],
            "BT": [self.BT[t].X if self.BT else 0.0 for t in range(T)],
        }
        for d in self.dc_list:
            out[d] = dict(
                PDC=[self.PDC[d, t].X for t in range(T)],
                Wproc=[self.Wproc[d, t].X for t in range(T)],
                pplus=[self.pplus[d, t].X for t in range(T)],
                pminus=[self.pminus[d, t].X for t in range(T)],
                wd_int=[self.wd_int[d, t].X for t in range(T)],
                wd_bat=[self.wd_bat[d, t].X for t in range(T)],
                res=[self.res[d, t].X for t in range(T)],
            )
        nu_out = {k: v.X for k, v in self.nu_out.items()}
        nu_in = {k: v.X for k, v in self.nu_in.items()}
        q_out = {k: v.X for k, v in self.q_out.items()}
        q_in = {k: v.X for k, v in self.q_in.items()}
        return out, nu_out, nu_in, q_out, q_in


# ---------------------------------------------------------------------------
# consensus projection and ADMM driver
# ---------------------------------------------------------------------------
def _project(groups, z_vals: dict) -> dict:
    """Euclidean projection of z onto the consensus set C (Eq. 67).

    Keys of ``z_vals``/the result are ``(group, microgrid)``.  For the
    mutual-support group ("u", t) the projection removes the cross-microgrid
    mean; for a workload group the copies of the two local representations are
    replaced by their mean.
    """
    out = {}
    for t in range(C.HORIZON):
        vals = [z_vals[(("u", t), m)] for m in range(len(C.MGS))]
        mean = sum(vals) / len(vals)
        for m in range(len(C.MGS)):
            out[(("u", t), m)] = vals[m] - mean
    for g in groups:
        if g[0] == "u":
            continue
        keys = [(g, m) for m in range(len(C.MGS)) if (g, m) in z_vals]
        mean = sum(z_vals[k] for k in keys) / len(keys)
        for k in keys:
            out[k] = mean
    return out


def solve_admm(case: C.CaseSpec, servers: dict, ds: dict, quotas: np.ndarray,
               active_pairs: set, rho: float, max_iter: int | None = None,
               tol_pri: float | None = None, tol_dual: float | None = None,
               beta0: float | None = None, verbose: bool = False,
               adapt: bool = True, relax: float = 1.0,
               warm: "Solution | None" = None) -> tuple[Solution, dict]:
    T, n_mg = C.HORIZON, len(C.MGS)
    max_iter = C.ADMM_MAX_ITER if max_iter is None else max_iter
    tol_pri = C.ADMM_TOL_PRI if tol_pri is None else tol_pri
    tol_dual = C.ADMM_TOL_DUAL if tol_dual is None else tol_dual
    beta = C.ADMM_BETA0 if beta0 is None else beta0

    locals_ = [LocalModel(m, case, servers, ds, quotas, active_pairs, rho,
                          eta=C.ADMM_ETA, beta=beta, name=f"local_m{m}")
               for m in range(n_mg)]

    groups = set()
    for loc in locals_:
        for cv in loc.consensus:
            groups.add(cv.group)
    scale = {"u": SCALE_U, "nu": SCALE_NU, "q": SCALE_Q}

    v = {}
    lam = {}
    for loc in locals_:
        for cv in loc.consensus:
            key = (cv.group, loc.m)
            v[key] = 0.0
            lam[key] = 0.0

    if warm is not None:
        # consensus warm start from a centralised solution (see docs/03_method.md).
        # For the mutual-support consensus the scaled dual is -price/beta: the
        # local derivative dJ/du equals the balance dual (price), so the
        # stationary penalty multiplier has the opposite sign.
        a = warm.arrays
        prices = warm.prices
        exchange = getattr(warm, "exchange", None)
        for loc in locals_:
            m = loc.m
            for cv in loc.consensus:
                g = cv.group
                key = (g, m)
                if g[0] == "u":
                    v[key] = (a["Pout"][m, cv.index] - a["Pin"][m, cv.index]) / cv.scale
                    # the consensus multiplier is the *exchange* price of the
                    # mutual-support balance (single value per period)
                    src = exchange if exchange is not None else None
                    if src is not None:
                        lam[key] = -float(src[cv.index]) / beta
                    elif prices is not None:
                        lam[key] = -float(prices[m, cv.index]) / beta
                elif g[0] == "nu":
                    _, d, dd, t = g
                    v[key] = float(a["nu"][d, dd, t]) / cv.scale
                else:
                    _, d, dd, t0, tau = g
                    v[key] = float(a["q"].get((d, dd, t0, tau), 0.0)) / cv.scale
    x_prev = [np.zeros(len(loc.var_list)) for loc in locals_]
    prev_v = None
    history = []
    converged = False
    rebuild = False
    for it in range(1, max_iter + 1):
        if rebuild:
            locals_ = [LocalModel(m, case, servers, ds, quotas, active_pairs, rho,
                                  eta=C.ADMM_ETA, beta=beta, name=f"local_m{m}")
                       for m in range(n_mg)]
            rebuild = False
        u_vals = {}
        objs = []
        for loc in locals_:
            v_loc = {cv.group: v[(cv.group, loc.m)] for cv in loc.consensus}
            lam_loc = {cv.group: lam[(cv.group, loc.m)] for cv in loc.consensus}
            x, u_loc, o = loc.solve_step(v_loc, lam_loc, x_prev[loc.m])
            x_prev[loc.m] = x
            objs.append(o)
            for cv in loc.consensus:
                u_vals[(cv.group, loc.m)] = u_loc[cv.group]

        # v-update: v = proj_C(alpha*u + (1-alpha)*v_old + lambda)
        z = {}
        for key, uv in u_vals.items():
            u_hat = relax * uv + (1.0 - relax) * v[key]
            z[key] = u_hat + lam[key]
        v_new = _project(groups, z)

        # dual update and normalised residuals (over-relaxed u_hat used in the
        # dual update as in standard ADMM with relaxation)
        r_pri_sq = 0.0
        for key, uv in u_vals.items():
            g = key[0]
            s = scale[g[0]]
            u_hat = relax * uv + (1.0 - relax) * v[key]
            d = u_hat - v_new[key]
            r_pri_sq += (d / s) ** 2
            lam[key] = lam[key] + d
        r_pri = float(np.sqrt(r_pri_sq))
        if prev_v is None:
            r_dual = float("inf")
        else:
            r_dual_sq = 0.0
            for key, vv in v_new.items():
                g = key[0]
                s = scale[g[0]]
                r_dual_sq += ((vv - v[key]) / s) ** 2
            r_dual = beta * float(np.sqrt(r_dual_sq))
        v = v_new
        prev_v = dict(v)
        history.append(dict(iter=it, r_pri=r_pri, r_dual=r_dual, beta=beta,
                            obj=sum(objs)))
        if verbose and (it % 25 == 0 or it == 1):
            print(f"    ADMM it {it:4d} r_pri={r_pri:.2e} r_dual={r_dual:.2e} beta={beta:.3g}")
        if r_pri <= tol_pri and r_dual <= tol_dual:
            converged = True
            break
        # Eq. (70) residual balancing; the penalty enters the quadratic objective,
        # so a changed beta calls for rebuilding the local models.
        changed = False
        if adapt:
            if r_pri > C.ADMM_MU_AD * r_dual:
                beta *= C.ADMM_TAU_INC
                changed = True
            elif r_dual > C.ADMM_MU_AD * r_pri:
                beta /= C.ADMM_TAU_DEC
                changed = True
        if changed:
            rebuild = True

    sol = _merge_solution(case, servers, locals_, ds)
    prices = np.zeros((n_mg, C.HORIZON))
    for m in range(n_mg):
        for t in range(C.HORIZON):
            prices[m, t] = abs(beta * lam[(("u", t), m)] / SCALE_U)
    sol.prices = prices
    info = dict(iterations=len(history), converged=converged, beta=beta,
                r_pri=history[-1]["r_pri"] if history else None,
                r_dual=history[-1]["r_dual"] if history else None,
                history=history, tolerance=dict(pri=tol_pri, dual=tol_dual))
    sol.metrics["admm"] = {k: info[k] for k in ("iterations", "converged", "beta",
                                                "r_pri", "r_dual")}
    return sol, info


def _merge_solution(case, servers, locals_, ds) -> Solution:
    T, n_mg, n_dc = C.HORIZON, len(C.MGS), len(C.DCS)
    arr = {k: np.zeros((n_mg, T)) for k in
           ("Pgen", "Pren", "Pdis", "Pch", "Pbuy", "Psell", "Pin", "Pout", "SOC",
            "B_CER", "B_TGC", "res_bal")}
    arr.update({k: np.zeros((n_dc, T)) for k in
                ("P_DC", "Wproc", "p_dc_plus", "p_dc_minus", "wdrop_int", "wdrop_bat",
                 "reserve")})
    nu = np.zeros((n_dc, n_dc, T))
    q = {}

    for loc in locals_:
        m = loc.m
        out, nu_out, nu_in, q_out, q_in = loc.extract_local()
        for key, dest in (("Pgen", "Pgen"), ("Pren", "Pren"), ("Pdis", "Pdis"),
                          ("Pch", "Pch"), ("Pbuy", "Pbuy"), ("Psell", "Psell"),
                          ("Pin", "Pin"), ("Pout", "Pout"), ("SOC", "SOC")):
            arr[dest][m, :] = out[key]
        arr["B_CER"][m, :] = out["BC"]
        arr["B_TGC"][m, :] = out["BT"]
        for d, dc_data in [(d, v) for d, v in out.items() if isinstance(d, int)]:
            arr["P_DC"][d, :] = dc_data["PDC"]
            arr["Wproc"][d, :] = dc_data["Wproc"]
            arr["p_dc_plus"][d, :] = dc_data["pplus"]
            arr["p_dc_minus"][d, :] = dc_data["pminus"]
            arr["wdrop_int"][d, :] = dc_data["wd_int"]
            arr["wdrop_bat"][d, :] = dc_data["wd_bat"]
            arr["reserve"][d, :] = dc_data["res"]
        # local (both-end inside) assignments
        for (d, dd, t), val in loc.nu.items():
            nu[d, dd, t] = val.X
        for (d, dd, t0, tau), val in loc.q.items():
            q[d, dd, t0, tau] = val.X
        # cross-MG copies: average the two local representations
        for (d, dd, t), val in nu_out.items():
            other = _find_other_local(locals_, dd)
            if other is None:
                continue
            v_dst = other.nu_in[(d, dd, t)].X
            nu[d, dd, t] = 0.5 * (val + v_dst)
        for (d, dd, t0, tau), val in q_out.items():
            other = _find_other_local(locals_, dd)
            if other is None:
                continue
            v_dst = other.q_in[(d, dd, t0, tau)].X
            q[d, dd, t0, tau] = 0.5 * (val + v_dst)

    arr["lam_int"] = ds["arr_int_nom"].copy()
    arr["lam_bat"] = ds["arr_bat_nom"].copy()
    arr["ren_nom"] = ds["ren_nom"].copy()
    arr["nu"] = nu
    arr["q"] = q
    costs, metrics = _costs_from_arrays(case, arr, servers)
    return Solution(case=case, objective=costs["objective"], status=2,
                    arrays=arr, costs=costs, metrics=metrics, solve_time=0.0,
                    active_pairs=None)


def _find_other_local(locals_, dest_dc):
    mg = C.DCS[dest_dc].mg
    for loc in locals_:
        if loc.m == mg:
            return loc
    return None
