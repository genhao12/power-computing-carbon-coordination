# -*- coding: utf-8 -*-
"""Tests for the M0–M5 comparison protocol and the carbon mechanisms.

These tests freeze the paper-level interface added in Milestone 1:

* the six comparison modes and their mechanism flags;
* the ``carbon_mechanism`` switch (``price_driven`` / ``exogenous_cap``) and the
  removal of the ex-post "97% of the no-budget arm" calibration;
* the ex-ante ``lambda_c x nodal carbon intensity`` term inside the MILP
  objective;
* the global heat switch (main experiments are electric-computing-carbon only);
* the WGAN-guided ``risk_aware`` reserve layer;
* the runtime/convergence statistics written to ``runtime_metrics.json``.
"""
import inspect
import unittest
from pathlib import Path

import numpy as np

from v70_lcc_v4.config import (MODE_SEQUENCE, MODE_SPECS, default_config,
                               load_config, mode_specs, normalize_mode)
from v70_lcc_v4.model import (PENALTY_AC_PER_MW, PENALTY_CARBON_PER_T,
                              PENALTY_DROP_PER_MWH, SolveInputs, solve_horizon)
from v70_lcc_v4.runner import (SolveMeter, _runtime_row, apply_risk_aware_reserve,
                               resolve_carbon_plan, run_arm, task_rows_for)
from v70_lcc_v4.scenario import build_scenario

ROOT = Path(__file__).resolve().parents[2]
BASE_JSON = ROOT / "v70_lcc_v4" / "configs" / "base.json"


class TestModeRegistry(unittest.TestCase):
    def test_six_modes_in_fixed_order(self):
        self.assertEqual(len(MODE_SEQUENCE), 6)
        self.assertEqual(MODE_SEQUENCE,
                         ("M0_benchmark", "M1_fixed_task", "M2_no_carbon",
                          "M3_no_ac_fb", "M4_linked", "M5_risk_aware"))
        self.assertEqual(set(MODE_SPECS), set(MODE_SEQUENCE))
        specs = mode_specs()
        self.assertEqual([name for name, _ in specs], list(MODE_SEQUENCE))

    def test_mode_mechanism_flags(self):
        m0 = MODE_SPECS["M0_benchmark"]
        self.assertEqual(m0["kind"], "benchmark")
        self.assertTrue(m0["fixed_tasks"])
        self.assertFalse(m0["storage_dispatch"])
        self.assertFalse(m0["migration"])
        self.assertFalse(m0["carbon_signal"])
        self.assertFalse(m0["carbon_constraint"])
        self.assertFalse(m0["line_feedback"])

        m1 = MODE_SPECS["M1_fixed_task"]
        self.assertTrue(m1["fixed_tasks"])
        self.assertTrue(m1["storage_dispatch"])
        self.assertFalse(m1["migration"])
        self.assertTrue(m1["carbon_signal"])
        self.assertTrue(m1["line_feedback"])

        m2 = MODE_SPECS["M2_no_carbon"]
        self.assertTrue(m2["migration"])
        self.assertFalse(m2["carbon_signal"])
        self.assertFalse(m2["carbon_constraint"])
        self.assertTrue(m2["line_feedback"])

        m3 = MODE_SPECS["M3_no_ac_fb"]
        self.assertTrue(m3["carbon_signal"])
        self.assertFalse(m3["line_feedback"])

        m4 = MODE_SPECS["M4_linked"]
        self.assertTrue(m4["migration"] and m4["line_feedback"]
                        and m4["carbon_signal"] and m4["carbon_constraint"])

        m5 = MODE_SPECS["M5_risk_aware"]
        self.assertTrue(m5["risk_reserve"])
        self.assertIn("risk_aware", m5["label"])
        self.assertIn("NOT a full two-stage Wasserstein DRO", m5["description"])

    def test_legacy_aliases_map_to_canonical_modes(self):
        mapping = {"benchmark": "M0_benchmark",
                   "fixed_task_same_objective": "M1_fixed_task",
                   "no_carbon_budget": "M2_no_carbon",
                   "no_line_feedback": "M3_no_ac_fb",
                   "linked": "M4_linked",
                   "full_linkage": "M4_linked",
                   "risk_aware": "M5_risk_aware"}
        for legacy, canonical in mapping.items():
            self.assertEqual(normalize_mode(legacy), canonical)
            self.assertEqual(normalize_mode(canonical), canonical)
        with self.assertRaises(ValueError):
            normalize_mode("not_a_mode")

    def test_runner_arm_interface_exposes_protocol_switches(self):
        params = inspect.signature(run_arm).parameters
        for name in ("carbon_signal", "carbon_price_cny_per_t", "risk_reserve",
                     "fixed_tasks", "line_feedback", "carbon_cap", "mode_name",
                     "carbon_meta", "flags"):
            self.assertIn(name, params)


