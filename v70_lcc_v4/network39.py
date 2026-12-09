# -*- coding: utf-8 -*-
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
    [1, 1, 97.6, 44.2, 0, 0, 2, 1.0393836, -13.536602, 345, 1, 1.06, 0.94],
    [2, 1, 0, 0, 0, 0, 2, 1.0484941, -9.7852666, 345, 1, 1.06, 0.94],
    [3, 1, 322, 2.4, 0, 0, 2, 1.0307077, -12.276384, 345, 1, 1.06, 0.94],
    [4, 1, 500, 184, 0, 0, 1, 1.00446, -12.626734, 345, 1, 1.06, 0.94],
    [5, 1, 0, 0, 0, 0, 1, 1.0060063, -11.192339, 345, 1, 1.06, 0.94],
    [6, 1, 0, 0, 0, 0, 1, 1.0082256, -10.40833, 345, 1, 1.06, 0.94],
    [7, 1, 233.8, 84, 0, 0, 1, 0.99839728, -12.755626, 345, 1, 1.06, 0.94],
    [8, 1, 522, 176.6, 0, 0, 1, 0.99787232, -13.335844, 345, 1, 1.06, 0.94],
    [9, 1, 6.5, -66.6, 0, 0, 1, 1.038332, -14.178442, 345, 1, 1.06, 0.94],
    [10, 1, 0, 0, 0, 0, 1, 1.0178431, -8.170875, 345, 1, 1.06, 0.94],
    [11, 1, 0, 0, 0, 0, 1, 1.0133858, -8.9369663, 345, 1, 1.06, 0.94],
    [12, 1, 8.53, 88, 0, 0, 1, 1.000815, -8.9988236, 345, 1, 1.06, 0.94],
    [13, 1, 0, 0, 0, 0, 1, 1.014923, -8.9299272, 345, 1, 1.06, 0.94],
    [14, 1, 0, 0, 0, 0, 1, 1.012319, -10.715295, 345, 1, 1.06, 0.94],
    [15, 1, 320, 153, 0, 0, 3, 1.0161854, -11.345399, 345, 1, 1.06, 0.94],
    [16, 1, 329, 32.3, 0, 0, 3, 1.0325203, -10.033348, 345, 1, 1.06, 0.94],
    [17, 1, 0, 0, 0, 0, 2, 1.0342365, -11.116436, 345, 1, 1.06, 0.94],
    [18, 1, 158, 30, 0, 0, 2, 1.0315726, -11.986168, 345, 1, 1.06, 0.94],
    [19, 1, 0, 0, 0, 0, 3, 1.0501068, -5.4100729, 345, 1, 1.06, 0.94],
    [20, 1, 680, 103, 0, 0, 3, 0.99101054, -6.8211783, 345, 1, 1.06, 0.94],
    [21, 1, 274, 115, 0, 0, 3, 1.0323192, -7.6287461, 345, 1, 1.06, 0.94],
    [22, 1, 0, 0, 0, 0, 3, 1.0501427, -3.1831199, 345, 1, 1.06, 0.94],
    [23, 1, 247.5, 84.6, 0, 0, 3, 1.0451451, -3.3812763, 345, 1, 1.06, 0.94],
    [24, 1, 308.6, -92.2, 0, 0, 3, 1.038001, -9.9137585, 345, 1, 1.06, 0.94],
    [25, 1, 224, 47.2, 0, 0, 2, 1.0576827, -8.3692354, 345, 1, 1.06, 0.94],
    [26, 1, 139, 17, 0, 0, 2, 1.0525613, -9.4387696, 345, 1, 1.06, 0.94],
    [27, 1, 281, 75.5, 0, 0, 2, 1.0383449, -11.362152, 345, 1, 1.06, 0.94],
    [28, 1, 206, 27.6, 0, 0, 3, 1.0503737, -5.9283592, 345, 1, 1.06, 0.94],
    [29, 1, 283.5, 26.9, 0, 0, 3, 1.0501149, -3.1698741, 345, 1, 1.06, 0.94],
    [30, 2, 0, 0, 0, 0, 2, 1.0499, -7.3704746, 345, 1, 1.06, 0.94],
    [31, 3, 9.2, 4.6, 0, 0, 1, 0.982, 0, 345, 1, 1.06, 0.94],
    [32, 2, 0, 0, 0, 0, 1, 0.9841, -0.1884374, 345, 1, 1.06, 0.94],
    [33, 2, 0, 0, 0, 0, 3, 0.9972, -0.19317445, 345, 1, 1.06, 0.94],
    [34, 2, 0, 0, 0, 0, 3, 1.0123, -1.631119, 345, 1, 1.06, 0.94],
    [35, 2, 0, 0, 0, 0, 3, 1.0494, 1.7765069, 345, 1, 1.06, 0.94],
    [36, 2, 0, 0, 0, 0, 3, 1.0636, 4.4684374, 345, 1, 1.06, 0.94],
    [37, 2, 0, 0, 0, 0, 2, 1.0275, -1.5828988, 345, 1, 1.06, 0.94],
    [38, 2, 0, 0, 0, 0, 3, 1.0265, 3.8928177, 345, 1, 1.06, 0.94],
    [39, 2, 1104, 250, 0, 0, 1, 1.03, -14.535256, 345, 1, 1.06, 0.94],
], dtype=float)

