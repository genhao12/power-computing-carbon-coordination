# -*- coding: utf-8 -*-
"""Network / AC power-flow unit tests."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

import numpy as np

from v70_lcc_v4.config import default_config
from v70_lcc_v4.network14 import Network

REFERENCE = json.loads((Path(__file__).parent / "reference_case14_pf.json")
                       .read_text(encoding="utf-8"))


class NetworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.net = Network()

    def test_standard_power_flow_matches_pypower(self):
        pg = np.array([0.0, 40.0, 0.0, 0.0, 0.0])
        res = self.net.ac_power_flow(pg, vset=self.net.gen[:, 5].copy(),
                                     enforce_q_limits=False)
        self.assertTrue(res["converged"])
        np.testing.assert_allclose(res["vm"], REFERENCE["bus_vm"], atol=1e-6)
        np.testing.assert_allclose(res["va_deg"], REFERENCE["bus_va_deg"], atol=1e-6)
        np.testing.assert_allclose(res["qg"], REFERENCE["gen_qg_mvar"], atol=1e-6)
        np.testing.assert_allclose(res["pg"], REFERENCE["gen_pg_mw"], atol=1e-5)
        self.assertAlmostEqual(res["total_loss_mw"], REFERENCE["total_loss_mw"], places=5)

    def test_ybus_symmetry_and_shunts(self):
        y = self.net.ybus
        np.testing.assert_allclose(y, y.T, atol=1e-12)
        # case14 bus 9 has Bs = +19 MVAr -> +j0.19 pu diagonal shunt; compare
        # with a network that has all bus shunts removed.
        net_no_shunt = Network()
        net_no_shunt.bs = np.zeros(net_no_shunt.nbus)
        net_no_shunt.ybus = net_no_shunt._build_ybus()
        diff = self.net.ybus[8, 8] - net_no_shunt.ybus[8, 8]
        self.assertAlmostEqual(diff.imag, 19.0 / 100.0, places=12)

    def test_dc_ptdf(self):
        h = self.net.ptdf_matrix()
        # injection at the reference bus does not create any flow by itself
        np.testing.assert_allclose(h[:, 0], np.zeros(h.shape[0]), atol=1e-12)
        # PTDF flow matches the direct DC solution of the same injections
        rng = np.random.default_rng(3)
        inj = rng.normal(0.0, 30.0, self.net.nbus)
        inj -= inj.mean()
        keep = np.arange(1, self.net.nbus)
        theta = np.zeros(self.net.nbus)
        theta[keep] = np.linalg.solve(self.net.bdc[np.ix_(keep, keep)], inj[keep] / self.net.base_mva)
        flows_direct = np.array([(theta[self.net.f[l]] - theta[self.net.t[l]])
                                 / self.net.x[l] * self.net.base_mva
                                 for l in range(self.net.nbranch)])
        np.testing.assert_allclose(h @ inj, flows_direct, atol=1e-8)

    def test_power_balance_of_standard_solution(self):
        pg = np.array([0.0, 40.0, 0.0, 0.0, 0.0])
        res = self.net.ac_power_flow(pg, vset=self.net.gen[:, 5].copy(),
                                     enforce_q_limits=False)
        generation = res["pg"].sum()
        demand = self.net.pd.sum()
        self.assertAlmostEqual(generation - demand, res["total_loss_mw"], places=4)


if __name__ == "__main__":
    unittest.main()


