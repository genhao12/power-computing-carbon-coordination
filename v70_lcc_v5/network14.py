# -*- coding: utf-8 -*-
"""IEEE 14-bus benchmark network: MATPOWER case14 data, AC power flow and DC helper models.

Data provenance
---------------
The bus / generator / branch / cost data below are copied from MATPOWER
``data/case14.m`` (IEEE 14 Bus Test Case, converted from the IEEE Common Data
Format ``ieee14cdf.txt`` on 2014-10-15 by ``cdf2matp`` rev. 2393; original
08/19/93 UW ARCHIVE, 100 MVA, 1962 W).  MATPOWER is BSD-3-Clause.

The standard case does not provide branch MVA ratings (rateA = 0).  Substitute
thermal ratings are therefore supplied by the caller (``config.py``); they are
explicitly labelled "substitute" in the parameter-source registry.

Standard solution used for validation (same MATPOWER file, Vm/Va/Pg/Qg columns):
  Vm  = [1.06, 1.045, 1.01, 1.019, 1.02, 1.07, 1.062, 1.09, 1.056,
         1.051, 1.057, 1.055, 1.05, 1.036]
  Va  = [0, -4.98, -12.72, -10.33, -8.78, -14.22, -13.37, -13.36, -14.94,
         -15.1, -14.79, -15.07, -15.16, -16.04]  (degrees)
  Pg  = [232.4, 40, 0, 0, 0]                    (MW)
  Qg  = [-16.9, 42.4, 23.4, 12.2, 17.4]         (MVAr)
"""
from __future__ import annotations

import numpy as np

BASE_MVA = 100.0

# columns: bus_i, type, Pd, Qd, Gs, Bs, area, Vm, Va, baseKV, zone, Vmax, Vmin
# type: 1 = PQ, 2 = PV, 3 = slack.  Vm/Va are the standard solved state.
BUS = np.array([
    [1, 3, 0.0, 0.0, 0.0, 0.0, 1, 1.06, 0.00, 0.0, 1, 1.06, 0.94],
    [2, 2, 21.7, 12.7, 0.0, 0.0, 1, 1.045, -4.98, 0.0, 1, 1.06, 0.94],
    [3, 2, 94.2, 19.0, 0.0, 0.0, 1, 1.01, -12.72, 0.0, 1, 1.06, 0.94],
    [4, 1, 47.8, -3.9, 0.0, 0.0, 1, 1.019, -10.33, 0.0, 1, 1.06, 0.94],
    [5, 1, 7.6, 1.6, 0.0, 0.0, 1, 1.02, -8.78, 0.0, 1, 1.06, 0.94],
    [6, 2, 11.2, 7.5, 0.0, 0.0, 1, 1.07, -14.22, 0.0, 1, 1.06, 0.94],
    [7, 1, 0.0, 0.0, 0.0, 0.0, 1, 1.062, -13.37, 0.0, 1, 1.06, 0.94],
    [8, 2, 0.0, 0.0, 0.0, 0.0, 1, 1.09, -13.36, 0.0, 1, 1.06, 0.94],
    [9, 1, 29.5, 16.6, 0.0, 19.0, 1, 1.056, -14.94, 0.0, 1, 1.06, 0.94],
    [10, 1, 9.0, 5.8, 0.0, 0.0, 1, 1.051, -15.10, 0.0, 1, 1.06, 0.94],
    [11, 1, 3.5, 1.8, 0.0, 0.0, 1, 1.057, -14.79, 0.0, 1, 1.06, 0.94],
    [12, 1, 6.1, 1.6, 0.0, 0.0, 1, 1.055, -15.07, 0.0, 1, 1.06, 0.94],
    [13, 1, 13.5, 5.8, 0.0, 0.0, 1, 1.05, -15.16, 0.0, 1, 1.06, 0.94],
    [14, 1, 14.9, 5.0, 0.0, 0.0, 1, 1.036, -16.04, 0.0, 1, 1.06, 0.94],
])

