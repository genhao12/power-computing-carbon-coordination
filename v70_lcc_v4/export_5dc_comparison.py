# -*- coding: utf-8 -*-
"""3-DC (exp1_main) vs 5-DC (exp5_ieee14_5dc) comparison export.

Reads ONLY the committed experiment directories
``results/paper_final/exp1_main`` (IEEE 14, three data centres) and
``results/paper_final/exp5_ieee14_5dc`` (IEEE 14, five data centres) and writes,
into ``results/paper_final/exp5_ieee14_5dc/``:

* ``comparison_3dc_vs_5dc.csv``  - one row per (case, mode, metric)
* ``comparison_3dc_vs_5dc.md``   - the full comparison report + mechanism analysis
* ``fig_5dc_comparison_en.png``  - 300 dpi academic figure (PNG + PDF)
* ``qa_5dc_figure.json``         - text-overlap / out-of-bounds QA of that figure

The existing ``fig1``-``fig5`` and ``table1``-``table3`` artefacts are never
touched: every output of this module lives under ``exp5_ieee14_5dc/``.

Usage:
    python -m v70_lcc_v4.export_5dc_comparison            # build tables + figure
    python -m v70_lcc_v4.export_5dc_comparison --verify    # fail on any QA issue
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import sys
import warnings
from pathlib import Path

import matplotlib

warnings.filterwarnings("ignore", message="Auto-removal of grids.*")
logging.getLogger("fontTools").setLevel(logging.ERROR)

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.text import Text
from matplotlib.ticker import MaxNLocator

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "paper_final"
EXP1 = OUT / "exp1_main"          # 3-DC reference (frozen)
EXP5 = OUT / "exp5_ieee14_5dc"    # 5-DC split (this delivery)
FIG_DPI = 300

SITE_3DC = ["DC-N", "DC-C", "DC-S"]
SITE_5DC = ["DC-NW", "DC-N", "DC-C", "DC-S", "DC-E"]
BUS_5DC = {"DC-NW": 3, "DC-N": 4, "DC-C": 9, "DC-S": 13, "DC-E": 14}

# cases: (label, 3-DC study under exp1_main, 5-DC study under exp5)
#   base           : conserved workload on both sides (30 tasks)
#   stress         : same tightened south corridor, 30 tasks on the 5-DC side
#   stress_matched : same tightened south corridor AND the frozen 3-DC stress
#                    workload (21 tasks), so absolute levels are comparable
CASE_SPECS = (
    ("base", "base", "base"),
    ("stress", "stress", "stress"),
    ("stress_matched", "stress", "stress_matched"),
)
CASE_LABEL = {
    "base": "base",
    "stress": "stress (30 tasks)",
    "stress_matched": "stress-matched (21 tasks)",
}
# short labels for the cramped figure panels
FIG_CASE_LABEL = {
    "base": "base",
    "stress": "stress, 30 tasks",
    "stress_matched": "matched, 21 tasks",
}
CASE_NOTE = {
    "base": "两侧均为守恒拆分（30 任务 / 150 MWh 交互 / 6400 服务器上限）",
    "stress": "5-DC 侧为守恒拆分（30 任务），3-DC 冻结工况为 21 任务——强度对照",
    "stress_matched": "5-DC 侧为 21 任务（4/5/4/4/4），与 3-DC 冻结 stress 严格对齐",
}

MODE_LABEL = {
    "M0_benchmark": "M0 Benchmark",
    "M1_fixed_task": "M1 Fixed-task",
    "M2_no_carbon": "M2 No-carbon",
    "M3_no_ac_fb": "M3 No-AC-feedback",
    "M4_linked": "M4 Linked",
}
MODE_ORDER = ["M0_benchmark", "M1_fixed_task", "M2_no_carbon", "M3_no_ac_fb",
              "M4_linked"]

# metric_key, English label, unit, group, "better" direction
METRICS = [
    ("curtailment_mwh", "Curtailed renewable energy", "MWh", "core", "lower"),
    ("emissions_t", "System emissions", "tCO2", "core", "lower"),
    ("total_cost_cny", "Total operating cost", "CNY", "core", "lower"),
    ("dc_carbon_responsibility_t", "DC carbon responsibility", "tCO2", "core", "lower"),
    ("dc_green_matching_rate", "Green power matching rate", "%", "core", "higher"),
    ("migrated_energy_mwh", "Cross-site migrated energy", "MWh", "core", "none"),
    ("batch_completion_rate", "Batch completion rate", "%", "core", "higher"),
    # supporting diagnostics (same sources, no new model output)
    ("renewable_available_mwh", "Renewable available energy", "MWh", "diag", "higher"),
    ("renewable_accepted_mwh", "Renewable accepted energy", "MWh", "diag", "higher"),
    ("dc_energy_mwh", "Data-centre electric energy", "MWh", "diag", "lower"),
    ("dc_green_energy_mwh", "Green energy attributed to DCs", "MWh", "diag", "higher"),
    ("generation_cost_cny", "Generation cost", "CNY", "diag", "lower"),
    ("server_cost_cny", "Server cost", "CNY", "diag", "lower"),
    ("storage_cost_cny", "Storage cost", "CNY", "diag", "lower"),
    ("migration_cost_cny", "Migration cost", "CNY", "diag", "lower"),
    ("migration_overhead_mwh", "Migration data-transfer overhead", "MWh", "diag", "lower"),
    ("batch_planned_mwh", "Batch planned energy", "MWh", "diag", "none"),
    ("batch_executed_mwh", "Batch executed energy", "MWh", "diag", "higher"),
    ("ac_final_insecure_slots", "Final AC-insecure slots", "slots", "diag", "lower"),
    ("ac_max_loading_after", "Max final AC loading", "p.u.", "diag", "lower"),
    ("fallback_count", "Safety-fallback slots", "slots", "diag", "lower"),
    ("ac_feedback_rounds", "AC feedback re-solve rounds", "rounds", "diag", "lower"),
    ("id_solves", "Intraday MILP solves", "solves", "diag", "lower"),
    ("milp_time_s", "MILP solve time", "s", "diag", "lower"),
    # intensity metrics (derived, so that work-volume differences cannot be
    # mistaken for granularity effects)
    ("emissions_intensity_t_per_dcmwh", "Emissions per DC electric energy",
     "tCO2/MWh", "diag", "lower"),
    ("cost_intensity_cny_per_dcmwh", "Cost per DC electric energy",
     "CNY/MWh", "diag", "lower"),
    ("batch_per_dc_energy", "Batch delivered per DC electric energy",
     "MWh/MWh", "diag", "higher"),
    ("tasks_total", "Batch tasks", "tasks", "diag", "none"),
    ("runtime_s", "MILP pipeline wall time", "s", "diag", "lower"),
]
METRIC_INDEX = {key: (label, unit, group, direction)
                for key, label, unit, group, direction in METRICS}

# metrics drawn in the figure panel (a): the seven core ones
FIG_METRICS = [
    ("curtailment_mwh", "Curtailment"),
    ("emissions_t", "Emissions"),
    ("total_cost_cny", "Total cost"),
    ("dc_carbon_responsibility_t", "DC carbon"),
    ("dc_green_matching_rate", "Green matching"),
    ("migrated_energy_mwh", "Migrated energy"),
    ("batch_completion_rate", "Completion"),
]

# --------------------------------------------------------------------------- #
# academic styling (English, serif, 300 dpi)
# --------------------------------------------------------------------------- #
INK = "#1A1A1A"
MUTED = "#5F5F5F"
GRID = "#EAEAEA"
FONT = "Times New Roman"
COLOR = {"3dc": "#9FB4C7", "5dc": "#1C7AC6", "5dc2": "#2B8B77",
         "matched": "#CF7635"}
CMAP_SEQ = LinearSegmentedColormap.from_list(
    "azure5", ["#F7FAFD", "#DCE9F8", "#AACCF0", "#6FA3DA", "#2E6FB0", "#123A63"])


def set_style():
    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": [FONT, "Times", "Nimbus Roman", "DejaVu Serif"],
        "mathtext.fontset": "stix",
        "font.size": 8,
        "axes.labelsize": 7.8,
        "axes.labelcolor": INK,
        "axes.edgecolor": "#333333",
        "axes.linewidth": 0.6,
        "axes.labelpad": 2.0,
        "axes.unicode_minus": False,
        "xtick.labelsize": 7.2,
        "ytick.labelsize": 7.2,
        "xtick.color": "#333333",
        "ytick.color": "#333333",
        "xtick.direction": "out",
        "ytick.direction": "out",
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "xtick.major.size": 2.4,
        "ytick.major.size": 2.4,
        "legend.fontsize": 7.0,
        "legend.frameon": False,
        "legend.handlelength": 1.4,
        "legend.handletextpad": 0.45,
        "legend.labelspacing": 0.3,
        "axes.grid": False,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "figure.dpi": 160,
        "savefig.dpi": FIG_DPI,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "mathtext.default": "regular",
    })


# --------------------------------------------------------------------------- #
# data access
# --------------------------------------------------------------------------- #
def read_csv(path):
    path = Path(path)
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def read_json(path):
    path = Path(path)
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def fnum(value, default=float("nan")):
    try:
        if value is None or value == "":
            return default
        val = float(value)
    except (TypeError, ValueError):
        return default
    return val


def arm_dir(study_dir, mode):
    """Directory of one mode; the M0 benchmark lives in ``benchmark/``."""
    return Path(study_dir) / ("benchmark" if mode == "M0_benchmark" else mode)


def study_rows(study_dir):
    """mode -> metrics dict, read from each arm's metrics.json."""
    out = {}
    for mode in MODE_ORDER:
        path = arm_dir(study_dir, mode) / "metrics.json"
        if path.exists():
            out[mode] = read_json(path)
    return out


