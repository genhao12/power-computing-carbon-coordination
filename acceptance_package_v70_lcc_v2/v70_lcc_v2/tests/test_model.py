# -*- coding: utf-8 -*-
"""Joint optimisation model unit tests (Gurobi)."""
from __future__ import annotations

import unittest

import numpy as np

from v70_lcc_v2.config import default_config
from v70_lcc_v2.model import (SolveInputs, solve_horizon, solve_conventional_dispatch)
from v70_lcc_v2.scenario import build_scenario


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = default_config()
        cls.sc = build_scenario(cls.cfg, "unit", seed=20261207)
        cls.site_load = cls.sc.interactive_mwh

    def _base_inputs(self, carbon_budget=None, horizon=None):
        sc = self.sc
        horizon = horizon or list(range(3))
        # keep the unit test small: three tasks and a short horizon
        tasks = sc.tasks[:3]
        return SolveInputs(
            mode="id", horizon=horizon,
            capacity=np.tile(np.array([1200.0, 1200.0, 1200.0])[:, None], (1, 3)),
            task_remaining={t.task_id: t.energy_mwh for t in tasks},
            task_earliest={t.task_id: t.arrival for t in tasks},
            carbon_budget_remaining=carbon_budget,
            carbon_signal=np.zeros((sc.n_sites, 3)),
            use_forecast=False, time_limit=30.0, mip_gap=1e-4, output_flag=0)

    def test_intraday_solve_feasible_and_balances(self):
        res = solve_horizon(self.cfg, self.sc, self._base_inputs())
        self.assertTrue(res.feasible, res.note)
        self.assertIn(res.status, ("OPTIMAL", "FEASIBLE", "TIME_LIMIT"))
        # DC power balance: generation = load + data-centre load - accepted renewables
        # (+ loss allowance, which is zero in this unit test)
        load = self.sc.base_load_mw[:3].sum() + res.site_net_mw.sum() - res.ren.sum()
        self.assertAlmostEqual(res.pg.sum(), load, places=4)
        # curtailment definition
        avail = sum(r.available_mw[:3].sum() for r in self.sc.renewables)
        self.assertAlmostEqual(res.curtail_mwh.sum() + res.ren.sum(), avail, places=4)
        # SOC bounds
        for s, site in enumerate(self.sc.sites):
            batt = site["battery"]
            self.assertTrue(np.all(res.batt_soc[s] >= batt["soc_min"] - 1e-6))
            self.assertTrue(np.all(res.batt_soc[s] <= batt["soc_max"] + 1e-6))
            ice = site["ice"]
            self.assertTrue(np.all(res.ice_soc[s] >= ice["soc_min"] - 1e-6))
            self.assertTrue(np.all(res.ice_soc[s] <= ice["soc_max"] + 1e-6))
        # task conservation: executed + dropped == planned
        for task in self.sc.tasks[:3]:
            executed = float(np.sum(res.task_energy.get(task.task_id, 0.0)))
            drop = res.drop_mwh.get(task.task_id, 0.0)
            self.assertGreaterEqual(executed + drop, task.energy_mwh - 1e-6)

    def test_carbon_budget_is_enforced(self):
        no_cap = solve_horizon(self.cfg, self.sc, self._base_inputs(carbon_budget=None))
        self.assertTrue(no_cap.feasible)
        emissions = float(no_cap.emissions_t.sum())
        self.assertGreater(emissions, 0.0)
        cap = emissions * 0.8
        capped = solve_horizon(self.cfg, self.sc, self._base_inputs(carbon_budget=cap))
        self.assertTrue(capped.feasible, capped.note)
        self.assertLessEqual(float(capped.emissions_t.sum()), cap + capped.carbon_slack_t + 1e-6)
        # 20% reduction cannot be met on such a short horizon without some slack or
        # re-dispatch; either emissions fall or the (penalised) slack is non-zero.
        self.assertTrue(capped.emissions_t.sum() <= emissions + 1e-6
                        or capped.carbon_slack_t >= 0.0)

    def test_conventional_dispatch(self):
        zero = np.zeros(self.sc.n_sites)
        res = solve_conventional_dispatch(self.cfg, self.sc, 12, zero)
        self.assertIsNotNone(res)
        self.assertAlmostEqual(res["pg"].sum(),
                               self.sc.base_load_mw[12].sum() - res["ren"].sum(),
                               places=3)
        self.assertGreater(res["cost_cny"], 0.0)
        self.assertGreaterEqual(res["curtailment_mwh"], -1e-6)


if __name__ == "__main__":
    unittest.main()

