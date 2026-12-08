# -*- coding: utf-8 -*-
"""Public-data adapter checks (fast; no Gurobi solve)."""
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from v70_lcc_v4.scenario_public import pv_power_pu, wind_power_pu


class TestPublicData(unittest.TestCase):
    def test_wind_power_curve(self):
        self.assertEqual(float(wind_power_pu([0, 2, 25, 30])[0]), 0.0)
        self.assertAlmostEqual(float(wind_power_pu([12])[0]), 1.0, places=6)
        self.assertEqual(float(wind_power_pu([25])[0]), 0.0)

    def test_pv_temperature_derate(self):
        self.assertEqual(float(pv_power_pu([0])[0]), 0.0)
        self.assertGreater(float(pv_power_pu([0.8], 25)[0]), 0.5)
        self.assertLess(float(pv_power_pu([0.8], 40)[0]),
                        float(pv_power_pu([0.8], 25)[0]))

    def test_a2_and_alibaba_inputs(self):
        root = Path(__file__).resolve().parents[2]
        a2 = pd.read_csv(root / "data_processed" / "liu_a2_curves.csv")
        tasks = pd.read_csv(root / "data_processed" / "alibaba_v2020_24h.csv")
        self.assertEqual(len(a2), 24)
        self.assertEqual(len(tasks), 30)
        for col in ("wind_mps", "ghi_pv_kw_m2"):
            self.assertIn(col, a2.columns)
        for col in ("task_id", "arrival_slot", "deadline_slot",
                    "energy_mwh", "data_gb", "origin_site"):
            self.assertIn(col, tasks.columns)
        self.assertTrue(np.all(tasks["deadline_slot"] >= tasks["arrival_slot"]))


if __name__ == "__main__":
    unittest.main()