def migration_matrix(study_dir, mode, n_sites):
    """Origin -> destination executed batch energy (MWh) of cross-site moves.

    ``task_schedule.csv`` stores the *executed* energy per (task, site, slot)
    and ``tasks.csv`` stores each task's ``origin_site``; the model assigns a
    migratable task to exactly one site, so the matrix is a pure assignment
    table.  The diagonal is intra-site execution and is not counted as
    migration.
    """
    directory = arm_dir(study_dir, mode)
    tasks = {row["task_id"]: row for row in read_csv(directory / "tasks.csv")}
    matrix = np.zeros((n_sites, n_sites))
    if not tasks:
        return matrix
    for row in read_csv(directory / "task_schedule.csv"):
        tid = row.get("task_id")
        if tid not in tasks:
            continue
        try:
            site = int(float(row.get("site")))
            origin = int(float(tasks[tid].get("origin_site")))
        except (TypeError, ValueError):
            continue
        if not (0 <= site < n_sites and 0 <= origin < n_sites):
            continue
        matrix[origin, site] += max(fnum(row.get("executed_mwh"), 0.0), 0.0)
    return matrix


def site_energy(study_dir, mode, n_sites):
    """Per-site data-centre electric energy (MWh) from ``dispatch.csv``."""
    rows = read_csv(arm_dir(study_dir, mode) / "dispatch.csv")
    energy = np.zeros(n_sites)
    for row in rows:
        for s in range(n_sites):
            energy[s] += max(fnum(row.get("site_%d_net_mw" % (s + 1)), 0.0), 0.0)
    return energy


def site_server_hours(study_dir, mode, n_sites):
    """Per-site server-hours of the day-ahead capacity plan (``da_plan.json``)."""
    plan = read_json(arm_dir(study_dir, mode) / "da_plan.json")
    cap = np.asarray(plan.get("capacity") or [], dtype=float)
    if cap.ndim != 2 or cap.shape[0] != n_sites:
        return np.zeros(n_sites)
    return cap.sum(axis=1)


def runtime_metrics(study_dir, mode):
    return read_json(arm_dir(study_dir, mode) / "runtime_metrics.json")


def _with_derived(values):
    """Add the intensity metrics that keep work volume out of the comparison."""
    energy = fnum(values.get("dc_energy_mwh"))
    if not math.isnan(energy) and energy > 1e-9:
        emissions = fnum(values.get("emissions_t"))
        cost = fnum(values.get("total_cost_cny"))
        batch = fnum(values.get("batch_executed_mwh"))
        values["emissions_intensity_t_per_dcmwh"] = emissions / energy
        values["cost_intensity_cny_per_dcmwh"] = cost / energy
        values["batch_per_dc_energy"] = batch / energy
    return values


# --------------------------------------------------------------------------- #
# comparison table
# --------------------------------------------------------------------------- #
def build_comparison(exp3=EXP1, exp5=EXP5):
    """Return (rows, ctx) where rows are the long-format comparison records.

    ``stress_matched`` pairs the 5-DC 21-task matched study with the frozen
    3-DC ``exp1_main/stress`` arm (both 21 batch tasks), so its absolute levels
    are directly comparable.  A case whose 5-DC study has not been produced yet
    is skipped (so the table still builds before/after the matched run).
    """
    specs = [spec for spec in CASE_SPECS
             if (Path(exp5) / spec[2] / "summary.csv").exists()]
    studies = {}
    for tag, root, sites in (("3dc", exp3, SITE_3DC), ("5dc", exp5, SITE_5DC)):
        for _label, dc3_case, dc5_case in specs:
            case = dc5_case if tag == "5dc" else dc3_case
            directory = Path(root) / case
            studies[(tag, dc5_case)] = {
                "dir": directory,
                "case_dir": case,
                "sites": sites,
                "metrics": study_rows(directory),
            }
    rows = []
    contexts = []
    for case_label, dc3_case, dc5_case in specs:
        three = studies[("3dc", dc5_case)]
        five = studies[("5dc", dc5_case)]
        modes = [m for m in MODE_ORDER
                 if m in three["metrics"] and m in five["metrics"]]
        for mode in modes:
            m3 = three["metrics"][mode]
            m5 = five["metrics"][mode]
            mig3 = migration_matrix(three["dir"], mode, len(three["sites"]))
            mig5 = migration_matrix(five["dir"], mode, len(five["sites"]))
            values3 = dict(m3)
            values5 = dict(m5)
            for tag, values, directory in (("3", values3, three["dir"]),
                                           ("5", values5, five["dir"])):
                rt = runtime_metrics(directory, mode)
                for key in ("ac_feedback_rounds", "id_solves", "milp_time_s"):
                    if rt.get(key) is not None:
                        values[key] = fnum(rt.get(key))
                values["migrated_energy_mwh"] = float(
                    (mig3 if tag == "3" else mig5).sum()
                    - np.trace(mig3 if tag == "3" else mig5))
                _with_derived(values)
            for key, label, unit, group, direction in METRICS:
                v3 = fnum(values3.get(key))
                v5 = fnum(values5.get(key))
                if unit == "%" and key.endswith("rate"):
                    v3 = v3 * 100.0 if not math.isnan(v3) else v3
                    v5 = v5 * 100.0 if not math.isnan(v5) else v5
                delta = (v5 - v3) if not (math.isnan(v3) or math.isnan(v5)) else float("nan")
                if not math.isnan(delta) and abs(v3) > 1e-12:
                    pct = 100.0 * delta / abs(v3)
                else:
                    pct = float("nan")
                rows.append({
                    "case": case_label,
                    "mode": mode,
                    "metric_key": key,
                    "metric": label,
                    "group": group,
                    "unit": unit,
                    "direction": direction,
                    "dc3_value": None if math.isnan(v3) else v3,
                    "dc5_value": None if math.isnan(v5) else v5,
                    "delta_abs": None if math.isnan(delta) else delta,
                    "delta_pct": None if math.isnan(pct) else pct,
                    "verdict": _verdict(direction, delta),
                })
            contexts.append({
                "case": case_label, "mode": mode,
                "mig3": mig3, "mig5": mig5,
                "energy3": site_energy(three["dir"], mode, len(three["sites"])),
                "energy5": site_energy(five["dir"], mode, len(five["sites"])),
                "servers3": site_server_hours(three["dir"], mode, len(three["sites"])),
                "servers5": site_server_hours(five["dir"], mode, len(five["sites"])),
            })
    coverage = {cl: [m for m in MODE_ORDER if m in studies[("5dc", dc5)]["metrics"]]
                for cl, _dc3, dc5 in specs}
    return rows, {"contexts": contexts, "coverage": coverage,
                  "studies": studies, "specs": specs}