class TestCarbonMechanism(unittest.TestCase):
    def test_base_config_is_price_driven_without_cap(self):
        cfg = load_config(str(BASE_JSON))
        self.assertEqual(cfg["carbon_mechanism"], "price_driven")
        self.assertEqual(cfg["carbon"]["mechanism"], "price_driven")
        self.assertEqual(cfg["carbon_scope"], "system_plus_dc")
        self.assertAlmostEqual(cfg["carbon"]["carbon_price_cny_per_t"], 150.0)
        self.assertFalse(cfg["carbon"]["budget_enabled"])
        plan = resolve_carbon_plan(cfg, m0_emissions_t=3265.46)
        self.assertEqual(plan["mechanism"], "price_driven")
        self.assertEqual(plan["scope"], "system_plus_dc")
        self.assertIsNone(plan["cap_t"])
        self.assertAlmostEqual(plan["carbon_price_cny_per_t"], 150.0)
        self.assertIn("ex ante", plan["cap_source"])

    def test_top_level_carbon_mechanism_switch_wins(self):
        cfg = default_config()
        cfg["carbon_mechanism"] = "exogenous_cap"
        cfg["carbon"]["mechanism"] = "price_driven"   # mirrored legacy field ignored
        plan = resolve_carbon_plan(cfg, m0_emissions_t=1000.0)
        self.assertEqual(plan["mechanism"], "exogenous_cap")
        self.assertAlmostEqual(plan["cap_t"], 970.0)

    def test_unknown_carbon_scope_is_rejected(self):
        cfg = default_config()
        cfg["carbon_scope"] = "somewhere"
        with self.assertRaises(ValueError):
            resolve_carbon_plan(cfg, m0_emissions_t=1000.0)

    def test_exogenous_cap_is_relative_to_m0_emissions(self):
        cfg = default_config()
        cfg["carbon_mechanism"] = "exogenous_cap"
        cfg["carbon"]["mechanism"] = "exogenous_cap"
        cfg["carbon"]["exogenous_cap_reduction"] = 0.05
        plan = resolve_carbon_plan(cfg, m0_emissions_t=1000.0)
        self.assertAlmostEqual(plan["cap_t"], 950.0)
        self.assertEqual(plan["carbon_price_cny_per_t"], 0.0)
        self.assertAlmostEqual(plan["cap_reduction_vs_m0"], 0.05)
        with self.assertRaises(ValueError):
            # the exogenous cap needs the M0 reference; it may not be guessed
            resolve_carbon_plan(cfg, m0_emissions_t=None)

    def test_no_carbon_mode_switches_everything_off(self):
        cfg = load_config(str(BASE_JSON))
        plan = resolve_carbon_plan(cfg, m0_emissions_t=3000.0, use_carbon=False)
        self.assertEqual(plan["mechanism"], "none")
        self.assertIsNone(plan["cap_t"])
        self.assertEqual(plan["carbon_price_cny_per_t"], 0.0)

    def test_no_ex_post_97_percent_calibration_remains(self):
        cfg = load_config(str(BASE_JSON))
        plan = resolve_carbon_plan(cfg, m0_emissions_t=3265.46)
        self.assertNotIn("0.97", plan["cap_source"])
        self.assertNotIn("no-budget", plan["cap_source"])
        # the legacy field still exists for auxiliary scripts but is not used
        self.assertIn("budget_reduction", cfg["carbon"])

    def test_carbon_price_term_is_inside_the_objective(self):
        cfg = default_config()
        cfg["carbon"]["mechanism"] = "price_driven"
        cfg["carbon"]["carbon_price_cny_per_t"] = 50.0
        cfg["carbon_scope"] = "system_plus_dc"
        scenario = build_scenario(cfg, "price_term", seed=cfg["seed"])
        T = scenario.slots
        signal = np.full((scenario.n_sites, T), 0.5)      # tCO2/MWh
        inp = SolveInputs(
            mode="da", horizon=list(range(T)),
            task_remaining={t.task_id: t.energy_mwh for t in scenario.tasks},
            task_earliest={t.task_id: t.arrival for t in scenario.tasks},
            carbon_signal=signal, carbon_price_cny_per_t=50.0,
            carbon_scope="system_plus_dc",
            use_forecast=True, time_limit=120.0, mip_gap=1e-4)
        res = solve_horizon(cfg, scenario, inp)
        self.assertTrue(res.feasible, res.status)
        terms = res.terms
        w = cfg["objective"]
        self.assertEqual(terms["carbon_scope"], "system_plus_dc")
        self.assertAlmostEqual(terms["carbon_price_system_cost_cny"],
                               50.0 * terms["emissions_t"], places=4)
        self.assertAlmostEqual(terms["carbon_price_dc_cost_cny"],
                               50.0 * terms["nodal_signal_t"], places=4)
        self.assertAlmostEqual(terms["carbon_price_cost_cny"],
                               terms["carbon_price_system_cost_cny"]
                               + terms["carbon_price_dc_cost_cny"], places=4)
        self.assertGreater(terms["nodal_signal_t"], 0.0)
        expected = (w["w_curtail"] * terms["curtailment_mwh"]
                    + w["w_cost"] * (terms["generation_cost_cny"]
                                     + terms["server_cost_cny"]
                                     + terms["storage_cost_cny"]
                                     + terms["migration_cost_cny"]
                                     + terms["carbon_price_cost_cny"])
                    + w["w_emissions"] * terms["emissions_t"]
                    + w["w_nodal"] * terms["nodal_signal_t"]
                    + PENALTY_CARBON_PER_T * terms["carbon_slack_t"]
                    + PENALTY_AC_PER_MW * terms["ac_slack_mw"]
                    + PENALTY_DROP_PER_MWH * terms["drop_mwh"])
        self.assertAlmostEqual(res.objective, expected, places=4)

    def test_dc_only_scope_excludes_the_system_term(self):
        cfg = default_config()
        cfg["carbon_scope"] = "dc_only"
        cfg["carbon"]["carbon_price_cny_per_t"] = 50.0
        scenario = build_scenario(cfg, "price_dc_only", seed=cfg["seed"])
        T = scenario.slots
        inp = SolveInputs(
            mode="da", horizon=list(range(T)),
            task_remaining={t.task_id: t.energy_mwh for t in scenario.tasks},
            task_earliest={t.task_id: t.arrival for t in scenario.tasks},
            carbon_signal=np.full((scenario.n_sites, T), 0.5),
            carbon_price_cny_per_t=50.0, carbon_scope="dc_only",
            use_forecast=True, time_limit=120.0, mip_gap=1e-4)
        res = solve_horizon(cfg, scenario, inp)
        self.assertTrue(res.feasible, res.status)
        self.assertEqual(res.terms["carbon_scope"], "dc_only")
        self.assertAlmostEqual(res.terms["carbon_price_system_cost_cny"], 0.0)
        self.assertAlmostEqual(res.terms["carbon_price_cost_cny"],
                               res.terms["carbon_price_dc_cost_cny"], places=4)
        self.assertAlmostEqual(res.terms["carbon_price_cost_cny"],
                               50.0 * res.terms["nodal_signal_t"], places=4)


