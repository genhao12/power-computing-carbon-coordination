# -*- coding: utf-8 -*-
"""One-off generator for v70_lcc_v4/network39.py from PYPOWER MATPOWER case39.

Run:  D:\\Anaconda\\python.exe tools/gen_network39.py (from the repo root)
Not used at runtime; the generated network39.py is committed.
"""
import io
import numpy as np
from pypower.api import case39, runpf, ppoption

c = case39()
bus = np.asarray(c["bus"], dtype=float)
gen = np.asarray(c["gen"], dtype=float)
branch = np.asarray(c["branch"], dtype=float)
rate = branch[:, 5]
# our model branch columns: fbus, tbus, r, x, b, ratio, status
branch_out = branch[:, [0, 1, 2, 3, 4, 8, 10]]
r, ok = runpf(c, ppoption(VERBOSE=0, OUT_ALL=0))
assert ok, "pypower case39 did not converge"
bus_ref = np.asarray(r["bus"], dtype=float)
gen_ref = np.asarray(r["gen"], dtype=float)

# cost / ramp / emission assignment by unit type (SUBSTITUTE, documented)
unit = [
    (0.030, 20.0, 300.0), (0.035, 22.0, 300.0), (0.040, 24.0, 250.0),
    (0.040, 25.0, 250.0), (0.025, 45.0, 250.0), (0.025, 46.0, 250.0),
    (0.028, 48.0, 250.0), (0.005, 10.0, 400.0), (0.005, 12.0, 400.0),
    (0.004, 8.0, 500.0),
]
gen_out = np.asarray([
    [gen[g, 0], gen[g, 1], gen[g, 2], gen[g, 3], gen[g, 4], gen[g, 5],
     gen[g, 6], gen[g, 7], gen[g, 8], 0.0, unit[g][0], unit[g][1], 0.0, unit[g][2]]
    for g in range(gen.shape[0])
], dtype=float)
bus_out = bus.copy()


def fmt(arr):
    return "".join("    [" + ", ".join("%.10g" % v for v in row) + "],\n"
                   for row in arr)


def fmt1(arr):
    return ", ".join("%.10g" % v for v in arr)


CLASS = '''
# MATPOWER case39 thermal ratings (substitute base-case ratings)
RATE_A = np.array([%(rate)s], dtype=float)

# PYPOWER runpf reference solution for the same case
PYPOWER_REF_VM = np.array([%(vm)s], dtype=float)
PYPOWER_REF_VA_DEG = np.array([%(va)s], dtype=float)
PYPOWER_REF_PG = np.array([%(pg)s], dtype=float)
PYPOWER_REF_QG = np.array([%(qg)s], dtype=float)
PYPOWER_REF_LOSS_MW = %(loss).10g


class Network39(Network):
    """Classed view of IEEE 39-bus with the certified AC/DC helper kernels."""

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
            self.rate = RATE_A.copy()
            self.rating_source = "MATPOWER case39 rateA (substitute)"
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
        self.slack_bus_id = SLACK_BUS_ID
        self.slack_idx = self.idx[SLACK_BUS_ID]
        self.name = "IEEE 39-bus (New England)"

    def ac_power_flow(self, *args, **kwargs):
        kwargs.setdefault("slack_bus", self.slack_bus_id)
        return super().ac_power_flow(*args, **kwargs)

    def ptdf_matrix(self, slack=None):
        return super().ptdf_matrix(
            self.slack_idx if slack is None else slack)

    def validate_standard_pf(self):
        res = self.ac_power_flow(PYPOWER_REF_PG, enforce_q_limits=False)
        vm_err = np.abs(res["vm"] - PYPOWER_REF_VM)
        va_err = np.abs(res["va_deg"] - PYPOWER_REF_VA_DEG)
        pg_err = np.abs(res["pg"] - PYPOWER_REF_PG)
        qg_err = np.abs(res["qg"] - PYPOWER_REF_QG)
        return {
            "converged": bool(res["converged"]),
            "iterations": int(res["iterations"]),
            "max_vm_error": float(vm_err.max()),
            "max_va_error_deg": float(va_err.max()),
            "max_pg_error_mw": float(pg_err.max()),
            "max_qg_error_mvar": float(qg_err.max()),
            "total_loss_mw": float(res["total_loss_mw"]),
            "reference_total_loss_mw": float(PYPOWER_REF_LOSS_MW),
            "max_loading_placeholder": float(np.max(res["branch_loading"])),
            "tol_ok": bool(res["converged"]
                           and vm_err.max() < 1e-6
                           and va_err.max() < 1e-6
                           and qg_err.max() < 1e-4),
            "reference": "PYPOWER runpf(case39)",
        }
''' % {
    "rate": fmt1(rate), "vm": fmt1(bus_ref[:, 7]), "va": fmt1(bus_ref[:, 8]),
    "pg": fmt1(gen_ref[:, 1]), "qg": fmt1(gen_ref[:, 2]),
    "loss": float(gen_ref[:, 1].sum() - bus_ref[:, 2].sum()),
}

HEAD = '''# -*- coding: utf-8 -*-
"""IEEE 39-bus (New England) benchmark network: MATPOWER case39 data + AC power flow.

Data provenance
---------------
Bus / generator / branch data copied from MATPOWER ``case39.m`` (New England
39-bus system, 100 MVA) as distributed by PYPOWER.  The standard case has no
single canonical paper cost curve, so the generator cost, ramp and emission
assignment below is a labelled **SUBSTITUTE** (coal / gas / hydro / low-carbon
split; see ``configs/ieee39_base.json`` and the README mapping).  Branch thermal
ratings use MATPOWER ``rateA`` (480-1800 MVA).

The standard solved AC state (PYPOWER ``runpf``) is embedded below and used by
``Network39.validate_standard_pf`` to verify that the same certified
Newton-Raphson AC kernel as the IEEE 14-bus case reproduces the reference
solution on this larger network (``network14.py`` itself is unchanged).
"""
from __future__ import annotations

import numpy as np

from .network14 import Network

BASE_MVA = 100.0
SLACK_BUS_ID = 31

# columns: bus_i, type, Pd, Qd, Gs, Bs, area, Vm, Va, baseKV, zone, Vmax, Vmin
BUS = np.array([
'''

text = (HEAD + fmt(bus_out) + "], dtype=float)\n\n"
        "# columns: bus, Pg, Qg, Qmax, Qmin, Vg, mBase, status, Pmax, Pmin,\n"
        "#          c2, c1, c0, ramp_up_MW_per_h (last four are model additions)\n"
        "GEN = np.array([\n" + fmt(gen_out) + "], dtype=float)\n\n"
        "# columns: fbus, tbus, r, x, b, ratio (0 -> 1), status\n"
        "BRANCH = np.array([\n" + fmt(branch_out) + "], dtype=float)\n"
        + CLASS)

io.open("v70_lcc_v4/network39.py", "w", encoding="utf-8").write(text)
print("wrote v70_lcc_v4/network39.py", len(text), "bytes")