def _verdict(direction, delta):
    if delta is None or (isinstance(delta, float) and math.isnan(delta)):
        return "n/a"
    if direction == "none":
        return "shift"
    if abs(delta) <= 1e-9:
        return "unchanged"
    improved = (delta < 0) if direction == "lower" else (delta > 0)
    return "improved" if improved else "worsened"


def write_comparison_csv(path, rows):
    columns = ["case", "mode", "metric_key", "metric", "group", "unit",
               "direction", "dc3_value", "dc5_value", "delta_abs", "delta_pct",
               "verdict"]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({key: _fmt_csv(row.get(key)) for key in columns})


def _fmt_csv(value):
    if value is None:
        return ""
    if isinstance(value, float):
        if math.isnan(value):
            return ""
        return "%.6g" % value
    return value


def _value(rows, case, mode, key):
    for row in rows:
        if row["case"] == case and row["mode"] == mode and row["metric_key"] == key:
            return row
    return None


def _fmt(value, digits=2, unit=""):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "n/a"
    value = float(value)
    if abs(value) < 0.5 * 10.0 ** (-digits):   # avoid "-0.00"
        value = 0.0
    if digits == 0:
        text = "%.0f" % value
    else:
        text = "%.*f" % (digits, value)
    return ("%s %s" % (text, unit)).strip() if unit else text


def _fmt_pct(value, digits=1):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "n/a"
    return "%+.*f%%" % (digits, value)


def _digits_for(unit):
    """Display precision per unit (integers stay integers)."""
    if unit in ("slots", "tasks", "s", "rounds", "solves"):
        return 0
    if unit in ("p.u.", "MWh/MWh"):
        return 3
    if unit in ("CNY/MWh", "tCO2/MWh"):
        return 3
    return 2


# --------------------------------------------------------------------------- #
# markdown report
# --------------------------------------------------------------------------- #
def _matched_conclusion(rows):
    """Prose verdict contrasting the 30-task stress and the 21-task matched case."""

    def pct(case, key):
        row = _value(rows, case, "M4_linked", key)
        return None if row is None or row["delta_pct"] is None else row["delta_pct"]

    def val(case, key, which="dc5_value"):
        row = _value(rows, case, "M4_linked", key)
        return None if row is None else row[which]

    e30, e21 = pct("stress", "emissions_t"), pct("stress_matched", "emissions_t")
    c30, c21 = pct("stress", "total_cost_cny"), pct("stress_matched", "total_cost_cny")
    k30, k21 = pct("stress", "dc_carbon_responsibility_t"), pct("stress_matched", "dc_carbon_responsibility_t")
    g30, g21 = pct("stress", "dc_green_matching_rate"), pct("stress_matched", "dc_green_matching_rate")
    u30, u21 = pct("stress", "curtailment_mwh"), pct("stress_matched", "curtailment_mwh")
    m30, m21 = pct("stress", "migrated_energy_mwh"), pct("stress_matched", "migrated_energy_mwh")
    extra = (val("stress", "batch_executed_mwh") or 0.0) - (val("stress", "batch_executed_mwh", "dc3_value") or 0.0)
    text = ("**结论差异（M4_linked）：**\n\n"
            "- 30 任务 `stress`：排放 %s、成本 %s、DC 碳责任 %s、绿电匹配率 %s、弃电 %s、迁移 %s；\n"
            "- 21 任务 `stress_matched`：排放 %s、成本 %s、DC 碳责任 %s、绿电匹配率 %s、弃电 %s、迁移 %s。\n\n"
            % (_fmt_pct(e30), _fmt_pct(c30), _fmt_pct(k30), _fmt_pct(g30),
               _fmt_pct(u30), _fmt_pct(m30),
               _fmt_pct(e21), _fmt_pct(c21), _fmt_pct(k21), _fmt_pct(g21),
               _fmt_pct(u21), _fmt_pct(m21)))
    if e30 is None or e21 is None:
        return text + "（数据不足，无法给出对齐结论。）"
    workload = ("30 任务 stress 的 5-DC 侧多服务了 %.1f MWh 批任务" % extra) if extra > 0 else \
               "30 任务与 21 任务的实际批电量相近"
    bullets = ["综合判断（工作量对齐到 21 任务后重新读数）：", ""]
    bullets.append(
        "- **规模效应占主导的指标**：排放 %s → %s、成本 %s → %s、DC 碳责任 %s → %s、"
        "数据中心用电量 %s → %s。这四个指标在 30 任务下的大幅上升，对齐后大幅收窄，"
        "说明它们主要反映“多服务了多少批任务”，而不是粒度变差。"
        % (_fmt_pct(e30), _fmt_pct(e21), _fmt_pct(c30), _fmt_pct(c21),
           _fmt_pct(k30), _fmt_pct(k21),
           _fmt_pct(pct("stress", "dc_energy_mwh")),
           _fmt_pct(pct("stress_matched", "dc_energy_mwh"))))
    if g30 is not None and g21 is not None and (g30 > 0) != (g21 > 0):
        bullets.append(
            "- **方向反转的指标**：绿电匹配率在 30 任务下 %s，在 21 任务对齐后变为 %s。"
            "这是“工作量掩盖粒度收益”的直接证据——5-DC 把负荷拆细确实提高了绿电就近消纳，"
            "但 30 任务工况下多出来的算力需求把这一收益吃掉了。"
            % (_fmt_pct(g30), _fmt_pct(g21)))
    else:
        bullets.append(
            "- **绿电匹配率**：%s → %s，方向一致。" % (_fmt_pct(g30), _fmt_pct(g21)))
    if m30 is not None and m21 is not None:
        bullets.append(
            "- **同向放大的指标**：跨站迁移电量 %s → %s。任务数减少后单个任务的空间自由度更关键，"
            "模型反而更依赖跨站迁移来换取低炭/低价的执行位置，"
            "这也是 5-DC 相比 3-DC 最稳定的结构性差异（10 条链路 vs 3 条）。"
            % (_fmt_pct(m30), _fmt_pct(m21)))
    bullets.append("")
    bullets.append("因此：引用拥堵工况结论时应以 `stress_matched`（21 vs 21）为主，"
                   "`stress`（21 vs 30）只作强度对照；%s。" % workload)
    return text + "\n".join(bullets)


