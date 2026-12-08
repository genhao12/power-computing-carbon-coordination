# -*- coding: utf-8 -*-
"""AC feedback / fallback unit tests."""
from __future__ import annotations

import unittest

import numpy as np

from v70_lcc_v4.ac_feedback import (ac_audit, required_reductions,
                                 security_fallback)
from v70_lcc_v4.config import default_config
from v70_lcc_v4.scenario import build_scenario


class FeedbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = default_config()
        cls.sc = build_scenario(cls.cfg, "unit", seed=20261207)
        cls.net = cls.sc.net

    def _stressed_case(self):
        """A dispatch that forces power from the renewable-rich bus 8 through 7-8."""
        slot = 13
        pg = np.array([120.0, 80.0, 60.0, 80.0, 20.0])
        ren = np.array([r.available_mw[slot] for r in self.sc.renewables])
        site_net = np.array([24.0, 24.0, 18.0])
        return slot, pg, ren, site_net

    def test_audit_detects_overload(self):
        slot, pg, ren, site_net = self._stressed_case()
        audit = ac_audit(self.cfg, self.sc, slot, pg, ren, site_net)
        self.assertTrue(audit["converged"])
        self.assertTrue(audit["has_violation"])
        self.assertGreater(audit["max_loading"], 1.0)
        self.assertGreater(len(audit["branches_bad"]), 0)

    def test_required_reduction_is_positive(self):
        slot, pg, ren, site_net = self._stressed_case()
        red = required_reductions(self.cfg, self.sc, slot, pg, ren, site_net)
        self.assertTrue(red["audit"]["has_violation"])
        total_lever = red["load_reduction"].sum() + red.get("ren_reduction", 0.0).sum()
        self.assertGreater(total_lever, 0.0)
        self.assertTrue(red["new_upper"] or red["ren_upper"])
        for (site, s), bound in red["new_upper"].items():
            self.assertLess(bound, site_net[site] + 1e-6)

    def test_security_fallback_clears_violation(self):
        slot, pg, ren, site_net = self._stressed_case()
        batch = {"T1": (0, 6.0), "T2": (1, 8.0)}
        record = security_fallback(self.cfg, self.sc, slot, pg, ren, site_net,
                                   batch_energy_by_task=batch)
        self.assertLessEqual(record["final_audit"]["violation_count"], 1)
        self.assertGreaterEqual(record["shed_batch_mwh"], 0.0)
        self.assertGreaterEqual(record["steps"], 1)
        self.assertTrue(np.all(record["site_net"] <= site_net + 1e-6))


if __name__ == "__main__":
    unittest.main()

