# -*- coding: utf-8 -*-
"""Unit tests for the pure 5-DC paper artefacts.

The tests are additive and *read-only* with respect to ``results/``: no result
file is created or rewritten here.  They pin the four things that the 5-DC
delivery must guarantee on top of the frozen 3-DC / IEEE39 baseline:

1. the table layer (:mod:`v70_lcc_v4.plot_paper_figs_5dc`, tables 1-3) is a
   pure recomputation of the persisted ``summary.csv`` / ``runtime_metrics``
   evidence - every published number is recomputed here independently and the
   table QA must report ``max_abs_error == 0.0``;
2. the figure builders are callable with the Agg backend and emit non-empty
   PNG/PDF files, and the English pass leaves no CJK text behind;
3. the per-origin-site completion / cross-site migration extractors are
   site-count agnostic: the same functions must work for the frozen 3-DC study
   (3 sites) and for the 5-DC study (5 sites), and the fig-2 site axis follows
   the extracted site count;
4. the ``run_paper_5dc`` row expectations equal the exp2/exp3 scan grids
   (35 points x 3 modes = 105 and 50 days x 4 modes = 200), with the persisted
   gates/completeness/acceptance artefacts agreeing with those counts.

The figure builders are exercised in a temporary directory only, so a test run
never touches ``results/paper_final`` or ``results/paper_5dc``.
"""
from __future__ import annotations

import csv
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from matplotlib import pyplot as plt
import matplotlib

from v70_lcc_v4 import plot_paper_figs as base
from v70_lcc_v4 import plot_paper_figs_5dc as p5

ROOT = Path(__file__).resolve().parents[2]
OUT5 = ROOT / "results" / "paper_5dc"
OUT3 = ROOT / "results" / "paper_final"

EXP1_BASE_5DC = OUT5 / "exp1_5dc" / "base"
EXP1_STRESS_5DC = OUT5 / "exp1_5dc" / "stress"
EXP2_5DC = OUT5 / "exp2_5dc_sensitivity"
EXP3_5DC = OUT5 / "exp3_5dc_risk_50d"
EXP4_BASE_5DC = OUT5 / "exp4_ieee39" / "base"
EXP4_STRESS_5DC = OUT5 / "exp4_ieee39" / "stress"

TABLE1_CASES = {"IEEE14-5DC-base": EXP1_BASE_5DC,
                "IEEE14-5DC-stress": EXP1_STRESS_5DC}
TABLE3_CASES = {"IEEE14-5DC-base": EXP1_BASE_5DC,
                "IEEE14-5DC-stress": EXP1_STRESS_5DC,
                "IEEE39-6DC-base": EXP4_BASE_5DC,
                "IEEE39-6DC-stress": EXP4_STRESS_5DC}

CORE_MODES = ["M1_fixed_task", "M3_no_ac_fb", "M4_linked"]
RISK_MODES = ["M1_fixed_task", "M2_no_carbon", "M4_linked", "M5_risk_aware"]
ALL_MODES_5 = ["M0_benchmark", "M1_fixed_task", "M2_no_carbon", "M3_no_ac_fb",
               "M4_linked"]