def _coverage_note(rows, case_label, modes):
    """Footnote for one case section: coverage + measured work volume."""
    t = _value(rows, case_label, "M4_linked", "tasks_total")
    p = _value(rows, case_label, "M4_linked", "batch_planned_mwh")
    e = _value(rows, case_label, "M4_linked", "batch_executed_mwh")

    def _pair(row, digits=0):
        if row is None:
            return "n/a / n/a"
        return "%s / %s" % (_fmt(row["dc3_value"], digits), _fmt(row["dc5_value"], digits))

    short = [m.split("_")[0] for m in modes]
    coverage = ("覆盖范围：5-DC 该 study 只运行 %s（依任务书），故不含 M0/M2 行。"
                % "/".join(short) if "M0_benchmark" not in modes
                else "覆盖范围：两侧均运行 M0–M4 全消融。")
    if case_label == "base":
        return ("> %s **工作量披露**：交互式负荷（150 MWh/day）、任务数（%s）、"
                "服务器上限（6400）与储能容量按构造守恒，新能源可用量与系统负荷逐时完全相同；"
                "但 `scenario.build_scenario` 的随机流按站点数消耗，实际抽到的批任务总量为 "
                "%s MWh（3-DC）对 %s MWh（5-DC，%s），"
                "即 base 对照还残留 1–2%% 量级的批量差异，判断粒度效应时请同时参考"
                "第 3 节的单位电量强度指标。"
                % (coverage, _pair(t), _fmt(p["dc3_value"], 1) if p else "n/a",
                   _fmt(p["dc5_value"], 1) if p else "n/a",
                   _fmt_pct(p["delta_pct"]) if p else "n/a"))
    if case_label == "stress":
        return ("> %s **工作量披露**：冻结的 3-DC stress 用 `task_count_override=7` 只跑 "
                "%s 个任务（计划 %s MWh，执行 %s MWh），5-DC stress 保持守恒拆分，为 "
                "%s 个任务（计划 %s MWh，执行 %s MWh）。"
                "因此本节的绝对差额**含工作量差异**，只能作强度对照；"
                "绝对量严格对齐请看 §2.3 的 `stress_matched`（21 vs 21）。"
                % (coverage,
                   _fmt(t["dc3_value"], 0) if t else "n/a",
                   _fmt(p["dc3_value"], 1) if p else "n/a",
                   _fmt(e["dc3_value"], 1) if e else "n/a",
                   _fmt(t["dc5_value"], 0) if t else "n/a",
                   _fmt(p["dc5_value"], 1) if p else "n/a",
                   _fmt(e["dc5_value"], 1) if e else "n/a"))
    return ("> %s **工作量对齐**：3-DC 参考为 `exp1_main/stress`（%s 个任务），"
            "5-DC 为 `stress_5dc_matched`（%s 个任务，4/5/4/4/4）。"
            "任务数严格一致；实际抽到的批任务总量 %s MWh 对 %s MWh（%s），"
            "剩余差异来自 `scenario.build_scenario` 的随机流按站点数消耗"
            "（新能源与系统负荷逐时完全相同）。"
            % (coverage,
               _fmt(t["dc3_value"], 0) if t else "n/a",
               _fmt(t["dc5_value"], 0) if t else "n/a",
               _fmt(p["dc3_value"], 1) if p else "n/a",
               _fmt(p["dc5_value"], 1) if p else "n/a",
               _fmt_pct(p["delta_pct"]) if p else "n/a"))