class TestHeatSwitch(unittest.TestCase):
    def test_main_config_strips_heat(self):
        cfg = load_config(str(BASE_JSON))
        self.assertFalse(cfg["heat"]["enabled"])
        scenario = build_scenario(cfg, "no_heat", seed=cfg["seed"])
        self.assertTrue(all(not site["heat"]["enabled"] for site in scenario.sites))
        self.assertEqual(scenario.metadata["heat_enabled"], [False] * scenario.n_sites)

    def test_heat_can_be_reenabled_or_overridden_per_site(self):
        cfg = load_config(str(BASE_JSON))
        cfg["heat"]["enabled"] = True
        scenario = build_scenario(cfg, "heat_on", seed=cfg["seed"])
        self.assertTrue(all(site["heat"]["enabled"] for site in scenario.sites))
        # an explicit per-site value always wins (used by the heat appendix)
        cfg["sites"][0]["heat"] = {"enabled": False}
        scenario = build_scenario(cfg, "heat_mixed", seed=cfg["seed"])
        self.assertFalse(scenario.sites[0]["heat"]["enabled"])
        self.assertTrue(scenario.sites[1]["heat"]["enabled"])


class TestRiskAwareReserve(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = load_config(str(BASE_JSON))
        cls.scenario = build_scenario(cls.cfg, "risk", seed=cls.cfg["seed"])
        cls.npz = ROOT / str(cls.cfg["risk_aware"]["profiles_path"])
        if not cls.npz.exists():
            raise unittest.SkipTest("WGAN scenario file is not available")

    def test_reserve_derates_forecast_only_by_default(self):
        tightened = apply_risk_aware_reserve(self.cfg, self.scenario)
        meta = tightened.metadata["risk_aware"]
        self.assertEqual(meta["apply_to"], "forecast")
        self.assertEqual(meta["label"], "WGAN-guided risk-aware reserve")
        self.assertIn("not a full two-stage Wasserstein DRO", meta["note"])
        factors = meta["energy_tightness_factors"]
        self.assertEqual(set(factors), {"wind", "pv_system", "pv_idc"})
        for value in factors.values():
            self.assertGreater(value, 0.0)
            self.assertLessEqual(value, 1.0)
        # realised availability is untouched, the day-ahead forecast is reduced
        for base_ren, new_ren in zip(self.scenario.renewables, tightened.renewables):
            np.testing.assert_allclose(new_ren.available_mw, base_ren.available_mw)
            self.assertLessEqual(float(new_ren.forecast_mw.sum()),
                                 float(base_ren.forecast_mw.sum()) + 1e-9)

    def test_reserve_can_be_applied_to_both_profiles(self):
        cfg = load_config(str(BASE_JSON))
        cfg["risk_aware"]["apply_to"] = "both"
        tightened = apply_risk_aware_reserve(cfg, self.scenario)
        self.assertEqual(tightened.metadata["risk_aware"]["apply_to"], "both")
        self.assertLess(float(sum(r.available_mw.sum() for r in tightened.renewables)),
                        float(sum(r.available_mw.sum() for r in self.scenario.renewables)))


class TestRuntimeAndTaskRows(unittest.TestCase):
    def test_solve_meter_and_runtime_row(self):
        meter = SolveMeter("day_ahead")

        class FakeResult:
            runtime = 1.5
            gurobi_runtime = 1.2
            status = "OPTIMAL"

        meter.add(FakeResult())
        data = meter.as_dict()
        self.assertEqual(data["calls"], 1)
        self.assertAlmostEqual(data["gurobi_s"], 1.2)
        self.assertEqual(data["status_counts"], {"OPTIMAL": 1})
        meter.add_conv({"runtime_s": 0.5, "status": "OPTIMAL"})
        self.assertAlmostEqual(meter.as_dict()["wall_s"], 2.0)
        row = _runtime_row("M4_linked", {
            "runtime_s": 10.0, "day_ahead_time_s": 2.0, "intraday_time_s": 8.0,
            "milp_time_s": 3.0, "gurobi_time_s": 2.0, "ac_feedback_rounds": 4,
            "ac_audit_rounds": 48, "fallback_count": 1,
            "solver_status_counts": {"OPTIMAL": 3}})
        for key in ("milp_time_s", "day_ahead_time_s", "intraday_time_s",
                    "ac_feedback_rounds", "fallback_count"):
            self.assertIsNotNone(row[key])

    def test_task_rows_use_the_solved_scenario(self):
        cfg = load_config(str(BASE_JSON))
        scenario = build_scenario(cfg, "tasks", seed=cfg["seed"])
        rows = task_rows_for(cfg, scenario, {})
        self.assertEqual(len(rows), len(scenario.tasks))
        self.assertTrue(all(row["executed_mwh"] == 0.0 for row in rows))


if __name__ == "__main__":
    unittest.main()