# --------------------------------------------------------------------------- #
# small independent readers (the tests must not trust the QA of the module)
# --------------------------------------------------------------------------- #
def _read_csv(path):
    with open(path, "r", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _fnum(value, default=float("nan")):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _summary(study):
    return {row["mode"]: row for row in _read_csv(Path(study) / "summary.csv")}


def _runtime(study):
    payload = _read_json(Path(study) / "runtime_metrics.json")
    return {row["mode"]: row for row in payload.get("table", [])}


def _cvar95(values):
    """Tail mean of the worst 5% order statistics (same definition as QA)."""
    values = np.sort(np.asarray(values, dtype=float))
    tail = values[int(math.floor(0.95 * (values.size - 1))):]
    return float(tail.mean())


def _pct(value, baseline):
    if baseline is None or math.isnan(baseline) or abs(baseline) < 1e-12:
        return None
    return 100.0 * (value / baseline - 1.0)


def _write_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


# --------------------------------------------------------------------------- #
# 1. tables 1-3 are pure recomputations of the persisted summary evidence
# --------------------------------------------------------------------------- #
HAVE_TABLE_SOURCES = all(
    (study / "summary.csv").exists()
    for study in list(TABLE1_CASES.values()) + [EXP3_5DC] + list(TABLE3_CASES.values())
)


@unittest.skipUnless(HAVE_TABLE_SOURCES,
                     "5-DC/paper_final summary.csv artefacts are required")
class FiveDCTableRecomputeTests(unittest.TestCase):
    """Every published table number must equal its summary.csv recomputation."""

    @classmethod
    def setUpClass(cls):
        p5.LANG = "zh"
        base.LANG = "zh"
        cls.t1 = p5.table1_rows()
        cls.t2 = p5.table2_rows()
        cls.t3 = p5.table3_rows()

    # ------------------------------------------------------------- coverage
    def test_table_shapes_and_coverage(self):
        self.assertEqual(len(self.t1), 8)   # 5 base modes + 3 stress modes
        self.assertEqual(len(self.t2), 4)   # M1/M2/M4/M5
        self.assertEqual(len(self.t3), 12)  # 4 cases x M1/M3/M4
        self.assertEqual({row["case"] for row in self.t1},
                         set(TABLE1_CASES))
        self.assertEqual({row["mode"] for row in self.t1 if row["case"].endswith("base")},
                         set(ALL_MODES_5))
        self.assertEqual({row["mode"] for row in self.t1 if row["case"].endswith("stress")},
                         set(CORE_MODES))
        self.assertEqual([row["mode"] for row in self.t2], RISK_MODES)
        self.assertEqual({row["case"] for row in self.t3}, set(TABLE3_CASES))
        for row in self.t3:
            self.assertIn(row["mode"], CORE_MODES)
        # site counts: IEEE 14 carries five DCs, IEEE 39 six
        for row in self.t3:
            expected = 5 if row["case"].startswith("IEEE14") else 6
            self.assertEqual(row["n_sites"], expected, row["case"])
            self.assertEqual(row["nbus"], 14 if expected == 5 else 39, row["case"])

    # ------------------------------------------------------------- table 1
    def test_table1_equals_summary_csv(self):
        checked = 0
        for case, study in TABLE1_CASES.items():
            data = _summary(study)
            bench_file = Path(study) / "benchmark" / "runtime_metrics.json"
            bench = _read_json(bench_file) if bench_file.exists() else {}
            base_row = data.get("M0_benchmark")
            base_emis = _fnum(base_row["emissions_t"]) if base_row else None
            base_cost = _fnum(base_row["total_cost_cny"]) if base_row else None
            base_curt = _fnum(base_row["curtailment_mwh"]) if base_row else None
            rows = [row for row in self.t1 if row["case"] == case]
            self.assertEqual(len(rows), len([m for m in ALL_MODES_5 if m in data]))
            for row in rows:
                src = data[row["mode"]]
                with self.subTest(case=case, mode=row["mode"]):
                    self.assertEqual(row["curtailment_mwh"], _fnum(src["curtailment_mwh"]))
                    self.assertEqual(row["curtailment_rate_pct"],
                                     100.0 * _fnum(src["curtailment_rate"]))
                    self.assertEqual(row["emissions_t"], _fnum(src["emissions_t"]))
                    self.assertEqual(row["dc_carbon_t"],
                                     _fnum(src["dc_carbon_responsibility_t"]))
                    self.assertEqual(row["green_pct"],
                                     100.0 * _fnum(src["dc_green_matching_rate"]))
                    self.assertEqual(row["cost_cny"], _fnum(src["total_cost_cny"]))
                    self.assertEqual(row["completion_pct"],
                                     100.0 * _fnum(src["batch_completion_rate"]))
                    self.assertEqual(row["fallback_count"],
                                     int(_fnum(src["fallback_count"])))
                    self.assertEqual(row["ac_insecure"],
                                     int(_fnum(src["ac_final_insecure_slots"])))
                    runtime = _fnum(src.get("runtime_s"))
                    if math.isnan(runtime):
                        runtime = _fnum(bench.get("runtime_s"), 0.0)
                    self.assertEqual(row["runtime_s"], runtime)
                    self.assertEqual(row["emissions_vs_m0_pct"],
                                     _pct(_fnum(src["emissions_t"]), base_emis))
                    self.assertEqual(row["cost_vs_m0_pct"],
                                     _pct(_fnum(src["total_cost_cny"]), base_cost))
                    self.assertEqual(row["curtailment_vs_m0_pct"],
                                     _pct(_fnum(src["curtailment_mwh"]), base_curt))
                    checked += 1
        self.assertEqual(checked, 8)

    # ------------------------------------------------------------- table 2
    def test_table2_equals_summary_csv(self):
        raw = {}
        for row in _read_csv(EXP3_5DC / "summary.csv"):
            raw.setdefault(row["mode"], []).append(row)
        self.assertEqual(len(self.t2), len(raw))
        for row in self.t2:
            rows_mode = raw[row["mode"]]
            with self.subTest(mode=row["mode"]):
                self.assertEqual(row["n_days"], len(rows_mode))
                self.assertEqual(row["n_days"], 50)
                for key, short in (("emissions_t", "emissions"),
                                   ("total_cost_cny", "cost"),
                                   ("curtailment_mwh", "curtailment")):
                    values = np.array([_fnum(item[key]) for item in rows_mode])
                    self.assertEqual(row["%s_mean" % short], float(values.mean()))
                    self.assertEqual(row["%s_median" % short], float(np.median(values)))
                    self.assertEqual(row["%s_p95" % short],
                                     float(np.percentile(values, 95)))
                    self.assertEqual(row["%s_cvar95" % short], _cvar95(values))
                completion = np.array([_fnum(item["batch_completion_rate"])
                                       for item in rows_mode])
                self.assertEqual(row["completion_mean_pct"],
                                 100.0 * float(completion.mean()))
                self.assertEqual(row["sla_days"],
                                 int(sum(1 for item in rows_mode
                                         if item["sla_status"] == "met")))
                self.assertEqual(row["ac_insecure_days"],
                                 int(sum(1 for item in rows_mode
                                         if int(_fnum(item["ac_final_insecure_slots"])) > 0)))

    # ------------------------------------------------------------- table 3
    def test_table3_equals_summary_runtime_and_scale(self):
        checked = 0
        for case, study in TABLE3_CASES.items():
            cfg = _read_json(Path(study) / "config_used.json")
            meta = _read_json(Path(study) / "scenario_metadata.json")
            net = cfg.get("network", {}) or {}
            case_id = str(net.get("case_id", "") or "").lower()
            case_text = str(net.get("case", "") or "").lower()
            nbus = 39 if ("39" in case_id or "39" in case_text) else 14
            sites = cfg.get("sites", []) or []
            data = _summary(study)
            runtime = _runtime(study)
            for row in [item for item in self.t3 if item["case"] == case]:
                src = data[row["mode"]]
                rt = runtime[row["mode"]]
                with self.subTest(case=case, mode=row["mode"]):
                    self.assertEqual(row["nbus"], nbus)
                    self.assertEqual(row["nbranch"],
                                     len(net.get("branch_rating_mva", []) or []))
                    self.assertEqual(row["ngen"],
                                     len((cfg.get("generation", {}) or {}).get(
                                         "emission_factor_t_per_mwh", []) or []))
                    self.assertEqual(row["n_sites"], len(sites))
                    self.assertEqual(row["dc_layout"],
                                     "/".join(str(s.get("name", "")) for s in sites))
                    self.assertEqual(row["n_tasks"], int(meta["n_tasks"]))
                    self.assertEqual(row["daily_load_mwh"],
                                     float(meta["total_system_load_mwh"]))
                    self.assertEqual(row["renewable_mwh"],
                                     float(meta["total_renewable_available_mwh"]))
                    self.assertEqual(row["ac_feedback_rounds"],
                                     int(_fnum(rt["ac_feedback_rounds"])))
                    self.assertEqual(row["milp_time_s"], _fnum(rt["milp_time_s"]))
                    self.assertEqual(row["curtailment_mwh"], _fnum(src["curtailment_mwh"]))
                    self.assertEqual(row["emissions_t"], _fnum(src["emissions_t"]))
                    self.assertEqual(row["runtime_s"], _fnum(src["runtime_s"]))
                    self.assertEqual(row["completion_pct"],
                                     100.0 * _fnum(src["batch_completion_rate"]))
                    self.assertEqual(row["ac_insecure"],
                                     int(_fnum(src["ac_final_insecure_slots"])))
                    checked += 1
        self.assertEqual(checked, 12)

    # ------------------------------------------------------------- table QA
    def test_table_qa_max_abs_error_is_zero(self):
        qa = p5.qa_tables(self.t1, self.t2, self.t3)
        self.assertTrue(qa["ok"], qa["issues"])
        self.assertEqual(qa["n_issues"], 0, qa["issues"])
        self.assertEqual(qa["max_abs_error"], 0.0)
        self.assertEqual(qa["n_rows_checked"], 24)
        self.assertTrue(qa["risk_stats_checked"])

    def test_published_table_csv_recompute_is_exact(self):
        """The on-disk tables/ and tables_zh/ CSVs equal a fresh recomputation."""
        comparisons = 0
        for lang, table_dir in (("zh", OUT5 / "tables_zh"),
                                ("en", OUT5 / "tables")):
            if not table_dir.is_dir():
                continue
            p5.LANG = lang
            base.LANG = lang
            fresh = {"table1": p5.table1_rows(),
                     "table2": p5.table2_rows(),
                     "table3": p5.table3_rows()}
            for name, rows in fresh.items():
                path = table_dir / (name + ".csv")
                if not path.exists():
                    continue
                published = _read_csv(path)
                self.assertEqual(len(published), len(rows), path)
                for fresh_row, pub_row in zip(rows, published):
                    for key, value in fresh_row.items():
                        if key not in pub_row:
                            continue
                        if isinstance(value, bool):
                            self.assertEqual(str(value), pub_row[key], (path, key))
                        elif isinstance(value, (int, float)):
                            self.assertEqual(float(value), _fnum(pub_row[key]),
                                             (path, key, value, pub_row[key]))
                        elif value is None:
                            self.assertIn(pub_row[key], ("", None), (path, key))
                        else:
                            self.assertEqual(str(value), pub_row[key], (path, key))
                        comparisons += 1
        self.assertGreater(comparisons, 300)
        p5.LANG = "zh"
        base.LANG = "zh"


# --------------------------------------------------------------------------- #
# 2. figure builders: callable, non-empty PNG/PDF, English pass has no CJK
# --------------------------------------------------------------------------- #
HAVE_FIGURE_SOURCES = all(p.exists() for p in (
    EXP1_BASE_5DC / "config_used.json", EXP1_STRESS_5DC / "config_used.json",
    EXP2_5DC / "summary.csv", EXP3_5DC / "summary.csv",
    OUT5 / "exp4_ieee39" / "base" / "summary.csv"))


@unittest.skipUnless(HAVE_FIGURE_SOURCES, "5-DC figure source artefacts are required")
class FiveDCFigureBuildTests(unittest.TestCase):
    def setUp(self):
        self._lang = p5.LANG
        self._base_lang = base.LANG

    def tearDown(self):
        p5.LANG = self._lang
        base.LANG = self._base_lang
        plt.close("all")

    def test_figure_registry_covers_fig1_to_fig7(self):
        names = [name for name, _builder in p5.FIGURES]
        self.assertEqual(names, p5.EXPECTED_FIGURES[:5])
        self.assertEqual(len(p5.EXPECTED_FIGURES), 7)
        self.assertEqual(p5.EXPECTED_FIGURES[5:],
                         ["fig6_5dc_spatiotemporal_dispatch",
                          "fig7_5dc_nodal_carbon_migration"])
        for _name, builder in p5.FIGURES:
            self.assertTrue(callable(builder))

    def test_builders_emit_non_empty_png_and_pdf(self):
        p5.LANG = "zh"
        base.LANG = "zh"
        self.assertEqual(matplotlib.get_backend().lower(), "agg")
        with tempfile.TemporaryDirectory(prefix="paper5dc_figs_") as tmp:
            for name, builder in p5.FIGURES:
                fig = builder()
                try:
                    self.assertGreaterEqual(len(fig.axes), 1, name)
                    png = Path(tmp) / (name + ".png")
                    pdf = Path(tmp) / (name + ".pdf")
                    fig.savefig(png, dpi=p5.FIG_DPI)
                    fig.savefig(pdf, dpi=p5.FIG_DPI)
                    png_bytes = png.read_bytes()
                    pdf_bytes = pdf.read_bytes()
                    self.assertTrue(png.exists() and png.stat().st_size > 0, name)
                    self.assertTrue(pdf.exists() and pdf.stat().st_size > 0, name)
                    self.assertEqual(png_bytes[:8], b"\x89PNG\r\n\x1a\n", name)
                    self.assertEqual(pdf_bytes[:4], b"%PDF", name)
                    # a real, non-trivial render rather than an empty canvas
                    self.assertGreater(len(png_bytes), 10000, name)
                    self.assertGreater(len(pdf_bytes), 5000, name)
                finally:
                    plt.close(fig)

    def test_english_builders_leave_no_cjk_text(self):
        p5.LANG = "en"
        base.LANG = "en"
        p5._install_translations()
        for name, builder in p5.FIGURES:
            fig = builder()
            try:
                base._anglicize(fig)
                info = base._qa_figure(fig)
                self.assertEqual(info["n_cjk_texts"], 0, (name, info["cjk_texts"]))
                self.assertGreater(info["n_texts"], 10, name)
                self.assertEqual(info["n_text_outside"], 0, name)
            finally:
                plt.close(fig)

    def test_main_dispatches_variant_5dc(self):
        stub_ok = {"ok": True, "figures": [], "tables": {"n_issues": 0}}
        with mock.patch.object(p5, "build_all", return_value=stub_ok) as called:
            self.assertEqual(base.main(["--variant", "5dc", "--lang", "en"]), 0)
            called.assert_called_once_with("en")
        stub_fail = {"ok": False, "figures": [],
                     "tables": {"n_issues": 1}}
        with mock.patch.object(p5, "build_all", return_value=stub_fail):
            self.assertEqual(
                base.main(["--variant", "5dc", "--lang", "zh", "--verify"]), 1)
        with mock.patch.object(base, "build_all", return_value=stub_ok) as called3:
            with mock.patch.object(p5, "build_all") as called5:
                self.assertEqual(base.main(["--lang", "zh"]), 0)
                called3.assert_called_once_with("zh")
                called5.assert_not_called()


# --------------------------------------------------------------------------- #
# 3. site-count adaptive completion / migration extractors (3-DC vs 5-DC)
# --------------------------------------------------------------------------- #
TASK_HEADER = ["task_id", "origin_site", "arrival", "energy_mwh",
               "executed_mwh"]
SCHEDULE_HEADER = ["task_id", "site", "slot", "executed_mwh"]


def _write_synthetic_study(root, n_sites):
    """A tiny study with ``n_sites`` sites and two cross-site migrations."""
    mode_dir = Path(root) / "M4_linked"
    mode_dir.mkdir(parents=True, exist_ok=True)
    energies = [10.0 + i for i in range(n_sites)]
    migrated_out = {0: 2.0, 1: 3.0}
    destinations = {0: 2, 1: n_sites - 1}
    tasks, schedule = [], []
    for site in range(n_sites):
        task_id = "T%02d" % site
        out = migrated_out.get(site, 0.0)
        tasks.append({"task_id": task_id, "origin_site": site, "arrival": 0,
                      "energy_mwh": energies[site], "executed_mwh": energies[site]})
        schedule.append({"task_id": task_id, "site": site, "slot": site,
                         "executed_mwh": energies[site] - out})
        if out:
            schedule.append({"task_id": task_id, "site": destinations[site],
                             "slot": 7, "executed_mwh": out})
    _write_csv(mode_dir / "tasks.csv", TASK_HEADER, tasks)
    _write_csv(mode_dir / "task_schedule.csv", SCHEDULE_HEADER, schedule)
    return energies


@unittest.skipUnless(HAVE_FIGURE_SOURCES, "5-DC figure source artefacts are required")
class SiteCountAdaptiveTests(unittest.TestCase):
    def setUp(self):
        self._lang = p5.LANG
        self._base_lang = base.LANG

    def tearDown(self):
        p5.LANG = self._lang
        base.LANG = self._base_lang
        plt.close("all")

    def test_synthetic_three_and_five_site_extraction(self):
        for n_sites in (3, 5):
            with self.subTest(n_sites=n_sites):
                with tempfile.TemporaryDirectory(prefix="sites_%d_" % n_sites) as tmp:
                    energies = _write_synthetic_study(tmp, n_sites)
                    completion = base.site_completion(tmp, "M4_linked")
                    self.assertEqual(sorted(completion), list(range(n_sites)))
                    self.assertEqual(len(completion), n_sites)
                    for site in range(n_sites):
                        planned, executed = completion[site]
                        self.assertEqual(planned, energies[site])
                        self.assertEqual(executed, energies[site])
                    migrated = base.migrated_by_slot(tmp, "M4_linked")
                    self.assertEqual(migrated, {7: 5.0})

    def test_real_3dc_and_5dc_completion_is_site_count_adaptive(self):
        comp3 = base.site_completion(OUT3 / "exp1_main" / "base", "M4_linked")
        names3 = p5._site_names(OUT3 / "exp1_main" / "base")
        self.assertEqual(sorted(comp3), [0, 1, 2])
        self.assertEqual(names3, ["DC-N", "DC-C", "DC-S"])

        comp5 = base.site_completion(OUT5 / "exp1_5dc" / "base", "M4_linked")
        names5 = p5._site_names(OUT5 / "exp1_5dc" / "base")
        self.assertEqual(sorted(comp5), [0, 1, 2, 3, 4])
        self.assertEqual(names5, ["DC-NW", "DC-N", "DC-C", "DC-S", "DC-E"])

        for completion, n_sites in ((comp3, 3), (comp5, 5)):
            self.assertEqual(len(completion), n_sites)
            for planned, executed in completion.values():
                self.assertGreater(planned, 0.0)
                self.assertAlmostEqual(executed / planned, 1.0, places=6)

    def test_real_migration_matrix_matches_the_schedule(self):
        for study, n_sites in ((OUT3 / "exp1_main" / "base", 3),
                               (OUT5 / "exp1_5dc" / "base", 5)):
            # fixed-task mode never migrates; linked mode must aggregate the
            # cross-site executed energy of every scheduled task row exactly.
            self.assertEqual(base.migrated_by_slot(study, "M1_fixed_task"), {})
            migrated = base.migrated_by_slot(study, "M4_linked")
            self.assertTrue(migrated, study)
            self.assertTrue(all(isinstance(slot, int) and 0 <= slot <= 23
                                for slot in migrated))
            self.assertTrue(all(value > 0.0 for value in migrated.values()))
            origins = {row["task_id"]: int(row["origin_site"])
                       for row in _read_csv(Path(study) / "M4_linked" / "tasks.csv")}
            expected = 0.0
            for row in _read_csv(Path(study) / "M4_linked" / "task_schedule.csv"):
                if int(row["site"]) != origins[row["task_id"]]:
                    expected += _fnum(row["executed_mwh"])
            self.assertAlmostEqual(sum(migrated.values()), expected, places=9)
            self.assertEqual(len(p5._site_names(study)), n_sites)

    def test_fig2_per_site_axis_follows_the_site_count(self):
        fig5 = p5.fig2_congested_day()
        try:
            labels5 = [text.get_text() for text in fig5.axes[3].get_xticklabels()]
        finally:
            plt.close(fig5)
        self.assertEqual(labels5, ["DC-NW", "DC-N", "DC-C", "DC-S", "DC-E"])

        fig3 = base.fig2_congested_day()
        try:
            labels3 = [text.get_text() for text in fig3.axes[3].get_xticklabels()]
        finally:
            plt.close(fig3)
        # the frozen 3-DC figure labels the three sites generically; what must
        # adapt is the site count (and the 5-DC pass upgrades the labels to the
        # real DC names above).
        self.assertEqual(len(labels3), 3)
        self.assertEqual(labels3, ["\u7ad9\u70b9 1", "\u7ad9\u70b9 2",
                                   "\u7ad9\u70b9 3"])


# --------------------------------------------------------------------------- #
# 4. run_paper_5dc expectations equal the exp2/exp3 scan grids (105 / 200)
# --------------------------------------------------------------------------- #
@unittest.skipUnless((OUT5 / "exp2_5dc_sensitivity").is_dir(),
                     "5-DC scan artefacts are required")
class FiveDCExpectedGridTests(unittest.TestCase):
    def test_expected_rows_match_the_scan_grids(self):
        from v70_lcc_v4.data_io.era5 import DATE_LIST
        from v70_lcc_v4.run_paper_5dc import (EXP2_MODES, EXP3_MODES, EXPECTED,
                                              _point_tag, exp2_points_5dc)

        points = exp2_points_5dc()
        self.assertEqual(len(points), 35)
        families = {}
        for point in points:
            families[point["sweep"]] = families.get(point["sweep"], 0) + 1
            self.assertIn("overrides", point)
            self.assertTrue(point["label"])
        self.assertEqual(families, {"branch_capacity": 5, "carbon_price": 6,
                                    "delay_migratable": 20,
                                    "renewable_penetration": 4})
        tags = [_point_tag(index, point) for index, point in enumerate(points)]
        self.assertEqual(len(tags), len(set(tags)))

        self.assertEqual(len(EXP2_MODES), 3)
        self.assertEqual(len(EXP3_MODES), 4)
        self.assertEqual(len(DATE_LIST), 50)
        self.assertEqual(EXPECTED["exp2_5dc_sensitivity"],
                         len(points) * len(EXP2_MODES))
        self.assertEqual(EXPECTED["exp2_5dc_sensitivity"], 105)
        self.assertEqual(EXPECTED["exp3_5dc_risk_50d"],
                         len(DATE_LIST) * len(EXP3_MODES))
        self.assertEqual(EXPECTED["exp3_5dc_risk_50d"], 200)

    def test_persisted_summary_rows_match_expected(self):
        from v70_lcc_v4.data_io.era5 import DATE_LIST
        from v70_lcc_v4.run_paper_5dc import (EXP2_MODES, EXP3_MODES, EXPECTED,
                                              OUT_ROOT)
        for tag, expected in EXPECTED.items():
            with self.subTest(study=tag):
                rows = _read_csv(Path(OUT_ROOT) / tag / "summary.csv")
                self.assertEqual(len(rows), expected)
        exp2_rows = _read_csv(EXP2_5DC / "summary.csv")
        self.assertEqual({row["mode"] for row in exp2_rows}, set(EXP2_MODES))
        for mode in EXP2_MODES:
            self.assertEqual(sum(1 for row in exp2_rows if row["mode"] == mode), 35)
        exp3_rows = _read_csv(EXP3_5DC / "summary.csv")
        self.assertEqual({row["mode"] for row in exp3_rows}, set(EXP3_MODES))
        for mode in EXP3_MODES:
            self.assertEqual(sum(1 for row in exp3_rows if row["mode"] == mode),
                             len(DATE_LIST))


# --------------------------------------------------------------------------- #
# 5. persisted acceptance / gate / QA artefacts of the final 5-DC delivery
# --------------------------------------------------------------------------- #
@unittest.skipUnless((OUT5 / "acceptance_summary.json").exists(),
                     "final 5-DC acceptance artefacts are required")
class FiveDCArtifactGateTests(unittest.TestCase):
    def test_acceptance_and_completeness_pass(self):
        acceptance = _read_json(OUT5 / "acceptance_summary.json")
        self.assertTrue(acceptance["passed"])
        self.assertTrue(acceptance["nan_free"])
        self.assertEqual(len(acceptance["acceptance"]), 4)
        for run in acceptance["acceptance"]:
            self.assertTrue(run["ok"], run["tag"])
            self.assertEqual(run["errors"], [], run["tag"])
        gates = acceptance["gates"]
        self.assertEqual(set(gates), {"exp2_5dc_sensitivity", "exp3_5dc_risk_50d"})
        self.assertTrue(gates["exp2_5dc_sensitivity"]["passed"])
        self.assertEqual(gates["exp2_5dc_sensitivity"]["n_rows"], 105)
        self.assertTrue(gates["exp3_5dc_risk_50d"]["passed"])
        self.assertEqual(gates["exp3_5dc_risk_50d"]["n_rows"], 200)

        completeness = _read_json(OUT5 / "completeness_check.json")
        self.assertTrue(completeness["passed"])
        expected = {"exp1_5dc/base": 5, "exp1_5dc/stress": 3,
                    "exp2_5dc_sensitivity": 105, "exp3_5dc_risk_50d": 200,
                    "exp4_ieee39/base": 3, "exp4_ieee39/stress": 3}
        self.assertEqual(completeness["expected"], expected)
        rows = {row["study"]: row for row in completeness["rows"]}
        self.assertEqual(set(rows), set(expected))
        for study, expected_rows in expected.items():
            row = rows[study]
            self.assertEqual(row["expected_runs"], expected_rows, study)
            self.assertEqual(row["n_rows"], expected_rows, study)
            self.assertEqual(row["missing_runs"], 0, study)
            self.assertEqual(row["nan_cells"], 0, study)
            self.assertTrue(row["exists"], study)
        self.assertTrue(completeness["nan_free"])

    def test_scan_gates_and_risk_stats_pass(self):
        gate2 = _read_json(EXP2_5DC / "gate.json")
        self.assertTrue(gate2["passed"])
        self.assertEqual(gate2["n_rows"], 105)
        self.assertEqual(gate2["n_points_done"], 35)
        self.assertEqual(gate2["n_points_expected"], 35)
        self.assertEqual(gate2["failed_points"], [])
        self.assertEqual(gate2["missing_points"], [])
        self.assertEqual(gate2["errors"], [])
        self.assertTrue(gate2["probes_all_infeasible"])

        gate3 = _read_json(EXP3_5DC / "gate.json")
        self.assertTrue(gate3["passed"])
        self.assertEqual(gate3["n_rows"], 200)
        self.assertEqual(gate3["n_days_done"], 50)
        self.assertEqual(gate3["n_days_expected"], 50)
        self.assertEqual(gate3["ac_insecure_days"], 0)
        self.assertEqual(gate3["failed_days"], [])
        self.assertEqual(gate3["missing_days"], [])
        self.assertEqual(gate3["errors"], [])

        risk = _read_json(EXP3_5DC / "risk_stats.json")
        self.assertEqual(set(risk), set(RISK_MODES))
        metrics = ("total_cost_cny", "emissions_t", "curtailment_mwh",
                   "dc_carbon_responsibility_t", "batch_completion_rate",
                   "sla_penalty_cny", "dc_green_matching_rate")
        for mode in RISK_MODES:
            entry = risk[mode]
            self.assertEqual(entry["n_days"], 50)
            self.assertEqual(entry["ac_insecure_days"], 0)
            for metric in metrics:
                for suffix in ("mean", "median", "p95", "cvar95"):
                    self.assertIn(suffix, entry[metric], (mode, metric))
                    self.assertTrue(math.isfinite(entry[metric][suffix]))

        last_run = _read_json(OUT5 / "last_run.json")
        self.assertTrue(last_run["passed"])

    def test_figure_qa_reports_cover_seven_figures(self):
        expected_names = p5.EXPECTED_FIGURES
        for lang, fig_dir in (("en", OUT5 / "figures_en"),
                              ("zh", OUT5 / "figures_zh")):
            report = _read_json(fig_dir / "qa_report.json")
            with self.subTest(lang=lang):
                self.assertEqual(report["variant"], "5dc")
                self.assertEqual(report["lang"], lang)
                entries = {entry["name"]: entry for entry in report["figures"]}
                self.assertEqual(set(entries), set(expected_names))
                for name in expected_names:
                    entry = entries[name]
                    self.assertTrue(entry["ok"], (lang, name))
                    self.assertEqual(entry["n_text_overlaps"], 0, (lang, name))
                    self.assertEqual(entry["n_text_outside"], 0, (lang, name))
                    if lang == "en" or name in expected_names[5:]:
                        self.assertEqual(entry["n_cjk_texts"], 0, (lang, name))
                    png = Path(entry["png"])
                    pdf = Path(entry["pdf"])
                    self.assertTrue(png.exists() and png.stat().st_size > 20000,
                                    (lang, name))
                    self.assertTrue(pdf.exists() and pdf.stat().st_size > 10000,
                                    (lang, name))
                self.assertTrue(report["coverage"]["ok"])
                self.assertEqual(report["coverage"]["missing"], [])
                self.assertTrue(report["tables"]["ok"])
                self.assertEqual(report["tables"]["n_issues"], 0)
                self.assertEqual(report["tables"]["max_abs_error"], 0.0)
                self.assertTrue(report["ok"])


if __name__ == "__main__":
    unittest.main()