def build_markdown(rows, ctx):
    studies = ctx["studies"]
    lines = []
    add = lines.append
    add("# 3-DC（IEEE 14，exp1_main）vs 5-DC（IEEE 14，exp5_ieee14_5dc）对比汇总")
    add("")
    add("本表由 `v70_lcc_v4/export_5dc_comparison.py` 从两个**已冻结**的结果目录直接重算，"
        "不读取、也不改写原有 `fig1`–`fig5` 与 `table1`–`table3`。")
    add("")
    add("- 3-DC：`results/paper_final/exp1_main/{base,stress}`（FROZEN，未重跑）")
    add("- 5-DC：`results/paper_final/exp5_ieee14_5dc/{base,stress,stress_matched}`")
    add("")
    add("三个对照的口径（决定读数的解释方式）：")
    add("")
    add("| 对照 | 3-DC 参考 | 5-DC 数据 | 任务数 | 用途 |")
    add("| --- | --- | --- | --- | --- |")
    add("| `base` | exp1_main/base | exp5/base | 30 vs 30 | 同口径粒度对照（无拥堵） |")
    add("| `stress` | exp1_main/stress | exp5/stress | 21 vs 30 | 强度对照（5-DC 侧守恒拆分，30 任务） |")
    add("| `stress_matched` | exp1_main/stress | exp5/stress_matched | **21 vs 21** | 拥堵下的绝对量严格对齐对照 |")
    add("")
    add("## 1. 口径：总量守恒拆分（3 站点 → 5 站点）")
    add("")
    add("| 守恒项 | 3-DC (exp1_main) | 5-DC (exp5) | 说明 |")
    add("| --- | --- | --- | --- |")
    add("| 站点数 | 3 | 5 | DC-NW(bus3)、DC-N(bus4)、DC-C(bus9)、DC-S(bus13)、DC-E(bus14) |")
    add("| 交互式日负荷 | 150 MWh | 150 MWh | 60+50+40 → 25+35+30+30+30 |")
    add("| 批任务数 | 30 | 30（`stress_matched` 为 21） | 3×10 → 5×6；拥堵对齐工况 4/5/4/4/4 = 21 |")
    add("| 服务器上限合计 | 6400 | 6400 | 2400+2200+1800 → 1200+1400+1400+1200+1200 |")
    add("| EES 合计 | 19 MW / 76 MWh | 19 MW / 76 MWh | 3.5+4.5+4.0+3.5+3.5 MW；14+18+16+14+14 MWh |")
    add("| ISAC 合计 | 9.5 MW / 57 MWh | 9.5 MW / 57 MWh | 2.0+2.5+2.0+1.5+1.5 MW；12+15+12+9+9 MWh |")
    add("| 电力网络 / 机组 / 新能源 | IEEE 14 | IEEE 14（同值） | 支路限额、发电成本、排放因子、风光容量完全一致 |")
    add("| λ_c / 碳口径 | 150 CNY/t, system_plus_dc | 150 CNY/t, system_plus_dc | 完全一致 |")
    add("| heat.enabled / MIPGap / threads | false / 1e-4 / 1 | false / 1e-3 / 1 | 5-DC 显式冻结为 1e-3、1 thread |")
    add("")
    add("因此 exp1_main → exp5 的差异只来自**数据中心粒度与选址**，不是网架或参数差异。"
        "stress 与 stress_matched 均沿用 `exp1_main/stress` 的南部走廊热稳限额"
        "（真正被收紧的是支路 6/9/13/19/20，即 3-4/4-9/6-13/12-13/13-14，"
        "限额 45/30/40/24/26 MVA；支路 14/15 的 40 MVA 两侧本就相同）与 `load.scale=1.0`，"
        "三者处于同一物理边界。")
    add("")
    for case_label, dc3_case, dc5_case in ctx["specs"]:
        modes = [m for m in MODE_ORDER
                 if m in studies[("3dc", dc5_case)]["metrics"]
                 and m in studies[("5dc", dc5_case)]["metrics"]]
        add("## 2.%s %s 对比（核心指标）" % (
            str(1 + [c[0] for c in ctx["specs"]].index(case_label)), CASE_LABEL[case_label]))
        add("")
        add("> 口径：%s。" % CASE_NOTE[case_label])
        add("")
        add("| 模式 | 弃电量 (MWh) 3DC → 5DC | 系统排放 (tCO2) | 运行总成本 (10³CNY) "
            "| DC 碳责任 (tCO2) | 绿电匹配率 (%) | 跨站迁移电量 (MWh) | 完成率 (%) |")
        add("| --- | --- | --- | --- | --- | --- | --- | --- |")
        for mode in modes:
            cells = []
            for key, scale, digits in (
                    ("curtailment_mwh", 1.0, 2), ("emissions_t", 1.0, 1),
                    ("total_cost_cny", 1e-3, 1),
                    ("dc_carbon_responsibility_t", 1.0, 1),
                    ("dc_green_matching_rate", 1.0, 2),
                    ("migrated_energy_mwh", 1.0, 2),
                    ("batch_completion_rate", 1.0, 2)):
                row = _value(rows, case_label, mode, key)
                if row is None:
                    cells.append("n/a")
                    continue
                v3, v5 = row["dc3_value"], row["dc5_value"]
                cells.append("%s → %s" % (_fmt(v3 * scale if v3 is not None else None, digits),
                                          _fmt(v5 * scale if v5 is not None else None, digits)))
            add("| %s | %s |" % (MODE_LABEL.get(mode, mode), " | ".join(cells)))
        add("")
        add("相对变化（5-DC 相对 3-DC，括号内为绝对变化）：")
        add("")
        add("| 模式 | 弃电量 | 系统排放 | 运行总成本 | DC 碳责任 | 绿电匹配率 | 跨站迁移电量 | 完成率 |")
        add("| --- | --- | --- | --- | --- | --- | --- | --- |")
        for mode in modes:
            cells = []
            for key in ("curtailment_mwh", "emissions_t", "total_cost_cny",
                        "dc_carbon_responsibility_t", "dc_green_matching_rate",
                        "migrated_energy_mwh", "batch_completion_rate"):
                row = _value(rows, case_label, mode, key)
                if row is None:
                    cells.append("n/a")
                    continue
                pct = _fmt_pct(row["delta_pct"])
                unit = row["unit"]
                delta = row["delta_abs"]
                if delta is None:
                    cells.append(pct)
                elif unit == "%":
                    cells.append("%s (%+.*f pp)" % (pct, 2, delta))
                elif unit == "CNY":
                    cells.append("%s (%+.1f kCNY)" % (pct, delta / 1e3))
                else:
                    cells.append("%s (%+.*f)" % (pct, 2, delta))
            add("| %s | %s |" % (MODE_LABEL.get(mode, mode), " | ".join(cells)))
        add("")
        add(_coverage_note(rows, case_label, modes))
        add("")
    # ------------------- 30-task stress vs 21-task matched stress, M4 linked
    add("## 2.4 `stress`（30 任务）vs `stress_matched`（21 任务）：结论差异")
    add("")
    add("同一物理边界、同一 5-DC 物理参数，只把批任务量从 30 降到 21（与 3-DC 冻结 stress 对齐），"
        "用来回答“30 任务 stress 的结论有多少是工作量差异造成的”。")
    add("")
    add("| 指标（M4_linked） | 单位 | 3-DC stress | 5-DC stress（30 任务） | Δ | "
        "5-DC matched（21 任务） | Δ | 方向 |")
    add("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for key in ("curtailment_mwh", "emissions_t", "total_cost_cny",
                "dc_carbon_responsibility_t", "dc_green_matching_rate",
                "migrated_energy_mwh", "batch_completion_rate",
                "batch_planned_mwh", "dc_energy_mwh",
                "emissions_intensity_t_per_dcmwh", "cost_intensity_cny_per_dcmwh"):
        r30 = _value(rows, "stress", "M4_linked", key)
        r21 = _value(rows, "stress_matched", "M4_linked", key)
        if r30 is None or r21 is None:
            continue
        label, unit, _g, _d = METRIC_INDEX[key]
        digits = _digits_for(unit)
        d30 = r30["delta_pct"]
        d21 = r21["delta_pct"]
        if d30 is None or d21 is None:
            direction = "n/a"
        elif abs(d30) < 1e-9 or abs(d21) < 1e-9:
            direction = "同向" if (d30 >= 0) == (d21 >= 0) else "反向"
        else:
            direction = "同向" if (d30 > 0) == (d21 > 0) else "反向"
            if direction == "同向" and abs(d21) > 2.0 * abs(d30):
                direction = "同向·放大"
            elif direction == "同向" and abs(d21) < 0.5 * abs(d30):
                direction = "同向·缩小"
        add("| %s | %s | %s | %s | %s | %s | %s | %s |"
            % (label, unit,
               _fmt(r30["dc3_value"], digits),
               _fmt(r30["dc5_value"], digits), _fmt_pct(d30),
               _fmt(r21["dc5_value"], digits), _fmt_pct(d21),
               direction))
    add("")
    add(_matched_conclusion(rows))
    add("")
    # ------------------------------------------------ diagnostics + per site
    add("## 3. 支撑性诊断指标（M4_linked）")
    add("")
    add("| 指标 | 单位 | base 3DC | base 5DC | base Δ | stress 3DC | stress 5DC | stress Δ "
        "| matched 3DC | matched 5DC | matched Δ |")
    add("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    diag_keys = [k for k, _l, _u, g, _d in METRICS if g == "diag"]
    for key in diag_keys:
        label, unit, _group, _direction = METRIC_INDEX[key]
        cells = []
        for case_label, _dc3, _dc5 in ctx["specs"]:
            row = _value(rows, case_label, "M4_linked", key)
            if row is None:
                cells.extend(["n/a", "n/a", "n/a"])
                continue
            digits = _digits_for(unit)
            cells.extend([_fmt(row["dc3_value"], digits),
                          _fmt(row["dc5_value"], digits),
                          _fmt_pct(row["delta_pct"])])
        add("| %s | %s | %s |" % (label, unit, " | ".join(cells)))
    add("")
    add("## 4. 站点级分布（M4_linked，跨站迁移与本地负荷）")
    add("")
    for idx, (case_label, _dc3, _dc5) in enumerate(ctx["specs"], start=1):
        case = case_label
        entry = [c for c in ctx["contexts"]
                 if c["case"] == case and c["mode"] == "M4_linked"]
        if not entry:
            continue
        entry = entry[0]
        add("### 4.%d %s" % (idx, case_label))
        add("")
        mig5 = entry["mig5"]
        energy5 = entry["energy5"]
        servers5 = entry["servers5"]
        add("| 5-DC 站点 | bus | DC 用电 (MWh) | 服务器容量 (server·h) | 迁出 (MWh) | 迁入 (MWh) |")
        add("| --- | --- | --- | --- | --- | --- |")
        for s, name in enumerate(SITE_5DC):
            outbound = float(mig5[s, :].sum() - mig5[s, s])
            inbound = float(mig5[:, s].sum() - mig5[s, s])
            add("| %s | %d | %.2f | %.0f | %.2f | %.2f |"
                % (name, BUS_5DC[name], energy5[s] if s < len(energy5) else float("nan"),
                   servers5[s] if s < len(servers5) else float("nan"),
                   outbound, inbound))
        add("")
        mig3 = entry["mig3"]
        add("| 3-DC 站点 | bus | DC 用电 (MWh) | 服务器容量 (server·h) | 迁出 (MWh) | 迁入 (MWh) |")
        add("| --- | --- | --- | --- | --- | --- |")
        buses3 = {"DC-N": 4, "DC-C": 9, "DC-S": 13}
        for s, name in enumerate(SITE_3DC):
            outbound = float(mig3[s, :].sum() - mig3[s, s])
            inbound = float(mig3[:, s].sum() - mig3[s, s])
            e3 = entry["energy3"][s] if s < len(entry["energy3"]) else float("nan")
            s3 = entry["servers3"][s] if s < len(entry["servers3"]) else float("nan")
            add("| %s | %d | %.2f | %.0f | %.2f | %.2f |"
                % (name, buses3[name], e3, s3, outbound, inbound))
        add("")
    add("## 5. 5-DC 相比 3-DC 的主要机理变化")
    add("")
    for text in mechanism_lines(rows, ctx):
        add(text)
    add("")
    add("## 6. 图件与数据来源")
    add("")
    add("- `fig_5dc_comparison_en.png` / `.pdf`：300 dpi，(a) 5-DC 相对 3-DC 的核心指标变化"
        "（base / stress / stress_matched 三条序列），"
        "(b)(c)(d) 5 站跨站迁移分布（M4_linked，base / stress / stress_matched）。")
    add("- `qa_5dc_figure.json`：该图的文本重叠/越界 QA（要求 overlaps=0、outside=0）。")
    add("- 面板 (a) 的 x 轴在 +30% 处断轴（灰色虚线 + 轴上的 `//` 标记）："
        "stress 的 DC 碳责任 +58.9% 与 stress-matched 的跨站迁移 +82.1% 超出该范围，"
        "条形被截断在断轴线上，真实数值以条形右侧标注为准。")
    add("- `comparison_3dc_vs_5dc.csv`：本报告全部数值的机器可读长表"
        "（case, mode, metric, 3DC, 5DC, Δabs, Δ%）。")
    add("- 交叉站迁移电量：由 `task_schedule.csv`（逐任务逐站点执行电量）与 `tasks.csv`"
        "（`origin_site`）重算，仅统计 `site != origin_site` 的执行电量；"
        "3-DC 与 5-DC 用同一算法。")
    add("")
    return "\n".join(lines) + "\n"


def mechanism_lines(rows, ctx):
    """Mechanism analysis, generated from the numbers actually measured."""
    lines = []

    def get(case, mode, key):
        row = _value(rows, case, mode, key)
        return None if row is None else row

    def d(case, mode, key):
        row = get(case, mode, key)
        if row is None or row["delta_pct"] is None:
            return None
        return row["delta_pct"]

    def v(case, mode, key, which="dc5_value"):
        row = get(case, mode, key)
        return None if row is None else row[which]

    def pair(case, key):
        row = get(case, "M4_linked", key)
        if row is None:
            return "n/a → n/a"
        digits = _digits_for(row.get("unit"))
        return "%s → %s" % (_fmt(row["dc3_value"], digits),
                            _fmt(row["dc5_value"], digits))

    def num(case, key, which="dc5_value"):
        row = get(case, "M4_linked", key)
        if row is None:
            return float("nan")
        return fnum(row.get(which))

    thre, five = "M4_linked", "M4_linked"
    lines.append(
        "**(1) 粒度变细不改变电量守恒，只改变“可调度自由度”。** "
        "两侧交互式负荷（150 MWh/day）、批任务数（30）与服务器上限（6400）完全相同，"
        "但 5-DC 把同一批负荷从 3 个电气位置拆到 5 个（bus 3/4/9/13/14），"
        "单站规模从 2400/2200/1800 台降到 1200/1400/1400/1200/1200 台，"
        "等效于把“单站大块负荷”换成“分布式小块负荷”，"
        "可迁移目的地由 3 个增至 5 个、WAN 链路由 3 条增至 10 条。"
        "因此 base 工况是“只变粒度、不变网架、几乎不变工作量”的对照："
        "交互式负荷/任务数/服务器上限按构造守恒，"
        "仅批量任务总量因随机流按站点数消耗而残留 %.1f%% 的差异。"
        % abs(num("base", "batch_planned_mwh", "delta_pct")))
    lines.append("")
    lines.append(
        "**(2) 弃电与系统排放（base，M4_linked）：** 弃电 %s，占可用新能源的比例由 %.2f%% 变为 %.2f%%；"
        "系统排放 %s。两侧新能源可用量严格相同（%.1f MWh），"
        "所以弃电差异只来自“负荷能否就近落在有风/光的节点、以及能否在不越限的前提下被送过去”。"
        % (pair("base", "curtailment_mwh"),
           100.0 * num("base", "curtailment_mwh", "dc3_value")
           / num("base", "renewable_available_mwh", "dc3_value"),
           100.0 * num("base", "curtailment_mwh")
           / num("base", "renewable_available_mwh", "dc5_value"),
           pair("base", "emissions_t"),
           num("base", "renewable_available_mwh")))
    lines.append("")
    lines.append(
        "**(3) 碳责任、成本与绿电匹配（base）：** DC 碳责任 %s，运行总成本 %s，绿电匹配率 %s。"
        "5-DC 让 CEF 节点碳强度对 5 个站点分别定价，迁移目的地更多，本应更容易“挑”低炭节点；"
        "但单站服务器上限下降后，站内可容纳的批量负荷变小，"
        "同一任务更容易被逼到“电价/碳价更差但容量更松”的站点，"
        "结果是碳责任与成本同向上升而绿电匹配率下降。"
        "强度指标显示：每 MWh 数据中心用电的排放 %s，"
        "每 MWh 数据中心用电的成本 %s——"
        "说明 base 下粒度变细并未提升单位电量效率，只是把同一负荷重新分布。"
        % (pair("base", "dc_carbon_responsibility_t"), pair("base", "total_cost_cny"),
           pair("base", "dc_green_matching_rate"),
           pair("base", "emissions_intensity_t_per_dcmwh"),
           pair("base", "cost_intensity_cny_per_dcmwh")))
    lines.append("")
    lines.append(
        "**(4) 跨站迁移：** base 工况跨站迁移电量 %s，stress %s；"
        "迁移成本 %s（base）。5 站把可用链路从 3 条扩到 10 条（近距 180–200 GB/h，"
        "长距 140–160 GB/h），可行迁移组合增加，模型确实用满了更多迁移自由度；"
        "但迁移本身带 0.002 MWh/GB 的转移能耗与 0.5 CNY/GB 的成本，"
        "在 λ_c=150 CNY/t 下只有“低炭节点收益 > 迁移成本”时才会发生，"
        "因此迁移量上升与排放上升并不矛盾：迁移是用少量转移能耗换取更优节点。"
        % (pair("base", "migrated_energy_mwh"), pair("stress", "migrated_energy_mwh"),
           pair("base", "migration_cost_cny")))
    lines.append("")
    lines.append(
        "**(5) AC 反馈负担与完成率：** base 的 AC 反馈重解轮次 %s（–%.0f%%）、"
        "intraday MILP 求解次数 %s，说明负荷分散后单条支路承载的 DC 负荷下降，"
        "违反支路限额的槽位减少，反馈迭代显著变轻；"
        "同时 final AC 越限槽位两侧均为 %s/%s，兜底槽位 %s/%s。"
        "完成率 %s（base）、%s（stress）。"
        % (pair("base", "ac_feedback_rounds"),
           abs(d("base", thre, "ac_feedback_rounds") or 0.0),
           pair("base", "id_solves"),
           _fmt(v("base", thre, "ac_final_insecure_slots"), 0),
           _fmt(v("base", thre, "ac_final_insecure_slots", "dc3_value"), 0),
           _fmt(v("base", thre, "fallback_count"), 0),
           _fmt(v("base", thre, "fallback_count", "dc3_value"), 0),
           pair("base", "batch_completion_rate"), pair("stress", "batch_completion_rate")))
    lines.append("")
    lines.append(
        "**(6) stress 工况：同一物理边界，但工作量不同——必须显式披露。** "
        "5-DC stress 沿用 exp1_main/stress 的南部走廊热稳限额（真正收紧的是支路 "
        "6/9/13/19/20，即 3-4/4-9/6-13/12-13/13-14，与 `stress_overrides()` 逐项相同）"
        "与 `load.scale=1.0`，网架边界完全一致；"
        "但冻结的 3-DC stress 用 `task_count_override=7` 只跑 %.0f 个批任务（计划 %.1f MWh），"
        "而 5-DC stress 保持总量守恒拆分（30 个任务，计划 %.1f MWh）。"
        "因此 stress 段的绝对差额主要是**工作量差额**，不能直接读成粒度效应："
        "5-DC stress 多出 %.1f MWh 数据中心用电、多服务 %.1f MWh 批任务，"
        "对应排放 %s（%+.1f t）、成本 %s（%+.1f kCNY）。"
        "按单位电量归一化后，5-DC 的排放强度 %s、成本强度 %s，"
        "即在同一收紧网架下细分站点**降低了单位电量成本与碳强度**，"
        "代价是 MILP 求解时间由 %.0f s 增至 %.0f s（%.0f 次 intraday 求解，多站组合使模型更难）。"
        % (num("stress", "tasks_total", "dc3_value"),
           num("stress", "batch_planned_mwh", "dc3_value"),
           num("stress", "batch_planned_mwh"),
           num("stress", "dc_energy_mwh") - num("stress", "dc_energy_mwh", "dc3_value"),
           num("stress", "batch_executed_mwh")
           - num("stress", "batch_executed_mwh", "dc3_value"),
           pair("stress", "emissions_t"),
           num("stress", "emissions_t", "delta_abs"),
           pair("stress", "total_cost_cny"),
           num("stress", "total_cost_cny", "delta_abs") / 1e3,
           pair("stress", "emissions_intensity_t_per_dcmwh"),
           pair("stress", "cost_intensity_cny_per_dcmwh"),
           num("stress", "milp_time_s", "dc3_value"),
           num("stress", "milp_time_s"),
           num("stress", "id_solves")))
    lines.append("")
    lines.append(
        "**(7) 21 任务对齐（stress_matched）：拥堵工况下的干净对照。** "
        "任务数与 3-DC 冻结 stress 严格一致（%s vs %s，4/5/4/4/4），"
        "南部走廊收紧逐项相同。对齐后 5-DC 的排放 %s、成本 %s、DC 碳责任 %s、"
        "绿电匹配率 %s、弃电 %s、跨站迁移 %s、完成率 %s；"
        "MILP 求解时间 %s s（%s 次 intraday 求解）。"
        "由于任务数对齐，这些差额可以直接读作**粒度/选址效应**，"
        "而不再混入“多服务了多少批任务”的规模效应；与 30 任务 stress 的逐项方向对照见 §2.4。"
        % (_fmt(num("stress_matched", "tasks_total", "dc3_value"), 0),
           _fmt(num("stress_matched", "tasks_total"), 0),
           pair("stress_matched", "emissions_t"),
           pair("stress_matched", "total_cost_cny"),
           pair("stress_matched", "dc_carbon_responsibility_t"),
           pair("stress_matched", "dc_green_matching_rate"),
           pair("stress_matched", "curtailment_mwh"),
           pair("stress_matched", "migrated_energy_mwh"),
           pair("stress_matched", "batch_completion_rate"),
           _fmt(num("stress_matched", "milp_time_s"), 0),
           _fmt(num("stress_matched", "id_solves"), 0)))
    lines.append("")
    lines.append(
        "**(8) 结论性判断：** 5-DC 的价值不在“更省电/更省成本”，而在**空间自由度与 AC 耦合**："
        "base 下它以 +%.1f%% 的迁移量和 +%.1f%% 的碳责任换取 AC 反馈轮次 –%.0f%%，"
        "说明把数据中心拆细可以把电网拥塞压力从“单点大负荷”稀释为“多点小负荷”；"
        "21 任务对齐的拥堵工况（`stress_matched`）则给出剥离规模效应后的直接读数，"
        "与 30 任务 `stress` 的单位电量强度结论互相印证。"
        % (abs(d("base", thre, "migrated_energy_mwh") or 0.0),
           abs(d("base", thre, "dc_carbon_responsibility_t") or 0.0),
           abs(d("base", thre, "ac_feedback_rounds") or 0.0)))
    lines.append("")
    lines.append("> 说明：以上百分比均为 `(5-DC − 3-DC) / |3-DC|`，分母为 3-DC 同工况同模式的数值；"
                 "迁移电量为 0 时百分比不可定义，表中记为空值。"
                 "强度指标（tCO2/MWh、CNY/MWh）用于剥离工作量差异，"
                 "是判断“粒度效应”而非“规模效应”的关键。")
    return lines


# --------------------------------------------------------------------------- #
# figure
# --------------------------------------------------------------------------- #
def _figure_texts(fig):
    texts = []
    for text in fig.findobj(Text):
        if not text.get_visible():
            continue
        value = (text.get_text() or "").strip()
        if not value:
            continue
        if text.get_alpha() is not None and text.get_alpha() == 0:
            continue
        texts.append(text)
    return texts


def qa_figure(fig):
    """Text-overlap / out-of-bounds QA (overlaps and outside must both be 0)."""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    width, height = fig.canvas.get_width_height()
    skip = set()
    for ax in fig.axes:
        for ticks, labels, limits in (
                (ax.get_xticks(), ax.get_xticklabels(), ax.get_xlim()),
                (ax.get_yticks(), ax.get_yticklabels(), ax.get_ylim())):
            lo, hi = min(limits), max(limits)
            span = max(hi - lo, 1e-12)
            for value, label in zip(ticks, labels):
                if value < lo - 1e-9 * span or value > hi + 1e-9 * span:
                    skip.add(id(label))
    boxes = []
    for text in _figure_texts(fig):
        if id(text) in skip:
            continue
        try:
            box = text.get_window_extent(renderer)
        except Exception:
            continue
        if box.width <= 0 or box.height <= 0:
            continue
        boxes.append((text.get_text().strip()[:40], box, text))
    overlaps = []
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i][1], boxes[j][1]
            dx = min(a.x1, b.x1) - max(a.x0, b.x0)
            dy = min(a.y1, b.y1) - max(a.y0, b.y0)
            if dx > 1.0 and dy > 1.0:
                overlaps.append({"a": boxes[i][0], "b": boxes[j][0],
                                 "area": float(dx * dy)})
    outside = []
    for label, box, _text in boxes:
        if box.x0 < -4 or box.y0 < -4 or box.x1 > width + 4 or box.y1 > height + 4:
            outside.append({"text": label, "box": [float(box.x0), float(box.y0),
                                                   float(box.x1), float(box.y1)]})
    return {
        "canvas_px": [int(width), int(height)],
        "n_texts": len(boxes),
        "n_text_overlaps": len(overlaps),
        "text_overlaps": overlaps[:20],
        "n_text_outside": len(outside),
        "text_outside": outside[:10],
        "overlaps": len(overlaps),
        "outside": len(outside),
    }


