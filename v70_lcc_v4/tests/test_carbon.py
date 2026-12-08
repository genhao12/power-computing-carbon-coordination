# -*- coding: utf-8 -*-
"""Carbon emission flow / green attribution unit tests."""
from __future__ import annotations

import unittest

import numpy as np

from v70_lcc_v4.carbon import attribute_flow, carbon_emission_flow, green_attribute_flow
from v70_lcc_v4.config import default_config
from v70_lcc_v4.network14 import Network
from v70_lcc_v4.scenario import build_scenario


class CarbonFlowTests(unittest.TestCase):
    def test_two_bus_hand_example(self):
        """Hand example from the C-OPF notes: gen 100 MW @1.0 + 50 MW @3.0 at bus 1,
        load 30 MW at bus 1, branch 1->2 sends 120 MW and receives 119 MW,
        load 119 MW at bus 2.  Expected nodal intensity 5/3 tCO2/MWh."""
        net = Network()
        source = np.zeros(net.nbus)
        source[0] = 100.0 * 1.0 + 50.0 * 3.0
        gen = np.zeros(net.nbus)
        gen[0] = 150.0
        load = np.zeros(net.nbus)
        load[0] = 30.0
        load[1] = 119.0
        pf = np.zeros(net.nbranch)
        pt = np.zeros(net.nbranch)
        pf[0] = 120.0
        pt[0] = -119.0
        res = attribute_flow(net, source, load, pf, pt, gen)
        self.assertAlmostEqual(res["w"][0], 250.0 / 150.0, places=9)
        self.assertAlmostEqual(res["w"][1], 250.0 / 150.0, places=9)
        self.assertAlmostEqual(res["conservation_rel_error"], 0.0, places=12)

    def test_scenario_cef_conservation(self):
        cfg = default_config()
        sc = build_scenario(cfg, "unit", seed=7)
        net = sc.net
        ef = np.asarray(cfg["generation"]["emission_factor_t_per_mwh"])
        gen_bus = np.asarray(net.gen_idx, dtype=int)
        ren_bus = np.asarray([net.idx[r.bus] for r in sc.renewables], dtype=int)
        for t in (0, 8, 16):
            pd = sc.base_load_mw[t].copy()
            for s, bus in enumerate([int(x["bus"]) for x in sc.sites]):
                pd[net.idx[bus]] += sc.interactive_mwh[s, t]
            ren = np.zeros(net.nbus)
            for r, prof in enumerate(sc.renewables):
                ren[ren_bus[r]] += prof.available_mw[t] * 0.5
            # crude feasible dispatch: slack supplies the balance
            pg = np.zeros(net.ngen)
            pg[0] = pd.sum() - ren.sum()
            res = net.ac_power_flow(pg, pd=pd - ren, qd=sc.base_q_mvar[t])
            cef = carbon_emission_flow(
                net, res["pg"], gen_bus, ef, ren, pd,
                pf=res["branch_p_from_mw"],
                pt=res["branch_loss_mw"] - res["branch_p_from_mw"])
            self.assertLess(cef["conservation_rel_error"], 1e-9)
            self.assertGreaterEqual(cef["w"].min(), -1e-9)
            self.assertLessEqual(cef["w"].max(), ef.max() + 1e-9)
            green = green_attribute_flow(
                net, ren, pd, np.zeros(net.nbus) + 0.0,
                pf=res["branch_p_from_mw"],
                pt=res["branch_loss_mw"] - res["branch_p_from_mw"])
            # green conservation: attributed green == injected green (lossless
            # approximation makes the residual equal to the loss attribution)
            self.assertLess(green["conservation_rel_error"], 1e-9)

    def test_cef_recovers_generator_factor_for_single_source(self):
        net = Network()
        ef = np.array([0.9, 0.5, 0.4, 0.2, 0.05])
        gen_bus = np.asarray(net.gen_idx, dtype=int)
        pg = np.zeros(net.ngen)
        pg[0] = net.pd.sum()
        ren = np.zeros(net.nbus)
        res = net.ac_power_flow(pg)
        cef = carbon_emission_flow(net, res["pg"], gen_bus, ef, ren, net.pd,
                                   pf=res["branch_p_from_mw"],
                                   pt=res["branch_loss_mw"] - res["branch_p_from_mw"])
        # every load bus is fed (directly or indirectly) by the single coal unit
        load_buses = np.where(net.pd > 1e-9)[0]
        np.testing.assert_allclose(cef["w"][load_buses], 0.9, atol=1e-9)
        # buses without load and without generation may carry no flow (w = 0)
        self.assertTrue(np.all(cef["w"] <= 0.9 + 1e-9))


if __name__ == "__main__":
    unittest.main()

