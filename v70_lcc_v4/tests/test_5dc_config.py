# -*- coding: utf-8 -*-
"""IEEE 14-bus FIVE data-centre (5-DC) configuration and model tests.

The 5-DC case is a *total-conservation* re-partition of the frozen
``exp1_main`` 3-DC system (``configs/base.json``): the same interactive energy,
the same number of batch tasks, the same server ceiling, the same storage
capacity and - critically - the same physical grid boundary.  These tests pin

1. the conserved totals and the exact 5-site parameter table,
2. the completeness/banding of the 5x5 WAN bandwidth matrix,
3. that the grid, carbon and solver inputs are inherited unchanged from
   ``exp1_main`` (base) and ``exp1_main/stress`` (stress),
4. that the scenario builder and the joint MILP work with five sites, and
5. that the shared modules stay site-count agnostic (no hard-coded
   ``DC-N`` / ``DC-C`` / ``DC-S`` assumptions).

They are additive: nothing in the existing 3-DC or IEEE-39 behaviour changes.
"""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

import numpy as np

from v70_lcc_v4.config import (FIVE_DC_CONFIG, FIVE_DC_STRESS_CONFIG,
                               FIVE_DC_STRESS_MATCHED_CONFIG, FIVE_DC_TOTALS,
                               FIVE_DC_WAN_LINKS, FIVE_DC_MATCHED_TASKS,
                               FIVE_DC_MATCHED_TASK_COUNTS, ROOT,
                               build_5dc_config, build_5dc_matched_stress_config,
                               five_dc_totals, load_config, stress_overrides)
from v70_lcc_v4.model import SolveInputs, solve_horizon
from v70_lcc_v4.scenario import build_scenario

CFG14_BASE = ROOT / "v70_lcc_v4" / "configs" / "base.json"
CFG14_STRESS = ROOT / "v70_lcc_v4" / "configs" / "stress.json"

SITE_SPEC = {
    "DC-NW": {"bus": 3, "pue": 1.32, "s_min": 250, "s_max": 1200,
              "battery": (3.5, 14.0), "ice": (2.0, 12.0),
              "interactive_daily_mwh": 25.0, "task_count": 6,
              "interactive_share": 0.50, "region": "northwest"},
    "DC-N": {"bus": 4, "pue": 1.35, "s_min": 250, "s_max": 1400,
             "battery": (4.5, 18.0), "ice": (2.5, 15.0),
             "interactive_daily_mwh": 35.0, "task_count": 6,
             "interactive_share": 0.55, "region": "north"},
    "DC-C": {"bus": 9, "pue": 1.30, "s_min": 250, "s_max": 1400,
             "battery": (4.0, 16.0), "ice": (2.0, 12.0),
             "interactive_daily_mwh": 30.0, "task_count": 6,
             "interactive_share": 0.50, "region": "central"},
    "DC-S": {"bus": 13, "pue": 1.40, "s_min": 250, "s_max": 1200,
             "battery": (3.5, 14.0), "ice": (1.5, 9.0),
             "interactive_daily_mwh": 30.0, "task_count": 6,
             "interactive_share": 0.45, "region": "south"},
    "DC-E": {"bus": 14, "pue": 1.38, "s_min": 250, "s_max": 1200,
             "battery": (3.5, 14.0), "ice": (1.5, 9.0),
             "interactive_daily_mwh": 30.0, "task_count": 6,
             "interactive_share": 0.45, "region": "east"},
}

# Near/adjacent links and the four long north-south links, per the task book.
NEAR_PAIRS = {frozenset(("DC-NW", "DC-N")), frozenset(("DC-NW", "DC-C")),
              frozenset(("DC-N", "DC-C")), frozenset(("DC-C", "DC-S")),
              frozenset(("DC-C", "DC-E")), frozenset(("DC-S", "DC-E"))}
LONG_PAIRS = {frozenset(("DC-NW", "DC-S")), frozenset(("DC-NW", "DC-E")),
              frozenset(("DC-N", "DC-S")), frozenset(("DC-N", "DC-E"))}


class FiveDCConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = build_5dc_config()
        cls.stress = build_5dc_config(stress=True)
        cls.cfg14 = load_config(str(CFG14_BASE))
        cls.stress14 = load_config(str(CFG14_STRESS))
        cls.totals = five_dc_totals(cls.cfg)

    # ------------------------------------------------------- total conservation
    def test_conserved_totals_base(self):
        t = self.totals
        self.assertEqual(t["n_sites"], 5)
        self.assertEqual(t["site_names"],
                         ["DC-NW", "DC-N", "DC-C", "DC-S", "DC-E"])
        self.assertAlmostEqual(t["interactive_daily_mwh"], 150.0, places=9)
        self.assertEqual(t["task_count"], 30)
        self.assertEqual(t["server_max"], 6400)
        self.assertAlmostEqual(t["battery_power_mw"], 19.0, places=9)
        self.assertAlmostEqual(t["battery_energy_mwh"], 76.0, places=9)
        self.assertAlmostEqual(t["ice_power_mw"], 9.5, places=9)
        self.assertAlmostEqual(t["ice_energy_mwh"], 57.0, places=9)
        self.assertEqual(t["n_wan_links"], 10)
        # the declared target table must agree with what the JSON really holds
        for key, expected in FIVE_DC_TOTALS.items():
            self.assertAlmostEqual(float(t[key]), float(expected), places=9,
                                   msg="%s" % key)

    def test_conservation_matches_frozen_3dc_system(self):
        cfg = self.cfg14
        self.assertAlmostEqual(
            float(sum(cfg["workload"]["interactive_daily_mwh"].values())),
            self.totals["interactive_daily_mwh"], places=9)
        self.assertEqual(int(sum(s["task_count"] for s in cfg["sites"])),
                         self.totals["task_count"])
        self.assertEqual(int(sum(s["s_max"] for s in cfg["sites"])),
                         self.totals["server_max"])

    def test_conserved_totals_stress(self):
        t = five_dc_totals(self.stress)
        self.assertEqual(t["site_names"], self.totals["site_names"])
        for key in ("interactive_daily_mwh", "task_count", "server_max",
                    "battery_power_mw", "battery_energy_mwh", "ice_power_mw",
                    "ice_energy_mwh", "n_wan_links"):
            self.assertAlmostEqual(float(t[key]), float(self.totals[key]),
                                   places=9, msg=key)

    # ------------------------------------------------------------ site table
    def test_site_parameter_table(self):
        sites = {s["name"]: s for s in self.cfg["sites"]}
        self.assertEqual(list(sites), list(SITE_SPEC))
        for name, spec in SITE_SPEC.items():
            site = sites[name]
            self.assertEqual(int(site["bus"]), spec["bus"], name)
            self.assertAlmostEqual(float(site["pue"]), spec["pue"], places=9, msg=name)
            self.assertEqual(int(site["s_min"]), spec["s_min"], name)
            self.assertEqual(int(site["s_max"]), spec["s_max"], name)
            self.assertEqual(int(site["task_count"]), spec["task_count"], name)
            self.assertAlmostEqual(float(site["interactive_share"]),
                                   spec["interactive_share"], places=9, msg=name)
            self.assertEqual(site["region"], spec["region"], name)
            self.assertAlmostEqual(float(site["battery"]["power_mw"]),
                                   spec["battery"][0], places=9, msg=name)
            self.assertAlmostEqual(float(site["battery"]["energy_mwh"]),
                                   spec["battery"][1], places=9, msg=name)
            self.assertAlmostEqual(float(site["ice"]["power_mw"]),
                                   spec["ice"][0], places=9, msg=name)
            self.assertAlmostEqual(float(site["ice"]["energy_mwh"]),
                                   spec["ice"][1], places=9, msg=name)
            daily = float(self.cfg["workload"]["interactive_daily_mwh"][name])
            self.assertAlmostEqual(daily, spec["interactive_daily_mwh"],
                                   places=9, msg=name)

    def test_sites_are_on_distinct_buses(self):
        buses = [int(s["bus"]) for s in self.cfg["sites"]]
        self.assertEqual(len(buses), len(set(buses)))
        self.assertTrue(all(1 <= b <= 14 for b in buses))

    # -------------------------------------------------------------- WAN matrix
    def test_wan_matrix_has_all_ten_bidirectional_links(self):
        band = self.cfg["workload"]["wan_bandwidth_gb_per_h"]
        names = [s["name"] for s in self.cfg["sites"]]
        self.assertEqual(len(band), 10, sorted(band))
        # every unordered pair appears exactly once, keyed "A|B"
        seen = set()
        for key, value in band.items():
            self.assertRegex(key, r"^[A-Za-z\-]+\|[A-Za-z\-]+$")
            left, right = key.split("|")
            self.assertIn(left, names)
            self.assertIn(right, names)
            self.assertNotEqual(left, right)
            pair = frozenset((left, right))
            self.assertNotIn(pair, seen, "duplicate link %s" % key)
            seen.add(pair)
            self.assertGreater(float(value), 0.0, key)
        self.assertEqual(seen, NEAR_PAIRS | LONG_PAIRS)
        self.assertEqual(len(NEAR_PAIRS | LONG_PAIRS), 10)

    def test_wan_bandwidth_bands(self):
        band = self.cfg["workload"]["wan_bandwidth_gb_per_h"]
        for key, value in band.items():
            pair = frozenset(key.split("|"))
            value = float(value)
            if pair in NEAR_PAIRS:
                self.assertTrue(180.0 <= value <= 200.0,
                                "near link %s out of [180,200]: %s" % (key, value))
            else:
                self.assertTrue(140.0 <= value <= 160.0,
                                "long link %s out of [140,160]: %s" % (key, value))
        # the three pairs that also exist in the 3-DC case keep exp1_main's value
        base_band = self.cfg14["workload"]["wan_bandwidth_gb_per_h"]
        for key in ("DC-N|DC-C", "DC-N|DC-S", "DC-C|DC-S"):
            self.assertAlmostEqual(float(band[key]), float(base_band[key]), places=9,
                                   msg=key)
        # the canonical table in config.py must agree with the JSON artifact
        for left, right, value, kind in FIVE_DC_WAN_LINKS:
            stored = band.get("%s|%s" % (left, right))
            if stored is None:
                stored = band.get("%s|%s" % (right, left))
            self.assertIsNotNone(stored, "%s|%s missing" % (left, right))
            self.assertAlmostEqual(float(stored), float(value), places=9)
            self.assertIn(kind, ("near", "long"))

    def test_migration_parameters(self):
        for cfg, delay in ((self.cfg, [2, 8]), (self.stress, [3, 8])):
            wl = cfg["workload"]
            self.assertAlmostEqual(float(wl["migration_energy_mwh_per_gb"]),
                                   0.002, places=9)
            self.assertAlmostEqual(float(wl["migration_cost_cny_per_gb"]),
                                   0.5, places=9)
            self.assertAlmostEqual(float(wl["batch_migratable_share"]),
                                   0.80, places=9)
            self.assertEqual([int(v) for v in wl["batch_delay_range"]], delay)

    # ------------------------------------------- inherited from exp1_main (3-DC)
    def test_grid_boundary_inherited_from_exp1_base(self):
        for key in ("branch_rating_mva", "vg_cap", "v_min", "v_max",
                    "flow_limit_factor", "q_load_factor"):
            self.assertEqual(self.cfg["network"][key],
                             self.cfg14["network"][key], key)
        for key in ("emission_factor_t_per_mwh", "cost_segments"):
            self.assertEqual(self.cfg["generation"][key],
                             self.cfg14["generation"][key], key)
        self.assertEqual(self.cfg["renewables"], self.cfg14["renewables"])
        self.assertEqual(self.cfg["load"]["daily_shape"],
                         self.cfg14["load"]["daily_shape"])
        self.assertEqual(self.cfg["load"]["scale"], self.cfg14["load"]["scale"])

    def test_carbon_and_heat_inputs_inherited_from_exp1(self):
        for cfg in (self.cfg, self.stress):
            self.assertEqual(cfg["carbon_mechanism"], "price_driven")
            self.assertEqual(cfg["carbon_scope"], "system_plus_dc")
            self.assertAlmostEqual(
                float(cfg["carbon"]["carbon_price_cny_per_t"]), 150.0, places=9)
            self.assertFalse(bool(cfg["heat"]["enabled"]))
            self.assertEqual(cfg["carbon_mechanism"], self.cfg14["carbon_mechanism"])
            self.assertEqual(cfg["carbon_scope"], self.cfg14["carbon_scope"])
            self.assertAlmostEqual(
                float(cfg["carbon"]["carbon_price_cny_per_t"]),
                float(self.cfg14["carbon"]["carbon_price_cny_per_t"]), places=9)

    def test_storage_and_server_parameters_match_exp1(self):
        ref = self.cfg14["sites"][0]
        for site in self.cfg["sites"]:
            self.assertEqual(site["p_idle_kw_per_server"],
                             ref["p_idle_kw_per_server"])
            self.assertEqual(site["p_load_kw_per_server"],
                             ref["p_load_kw_per_server"])
            self.assertEqual(site["server_cost_cny_per_server_h"],
                             ref["server_cost_cny_per_server_h"])
            for kind in ("battery", "ice"):
                for key in ("eta_ch", "eta_dis", "soc_min", "soc_max",
                            "soc_init", "cost_cny_per_mwh"):
                    self.assertEqual(site[kind][key], ref[kind][key],
                                     "%s.%s.%s" % (site["name"], kind, key))
            self.assertEqual(site["ice"]["enabled"], ref["ice"]["enabled"])

    def test_solver_settings_frozen(self):
        for cfg in (self.cfg, self.stress):
            self.assertAlmostEqual(float(cfg["solver"]["mip_gap"]), 1e-3, places=12)
            self.assertEqual(int(cfg["solver"]["threads"]), 1)

    def test_objective_weights_match_exp1(self):
        for key in ("w_curtail", "w_cost", "w_emissions", "w_nodal", "w_drop"):
            self.assertEqual(self.cfg["objective"][key],
                             self.cfg14["objective"][key], key)

    # ------------------------------------------------ same boundary as 3-DC stress
    def test_stress_boundary_is_the_3dc_stress_boundary(self):
        expected = [float(v) for v in stress_overrides()["network"]["branch_rating_mva"]]
        got = [float(v) for v in self.stress["network"]["branch_rating_mva"]]
        self.assertEqual(got, expected)
        # and identical to the frozen file-based 3-DC stress case
        self.assertEqual(got,
                         [float(v) for v in self.stress14["network"]["branch_rating_mva"]])
        self.assertEqual(len(stress_overrides()["network"]["branch_rating_mva"]), 20)

    def test_stress_tightens_only_the_south_corridor(self):
        base = [float(v) for v in self.cfg["network"]["branch_rating_mva"]]
        stress = [float(v) for v in self.stress["network"]["branch_rating_mva"]]
        tightened = [i for i, (a, b) in enumerate(zip(base, stress)) if a != b]
        base14 = [float(v) for v in self.cfg14["network"]["branch_rating_mva"]]
        stress14 = [float(v) for v in self.stress14["network"]["branch_rating_mva"]]
        tightened14 = [i for i, (a, b) in enumerate(zip(base14, stress14)) if a != b]
        self.assertEqual(tightened, tightened14)
        self.assertTrue(tightened)
        self.assertTrue(all(b <= a for a, b in zip(base, stress)))
        self.assertEqual(self.stress["load"]["scale"], self.cfg14["load"]["scale"])

    def test_stress_keeps_the_conserved_workload_split(self):
        self.assertEqual(
            [s["name"] for s in self.stress["sites"]],
            [s["name"] for s in self.cfg["sites"]])
        for left, right in zip(self.stress["sites"], self.cfg["sites"]):
            self.assertEqual(left["task_count"], right["task_count"])
            self.assertEqual(left["s_max"], right["s_max"])
        self.assertEqual(self.stress["workload"]["interactive_daily_mwh"],
                         self.cfg["workload"]["interactive_daily_mwh"])
        self.assertNotIn("task_count_override", self.stress["workload"])

    # ---------------------------------------------------------------- scenario
    def test_config_files_are_valid_json(self):
        for path in (FIVE_DC_CONFIG, FIVE_DC_STRESS_CONFIG):
            self.assertTrue(Path(path).exists(), path)
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
            self.assertEqual(payload["package_version"], "v70_lcc_v4")
            self.assertIn("total-conservation", payload["_comment"])

    def test_scenario_builds_five_sites(self):
        sc = build_scenario(self.cfg, "unit_5dc", seed=self.cfg["seed"])
        self.assertEqual(sc.n_sites, 5)
        self.assertEqual([s["name"] for s in sc.sites], self.totals["site_names"])
        self.assertEqual(len(sc.tasks), 30)
        self.assertAlmostEqual(float(sc.interactive_mwh.sum()), 150.0, places=6)
        self.assertAlmostEqual(
            float(sc.metadata["total_interactive_mwh"]), 150.0, places=6)
        self.assertAlmostEqual(
            float(sum(t.energy_mwh for t in sc.tasks)),
            float(sc.metadata["total_batch_mwh"]), places=9)
        self.assertEqual(len(sc.wan_bandwidth_gb_per_h), 20)
        self.assertTrue(all(v > 0.0 for v in sc.wan_bandwidth_gb_per_h.values()))
        # symmetric resolution: "A|B" also covers "B|A"
        self.assertEqual(sc.wan_bandwidth_gb_per_h[(0, 1)],
                         sc.wan_bandwidth_gb_per_h[(1, 0)])
        # every task starts at one of the five sites
        for task in sc.tasks:
            self.assertLess(task.origin_site, 5)

    # ------------------------------------------------------------------- model
    def test_model_builds_and_solves_with_five_sites(self):
        cfg = self.cfg
        cfg = dict(cfg)
        cfg["solver"] = dict(cfg.get("solver") or {})
        cfg["solver"]["threads"] = 1
        sc = build_scenario(cfg, "unit_5dc_model", seed=cfg["seed"])
        horizon = list(range(4))
        tasks = sc.tasks[:5]
        cap = np.array([s["s_max"] for s in sc.sites], dtype=float)[:, None]
        inp = SolveInputs(
            mode="id", horizon=horizon,
            capacity=np.tile(cap, (1, len(horizon))),
            task_remaining={t.task_id: t.energy_mwh for t in tasks},
            task_earliest={t.task_id: t.arrival for t in tasks},
            carbon_signal=np.zeros((sc.n_sites, len(horizon))),
            carbon_price_cny_per_t=150.0, carbon_scope="system_plus_dc",
            use_forecast=False, time_limit=60.0, mip_gap=1e-3, threads=1,
            output_flag=0)
        res = solve_horizon(cfg, sc, inp)
        self.assertTrue(res.feasible, res.note)
        self.assertIn(res.status, ("OPTIMAL", "FEASIBLE", "TIME_LIMIT"))
        self.assertEqual(res.site_net_mw.shape, (5, len(horizon)))
        self.assertEqual(res.server_count.shape, (5, len(horizon)))
        self.assertEqual(res.batt_soc.shape, (5, len(horizon) + 1))
        self.assertEqual(res.ice_soc.shape, (5, len(horizon) + 1))
        # DC power balance on the horizon
        load = sc.base_load_mw[:len(horizon)].sum() + res.site_net_mw.sum() - res.ren.sum()
        self.assertAlmostEqual(res.pg.sum(), load, places=4)
        # five sites, each with a storage fleet
        for s, site in enumerate(sc.sites):
            self.assertGreaterEqual(res.batt_soc[s].min(),
                                    float(site["battery"]["soc_min"]) - 1e-6)
            self.assertLessEqual(res.batt_soc[s].max(),
                                 float(site["battery"]["soc_max"]) + 1e-6)

    def test_day_ahead_integer_build_with_five_sites(self):
        cfg = self.cfg
        sc = build_scenario(cfg, "unit_5dc_da", seed=cfg["seed"])
        horizon = list(range(6))
        tasks = sc.tasks[:6]
        inp = SolveInputs(
            mode="da", horizon=horizon,
            task_remaining={t.task_id: t.energy_mwh for t in tasks},
            task_earliest={t.task_id: t.arrival for t in tasks},
            carbon_signal=np.zeros((sc.n_sites, len(horizon))),
            use_forecast=True, time_limit=60.0, mip_gap=1e-3, threads=1,
            output_flag=0)
        res = solve_horizon(cfg, sc, inp)
        self.assertTrue(res.feasible, res.note)
        self.assertEqual(res.server_count.shape[0], 5)
        for s, site in enumerate(sc.sites):
            self.assertTrue(np.all(res.server_count[s] >= float(site["s_min"]) - 1e-6))
            self.assertTrue(np.all(res.server_count[s] <= float(site["s_max"]) + 1e-6))


