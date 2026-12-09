# -*- coding: utf-8 -*-
"""IEEE 39-bus extension tests: reference AC solution and scenario template."""
import unittest
from pathlib import Path

from v70_lcc_v4.config import load_config
from v70_lcc_v4.network39 import Network39
from v70_lcc_v4.scenario import build_scenario

ROOT = Path(__file__).resolve().parents[2]
CFG39 = ROOT / "v70_lcc_v4" / "configs" / "ieee39_base.json"


class TestNetwork39(unittest.TestCase):
    def test_ac_power_flow_matches_pypower_reference(self):
        net = Network39()
        res = net.validate_standard_pf()
        self.assertTrue(res["converged"])
        self.assertTrue(res["tol_ok"])
        self.assertLess(res["max_vm_error"], 1e-9)
        self.assertLess(res["max_qg_error_mvar"], 1e-5)
        self.assertAlmostEqual(res["total_loss_mw"],
                               res["reference_total_loss_mw"], places=4)
        self.assertEqual(net.slack_bus_id, 31)
        self.assertEqual(net.slack_idx, 30)

    def test_validation_unaffected_by_operational_vg_cap(self):
        for cap in (None, 1.05):
            res = Network39(vg_cap=cap).validate_standard_pf()
            self.assertTrue(res["tol_ok"])
            self.assertLess(res["max_vm_error"], 1e-9)

    def test_ieee39_scenario_template(self):
        cfg = load_config(str(CFG39))
        scenario = build_scenario(cfg, "ieee39_test", seed=cfg["seed"])
        self.assertEqual(scenario.net.nbus, 39)
        self.assertEqual(scenario.net.nbranch, 46)
        self.assertEqual(scenario.n_sites, 6)
        self.assertEqual(len(scenario.renewables), 4)
        self.assertEqual(len(scenario.tasks), 24)
        self.assertGreater(scenario.metadata["total_system_load_mwh"], 100000.0)


if __name__ == "__main__":
    unittest.main()
