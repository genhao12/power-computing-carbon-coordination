# -*- coding: utf-8 -*-
"""Unit tests for the v70_lcc_v5 experiment layer (fast, no full-day runs)."""
from __future__ import annotations

import unittest

import numpy as np

from v70_lcc_v5 import analysis_v5
from v70_lcc_v5.abc import GROUP_LABELS, prepare_scenario
from v70_lcc_v5.config import PACKAGE_VERSION, default_config
from v70_lcc_v5.model import SolveInputs, solve_horizon
from v70_lcc_v5.scenario import build_scenario


class TestConfig(unittest.TestCase):
    def test_package_version(self):
        cfg = default_config()
        self.assertEqual(PACKAGE_VERSION, "v70_lcc_v5")
        self.assertEqual(cfg["package_version"], PACKAGE_VERSION)

    def test_abc_groups_declared(self):
        cfg = default_config()
        groups = cfg["abc_experiment"]["groups"]
        self.assertEqual(groups, ["A_fixed_task", "B_flexible_locked_schedule",
                                  "C_full_linkage"])
        self.assertEqual(cfg["abc_experiment"]["diagnostic_days"],
                         ["2023-03-27", "2023-12-19"])
        self.assertEqual(cfg["abc_experiment"]["e6_waits_h"], [0, 1, 2, 4])

    def test_heat_disabled_by_default(self):
        cfg = default_config()
        scenario = prepare_scenario(build_scenario(cfg))
        for site in scenario.sites:
            self.assertFalse(site["heat"]["enabled"])

    def test_group_labels(self):
        self.assertEqual(GROUP_LABELS["A"], "A_fixed_task")
        self.assertNotIn("D", GROUP_LABELS)


class TestFixedCapacity(unittest.TestCase):
    """The day-ahead MILP must honour a pinned server-count plan (group B)."""

    def test_day_ahead_uses_pinned_capacity(self):
        cfg = default_config()
        cfg["solver"]["threads"] = 1
        cfg["solver"]["time_limit"] = 60.0
        scenario = prepare_scenario(build_scenario(cfg))
        sites = scenario.sites
        pin = np.array([[float(s_max) for _ in range(scenario.slots)]
                        for s_max in (1800.0, 1700.0, 1500.0)])
        inp = SolveInputs(
            mode="da", horizon=list(range(scenario.slots)),
            task_remaining={t.task_id: t.energy_mwh for t in scenario.tasks},
            task_earliest={t.task_id: t.arrival for t in scenario.tasks},
            fixed_capacity=pin, use_forecast=True,
            time_limit=float(cfg["solver"]["time_limit"]), mip_gap=1e-3)
        result = solve_horizon(cfg, scenario, inp)
        self.assertTrue(result.feasible, result.status)
        np.testing.assert_allclose(result.server_count, pin, atol=1e-9)
        # site IT load follows the pinned server count through the idle term
        idle = np.array([s["p_idle_kw_per_server"] / 1000.0 for s in sites])
        self.assertTrue(np.all(result.it_load_mw >= idle[:, None] * pin - 1e-6))


class TestPairedStats(unittest.TestCase):
    def test_known_delta(self):
        stats = analysis_v5.paired_stats([-2.0, -1.0, 0.0, 1.0])
        self.assertEqual(stats["n"], 4)
        self.assertAlmostEqual(stats["mean"], -0.5)
        self.assertEqual(stats["improved"], 2)
        self.assertEqual(stats["unchanged"], 1)
        self.assertEqual(stats["worsened"], 1)

    def test_empty(self):
        stats = analysis_v5.paired_stats([])
        self.assertEqual(stats["n"], 0)

    def test_missing_values_are_skipped(self):
        stats = analysis_v5.paired_stats([-1.0, float("nan"), -3.0])
        self.assertEqual(stats["n"], 2)
        self.assertAlmostEqual(stats["mean"], -2.0)


class TestFormatting(unittest.TestCase):
    def test_near_zero_is_normalised(self):
        self.assertEqual(analysis_v5._fmt(-1e-12), "0.00")
        self.assertEqual(analysis_v5._fmt(1.234, 1), "1.2")
        self.assertEqual(analysis_v5._fmt(float("nan")), "—")


if __name__ == "__main__":
    unittest.main()