class FiveDCMatchedStressTests(unittest.TestCase):
    """The workload-matched congested case (exactly 21 batch tasks).

    The frozen 3-DC ``exp1_main/stress`` arm runs ``task_count_override = 7`` on
    three sites = 21 batch tasks.  ``stress_5dc_matched.json`` reproduces that
    number (4/5/4/4/4) so the congested 3-DC vs 5-DC comparison is task-count
    aligned; everything else must stay identical to ``stress_5dc.json``.
    """

    @classmethod
    def setUpClass(cls):
        cls.cfg = build_5dc_matched_stress_config()
        cls.ref = build_5dc_config(stress=True)          # 30-task stress
        cls.cfg14_stress = load_config(str(CFG14_STRESS))

    # ------------------------------------------------------------- 21 tasks
    def test_exactly_21_batch_tasks(self):
        self.assertEqual(sum(int(s["task_count"]) for s in self.cfg["sites"]),
                         FIVE_DC_MATCHED_TASKS)
        self.assertEqual(FIVE_DC_MATCHED_TASKS, 21)
        self.assertEqual(
            {s["name"]: int(s["task_count"]) for s in self.cfg["sites"]},
            {"DC-NW": 4, "DC-N": 5, "DC-C": 4, "DC-S": 4, "DC-E": 4})
        self.assertEqual(five_dc_totals(self.cfg)["task_count"], 21)

    def test_task_count_matches_the_frozen_3dc_stress_case(self):
        override = int(self.cfg14_stress["workload"]["task_count_override"])
        n_sites = len(self.cfg14_stress["sites"])
        self.assertEqual(override * n_sites, 21)
        self.assertEqual(FIVE_DC_MATCHED_TASKS, override * n_sites)

    def test_no_task_count_override(self):
        self.assertNotIn("task_count_override", self.cfg["workload"])

    # ------------------------------------------- conserved physical envelope
    def test_conserved_physical_totals(self):
        totals = five_dc_totals(self.cfg)
        self.assertEqual(totals["n_sites"], 5)
        self.assertAlmostEqual(totals["interactive_daily_mwh"], 150.0, places=9)
        self.assertEqual(totals["server_max"], 6400)
        self.assertAlmostEqual(totals["battery_power_mw"], 19.0, places=9)
        self.assertAlmostEqual(totals["battery_energy_mwh"], 76.0, places=9)
        self.assertAlmostEqual(totals["ice_power_mw"], 9.5, places=9)
        self.assertAlmostEqual(totals["ice_energy_mwh"], 57.0, places=9)
        self.assertEqual(totals["n_wan_links"], 10)

    # --------------------------------- same south-corridor boundary as 3-DC
    def test_branch_ratings_identical_to_exp1_stress(self):
        got = [float(v) for v in self.cfg["network"]["branch_rating_mva"]]
        exp1 = [float(v) for v in self.cfg14_stress["network"]["branch_rating_mva"]]
        overrides = [float(v)
                     for v in stress_overrides()["network"]["branch_rating_mva"]]
        self.assertEqual(got, exp1)
        self.assertEqual(got, overrides)
        self.assertEqual(len(got), 20)
        # the five corridors whose rating really changes vs the base case
        # (MATPOWER case14 branch order: 3-4, 4-9, 6-13, 12-13, 13-14)
        base = [float(v) for v in build_5dc_config()["network"]["branch_rating_mva"]]
        tightened = [i + 1 for i, (a, b) in enumerate(zip(base, got)) if a != b]
        self.assertEqual(tightened, [6, 9, 13, 19, 20])
        ratings = [got[i - 1] for i in tightened]
        self.assertEqual(ratings, [45.0, 30.0, 40.0, 24.0, 26.0])

    def test_load_scale_and_grid_inputs(self):
        for key in ("vg_cap", "v_min", "v_max", "flow_limit_factor", "q_load_factor"):
            self.assertEqual(self.cfg["network"][key],
                             self.cfg14_stress["network"][key], key)
        self.assertEqual(float(self.cfg["load"]["scale"]), 1.0)
        self.assertEqual(float(self.cfg14_stress["load"]["scale"]), 1.0)
        self.assertEqual(self.cfg["generation"], self.cfg14_stress["generation"])
        self.assertEqual(self.cfg["renewables"], self.cfg14_stress["renewables"])

    # --------------------------------- identical to stress_5dc except tasks
    def test_identical_to_30_task_stress_except_task_count(self):
        differing = _diff_paths(self.ref, self.cfg)
        expected = {"/_comment", "/case_name", "/description"}
        for i in range(5):
            expected.add("/sites[%d]/task_count" % i)
        self.assertEqual(set(differing), expected,
                         "unexpected config drift: %s" % sorted(differing))

    def test_workload_and_solver_inputs_unchanged(self):
        for key in ("batch_energy_mwh_range", "batch_arrival_range",
                    "batch_delay_range", "batch_data_gb_range",
                    "batch_migratable_share", "migration_cost_cny_per_gb",
                    "migration_energy_mwh_per_gb", "interactive_daily_mwh",
                    "interactive_shape", "wan_bandwidth_gb_per_h"):
            self.assertEqual(self.cfg["workload"][key],
                             self.ref["workload"][key], key)
        self.assertEqual([float(v) for v in self.cfg["workload"]["batch_energy_mwh_range"]],
                         [6.0, 14.0])
        self.assertEqual([int(v) for v in self.cfg["workload"]["batch_arrival_range"]],
                         [8, 14])
        self.assertEqual([int(v) for v in self.cfg["workload"]["batch_delay_range"]],
                         [3, 8])
        self.assertEqual(self.cfg["solver"], self.ref["solver"])
        self.assertAlmostEqual(float(self.cfg["solver"]["mip_gap"]), 1e-3, places=12)
        self.assertEqual(int(self.cfg["solver"]["threads"]), 1)
        self.assertEqual(self.cfg["carbon"], self.ref["carbon"])
        self.assertAlmostEqual(
            float(self.cfg["carbon"]["carbon_price_cny_per_t"]), 150.0, places=9)
        self.assertEqual(self.cfg["carbon_scope"], "system_plus_dc")
        self.assertFalse(bool(self.cfg["heat"]["enabled"]))

    # ---------------------------------------------------------------- scenario
    def test_config_file_is_valid_json(self):
        self.assertTrue(Path(FIVE_DC_STRESS_MATCHED_CONFIG).exists())
        payload = json.loads(Path(FIVE_DC_STRESS_MATCHED_CONFIG)
                             .read_text(encoding="utf-8"))
        self.assertEqual(payload["package_version"], "v70_lcc_v4")
        self.assertIn("WORKLOAD-MATCHED", payload["_comment"])

    def test_scenario_builds_21_tasks_on_five_sites(self):
        sc = build_scenario(self.cfg, "unit_5dc_matched", seed=self.cfg["seed"])
        self.assertEqual(sc.n_sites, 5)
        self.assertEqual(len(sc.tasks), 21)
        self.assertAlmostEqual(float(sc.interactive_mwh.sum()), 150.0, places=6)
        per_site = {}
        for task in sc.tasks:
            per_site[task.origin_site] = per_site.get(task.origin_site, 0) + 1
        self.assertEqual(per_site, {0: 4, 1: 5, 2: 4, 3: 4, 4: 4})
        self.assertEqual(len(sc.wan_bandwidth_gb_per_h), 20)

    def test_scenario_task_count_matches_frozen_3dc_stress(self):
        sc5 = build_scenario(self.cfg, "unit_5dc_matched", seed=self.cfg["seed"])
        sc3 = build_scenario(self.cfg14_stress, "unit_3dc_stress",
                             seed=self.cfg14_stress["seed"])
        self.assertEqual(len(sc5.tasks), len(sc3.tasks))
        self.assertEqual(len(sc5.tasks), 21)
        # same renewable/load boundary: identical available renewable energy
        self.assertAlmostEqual(
            float(sum(r.available_mw.sum() for r in sc5.renewables)),
            float(sum(r.available_mw.sum() for r in sc3.renewables)), places=6)

    # ------------------------------------------------------------------- model
    def test_model_builds_and_solves_with_21_tasks(self):
        cfg = build_5dc_matched_stress_config()
        sc = build_scenario(cfg, "unit_5dc_matched_model", seed=cfg["seed"])
        horizon = list(range(4))
        tasks = sc.tasks[:5]
        cap = np.array([s["s_max"] for s in sc.sites], dtype=float)[:, None]
        inp = SolveInputs(
            mode="id", horizon=horizon,
            capacity=np.tile(cap, (1, len(horizon))),
            task_remaining={t.task_id: t.energy_mwh for t in tasks},
            task_earliest={t.task_id: t.arrival for t in tasks},
            carbon_signal=np.zeros((sc.n_sites, len(horizon))),
            carbon_price_cny_per_t=150.0, carbon_scope="system_plus_dc",
            use_forecast=False, time_limit=60.0, mip_gap=1e-3, threads=1,
            output_flag=0)
        res = solve_horizon(cfg, sc, inp)
        self.assertTrue(res.feasible, res.note)
        self.assertIn(res.status, ("OPTIMAL", "FEASIBLE", "TIME_LIMIT"))
        self.assertEqual(res.site_net_mw.shape, (5, len(horizon)))
        load = sc.base_load_mw[:len(horizon)].sum() + res.site_net_mw.sum() - res.ren.sum()
        self.assertAlmostEqual(res.pg.sum(), load, places=4)

    # ------------------------------------------------------------------ helper
    def test_helper_equivalence(self):
        via_flag = build_5dc_config(stress=True, matched_stress=True)
        via_helper = build_5dc_matched_stress_config()
        self.assertEqual(via_flag, via_helper)
        self.assertEqual(build_5dc_config(matched_stress=True), via_helper)