# columns: bus, Pg, Qg, Qmax, Qmin, Vg, mBase, status, Pmax, Pmin,
#          c2, c1, c0, ramp_up_MW_per_h (last four are model additions)
GEN = np.array([
    [30, 250, 161.762, 400, 140, 1.0499, 100, 1, 1040, 0, 0.03, 20, 0, 300],
    [31, 677.871, 221.574, 300, -100, 0.982, 100, 1, 646, 0, 0.035, 22, 0, 300],
    [32, 650, 206.965, 300, 150, 0.9841, 100, 1, 725, 0, 0.04, 24, 0, 250],
    [33, 632, 108.293, 250, 0, 0.9972, 100, 1, 652, 0, 0.04, 25, 0, 250],
    [34, 508, 166.688, 167, 0, 1.0123, 100, 1, 508, 0, 0.025, 45, 0, 250],
    [35, 650, 210.661, 300, -100, 1.0494, 100, 1, 687, 0, 0.025, 46, 0, 250],
    [36, 560, 100.165, 240, 0, 1.0636, 100, 1, 580, 0, 0.028, 48, 0, 250],
    [37, 540, -1.36945, 250, 0, 1.0275, 100, 1, 564, 0, 0.005, 10, 0, 400],
    [38, 830, 21.7327, 300, -150, 1.0265, 100, 1, 865, 0, 0.005, 12, 0, 400],
    [39, 1000, 78.4674, 300, -100, 1.03, 100, 1, 1100, 0, 0.004, 8, 0, 500],
], dtype=float)

# columns: fbus, tbus, r, x, b, ratio (0 -> 1), status
BRANCH = np.array([
    [1, 2, 0.0035, 0.0411, 0.6987, 0, 1],
    [1, 39, 0.001, 0.025, 0.75, 0, 1],
    [2, 3, 0.0013, 0.0151, 0.2572, 0, 1],
    [2, 25, 0.007, 0.0086, 0.146, 0, 1],
    [2, 30, 0, 0.0181, 0, 1.025, 1],
    [3, 4, 0.0013, 0.0213, 0.2214, 0, 1],
    [3, 18, 0.0011, 0.0133, 0.2138, 0, 1],
    [4, 5, 0.0008, 0.0128, 0.1342, 0, 1],
    [4, 14, 0.0008, 0.0129, 0.1382, 0, 1],
    [5, 6, 0.0002, 0.0026, 0.0434, 0, 1],
    [5, 8, 0.0008, 0.0112, 0.1476, 0, 1],
    [6, 7, 0.0006, 0.0092, 0.113, 0, 1],
    [6, 11, 0.0007, 0.0082, 0.1389, 0, 1],
    [6, 31, 0, 0.025, 0, 1.07, 1],
    [7, 8, 0.0004, 0.0046, 0.078, 0, 1],
    [8, 9, 0.0023, 0.0363, 0.3804, 0, 1],
    [9, 39, 0.001, 0.025, 1.2, 0, 1],
    [10, 11, 0.0004, 0.0043, 0.0729, 0, 1],
    [10, 13, 0.0004, 0.0043, 0.0729, 0, 1],
    [10, 32, 0, 0.02, 0, 1.07, 1],
    [12, 11, 0.0016, 0.0435, 0, 1.006, 1],
    [12, 13, 0.0016, 0.0435, 0, 1.006, 1],
    [13, 14, 0.0009, 0.0101, 0.1723, 0, 1],
    [14, 15, 0.0018, 0.0217, 0.366, 0, 1],
    [15, 16, 0.0009, 0.0094, 0.171, 0, 1],
    [16, 17, 0.0007, 0.0089, 0.1342, 0, 1],
    [16, 19, 0.0016, 0.0195, 0.304, 0, 1],
    [16, 21, 0.0008, 0.0135, 0.2548, 0, 1],
    [16, 24, 0.0003, 0.0059, 0.068, 0, 1],
    [17, 18, 0.0007, 0.0082, 0.1319, 0, 1],
    [17, 27, 0.0013, 0.0173, 0.3216, 0, 1],
    [19, 20, 0.0007, 0.0138, 0, 1.06, 1],
    [19, 33, 0.0007, 0.0142, 0, 1.07, 1],
    [20, 34, 0.0009, 0.018, 0, 1.009, 1],
    [21, 22, 0.0008, 0.014, 0.2565, 0, 1],
    [22, 23, 0.0006, 0.0096, 0.1846, 0, 1],
    [22, 35, 0, 0.0143, 0, 1.025, 1],
    [23, 24, 0.0022, 0.035, 0.361, 0, 1],
    [23, 36, 0.0005, 0.0272, 0, 1, 1],
    [25, 26, 0.0032, 0.0323, 0.531, 0, 1],
    [25, 37, 0.0006, 0.0232, 0, 1.025, 1],
    [26, 27, 0.0014, 0.0147, 0.2396, 0, 1],
    [26, 28, 0.0043, 0.0474, 0.7802, 0, 1],
    [26, 29, 0.0057, 0.0625, 1.029, 0, 1],
    [28, 29, 0.0014, 0.0151, 0.249, 0, 1],
    [29, 38, 0.0008, 0.0156, 0, 1.025, 1],
], dtype=float)