# columns: bus, Pg, Qg, Qmax, Qmin, Vg, mBase, status, Pmax, Pmin,
#          c2, c1, c0, ramp_up_MW_per_h (the last column is a model addition)
GEN = np.array([
    [1, 232.4, -16.9, 10.0, 0.0, 1.06, 100.0, 1, 332.4, 0.0, 0.0430292599, 20.0, 0.0, 120.0],
    [2, 40.0, 42.4, 50.0, -40.0, 1.045, 100.0, 1, 140.0, 0.0, 0.25, 20.0, 0.0, 80.0],
    [3, 0.0, 23.4, 40.0, 0.0, 1.01, 100.0, 1, 100.0, 0.0, 0.01, 40.0, 0.0, 60.0],
    [6, 0.0, 12.2, 24.0, -6.0, 1.07, 100.0, 1, 100.0, 0.0, 0.01, 40.0, 0.0, 60.0],
    [8, 0.0, 17.4, 24.0, -6.0, 1.09, 100.0, 1, 100.0, 0.0, 0.01, 40.0, 0.0, 60.0],
])

# columns: fbus, tbus, r, x, b, ratio (0 -> 1), status
BRANCH = np.array([
    [1, 2, 0.01938, 0.05917, 0.0528, 0.0, 1],
    [1, 5, 0.05403, 0.22304, 0.0492, 0.0, 1],
    [2, 3, 0.04699, 0.19797, 0.0438, 0.0, 1],
    [2, 4, 0.05811, 0.17632, 0.0340, 0.0, 1],
    [2, 5, 0.05695, 0.17388, 0.0346, 0.0, 1],
    [3, 4, 0.06701, 0.17103, 0.0128, 0.0, 1],
    [4, 5, 0.01335, 0.04211, 0.0000, 0.0, 1],
    [4, 7, 0.00000, 0.20912, 0.0000, 0.978, 1],
    [4, 9, 0.00000, 0.55618, 0.0000, 0.969, 1],
    [5, 6, 0.00000, 0.25202, 0.0000, 0.932, 1],
    [6, 11, 0.09498, 0.19890, 0.0000, 0.0, 1],
    [6, 12, 0.12291, 0.25581, 0.0000, 0.0, 1],
    [6, 13, 0.06615, 0.13027, 0.0000, 0.0, 1],
    [7, 8, 0.00000, 0.17615, 0.0000, 0.0, 1],
    [7, 9, 0.00000, 0.11001, 0.0000, 0.0, 1],
    [9, 10, 0.03181, 0.08450, 0.0000, 0.0, 1],
    [9, 14, 0.12711, 0.27038, 0.0000, 0.0, 1],
    [10, 11, 0.08205, 0.19207, 0.0000, 0.0, 1],
    [12, 13, 0.22092, 0.19988, 0.0000, 0.0, 1],
    [13, 14, 0.17093, 0.34802, 0.0000, 0.0, 1],
])

# MATPOWER standard solved state (case14.m columns Vm / Va / Pg / Qg)
STD_VM = np.array([1.06, 1.045, 1.01, 1.019, 1.02, 1.07, 1.062, 1.09,
                   1.056, 1.051, 1.057, 1.055, 1.05, 1.036])
STD_VA_DEG = np.array([0.0, -4.98, -12.72, -10.33, -8.78, -14.22, -13.37,
                       -13.36, -14.94, -15.10, -14.79, -15.07, -15.16, -16.04])
STD_PG = np.array([232.4, 40.0, 0.0, 0.0, 0.0])
STD_QG = np.array([-16.9, 42.4, 23.4, 12.2, 17.4])

# High-precision reference solution obtained with PYPOWER (MATPOWER Python port)
# ``runpf(case14())``.  The Vm/Va columns stored in case14.m are a *rounded* CDF
# state (3 decimals / 0.01 deg), so they differ from any exact power-flow solution;
# unit tests therefore compare against this reference instead.
PYPOWER_REF_VM = np.array([1.06, 1.0449999999999997, 1.01, 1.0176708536972445,
                           1.0195138598224718, 1.0700000000000003, 1.0615195324936584,
                           1.09, 1.0559317206396504, 1.0509846250020818,
                           1.056906518541522, 1.0551885631973956,
                           1.050381713629174, 1.0355299458557001])