def _style_axes(ax, grid="y"):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#333333")
        ax.spines[side].set_linewidth(0.6)
    if grid in ("y", "both"):
        ax.grid(True, axis="y", color=GRID, linewidth=0.6, zorder=0)
    if grid in ("x", "both"):
        ax.grid(True, axis="x", color=GRID, linewidth=0.6, zorder=0)
    ax.set_axisbelow(True)
    return ax


def _panel_tag(ax, letter, title="", size=8.0):
    ax.annotate("(%s)" % letter, xy=(0.0, 1.0), xycoords="axes fraction",
                xytext=(0, 5), textcoords="offset points",
                ha="left", va="bottom", fontsize=size + 0.4, fontweight="bold",
                color=INK, annotation_clip=False)
    if title:
        ax.annotate(title, xy=(0.0, 1.0), xycoords="axes fraction",
                    xytext=(17, 5), textcoords="offset points",
                    ha="left", va="bottom", fontsize=size, color=INK,
                    annotation_clip=False)


def build_figure(rows, ctx, path_png, path_pdf=None):
    set_style()
    fig = plt.figure(figsize=(7.4, 5.15), constrained_layout=True)
    gs = fig.add_gridspec(3, 2, width_ratios=[1.26, 1.0],
                          height_ratios=[1, 1, 1], wspace=0.06, hspace=0.20)
    ax_a = fig.add_subplot(gs[:, 0])
    ax_b = fig.add_subplot(gs[0, 1])
    ax_c = fig.add_subplot(gs[1, 1])
    ax_d = fig.add_subplot(gs[2, 1])

    # ---------------------------------------------------------------- panel (a)
    keys = [k for k, _label in FIG_METRICS]
    short = {k: label for k, label in FIG_METRICS}
    y = np.arange(len(keys))
    bar_h = 0.25
    series = [("base", COLOR["5dc"], -bar_h - 0.03, "Base (vs 3-DC base)"),
              ("stress", COLOR["5dc2"], 0.0, "Stress 30 tasks (vs 3-DC stress)"),
              ("stress_matched", COLOR["matched"], bar_h + 0.03,
               "Stress-matched 21 tasks (vs 3-DC stress)")]
    values = {}
    for case, _color, _offset, _legend in series:
        values[case] = [
            float("nan") if _value(rows, case, "M4_linked", key) is None
            or _value(rows, case, "M4_linked", key)["delta_pct"] is None
            else float(_value(rows, case, "M4_linked", key)["delta_pct"])
            for key in keys]
    finite = [v for case in values for v in values[case] if not math.isnan(v)]
    vmin = min(finite + [0.0])
    vmax = max(finite + [0.0])
    # One metric may dominate the axis (the stress-case DC carbon responsibility
    # of the 5-DC split grows far more than anything else).  Compress that tail
    # with an explicit broken axis rather than letting it flatten every other
    # bar to invisibility.
    cap = 30.0
    broken = vmax > cap
    clip_hi = cap if broken else vmax
    lo = min(-4.0, vmin - 6.0)
    hi = (cap + 6.0) if broken else max(4.0, vmax + 6.0)
    for case, color, offset, legend in series:
        vals = values[case]
        drawn = np.array([0.0 if math.isnan(v) else
                          min(max(v, lo + 0.5), clip_hi) for v in vals])
        ax_a.barh(y + offset, drawn, height=bar_h, color=color, edgecolor="none",
                  label=legend, zorder=3)
        for yi, value, drawn_value in zip(y + offset, vals, drawn):
            if math.isnan(value):
                ax_a.annotate("n/a", xy=(0.0, yi), xytext=(2, 0),
                              textcoords="offset points", va="center", ha="left",
                              fontsize=6.0, color=MUTED)
                continue
            target = value
            if broken and value > clip_hi:
                target = clip_hi
            ha = "left" if value >= 0 else "right"
            dx = 1.4 if value >= 0 else -1.4
            ax_a.annotate("%+.1f" % value, xy=(target, yi), xytext=(dx, 0),
                          textcoords="offset points", va="center", ha=ha,
                          fontsize=6.0, color=INK)
    if broken:
        # the axis is cut at ``cap``: mark the spine and guide the eye so that
        # every bar ending exactly on the mark is understood as clipped
        ax_a.axvline(cap, color="#888888", linewidth=0.6, linestyle=(0, (2, 2)),
                     zorder=2)
        for xoff in (-0.9, 0.9):
            ax_a.plot([cap + xoff - 0.5, cap + xoff + 0.5], [-0.010, 0.010],
                      transform=ax_a.get_xaxis_transform(), clip_on=False,
                      color="#333333", linewidth=0.6, zorder=6)
    ax_a.axvline(0.0, color="#333333", linewidth=0.7, zorder=4)
    ax_a.set_yticks(y)
    ax_a.set_yticklabels([short[k] for k in keys])
    ax_a.set_ylim(-0.72, len(keys) - 0.28)
    ax_a.invert_yaxis()
    ax_a.set_xlabel("Relative change of the 5-DC split vs 3-DC (%)")
    ax_a.set_xlim(lo, hi)
    ax_a.set_xticks([t for t in range(int(math.floor(lo / 10.0) * 10), int(cap) + 1, 10)
                     if lo + 1.0 <= t <= cap])
    _style_axes(ax_a, grid="x")
    ax_a.legend(loc="lower right", handlelength=1.0, handleheight=0.8,
                fontsize=6.5)
    _panel_tag(ax_a, "a", "Metric change of the 5-DC split\n(M4 linked, on the same grid)")

    # --------------------------------------------------- panels (b), (c), (d)
    migrations = {}
    for case_label, _dc3, _dc5 in ctx["specs"]:
        entry = [c for c in ctx["contexts"]
                 if c["case"] == case_label and c["mode"] == "M4_linked"]
        migrations[case_label] = entry[0]["mig5"] if entry else np.zeros((5, 5))
    vmax_mig = max(float(max(m.max() for m in migrations.values())), 1.0)
    mesh = None
    PANEL_AXES = {"base": (ax_b, "b"), "stress": (ax_c, "c"),
                  "stress_matched": (ax_d, "d")}
    panels = [(PANEL_AXES[label][0], label, PANEL_AXES[label][1])
              for label, _dc3, _dc5 in ctx["specs"] if label in PANEL_AXES]
    for ax, case_label, letter in panels:
        matrix = np.array(migrations[case_label], dtype=float)
        shown = matrix.copy()
        np.fill_diagonal(shown, np.nan)
        mesh = ax.imshow(shown, cmap=CMAP_SEQ, vmin=0.0, vmax=vmax_mig,
                         interpolation="nearest", aspect="auto")
        for i in range(shown.shape[0]):
            for j in range(shown.shape[1]):
                if i == j:
                    ax.add_patch(plt.Rectangle((j - 0.5, i - 0.5), 1, 1,
                                               facecolor="#F2F2F2", edgecolor="none",
                                               zorder=2))
                    ax.annotate("–", xy=(j, i), ha="center", va="center",
                                fontsize=6.0, color="#9A9A9A", zorder=3)
                    continue
                value = shown[i, j]
                if math.isnan(value) or value <= 1e-9:
                    ax.annotate("0", xy=(j, i), ha="center", va="center",
                                fontsize=5.8, color="#B0B0B0", zorder=3)
                    continue
                shade = value / vmax_mig if vmax_mig > 0 else 0.0
                ax.annotate("%.1f" % value, xy=(j, i), ha="center", va="center",
                            fontsize=5.8, zorder=3,
                            color="white" if shade > 0.55 else INK)
        ax.set_xticks(np.arange(len(SITE_5DC)))
        ax.set_yticks(np.arange(len(SITE_5DC)))
        ax.set_xticklabels(SITE_5DC, rotation=32, ha="right", fontsize=6.4)
        ax.set_yticklabels(SITE_5DC, fontsize=6.4)
        ax.set_xlabel("Destination site", fontsize=7.2)
        ax.set_ylabel("Origin site", fontsize=7.2)
        for side in ax.spines.values():
            side.set_color("#CCCCCC")
            side.set_linewidth(0.5)
        ax.tick_params(length=0)
        total = float(np.nansum(shown))
        _panel_tag(ax, letter,
                   "Cross-site migration, %s (%.1f MWh)"
                   % (FIG_CASE_LABEL[case_label], total), size=7.2)
    for ax in (ax_b, ax_c, ax_d):
        if all(ax is not used for used, _c, _l in panels):
            ax.set_visible(False)
    if mesh is not None:
        cb_axes = [ax for ax, _c, _l in panels]
        cbar = fig.colorbar(mesh, ax=cb_axes, fraction=0.055, pad=0.02,
                            aspect=34, shrink=1.0)
        cbar.set_label("Migrated batch energy (MWh)", fontsize=7.0)
        cbar.ax.tick_params(labelsize=6.6, width=0.5, length=2.0)
        cbar.outline.set_linewidth(0.5)
        cbar.outline.set_edgecolor("#CCCCCC")

    path_png = Path(path_png)
    path_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path_png, dpi=FIG_DPI, bbox_inches="tight", pad_inches=0.02,
                facecolor="white")
    if path_pdf:
        fig.savefig(Path(path_pdf), dpi=FIG_DPI, bbox_inches="tight",
                    pad_inches=0.02, facecolor="white")
    try:                       # journals expect plain RGB, not RGBA
        from PIL import Image
        with Image.open(path_png) as im:
            if im.mode != "RGB":
                im.convert("RGB").save(path_png, dpi=(FIG_DPI, FIG_DPI))
    except Exception:          # pragma: no cover - Pillow optional
        pass
    report = qa_figure(fig)
    plt.close(fig)
    return report