def _diff_paths(left, right, path=""):
    """Recursively list the JSON paths where two config trees differ."""
    out = []
    if isinstance(left, dict) and isinstance(right, dict):
        for key in sorted(set(left) | set(right)):
            if key not in left or key not in right:
                out.append("%s/%s MISSING" % (path, key))
            else:
                out.extend(_diff_paths(left[key], right[key], "%s/%s" % (path, key)))
    elif isinstance(left, list) and isinstance(right, list):
        if len(left) != len(right):
            out.append("%s LEN" % path)
        else:
            for i, (a, b) in enumerate(zip(left, right)):
                out.extend(_diff_paths(a, b, "%s[%d]" % (path, i)))
    elif left != right:
        out.append(path)
    return out


class SiteCountAgnosticTests(unittest.TestCase):
    """The shared modules must not assume the 3-DC site names/count."""

    MODULES = ("model.py", "runner.py", "carbon.py", "report.py",
               "acceptance.py", "scenario.py", "ac_feedback.py")

    def test_no_hardcoded_three_site_names(self):
        pkg = ROOT / "v70_lcc_v4"
        pattern = re.compile(r"[\"']DC-(NW|N|C|S|E)[\"']")
        for name in self.MODULES:
            path = pkg / name
            self.assertTrue(path.exists(), path)
            text = path.read_text(encoding="utf-8")
            hits = pattern.findall(text)
            self.assertEqual(hits, [], "%s hard-codes site names %r" % (name, hits))

    def test_modules_iterate_over_cfg_sites(self):
        """Site loops must go through scenario.sites / cfg["sites"] length."""
        pkg = ROOT / "v70_lcc_v4"
        model_text = (pkg / "model.py").read_text(encoding="utf-8")
        self.assertIn("nsites = scenario.n_sites", model_text)
        self.assertIn("for s, site in enumerate(scenario.sites)", model_text)
        self.assertNotIn("range(3)", model_text)
        runner_text = (pkg / "runner.py").read_text(encoding="utf-8")
        self.assertIn("nsites = scenario.n_sites", runner_text)
        self.assertNotIn("range(3)", runner_text)


if __name__ == "__main__":
    unittest.main()