# MATPOWER case39 thermal ratings (substitute base-case ratings)
RATE_A = np.array([600, 1000, 500, 500, 900, 500, 500, 600, 500, 1200, 900, 900, 480, 1800, 900, 900, 900, 600, 600, 900, 500, 500, 600, 600, 600, 600, 600, 600, 600, 600, 600, 900, 900, 900, 900, 600, 900, 600, 900, 600, 900, 600, 600, 600, 600, 1200], dtype=float)

# PYPOWER runpf reference solution for the same case
PYPOWER_REF_VM = np.array([1.039383642, 1.048494113, 1.030707707, 1.004459967, 1.006006257, 1.008225578, 0.9983972835, 0.9978723158, 1.038331965, 1.01784313, 1.01338578, 1.000815032, 1.014922963, 1.012318962, 1.016185365, 1.032520259, 1.034236506, 1.031572601, 1.050106758, 0.9910105435, 1.032319182, 1.050142737, 1.045145075, 1.03800101, 1.057682748, 1.052561293, 1.038344912, 1.050373657, 1.050114902, 1.0499, 0.982, 0.9841, 0.9972, 1.0123, 1.0494, 1.0636, 1.0275, 1.0265, 1.03], dtype=float)
PYPOWER_REF_VA_DEG = np.array([-13.5366018, -9.785266606, -12.27638365, -12.62673447, -11.19233883, -10.40833013, -12.75562551, -13.33584359, -14.17844157, -8.170875035, -8.936966343, -8.998823647, -8.929927195, -10.71529482, -11.3453995, -10.0333483, -11.11643598, -11.98616791, -5.410072882, -6.821178265, -7.628746066, -3.183119859, -3.381276273, -9.913758538, -8.369235398, -9.438769577, -11.3621519, -5.928359209, -3.169874112, -7.370474602, 0, -0.1884373973, -0.1931744549, -1.631119019, 1.776506875, 4.468437449, -1.582898751, 3.892817744, -14.53525619], dtype=float)
PYPOWER_REF_PG = np.array([250, 677.8711258, 650, 632, 508, 650, 560, 540, 830, 1000], dtype=float)
PYPOWER_REF_QG = np.array([161.7616482, 221.5744864, 206.9648551, 108.2927866, 166.6883697, 210.6613839, 100.1647924, -1.369447392, 21.73272896, 78.46735923], dtype=float)
PYPOWER_REF_LOSS_MW = 43.64112576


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
        # Compare against the PYPOWER reference with the original MATPOWER
        # voltage set-points; an operational vg_cap must not change this check.
        res = self.ac_power_flow(PYPOWER_REF_PG, vset=self.vg_original,
                                 enforce_q_limits=False)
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
