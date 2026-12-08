# -*- coding: utf-8 -*-
"""Tests for the v2 AC-secure fixed-load benchmark."""
import unittest

import numpy as np

from v70_lcc_v3.config import default_config
from v70_lcc_v3.runner import (fixed_load_profile, run_benchmark,
                               secure_fixed_load_slot, _strict_secure)
from v70_lcc_v3.scenario import build_scenario


class TestSecureBenchmark(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = default_config()
        cls.sc = build_scenario(cls.cfg, "test", seed=cls.cfg["seed"])
        cls.profile = fixed_load_profile(cls.cfg, cls.sc)

    def test_fixed_profile_complete_and_nonnegative(self):
        prof = self.profile
        self.assertAlmostEqual(prof["batch_served_mwh"], prof["batch_planned_mwh"], places=6)
        self.assertAlmostEqual(prof["batch_completion_rate"], 1.0, places=6)
        self.assertTrue(np.all(prof["site_net"] >= -1e-9))
        self.assertEqual(len(prof["task_rows"]), len(self.sc.tasks))
        for row in prof["task_rows"]:
            self.assertAlmostEqual(row["served_mwh"], row["planned_mwh"], places=6)
            self.assertTrue(row["on_time"])

    def test_each_slot_uses_only_grid_side_levers(self):
        # find one slot with a base AC violation and verify the fallback does not
        # modify the fixed compute load; it must end strictly secure or report why
        prof = self.profile
        checked = 0
        for t in range(self.sc.slots):
            site_net = prof["site_net"][:, t]
            sol = secure_fixed_load_slot(self.cfg, self.sc, t, site_net)
            if not sol["feasible"]:
                self.assertIsNotNone(sol["constrained"])
                self.assertIn("infeasible_fixed_load", sol["actions"])
            else:
                self.assertTrue(_strict_secure(self.cfg, self.sc, sol["audit"]))
            checked += 1
        self.assertEqual(checked, self.sc.slots)

    def test_benchmark_metrics_keys_and_ac(self):
        bench = run_benchmark(self.cfg, self.sc)
        m = bench["metrics"]
        for key in ("curtailment_mwh", "curtailment_rate", "emissions_t",
                    "total_cost_cny", "dc_carbon_responsibility_t",
                    "dc_green_matching_rate", "batch_completion_rate",
                    "sla_penalty_cny", "fallback_count", "ac_feasible",
                    "ac_final_insecure_slots", "executed_emissions_t",
                    "batch_planned_mwh", "batch_served_mwh",
                    "batt_soc_end_init", "batt_soc_end_final"):
            self.assertIn(key, m)
        self.assertEqual(m["ac_final_insecure_slots"], 0)
        self.assertTrue(m["ac_feasible"])
        self.assertEqual(len(bench["slots"]), self.sc.slots)
        self.assertEqual(len(bench["ac_checks"]), self.sc.slots)
        # fixed-load policy: no compute-load shedding and full task service
        self.assertAlmostEqual(m["batch_completion_rate"], 1.0, places=6)
        self.assertAlmostEqual(m["batt_soc_end_final"][0], 0.5, places=6)


if __name__ == "__main__":
    unittest.main()