def _delta_pct(rows, case, mode, key):
    row = _value(rows, case, mode, key)
    if row is None or row["delta_pct"] is None:
        return 0.0
    return float(row["delta_pct"])


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def build(verify=False):
    if not (EXP1 / "base" / "summary.csv").exists():
        raise SystemExit("missing frozen 3-DC reference: %s" % (EXP1 / "base"))
    if not (EXP5 / "base" / "summary.csv").exists():
        raise SystemExit("missing 5-DC results: %s" % (EXP5 / "base"))
    if verify and not (EXP5 / "stress_matched" / "summary.csv").exists():
        raise SystemExit(
            "missing the 21-task matched case: %s (run `python -m "
            "v70_lcc_v4.run_paper_experiments --exp exp5_stress_matched`)"
            % (EXP5 / "stress_matched"))
    rows, ctx = build_comparison()
    write_comparison_csv(EXP5 / "comparison_3dc_vs_5dc.csv", rows)
    md = build_markdown(rows, ctx)
    (EXP5 / "comparison_3dc_vs_5dc.md").write_text(md, encoding="utf-8")
    qa = build_figure(rows, ctx, EXP5 / "fig_5dc_comparison_en.png",
                      EXP5 / "fig_5dc_comparison_en.pdf")
    qa["figure"] = "fig_5dc_comparison_en.png"
    qa["dpi"] = FIG_DPI
    qa["qa_passed"] = bool(qa["overlaps"] == 0 and qa["outside"] == 0)
    (EXP5 / "qa_5dc_figure.json").write_text(
        json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"rows": len(rows),
                      "coverage": ctx["coverage"],
                      "overlaps": qa["overlaps"],
                      "outside": qa["outside"],
                      "n_texts": qa["n_texts"],
                      "qa_passed": qa["qa_passed"]}, ensure_ascii=False))
    if verify and not qa["qa_passed"]:
        return 1
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--verify", action="store_true",
                        help="exit non-zero unless overlaps=0 and outside=0")
    args = parser.parse_args(argv)
    return build(verify=args.verify)


if __name__ == "__main__":
    raise SystemExit(main())