PYPOWER_REF_VA_DEG = np.array([0.0, -4.982589141866732, -12.725099938025291,
                               -10.312901092220422, -8.773853898144827,
                               -14.220946463441642, -13.359627365148645,
                               -13.359627365143664, -14.938521295007591,
                               -15.097288462840773, -14.790622031074788,
                               -15.07558452016237, -15.156276335963279,
                               -16.033644528961993])
PYPOWER_REF_PG = np.array([232.39327235325828, 40.0, 0.0, 0.0, 0.0])
PYPOWER_REF_QG = np.array([-16.549300542088282, 43.55710013352781,
                           25.075348495409457, 12.73094440460163,
                           17.62345136639938])
PYPOWER_REF_LOSS_MW = 13.393272357431824


class Network:
    """Classed view of the IEEE 14-bus case with AC / DC helper matrices."""

    def __init__(self, branch_rating_mva=None, vg_cap=None):
        self.base_mva = BASE_MVA
        self.bus = BUS.copy()
        self.gen = GEN.copy()
        self.branch = BRANCH.copy()
        self.nbus = self.bus.shape[0]
        self.nbranch = self.branch.shape[0]
        self.ngen = self.gen.shape[0]
        self.bus_ids = self.bus[:, 0].astype(int)
        self.idx = {int(b): i for i, b in enumerate(self.bus_ids)}
        self.pd = self.bus[:, 2].copy()
        self.qd = self.bus[:, 3].copy()
        self.gs = self.bus[:, 4].copy()
        self.bs = self.bus[:, 5].copy()
        self.vmax = self.bus[:, 11].copy()
        self.vmin = self.bus[:, 12].copy()
        self.gen_bus = self.gen[:, 0].astype(int)
        self.gen_idx = [self.idx[b] for b in self.gen_bus]
        self.pmax = self.gen[:, 8].copy()
        self.pmin = self.gen[:, 9].copy()
        self.c2 = self.gen[:, 10].copy()
        self.c1 = self.gen[:, 11].copy()
        self.c0 = self.gen[:, 12].copy()
        self.ramp = self.gen[:, 13].copy()
        self.vg_original = self.gen[:, 5].copy()
        self.vg = self.gen[:, 5].copy()
        if vg_cap is not None:
            self.vg = np.minimum(self.vg, float(vg_cap))
        self.vset = self.vg.copy()
        self.f = self.branch[:, 0].astype(int) - 1
        self.t = self.branch[:, 1].astype(int) - 1
        self.r = self.branch[:, 2].copy()
        self.x = self.branch[:, 3].copy()
        self.b = self.branch[:, 4].copy()
        ratio = self.branch[:, 5].copy()
        ratio[ratio == 0.0] = 1.0
        self.tap = ratio
        self.status = self.branch[:, 6].astype(int)
        if branch_rating_mva is None:
            self.rate = np.full(self.nbranch, 9900.0)
            self.rating_source = "placeholder (no rating)"
        else:
            self.rate = np.asarray(branch_rating_mva, dtype=float).copy()
            if self.rate.shape != (self.nbranch,):
                raise ValueError("branch ratings must have one value per branch")
            self.rating_source = "substitute"
        self.ybus = self._build_ybus()
        self.g = self.ybus.real
        self.bmat = self.ybus.imag
        self.bdc = self._build_bdc()
        self._ptdf = None

    # ------------------------------------------------------------------ Ybus
    def _build_ybus(self):
        y = np.zeros((self.nbus, self.nbus), dtype=complex)
        for l in range(self.nbranch):
            if self.status[l] == 0:
                continue
            f, t = self.f[l], self.t[l]
            z = complex(self.r[l], self.x[l])
            ys = 1.0 / z
            bc = 1j * self.b[l] / 2.0
            tau = self.tap[l]
            y[f, f] += (ys + bc) / (tau * tau)
            y[t, t] += ys + bc
            y[f, t] += -ys / tau
            y[t, f] += -ys / tau
        for i in range(self.nbus):
            y[i, i] += complex(self.gs[i], self.bs[i]) / self.base_mva
        return y

    def _build_bdc(self):
        """DC susceptance matrix (taps ignored): P = Bdc @ theta."""
        b = np.zeros((self.nbus, self.nbus))
        for l in range(self.nbranch):
            if self.status[l] == 0:
                continue
            f, t = self.f[l], self.t[l]
            x = self.x[l]
            b[f, f] += 1.0 / x
            b[t, t] += 1.0 / x
            b[f, t] -= 1.0 / x
            b[t, f] -= 1.0 / x
        return b

    def branch_flow_from_theta(self, theta_rad):
        """DC branch active flows in MW for a vector of bus angles (radians)."""
        flows = np.zeros(self.nbranch)
        for l in range(self.nbranch):
            flows[l] = (theta_rad[self.f[l]] - theta_rad[self.t[l]]) / self.x[l] * self.base_mva
        return flows

    def ptdf_matrix(self, slack=0):
        """Branch PTDF wrt net bus injections (MW -> MW).

        The reference-bus column is zero (changing the slack injection is
        absorbed at the slack bus); for a balanced injection vector the PTDF
        gives the same branch flows as solving the reduced DC power flow.
        """
        if self._ptdf is None:
            keep = [i for i in range(self.nbus) if i != slack]
            b_red = self.bdc[np.ix_(keep, keep)]
            inv = np.linalg.inv(b_red)
            h = np.zeros((self.nbranch, self.nbus))
            for l in range(self.nbranch):
                row = np.zeros(self.nbus)
                row[self.f[l]] += 1.0 / self.x[l]
                row[self.t[l]] -= 1.0 / self.x[l]
                h[l, keep] = row[keep] @ inv
            self._ptdf = h
        return self._ptdf

    # ------------------------------------------------------------------ AC PF
    def ac_power_flow(self, pg, pd=None, qd=None, vset=None, slack_bus=1,
                      tol=1e-9, max_iter=40, enforce_q_limits=True,
                      init_vm=None, init_va=None):
        """Newton-Raphson AC power flow.

        ``pg`` is the active generation (MW) for every generator; the slack
        generator value is ignored (the slack bus absorbs the mismatch and the
        network losses).  ``pd``/``qd`` may be used to pass a modified load
        vector (base load + data-centre load - accepted renewable injections).
        """
        pd = self.pd.copy() if pd is None else np.asarray(pd, float).copy()
        qd = self.qd.copy() if qd is None else np.asarray(qd, float).copy()
        vset = self.vset.copy() if vset is None else np.asarray(vset, float).copy()
        pg = np.asarray(pg, float).copy()
        if pd.shape != (self.nbus,) or qd.shape != (self.nbus,):
            raise ValueError("pd/qd must have nbus entries")
        if vset.shape != (self.ngen,):
            raise ValueError("vset must have ngen entries")
        slack_idx = self.idx[int(slack_bus)]
        slack_gen = self.gen_idx.index(slack_idx)

        types = self.bus[:, 1].astype(int).copy()
        types[slack_idx] = 3
        # turn fixed-P generator buses into PV buses; non-generator buses stay PQ
        for g, b in enumerate(self.gen_idx):
            if b == slack_idx:
                continue
            types[b] = 2
        vm = np.ones(self.nbus) if init_vm is None else np.asarray(init_vm, float).copy()
        va = np.zeros(self.nbus) if init_va is None else np.asarray(init_va, float).copy()
        for g, b in enumerate(self.gen_idx):
            vm[b] = vset[g]
        vm[slack_idx] = vset[slack_gen]

        gen_p_by_bus = np.zeros(self.nbus)
        for g, b in enumerate(self.gen_idx):
            gen_p_by_bus[b] += pg[g]
        # work in per-unit inside Newton-Raphson; Ybus is per unit
        p_spec = (gen_p_by_bus - pd) / self.base_mva
        q_spec = -qd / self.base_mva
        qmin_by_gen = {g: float(self.gen[g, 4]) for g in range(self.ngen)}
        qmax_by_gen = {g: float(self.gen[g, 3]) for g in range(self.ngen)}
        q_at_limit = {g: False for g in range(self.ngen)}

        iterations = 0
        converged = False
        final = None
        for _limit_round in range(6):
            pq = np.where(types == 1)[0]
            non_slack = np.array([i for i in range(self.nbus) if i != slack_idx])
            for _it in range(max_iter):
                iterations += 1
                p_calc, q_calc = self._calc_pq(vm, va)
                mis = np.concatenate([(p_spec - p_calc)[non_slack],
                                      (q_spec - q_calc)[pq]])
                if mis.size == 0 or np.max(np.abs(mis)) < tol:
                    converged = True
                    break
                jac = self._jacobian(vm, va, va, pq, non_slack)
                dx = np.linalg.solve(jac, mis)
                n_theta = len(non_slack)
                va[non_slack] += dx[:n_theta]
                vm[pq] += dx[n_theta:]
                vm[pq] = np.clip(vm[pq], 0.4, 1.6)
            # generator Q outputs
            p_calc, q_calc = self._calc_pq(vm, va)
            qg = np.zeros(self.ngen)
            for g, b in enumerate(self.gen_idx):
                qg[g] = q_calc[b] * self.base_mva + qd[b]
            switched = False
            if enforce_q_limits:
                for g, b in enumerate(self.gen_idx):
                    if g == slack_gen or types[b] != 2 or q_at_limit[g]:
                        continue
                    if qg[g] > qmax_by_gen[g] + 1e-6:
                        q_at_limit[g] = True
                        types[b] = 1
                        q_spec[b] = (qmax_by_gen[g] - qd[b]) / self.base_mva
                        switched = True
                    elif qg[g] < qmin_by_gen[g] - 1e-6:
                        q_at_limit[g] = True
                        types[b] = 1
                        q_spec[b] = (qmin_by_gen[g] - qd[b]) / self.base_mva
                        switched = True
            if switched:
                continue
            final = self._finalize(vm, va, pg, pd, qd, slack_idx, iterations,
                                   converged, q_at_limit)
            break
        if final is None:
            final = self._finalize(vm, va, pg, pd, qd, slack_idx, iterations,
                                   converged, q_at_limit)
        return final

    def _calc_pq(self, vm, va):
        v = vm * np.exp(1j * va)
        s = v * np.conj(self.ybus @ v)
        return s.real, s.imag

    def _jacobian(self, vm, va, _va_unused, pq, non_slack):
        """Standard polar-coordinate power-flow Jacobian (P rows, Q rows)."""
        g, b = self.g, self.bmat
        v = vm
        p_calc, q_calc = self._calc_pq(vm, va)
        n = self.nbus
        dP_dt = np.zeros((n, n))
        dP_dv = np.zeros((n, n))
        dQ_dt = np.zeros((n, n))
        dQ_dv = np.zeros((n, n))
        for i in range(n):
            for k in range(n):
                theta = va[i] - va[k]
                if i == k:
                    dP_dt[i, i] = -q_calc[i] - b[i, i] * v[i] ** 2
                    dP_dv[i, i] = p_calc[i] / v[i] + g[i, i] * v[i]
                    dQ_dt[i, i] = p_calc[i] - g[i, i] * v[i] ** 2
                    dQ_dv[i, i] = q_calc[i] / v[i] - b[i, i] * v[i]
                else:
                    dP_dt[i, k] = v[i] * v[k] * (g[i, k] * np.sin(theta) - b[i, k] * np.cos(theta))
                    dP_dv[i, k] = v[i] * (g[i, k] * np.cos(theta) + b[i, k] * np.sin(theta))
                    dQ_dt[i, k] = -v[i] * v[k] * (g[i, k] * np.cos(theta) + b[i, k] * np.sin(theta))
                    dQ_dv[i, k] = v[i] * (g[i, k] * np.sin(theta) - b[i, k] * np.cos(theta))
        j11 = dP_dt[np.ix_(non_slack, non_slack)]
        j12 = dP_dv[np.ix_(non_slack, pq)]
        j21 = dQ_dt[np.ix_(pq, non_slack)]
        j22 = dQ_dv[np.ix_(pq, pq)]
        return np.block([[j11, j12], [j21, j22]])

    def _finalize(self, vm, va, pg, pd, qd, slack_idx, iterations, converged, q_at_limit):
        v = vm * np.exp(1j * va)
        s_from = np.zeros(self.nbranch, dtype=complex)
        s_to = np.zeros(self.nbranch, dtype=complex)
        for l in range(self.nbranch):
            f, t = self.f[l], self.t[l]
            z = complex(self.r[l], self.x[l])
            ys = 1.0 / z
            bc = 1j * self.b[l] / 2.0
            tau = self.tap[l]
            yff = (ys + bc) / (tau * tau)
            yft = -ys / tau
            ytf = -ys / tau
            ytt = ys + bc
            i_f = yff * v[f] + yft * v[t]
            i_t = ytf * v[f] + ytt * v[t]
            s_from[l] = v[f] * np.conj(i_f)
            s_to[l] = v[t] * np.conj(i_t)
        s_from_mva = s_from * self.base_mva
        s_to_mva = s_to * self.base_mva
        loss = (s_from_mva + s_to_mva).real
        loading = np.maximum(np.abs(s_from_mva), np.abs(s_to_mva)) / np.maximum(self.rate, 1e-9)
        s_bus = v * np.conj(self.ybus @ v) * self.base_mva
        pg_out = pg.copy()
        qg_out = np.zeros(self.ngen)
        for g, b in enumerate(self.gen_idx):
            qg_out[g] = s_bus.imag[b] + qd[b]
            if b == slack_idx:
                pg_out[g] = s_bus.real[b] + pd[b]
        return {
            "converged": bool(converged),
            "iterations": int(iterations),
            "vm": vm.copy(),
            "va_rad": va.copy(),
            "va_deg": np.degrees(va),
            "pg": pg_out,
            "qg": qg_out,
            "branch_s_from_mva": np.abs(s_from_mva),
            "branch_s_to_mva": np.abs(s_to_mva),
            "branch_p_from_mw": s_from_mva.real,
            "branch_q_from_mvar": s_from_mva.imag,
            "branch_loss_mw": loss,
            "branch_loading": loading,
            "bus_p_inj_mw": s_bus.real,
            "bus_q_inj_mvar": s_bus.imag,
            "total_loss_mw": float(loss.sum()),
            "slack_pg": float(pg_out[self.gen_idx.index(slack_idx)]),
        }

    # -------------------------------------------------------------- validate
    def validate_standard_pf(self):
        """Reproduce the MATPOWER/PYPOWER case14 solved state and return the errors.

        Two references are reported: the rounded CDF state embedded in case14.m
        (``STD_*``) and a high-precision PYPOWER ``runpf`` solution
        (``PYPOWER_REF_*``).  Only the latter is used for the pass/fail flag.
        """
        pg = np.array([0.0, 40.0, 0.0, 0.0, 0.0])  # slack ignored
        res = self.ac_power_flow(pg, vset=self.gen[:, 5].copy(), enforce_q_limits=False)
        vm_err = np.abs(res["vm"] - PYPOWER_REF_VM)
        va_err = np.abs(res["va_deg"] - PYPOWER_REF_VA_DEG)
        qg_err = np.abs(res["qg"] - PYPOWER_REF_QG)
        return {
            "converged": res["converged"],
            "iterations": res["iterations"],
            "reference": "PYPOWER runpf(case14), 1e-6 tolerances",
            "max_vm_error": float(vm_err.max()),
            "max_va_error_deg": float(va_err.max()),
            "max_pg_error_mw": float(np.max(np.abs(res["pg"] - PYPOWER_REF_PG))),
            "max_qg_error_mvar": float(qg_err.max()),
            "total_loss_mw": res["total_loss_mw"],
            "reference_total_loss_mw": PYPOWER_REF_LOSS_MW,
            "max_loading_placeholder": float(np.max(res["branch_loading"])),
            # rounded CDF state (case14.m columns) is only informational
            "cdf_state_max_vm_error": float(np.max(np.abs(res["vm"] - STD_VM))),
            "cdf_state_max_va_error_deg": float(np.max(np.abs(res["va_deg"] - STD_VA_DEG))),
            "cdf_state_max_qg_error_mvar": float(np.max(np.abs(res["qg"] - STD_QG))),
            "tol_ok": bool(res["converged"]
                           and vm_err.max() < 1e-6
                           and va_err.max() < 1e-6
                           and qg_err.max() < 1e-4),
        }
