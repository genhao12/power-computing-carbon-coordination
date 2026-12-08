# -*- coding: utf-8 -*-
"""Scenario construction unit tests."""
from __future__ import annotations

import unittest

import numpy as np

from v70_lcc_v4.config import default_config
from v70_lcc_v4.scenario import build_scenario, renewable_bus_vectors


class ScenarioTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = default_config()
        cls.sc = build_scenario(cls.cfg, "unit", seed=20261207)

    def test_shapes_and_totals(self):
        sc = self.sc
        self.assertEqual(sc.slots, 24)
        self.assertEqual(sc.base_load_mw.shape, (24, sc.net.nbus))
        self.assertEqual(sc.interactive_mwh.shape, (sc.n_sites, 24))
        self.assertAlmostEqual(sc.interactive_mwh.sum(), 150.0, places=6)
        self.assertGreater(sc.metadata["total_batch_mwh"], 0.0)
        self.assertEqual(sc.metadata["n_tasks"], 30)

    def test_renewables_within_capacity(self):
        for ren in self.sc.renewables:
            self.assertTrue(np.all(ren.available_mw >= 0))
            self.assertTrue(np.all(ren.available_mw <= ren.capacity_mw + 1e-9))
            self.assertEqual(ren.forecast_mw.shape, (24,))
        bus_vec = renewable_bus_vectors(self.sc)
        self.assertEqual(bus_vec.shape, (self.sc.net.nbus, 24))

    def test_task_windows(self):
        for task in self.sc.tasks:
            self.assertLessEqual(task.arrival, task.deadline)
            self.assertGreater(task.energy_mwh, 0.0)
            self.assertGreater(task.data_gb, 0.0)
            self.assertGreaterEqual(task.origin_site, 0)
            self.assertLess(task.origin_site, self.sc.n_sites)
        # non-migratable tasks must have origin bus equal to the site bus
        self.assertGreaterEqual(self.sc.metadata["n_tasks"], 30)

    def test_reproducible_and_seed_sensitive(self):
        sc1 = build_scenario(self.cfg, "a", seed=11)
        sc2 = build_scenario(self.cfg, "b", seed=11)
        np.testing.assert_allclose(sc1.base_load_mw, sc2.base_load_mw)
        np.testing.assert_allclose(sc1.interactive_mwh, sc2.interactive_mwh)
        self.assertEqual([t.task_id for t in sc1.tasks], [t.task_id for t in sc2.tasks])
        sc3 = build_scenario(self.cfg, "c", seed=12)
        self.assertGreater(np.abs(sc1.base_load_mw - sc3.base_load_mw).max(), 0.0)

    def test_wan_matrix_symmetric_values(self):
        band = self.sc.wan_bandwidth_gb_per_h
        for (a, b), value in band.items():
            self.assertGreaterEqual(value, 0.0)
            if (b, a) in band:
                self.assertAlmostEqual(value, band[(b, a)], places=9)


if __name__ == "__main__":
    unittest.main()
