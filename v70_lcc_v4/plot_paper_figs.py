# -*- coding: utf-8 -*-
"""Milestone-3 paper figures and tables (single source: results/paper_final).

Reads ONLY the four committed experiment directories
``exp1_main``, ``exp2_sensitivity``, ``exp3_risk_50d`` and ``exp4_ieee39``
(all with the unified MIPGap=1e-3 pipeline where applicable) and writes

* results/paper_final/figures/fig1..fig5  (PDF + PNG, 300 dpi)
* results/paper_final/tables/table1..table3 (Markdown + CSV)
* results/paper_final/figures/qa_report.json (file/text/table QA)

Usage:
    python -m v70_lcc_v4.plot_paper_figs            # build figures + tables
    python -m v70_lcc_v4.plot_paper_figs --verify   # also run QA and fail on issues
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import re
import sys
import warnings
from pathlib import Path

import matplotlib

warnings.filterwarnings("ignore", message="Auto-removal of grids.*")
logging.getLogger("fontTools").setLevel(logging.ERROR)

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.text import Text

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "paper_final"
EXP1 = OUT / "exp1_main"
EXP2 = OUT / "exp2_sensitivity"
EXP3 = OUT / "exp3_risk_50d"
EXP4 = OUT / "exp4_ieee39"
FIG_DIR = OUT / "figures"
TAB_DIR = OUT / "tables"

MODES = ["M0_benchmark", "M1_fixed_task", "M2_no_carbon", "M3_no_ac_fb",
         "M4_linked", "M5_risk_aware"]
MODE_LABEL = {
    "M0_benchmark": "M0 基准",
    "M1_fixed_task": "M1 固定任务",
    "M2_no_carbon": "M2 无碳机制",
    "M3_no_ac_fb": "M3 无AC反馈",
    "M4_linked": "M4 完整联动",
    "M5_risk_aware": "M5 风险感知",
}
COLOR = {
    "M0_benchmark": "#6c757d",
    "M1_fixed_task": "#1f77b4",
    "M2_no_carbon": "#ff7f0e",
    "M3_no_ac_fb": "#2ca02c",
    "M4_linked": "#d62728",
    "M5_risk_aware": "#9467bd",
}

# --------------------------------------------------------------------------- #
# language handling (zh default, en for the Renewable Energy submission)
# --------------------------------------------------------------------------- #
LANG = "zh"
MODE_LABEL_EN = {
    "M0_benchmark": "M0 Benchmark",
    "M1_fixed_task": "M1 Fixed-task",
    "M2_no_carbon": "M2 No-carbon",
    "M3_no_ac_fb": "M3 No-AC-feedback",
    "M4_linked": "M4 Linked",
    "M5_risk_aware": "M5 Risk-aware",
}


def mlabel(mode):
    if LANG == "en":
        return MODE_LABEL_EN.get(mode, mode)
    return MODE_LABEL[mode]


_EN_TEXT = {
    "(a) DC 负荷与风光消纳": "(a) DC load and renewable consumption",
    "(a) 南部走廊支路容量限额": "(a) South-corridor capacity limit",
    "(a) 弃电 / MWh": "(a) Curtailment / MWh",
    "(a) 弃电对比": "(a) Curtailment",
    "(a) 排放分布": "(a) Emissions distribution",
    "(a) 最终支路最大负载率": "(a) Max branch loading (final)",
    "(b) 成本分布": "(b) Cost distribution",
    "(b) 碳价 λ_c（CNY/t）": "(b) Carbon price λ_c (CNY/t)",
    "(b) 系统排放 / tCO2": "(b) Emissions / tCO2",
    "(b) 系统排放对比": "(b) Emissions",
    "(b) 逐时弃风弃光": "(b) Hourly curtailment",
    "(c) 延迟×可迁移比例（M4 排放 / tCO2）\n"
    "注：0/1 h 零窗口在冻结服务器容量模板下 DA 不可行，作为不可行探针记录，未纳入扫描":
        "(c) Delay × migratable share (M4 emissions / tCO2)\n"
        "0/1 h zero-window: day-ahead infeasible probe, excluded from the scan",
    "(c) 弃电分布": "(c) Curtailment distribution",
    "(c) 批任务完成率 / %": "(c) Batch completion / %",
    "(c) 批任务完成率对比": "(c) Batch completion",
    "(c) 批任务累计完成率": "(c) Cumulative batch completion",
    "(c) 批任务跨站迁移电量": "(c) Batch cross-site migration energy",
    "(d) 单方案求解耗时 / s": "(d) Per-case solve time / s",
    "(d) 各原始站点任务完成率": "(d) Completion by origin site",
    "(d) 数据中心绿电匹配率": "(d) DC green matching ratio",
    "(d) 求解耗时对比": "(d) Solve time",
    "(d) 风光渗透率": "(d) Renewable penetration",
    "Fig. 1  IEEE 14 节点常规日：M1 固定任务 vs M4 完整联动":
        "Fig. 1  IEEE 14-bus regular day: M1 fixed-task vs M4 linked",
    "Fig. 2  IEEE 14 节点拥堵日：M3 无AC反馈 vs M4 完整联动":
        "Fig. 2  IEEE 14-bus congested day: M3 no-AC-feedback vs M4 linked",
    "Fig. 3  IEEE 14 节点四维敏感性（M1/M3/M4）":
        "Fig. 3  IEEE 14-bus four-dimensional sensitivity (M1/M3/M4)",
    "Fig. 4  50 日风险场景分布与 CVaR95（菱形为 CVaR95）":
        "Fig. 4  50-day risk-scenario distributions and CVaR95 (diamond = CVaR95)",
    "Fig. 5  IEEE 39 节点常规/拥堵扩展性（M1/M3/M4）":
        "Fig. 5  IEEE 39-bus base/stress scalability (M1/M3/M4)",
    "M1 固定任务": "M1 Fixed-task",
    "M1 固定任务 DC负荷": "M1 Fixed-task DC load",
    "M1 固定任务 风光消纳": "M1 Fixed-task renewable",
    "M1 固定任务（无迁移）": "M1 Fixed-task (no migration)",
    "M2 无碳机制": "M2 No-carbon",
    "M3 无AC反馈": "M3 No-AC-feedback",
    "M3 无AC反馈 削减可再生": "M3 No-AC-feedback renewable shed",
    "M3 无AC反馈 最终负载率": "M3 No-AC-feedback final loading",
    "M4 完整联动": "M4 Linked",
    "M4 完整联动 DC负荷": "M4 Linked DC load",
    "M4 完整联动 削减可再生": "M4 Linked renewable shed",
    "M4 完整联动 最终负载率": "M4 Linked final loading",
    "M4 完整联动 风光消纳": "M4 Linked renewable",
    "M5 风险感知": "M5 Risk-aware",
    "削减可再生 / MWh": "Renewable shed / MWh",
    "功率 / MW": "Power / MW",
    "可迁移比例": "Migratable share",
    "完成率 / %": "Completion / %",
    "容量系数": "Capacity factor",
    "常规日\nBASE": "Regular day\nBASE",
    "弃电 / MWh": "Curtailment / MWh",
    "总成本 / 万元": "Total cost / 10k CNY",
    "拥堵日\nSTRESS": "Congested day\nSTRESS",
    "时隙 / h": "Slot / h",
    "最大延迟": "Max delay",
    "站点 1": "Site 1",
    "站点 2": "Site 2",
    "站点 3": "Site 3",
    "系统排放 / tCO2": "Emissions / tCO2",
    "绿电匹配 / %": "Green matching / %",
    "负载率 / p.u.": "Loading / p.u.",
    "迁移执行电量 / MWh": "Migrated energy / MWh",
    "风光渗透率 / %": "Renewable penetration / %",
}
_FALLBACK_TITLE = re.compile(
    r"^\(b\) 执行期回退削减（M3 (\d+) 次 / M4 (\d+) 次触发）$")
_SITE_TITLE = re.compile(r"^站点 (\d+)$")

_EN_TOKENS = sorted({
    "DC负荷": "DC load",
    "风光消纳": "renewable",
    "削减可再生": "renewable shed",
    "最终负载率": "final loading",
    "（无迁移）": " (no migration)",
    "回退触发": "fallback triggers",
    "常规日": "Regular day",
    "拥堵日": "Congested day",
    "站点 ": "Site ",
    "次触发": "triggers",
    "排放 / tCO2": "emissions / tCO2",
    "完成率 / %": "Completion / %",
    "弃电 / MWh": "Curtailment / MWh",
    "系统排放 / tCO2": "Emissions / tCO2",
    "时隙 / h": "Slot / h",
    "功率 / MW": "Power / MW",
    "负载率 / p.u.": "Loading / p.u.",
    "绿电匹配 / %": "Green matching / %",
    "迁移执行电量 / MWh": "Migrated energy / MWh",
    "可迁移比例": "Migratable share",
    "最大延迟": "Max delay",
    "容量系数": "Capacity factor",
    "万元": "10k CNY",
    "总成本": "Total cost",
    "系统排放": "Emissions",
    "批任务完成率": "Batch completion",
    "批任务累计完成率": "Cumulative batch completion",
    "批任务跨站迁移电量": "Batch cross-site migration energy",
    "数据中心绿电匹配率": "DC green matching ratio",
    "最终支路最大负载率": "Max branch loading (final)",
    "执行期回退削减": "Execution fallback shedding",
    "各原始站点任务完成率": "Completion by origin site",
    "逐时弃风弃光": "Hourly curtailment",
    "南部走廊支路容量限额": "South-corridor capacity limit",
    "延迟×可迁移比例": "Delay × migratable share",
    "风光渗透率": "Renewable penetration",
    "排放分布": "Emissions distribution",
    "成本分布": "Cost distribution",
    "弃电分布": "Curtailment distribution",
    "弃电对比": "Curtailment",
    "系统排放对比": "Emissions",
    "批任务完成率对比": "Batch completion",
    "求解耗时对比": "Solve time",
    "单方案求解耗时": "Per-case solve time",
    "常规/拥堵扩展性": "base/stress scalability",
    "日风险场景分布与": "-day risk-scenario distributions and ",
    "节点常规日": "bus regular day",
    "节点拥堵日": "bus congested day",
    "节点四维敏感性": "bus four-dimensional sensitivity",
    "注：": "Note: ",
}.items())
_EN_TOKENS = sorted(_EN_TOKENS, key=lambda pair: len(pair[0]), reverse=True)


def _to_en(text):
    value = text.strip()
    if not value:
        return text
    exact = _EN_TEXT.get(value)
    if exact is not None:
        return text.replace(value, exact)
    match = _FALLBACK_TITLE.match(value)
    if match:
        return text.replace(
            value, "(b) Execution fallback shedding (M3 %s / M4 %s triggers)"
            % (match.group(1), match.group(2)))
    match = _SITE_TITLE.match(value)
    if match:
        return text.replace(value, "Site %s" % match.group(1))
    translated = text
    for zh, en in _EN_TOKENS:
        if zh in translated:
            translated = translated.replace(zh, en)
    return translated


def _relabel_ticks(fig):
    """Re-apply translated tick labels so a later draw() cannot revert them."""
    changed = False
    for ax in fig.axes:
        for getter, setter in ((ax.get_xticklabels, ax.set_xticklabels),
                               (ax.get_yticklabels, ax.set_yticklabels)):
            labels = [item.get_text() for item in getter()]
            translated = [_to_en(item) for item in labels]
            if translated != labels:
                setter(translated)
                changed = True
    return changed


def _anglicize(fig):
    """Translate every rendered Text in place, then let the layout re-flow."""
    for text in fig.findobj(Text):
        try:
            current = text.get_text()
        except Exception:
            continue
        if current and _has_cjk(current):
            text.set_text(_to_en(current))
    fig.canvas.draw()
    if _relabel_ticks(fig):
        fig.canvas.draw()


def _has_cjk(text):
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


plt.rcParams.update({
    "font.sans-serif": ["Microsoft YaHei", "SimHei", "DejaVu Sans"],
    "axes.unicode_minus": False,
    "font.size": 9,
    "axes.titlesize": 10,
    "axes.labelsize": 9,
    "legend.fontsize": 8,
    "xtick.labelsize": 8,
    "ytick.labelsize": 8,
    "axes.grid": True,
    "grid.alpha": 0.25,
    "grid.linewidth": 0.5,
    "figure.dpi": 120,
    "savefig.dpi": 300,
    "pdf.fonttype": 42,
    "ps.fonttype": 42,
    "axes.spines.top": False,
    "axes.spines.right": False,
})


# --------------------------------------------------------------------------- #
# io helpers
# --------------------------------------------------------------------------- #
def read_csv(path):
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    with open(path, "r", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_csv(path, rows, columns):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k) for k in columns})


def fnum(value, default=float("nan")):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def mode_rows(study_dir):
    rows = read_csv(Path(study_dir) / "summary.csv")
    return {row["mode"]: row for row in rows}


def runtime_rows(study_dir):
    payload = read_json(Path(study_dir) / "runtime_metrics.json")
    return {row["mode"]: row for row in payload.get("table", [])}


def slots(study_dir, mode):
    return read_csv(Path(study_dir) / mode / "slots.csv")


def ac_checks(study_dir, mode):
    return read_csv(Path(study_dir) / mode / "ac_checks.csv")


def task_rows(study_dir, mode):
    return read_csv(Path(study_dir) / mode / "tasks.csv")


def task_schedule(study_dir, mode):
    return read_csv(Path(study_dir) / mode / "task_schedule.csv")


def migrated_by_slot(study_dir, mode):
    tasks = {row["task_id"]: int(row["origin_site"]) for row in task_rows(study_dir, mode)}
    out = {}
    for row in task_schedule(study_dir, mode):
        site = int(row["site"])
        origin = tasks.get(row["task_id"])
        if origin is None or site == origin:
            continue
        out[int(row["slot"])] = out.get(int(row["slot"]), 0.0) + fnum(row["executed_mwh"])
    return out


def site_completion(study_dir, mode):
    """Final delivered / planned per origin site from the task table."""
    by_site = {}
    for row in task_rows(study_dir, mode):
        site = int(row["origin_site"])
        planned, executed = by_site.get(site, (0.0, 0.0))
        by_site[site] = (planned + fnum(row["energy_mwh"]), executed + fnum(row["executed_mwh"]))
    return by_site


def cvar95(values):
    values = np.sort(np.asarray(values, dtype=float))
    if values.size == 0:
        return float("nan")
    tail = values[int(math.floor(0.95 * (values.size - 1))):]
    return float(tail.mean())


# --------------------------------------------------------------------------- #
# figure 1: IEEE14 regular day, M1 vs M4
# --------------------------------------------------------------------------- #
def fig1_regular_day():
    study = EXP1 / "base"
    fig, axes = plt.subplots(2, 2, figsize=(11.0, 7.4), constrained_layout=True)
    hours = np.arange(24)
    for mode, style in (("M1_fixed_task", "--"), ("M4_linked", "-")):
        sl = slots(study, mode)
        t = np.array([int(r["slot"]) for r in sl])
        load = np.array([fnum(r["dc_load_mw"]) for r in sl])
        ren = np.array([sum(fnum(r["ren_%d_mw" % i]) for i in range(1, 5)) for r in sl])
        curt = np.array([fnum(r["curtail_mwh"]) for r in sl])
        green = np.array([100 * fnum(r["green_matching"]) for r in sl])
        axes[0, 0].plot(t, load, style, color=COLOR[mode], lw=1.5,
                        label="%s DC负荷" % mlabel(mode))
        axes[0, 0].plot(t, ren, style, color=COLOR[mode], lw=1.0, alpha=0.55,
                        label="%s 风光消纳" % mlabel(mode))
        axes[0, 1].plot(t, curt, style, color=COLOR[mode], lw=1.5,
                        label=mlabel(mode))
        axes[1, 1].plot(t, green, style, color=COLOR[mode], lw=1.5,
                        label=mlabel(mode))
    mig1 = migrated_by_slot(study, "M1_fixed_task")
    mig4 = migrated_by_slot(study, "M4_linked")
    axes[1, 0].bar(hours - 0.2, [mig1.get(h, 0.0) for h in hours], width=0.4,
                   color=COLOR["M1_fixed_task"], label="M1 固定任务（无迁移）")
    axes[1, 0].bar(hours + 0.2, [mig4.get(h, 0.0) for h in hours], width=0.4,
                   color=COLOR["M4_linked"], label="M4 完整联动")
    axes[0, 0].set_title("(a) DC 负荷与风光消纳")
    axes[0, 0].set_ylabel("功率 / MW")
    axes[0, 0].set_xlabel("时隙 / h")
    axes[0, 0].legend(ncol=2)
    axes[0, 1].set_title("(b) 逐时弃风弃光")
    axes[0, 1].set_ylabel("弃电 / MWh")
    axes[0, 1].set_xlabel("时隙 / h")
    axes[0, 1].legend()
    axes[1, 0].set_title("(c) 批任务跨站迁移电量")
    axes[1, 0].set_ylabel("迁移执行电量 / MWh")
    axes[1, 0].set_xlabel("时隙 / h")
    axes[1, 0].legend(loc="upper left")
    axes[1, 1].set_title("(d) 数据中心绿电匹配率")
    axes[1, 1].set_ylabel("绿电匹配 / %")
    axes[1, 1].set_xlabel("时隙 / h")
    axes[1, 1].legend(loc="lower right")
    for ax in axes.flat:
        ax.set_xticks(range(0, 24, 3))
        ax.set_xlim(-0.5, 23.5)
    fig.suptitle("Fig. 1  IEEE 14 节点常规日：M1 固定任务 vs M4 完整联动", fontsize=11)
    return fig


# --------------------------------------------------------------------------- #
# figure 2: IEEE14 congested day, M3 vs M4
# --------------------------------------------------------------------------- #
def fig2_congested_day():
    study = EXP1 / "stress"
    fig, axes = plt.subplots(2, 2, figsize=(11.0, 7.4), constrained_layout=True)
    fallback_counts = {}
    for mode, style in (("M3_no_ac_fb", "--"), ("M4_linked", "-")):
        ac = ac_checks(study, mode)
        t = np.array([int(r["slot"]) for r in ac])
        after = np.array([fnum(r["after_max_loading"]) for r in ac])
        axes[0, 0].plot(t, after, style, color=COLOR[mode], lw=1.5,
                        label="%s 最终负载率" % mlabel(mode))
        sl = slots(study, mode)
        ts = np.array([int(r["slot"]) for r in sl])
        shed = np.array([fnum(r["shed_renewable_mwh"]) for r in sl])
        fb = np.array([str(r.get("fallback", "")).lower() == "true" for r in sl])
        axes[0, 1].bar(ts + (0.2 if mode == "M4_linked" else -0.2), shed,
                       width=0.4, color=COLOR[mode], alpha=0.75,
                       label="%s 削减可再生" % mlabel(mode))
        fallback_counts[mode] = int(fb.sum())
    axes[0, 0].axhline(1.0, color="black", lw=0.9, ls=":")
    axes[0, 0].set_title("(a) 最终支路最大负载率")
    axes[0, 0].set_ylabel("负载率 / p.u.")
    axes[0, 0].set_xlabel("时隙 / h")
    axes[0, 0].legend()
    axes[0, 1].set_title("(b) 执行期回退削减（M3 %d 次 / M4 %d 次触发）"
                         % (fallback_counts.get("M3_no_ac_fb", 0),
                            fallback_counts.get("M4_linked", 0)))
    axes[0, 1].set_ylabel("削减可再生 / MWh")
    axes[0, 1].set_xlabel("时隙 / h")
    axes[0, 1].legend(loc="upper left", fontsize=7)
    for mode in ("M3_no_ac_fb", "M4_linked"):
        sl = slots(study, mode)
        t = np.array([int(r["slot"]) for r in sl])
        plan = np.cumsum([fnum(r["batch_planned_slot_mwh"]) for r in sl])
        done = np.cumsum([fnum(r["batch_exec_mwh"]) for r in sl])
        axes[1, 0].plot(t, 100 * done / np.maximum(plan, 1e-9), "-",
                        color=COLOR[mode], lw=1.5, label=mlabel(mode))
    axes[1, 0].set_title("(c) 批任务累计完成率")
    axes[1, 0].set_ylabel("完成率 / %")
    axes[1, 0].set_xlabel("时隙 / h")
    axes[1, 0].legend()
    comp = {mode: site_completion(study, mode) for mode in ("M3_no_ac_fb", "M4_linked")}
    sites = sorted(comp["M4_linked"].keys())
    width = 0.36
    for k, mode in enumerate(("M3_no_ac_fb", "M4_linked")):
        vals = []
        for site in sites:
            planned, executed = comp[mode].get(site, (0.0, 0.0))
            vals.append(100 * executed / planned if planned else 0.0)
        axes[1, 1].bar(np.arange(len(sites)) + (k - 0.5) * width, vals, width=width,
                       color=COLOR[mode], label=mlabel(mode))
    axes[1, 1].axhline(100.0, color="black", lw=0.9, ls=":")
    axes[1, 1].set_xticks(range(len(sites)))
    axes[1, 1].set_xticklabels(["站点 %d" % (s + 1) for s in sites])
    axes[1, 1].set_ylim(60, 105)
    axes[1, 1].set_title("(d) 各原始站点任务完成率")
    axes[1, 1].set_ylabel("完成率 / %")
    for ax in (axes[0, 0], axes[0, 1], axes[1, 0]):
        ax.set_xticks(range(0, 24, 3))
        ax.set_xlim(-0.5, 23.5)
    fig.suptitle("Fig. 2  IEEE 14 节点拥堵日：M3 无AC反馈 vs M4 完整联动", fontsize=11)
    return fig


# --------------------------------------------------------------------------- #
# exp2 parsing
# --------------------------------------------------------------------------- #
def exp2_frame():
    rows = read_csv(EXP2 / "summary.csv")
    frame = {}
    for row in rows:
        point = row["point"]
        mode = row["mode"]
        key = None
        if "branch_capacity" in point:
            key = ("branch", float(point.split("x")[-1]))
        elif "carbon_price" in point:
            match = re.search(r"carbon_price_(\d+)CNYt", point)
            key = ("price", float(match.group(1)))
        elif "delay_migratable" in point:
            match = re.search(r"maxdelay=(\d+)h_migratable=(\d+)pct", point)
            key = ("delay", int(match.group(1)), int(match.group(2)))
        elif "renewable_penetration" in point:
            match = re.search(r"penetration_(\d+)pct", point)
            key = ("penetration", int(match.group(1)))
        if key is None:
            continue
        frame.setdefault(key, {})[mode] = row
    return frame


def fig3_sensitivity():
    frame = exp2_frame()
    fig, axes = plt.subplots(2, 2, figsize=(11.5, 8.0), constrained_layout=True)
    modes = ["M1_fixed_task", "M3_no_ac_fb", "M4_linked"]
    # (a) corridor capacity
    factors = [1.0, 0.9, 0.8, 0.7, 0.6]
    for mode in modes:
        ys = [fnum(frame[("branch", f)][mode]["curtailment_mwh"]) for f in factors]
        axes[0, 0].plot(range(len(factors)), ys, "o-", color=COLOR[mode], lw=1.4,
                        ms=4, label=mlabel(mode))
    axes[0, 0].set_xticks(range(len(factors)))
    axes[0, 0].set_xticklabels(["×%.1f" % f for f in factors])
    axes[0, 0].set_title("(a) 南部走廊支路容量限额")
    axes[0, 0].set_ylabel("弃电 / MWh")
    axes[0, 0].set_xlabel("容量系数")
    axes[0, 0].legend()
    # (b) carbon price
    prices = [0.0, 50.0, 100.0, 150.0, 200.0, 300.0]
    for mode in modes:
        ys = [fnum(frame[("price", p)][mode]["emissions_t"]) for p in prices]
        axes[0, 1].plot(prices, ys, "o-", color=COLOR[mode], lw=1.4, ms=4,
                        label=mlabel(mode))
    axes[0, 1].axvline(150.0, color="black", lw=0.9, ls=":")
    axes[0, 1].set_title("(b) 碳价 λ_c（CNY/t）")
    axes[0, 1].set_ylabel("系统排放 / tCO2")
    axes[0, 1].set_xlabel("λ_c / (CNY/t)")
    axes[0, 1].legend()
    # (c) delay x migratable heatmap for M4 emissions
    delays = [2, 4, 6, 8]
    shares = [0, 20, 50, 80, 100]
    grid = np.array([[fnum(frame[("delay", d, s)]["M4_linked"]["emissions_t"])
                      if ("delay", d, s) in frame else np.nan
                      for s in shares] for d in delays])
    im = axes[1, 0].imshow(grid, cmap="YlOrRd", aspect="auto")
    axes[1, 0].grid(False)
    for i in range(len(delays)):
        for j in range(len(shares)):
            val = grid[i, j]
            rgba = im.cmap(im.norm(val))
            luminance = 0.299 * rgba[0] + 0.587 * rgba[1] + 0.114 * rgba[2]
            axes[1, 0].text(j, i, "%.0f" % val, ha="center", va="center", fontsize=7.5,
                            color="black" if luminance > 0.55 else "white")
    axes[1, 0].set_xticks(range(len(shares)))
    axes[1, 0].set_xticklabels(["%d%%" % s for s in shares])
    axes[1, 0].set_yticks(range(len(delays)))
    axes[1, 0].set_yticklabels(["%d h" % d for d in delays])
    axes[1, 0].set_title("(c) 延迟×可迁移比例（M4 排放 / tCO2）\n"
                         "注：0/1 h 零窗口在冻结服务器容量模板下 DA 不可行，"
                         "作为不可行探针记录，未纳入扫描", fontsize=8.5)
    axes[1, 0].set_xlabel("可迁移比例")
    axes[1, 0].set_ylabel("最大延迟")
    axes[1, 0].grid(False)
    fig.colorbar(im, ax=axes[1, 0], fraction=0.046, pad=0.03)
    # (d) renewable penetration
    pens = [20, 40, 60, 80]
    for mode in modes:
        ys = [fnum(frame[("penetration", p)][mode]["curtailment_mwh"]) for p in pens]
        axes[1, 1].plot(pens, ys, "o-", color=COLOR[mode], lw=1.4, ms=4,
                        label=mlabel(mode))
    axes[1, 1].set_title("(d) 风光渗透率")
    axes[1, 1].set_ylabel("弃电 / MWh")
    axes[1, 1].set_xlabel("风光渗透率 / %")
    axes[1, 1].legend()
    fig.suptitle("Fig. 3  IEEE 14 节点四维敏感性（M1/M3/M4）", fontsize=11)
    return fig


# --------------------------------------------------------------------------- #
# figure 4: 50-day distributions and CVaR95
# --------------------------------------------------------------------------- #
def exp3_values(metric):
    rows = read_csv(EXP3 / "summary.csv")
    out = {}
    for row in rows:
        out.setdefault(row["mode"], []).append(fnum(row[metric]))
    return out


def fig4_risk_distribution():
    modes = ["M1_fixed_task", "M2_no_carbon", "M4_linked", "M5_risk_aware"]
    specs = [("emissions_t", "系统排放 / tCO2", "(a) 排放分布"),
             ("total_cost_cny", "总成本 / 万元", "(b) 成本分布"),
             ("curtailment_mwh", "弃电 / MWh", "(c) 弃电分布")]
    fig, axes = plt.subplots(1, 3, figsize=(12.4, 4.3), constrained_layout=True)
    for ax, (metric, ylabel, title) in zip(axes, specs):
        data = exp3_values(metric)
        values = [np.asarray(data[m]) / (1e4 if metric == "total_cost_cny" else 1.0)
                  for m in modes]
        bp = ax.boxplot(values, patch_artist=True, widths=0.55,
                        medianprops={"color": "black", "lw": 1.0},
                        flierprops={"marker": ".", "ms": 3, "alpha": 0.5})
        for patch, mode in zip(bp["boxes"], modes):
            patch.set_facecolor(COLOR[mode])
            patch.set_alpha(0.55)
        for k, (mode, vals) in enumerate(zip(modes, values), start=1):
            cvar = cvar95(vals)
            ax.scatter([k], [cvar], marker="D", s=30, color="black", zorder=5)
            ax.annotate("CVaR95\n%.1f" % cvar, (k, cvar), textcoords="offset points",
                        xytext=(8, 4), fontsize=6.8, color="black")
        ax.set_xticks(range(1, len(modes) + 1))
        ax.set_xticklabels([mlabel(m) for m in modes], rotation=18)
        ax.set_ylabel(ylabel)
        ax.set_title(title)
    fig.suptitle("Fig. 4  50 日风险场景分布与 CVaR95（菱形为 CVaR95）", fontsize=11)
    return fig


# --------------------------------------------------------------------------- #
# figure 5: IEEE39 scalability
# --------------------------------------------------------------------------- #
def fig5_ieee39():
    cases = [("base", EXP4 / "base", "常规日"), ("stress", EXP4 / "stress", "拥堵日")]
    modes = ["M1_fixed_task", "M3_no_ac_fb", "M4_linked"]
    metrics = [("curtailment_mwh", "(a) 弃电 / MWh", "curtailment", True),
               ("emissions_t", "(b) 系统排放 / tCO2", "emissions", False),
               ("batch_completion_rate", "(c) 批任务完成率 / %", "completion", False),
               ("runtime_s", "(d) 单方案求解耗时 / s", "runtime", True)]
    fig, axes = plt.subplots(2, 2, figsize=(11.0, 7.2), constrained_layout=True)
    width = 0.26
    for ax, (metric, ylabel, name, use_log) in zip(axes.flat, metrics):
        for k, mode in enumerate(modes):
            vals = []
            for _, study, _ in cases:
                rows = mode_rows(study)
                value = fnum(rows[mode][metric])
                if metric == "batch_completion_rate":
                    value *= 100
                vals.append(value)
            xs = np.arange(len(cases)) + (k - 1) * width
            bars = ax.bar(xs, vals, width=width, color=COLOR[mode], label=mlabel(mode))
            if metric in ("curtailment_mwh", "emissions_t"):
                for x, v in zip(xs, vals):
                    ax.annotate(("%.0f" % v) if v >= 10 else ("%.2f" % v),
                                (x, v), textcoords="offset points", xytext=(0, 2),
                                ha="center", fontsize=6.6)
        ax.set_xticks(range(len(cases)))
        ax.set_xticklabels(["%s\n%s" % (label, case.upper()) for case, _, label in cases])
        ax.set_ylabel(ylabel)
        if use_log:
            ax.set_yscale("log")
        ax.margins(y=0.16)
        ax.set_title({"curtailment": "(a) 弃电对比", "emissions": "(b) 系统排放对比",
                      "completion": "(c) 批任务完成率对比",
                      "runtime": "(d) 求解耗时对比"}[name])
        if name == "emissions":
            ax.legend(loc="upper left", fontsize=8)
    fig.suptitle("Fig. 5  IEEE 39 节点常规/拥堵扩展性（M1/M3/M4）", fontsize=11)
    return fig


# --------------------------------------------------------------------------- #
# tables
# --------------------------------------------------------------------------- #
def table1_rows():
    rows = []
    for case, study in (("IEEE14-base", EXP1 / "base"), ("IEEE14-stress", EXP1 / "stress")):
        data = mode_rows(study)
        bench_rt = {}
        bench_rt_path = Path(study) / "benchmark" / "runtime_metrics.json"
        if bench_rt_path.exists():
            bench_rt = read_json(bench_rt_path)
        base = data["M0_benchmark"]
        base_emis = fnum(base["emissions_t"])
        base_cost = fnum(base["total_cost_cny"])
        base_curt = fnum(base["curtailment_mwh"])
        for mode in MODES[:5]:
            if mode not in data:
                continue
            row = data[mode]
            emis = fnum(row["emissions_t"])
            cost = fnum(row["total_cost_cny"])
            curt = fnum(row["curtailment_mwh"])
            runtime = fnum(row.get("runtime_s"))
            if math.isnan(runtime):
                runtime = fnum(bench_rt.get("runtime_s"), 0.0)
            rows.append({
                "case": case, "mode": mode, "mode_label": mlabel(mode),
                "curtailment_mwh": curt,
                "curtailment_rate_pct": 100 * fnum(row["curtailment_rate"]),
                "emissions_t": emis,
                "emissions_vs_m0_pct": 100.0 * (emis / base_emis - 1.0) if base_emis else 0.0,
                "dc_carbon_t": fnum(row["dc_carbon_responsibility_t"]),
                "green_pct": 100 * fnum(row["dc_green_matching_rate"]),
                "cost_cny": cost,
                "cost_vs_m0_pct": 100.0 * (cost / base_cost - 1.0) if base_cost else 0.0,
                "completion_pct": 100 * fnum(row["batch_completion_rate"]),
                "sla_status": row["sla_status"],
                "fallback_count": int(fnum(row["fallback_count"])),
                "ac_insecure": int(fnum(row["ac_final_insecure_slots"])),
                "runtime_s": runtime,
                "curtailment_vs_m0_pct": 100.0 * (curt / base_curt - 1.0) if base_curt else 0.0,
            })
    return rows


def table1_writer(rows):
    header = ["case", "mode", "mode_label", "curtailment_mwh", "curtailment_rate_pct",
              "emissions_t", "emissions_vs_m0_pct", "dc_carbon_t", "green_pct",
              "cost_cny", "cost_vs_m0_pct", "completion_pct", "sla_status",
              "fallback_count", "ac_insecure", "runtime_s", "curtailment_vs_m0_pct"]
    if LANG == "en":
        md = ["# Table 1  IEEE 14-bus base/congested day: M0-M4 metrics and ablation", "",
              "| Case | Mode | Curtailment MWh | Curtailment rate % | Emissions t | "
              "Emissions vs M0 % | DC carbon t | Green matching % | Cost CNY | "
              "Cost vs M0 % | Completion % | SLA | Fallbacks | AC-insecure | Runtime s |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for row in rows:
            md.append("| %s | %s | %.2f | %.2f | %.1f | %+.2f | %.1f | %.2f | %.0f | %+.2f | "
                      "%.2f | %s | %d | %d | %.1f |" % (
                          row["case"], row["mode_label"], row["curtailment_mwh"],
                          row["curtailment_rate_pct"], row["emissions_t"],
                          row["emissions_vs_m0_pct"], row["dc_carbon_t"], row["green_pct"],
                          row["cost_cny"], row["cost_vs_m0_pct"], row["completion_pct"],
                          row["sla_status"], row["fallback_count"], row["ac_insecure"],
                          row["runtime_s"]))
        md += ["", "Note: M0 runtime is taken from benchmark/runtime_metrics.json; "
                   "all Δ columns are relative to the same-case M0."]
    else:
        md = ["# Table 1  IEEE 14 节点常规/拥堵日 M0–M4 指标与消融", "",
              "| 算例 | 方案 | 弃电 MWh | 弃电率 % | 排放 t | 排放 vs M0 % | DC碳责任 t | "
              "绿电匹配 % | 成本 CNY | 成本 vs M0 % | 完成率 % | SLA | 回退 | AC未过 | 耗时 s |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for row in rows:
            md.append("| %s | %s | %.2f | %.2f | %.1f | %+.2f | %.1f | %.2f | %.0f | %+.2f | "
                      "%.2f | %s | %d | %d | %.1f |" % (
                          row["case"], row["mode_label"], row["curtailment_mwh"],
                          row["curtailment_rate_pct"], row["emissions_t"],
                          row["emissions_vs_m0_pct"], row["dc_carbon_t"], row["green_pct"],
                          row["cost_cny"], row["cost_vs_m0_pct"], row["completion_pct"],
                          row["sla_status"], row["fallback_count"], row["ac_insecure"],
                          row["runtime_s"]))
        md += ["", "注：M0 耗时取自 benchmark/runtime_metrics.json；Δ 列均为相对同算例 M0。"]
    (TAB_DIR / "table1.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    write_csv(TAB_DIR / "table1.csv", rows, header)
    return rows


def table2_rows():
    rows = []
    metrics = [("emissions_t", "emissions"), ("total_cost_cny", "cost"),
               ("curtailment_mwh", "curtailment")]
    data = {}
    for row in read_csv(EXP3 / "summary.csv"):
        data.setdefault(row["mode"], []).append(row)
    for mode in ["M1_fixed_task", "M2_no_carbon", "M4_linked", "M5_risk_aware"]:
        rows_mode = data.get(mode, [])
        if not rows_mode:
            continue
        entry = {"mode": mode, "mode_label": mlabel(mode), "n_days": len(rows_mode)}
        for key, short in metrics:
            vals = np.array([fnum(r[key]) for r in rows_mode])
            entry["%s_mean" % short] = float(vals.mean())
            entry["%s_median" % short] = float(np.median(vals))
            entry["%s_p95" % short] = float(np.percentile(vals, 95))
            entry["%s_cvar95" % short] = cvar95(vals)
        comp = np.array([fnum(r["batch_completion_rate"]) for r in rows_mode])
        entry["completion_mean_pct"] = 100 * float(comp.mean())
        entry["sla_days"] = int(sum(1 for r in rows_mode if r["sla_status"] == "met"))
        entry["ac_insecure_days"] = int(sum(
            1 for r in rows_mode if int(fnum(r["ac_final_insecure_slots"])) > 0))
        rows.append(entry)
    return rows


def table2_writer(rows):
    header = ["mode", "mode_label", "n_days",
              "emissions_mean", "emissions_median", "emissions_p95", "emissions_cvar95",
              "cost_mean", "cost_median", "cost_p95", "cost_cvar95",
              "curtailment_mean", "curtailment_median", "curtailment_p95",
              "curtailment_cvar95", "completion_mean_pct", "sla_days", "ac_insecure_days"]
    if LANG == "en":
        md = ["# Table 2  50-day risk-scenario statistics (ERA5 days, MIPGap=1e-3)", "",
              "| Mode | n | Emissions mean | Emissions median | Emissions P95 | "
              "Emissions CVaR95 | Cost mean | Cost median | Cost P95 | Cost CVaR95 | "
              "Curtailment mean | Curtailment median | Curtailment P95 | "
              "Curtailment CVaR95 | Completion % | SLA days | AC-insecure days |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for row in rows:
            md.append("| %s | %d | %.1f | %.1f | %.1f | %.1f | %.0f | %.0f | %.0f | %.0f | "
                      "%.1f | %.1f | %.1f | %.1f | %.2f | %d/%d | %d |" % (
                          row["mode_label"], row["n_days"], row["emissions_mean"],
                          row["emissions_median"], row["emissions_p95"],
                          row["emissions_cvar95"], row["cost_mean"], row["cost_median"],
                          row["cost_p95"], row["cost_cvar95"], row["curtailment_mean"],
                          row["curtailment_median"], row["curtailment_p95"],
                          row["curtailment_cvar95"], row["completion_mean_pct"],
                          row["sla_days"], row["n_days"], row["ac_insecure_days"]))
        md += ["", "Note: statistics over 50 frozen ERA5 days (MIPGap=1e-3); "
                   "CVaR95 is the mean of the worst 5% tail."]
    else:
        md = ["# Table 2  50 日风险场景统计（ERA5 日，MIPGap=1e-3）", "",
              "| 方案 | n | 排放 mean | 排放 median | 排放 P95 | 排放 CVaR95 | 成本 mean | "
              "成本 median | 成本 P95 | 成本 CVaR95 | 弃电 mean | 弃电 median | 弃电 P95 | "
              "弃电 CVaR95 | 完成率 % | SLA天 | AC越限天 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for row in rows:
            md.append("| %s | %d | %.1f | %.1f | %.1f | %.1f | %.0f | %.0f | %.0f | %.0f | "
                      "%.1f | %.1f | %.1f | %.1f | %.2f | %d/%d | %d |" % (
                          row["mode_label"], row["n_days"], row["emissions_mean"],
                          row["emissions_median"], row["emissions_p95"],
                          row["emissions_cvar95"], row["cost_mean"], row["cost_median"],
                          row["cost_p95"], row["cost_cvar95"], row["curtailment_mean"],
                          row["curtailment_median"], row["curtailment_p95"],
                          row["curtailment_cvar95"], row["completion_mean_pct"],
                          row["sla_days"], row["n_days"], row["ac_insecure_days"]))
        md += ["", "注：统计基于 50 个冻结 ERA5 日（MIPGap=1e-3）；CVaR95 为最差 5% 尾部均值。"]
    (TAB_DIR / "table2.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    write_csv(TAB_DIR / "table2.csv", rows, header)
    return rows


def _scale_info(study_dir):
    cfg = read_json(Path(study_dir) / "config_used.json")
    meta = read_json(Path(study_dir) / "scenario_metadata.json")
    case_id = str((cfg.get("network", {}) or {}).get("case_id", "ieee14")).lower()
    nbus = 39 if case_id in ("ieee39", "case39", "39") else 14
    nbranch = len(cfg["network"]["branch_rating_mva"])
    ngen = len(cfg["generation"]["emission_factor_t_per_mwh"])
    return {
        "nbus": nbus, "nbranch": nbranch, "ngen": ngen,
        "n_sites": len(cfg["sites"]), "n_tasks": int(meta["n_tasks"]),
        "daily_load_mwh": float(meta["total_system_load_mwh"]),
        "renewable_mwh": float(meta["total_renewable_available_mwh"]),
    }


def table3_rows():
    specs = [("IEEE14-base", EXP1 / "base", "M1_fixed_task", "M3_no_ac_fb", "M4_linked"),
             ("IEEE14-stress", EXP1 / "stress", "M1_fixed_task", "M3_no_ac_fb", "M4_linked"),
             ("IEEE39-base", EXP4 / "base", "M1_fixed_task", "M3_no_ac_fb", "M4_linked"),
             ("IEEE39-stress", EXP4 / "stress", "M1_fixed_task", "M3_no_ac_fb", "M4_linked")]
    rows = []
    for case, study, *modes in specs:
        scale = _scale_info(study)
        summary = mode_rows(study)
        runtime = runtime_rows(study)
        for mode in modes:
            row = summary[mode]
            rt = runtime.get(mode, {})
            rows.append({
                "case": case, "mode": mode, "mode_label": mlabel(mode),
                **scale,
                "ac_feedback_rounds": int(fnum(rt.get("ac_feedback_rounds"))),
                "milp_time_s": fnum(rt.get("milp_time_s")),
                "runtime_s": fnum(row["runtime_s"]),
                "curtailment_mwh": fnum(row["curtailment_mwh"]),
                "emissions_t": fnum(row["emissions_t"]),
                "completion_pct": 100 * fnum(row["batch_completion_rate"]),
                "sla_status": row["sla_status"],
                "ac_insecure": int(fnum(row["ac_final_insecure_slots"])),
            })
    return rows


def table3_writer(rows):
    header = ["case", "mode", "mode_label", "nbus", "nbranch", "ngen", "n_sites",
              "n_tasks", "daily_load_mwh", "renewable_mwh", "ac_feedback_rounds",
              "milp_time_s", "runtime_s", "curtailment_mwh", "emissions_t",
              "completion_pct", "sla_status", "ac_insecure"]
    if LANG == "en":
        md = ["# Table 3  IEEE 14 vs IEEE 39: scale, AC-feedback rounds, solve time "
              "and core metrics (M1/M3/M4)", "",
              "| Case | Mode | Buses | Branches | Generators | Sites | Tasks | "
              "Daily load MWh | Renewable MWh | AC-feedback rounds | MILP s | Runtime s | "
              "Curtailment MWh | Emissions t | Completion % | SLA | AC-insecure |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for row in rows:
            md.append("| %s | %s | %d | %d | %d | %d | %d | %.0f | %.0f | %d | %.1f | %.1f | "
                      "%.1f | %.0f | %.2f | %s | %d |" % (
                          row["case"], row["mode_label"], row["nbus"], row["nbranch"],
                          row["ngen"], row["n_sites"], row["n_tasks"], row["daily_load_mwh"],
                          row["renewable_mwh"], row["ac_feedback_rounds"], row["milp_time_s"],
                          row["runtime_s"], row["curtailment_mwh"], row["emissions_t"],
                          row["completion_pct"], row["sla_status"], row["ac_insecure"]))
        md += ["", "Note: scale and load from config_used.json / scenario_metadata.json; "
                   "AC-feedback rounds and MILP time from runtime_metrics.json; "
                   "M0/M2/M5 are reported in Tables 1-2."]
    else:
        md = ["# Table 3  IEEE 14 vs IEEE 39 规模、AC 反馈与求解耗时（M1/M3/M4）", "",
              "| 算例 | 方案 | 节点 | 支路 | 机组 | 站点 | 任务 | 日负荷 MWh | 风光 MWh | "
              "AC反馈轮次 | MILP s | 耗时 s | 弃电 MWh | 排放 t | 完成率 % | SLA | AC未过 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for row in rows:
            md.append("| %s | %s | %d | %d | %d | %d | %d | %.0f | %.0f | %d | %.1f | %.1f | "
                      "%.1f | %.0f | %.2f | %s | %d |" % (
                          row["case"], row["mode_label"], row["nbus"], row["nbranch"],
                          row["ngen"], row["n_sites"], row["n_tasks"], row["daily_load_mwh"],
                          row["renewable_mwh"], row["ac_feedback_rounds"], row["milp_time_s"],
                          row["runtime_s"], row["curtailment_mwh"], row["emissions_t"],
                          row["completion_pct"], row["sla_status"], row["ac_insecure"]))
        md += ["", "注：规模与负荷来自 config_used.json / scenario_metadata.json；"
               "AC 反馈轮次与 MILP 耗时来自 runtime_metrics.json；M0/M2/M5 见 Table 1–2。"]
    (TAB_DIR / "table3.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    write_csv(TAB_DIR / "table3.csv", rows, header)
    return rows


# --------------------------------------------------------------------------- #
# QA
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


def _qa_figure(fig):
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    width, height = fig.canvas.get_width_height()
    # tick labels outside the current view interval exist as Text objects but
    # are not rendered; exclude them from the collision check.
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
    texts = _figure_texts(fig)
    boxes = []
    for text in texts:
        if id(text) in skip:
            continue
        try:
            box = text.get_window_extent(renderer)
        except Exception:
            continue
        if text.get_clip_on():
            clip = text.get_clip_box()
            if clip is not None:
                box = box.intersection(box, clip)
                if box is None or box.width <= 0 or box.height <= 0:
                    continue
        if box.width <= 0 or box.height <= 0:
            continue
        boxes.append((text.get_text().strip()[:40], box))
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
    for label, box in boxes:
        if box.x0 < -6 or box.y0 < -6 or box.x1 > width + 6 or box.y1 > height + 6:
            outside.append(label)
    cjk = [label for label, _ in boxes if _has_cjk(label)]
    return {
        "n_texts": len(boxes), "n_text_overlaps": len(overlaps),
        "text_overlaps": overlaps[:20], "n_text_outside": len(outside),
        "text_outside": outside[:10], "n_cjk_texts": len(cjk),
        "cjk_texts": cjk[:10],
    }


def _close(value, expected, tol=0.0):
    if tol == 0.0:
        return float(value) == float(expected)
    return abs(float(value) - float(expected)) <= tol


def qa_tables(t1, t2, t3):
    issues = []
    max_error = 0.0
    exp1 = {}
    for case, study in (("IEEE14-base", EXP1 / "base"), ("IEEE14-stress", EXP1 / "stress")):
        exp1[case] = mode_rows(study)
    # table1 direct columns
    for row in t1:
        src = exp1[row["case"]][row["mode"]]
        for out_key, src_key, scale in (("curtailment_mwh", "curtailment_mwh", 1.0),
                                        ("emissions_t", "emissions_t", 1.0),
                                        ("dc_carbon_t", "dc_carbon_responsibility_t", 1.0),
                                        ("cost_cny", "total_cost_cny", 1.0),
                                        ("completion_pct", "batch_completion_rate", 100.0),
                                        ("runtime_s", "runtime_s", 1.0)):
            expected = fnum(src[src_key]) * scale
            if out_key == "runtime_s" and math.isnan(expected):
                bench = Path(EXP1 / ("base" if row["case"] == "IEEE14-base" else "stress")
                             ) / "benchmark" / "runtime_metrics.json"
                expected = fnum(read_json(bench).get("runtime_s"), 0.0)
            max_error = max(max_error, abs(float(row[out_key]) - expected))
            if not _close(row[out_key], expected):
                issues.append("table1 %s/%s %s %r != %r"
                              % (row["case"], row["mode"], out_key, row[out_key], expected))
    # table2 recompute all metrics from raw summary
    raw = {}
    for row in read_csv(EXP3 / "summary.csv"):
        raw.setdefault(row["mode"], []).append(row)
    for row in t2:
        rows_mode = raw.get(row["mode"], [])
        if not rows_mode:
            continue
        for key, short in (("emissions_t", "emissions"), ("total_cost_cny", "cost"),
                           ("curtailment_mwh", "curtailment")):
            vals = np.array([fnum(r[key]) for r in rows_mode])
            for suffix, expected in (("mean", float(vals.mean())),
                                     ("median", float(np.median(vals))),
                                     ("p95", float(np.percentile(vals, 95))),
                                     ("cvar95", cvar95(vals))):
                col = "%s_%s" % (short, suffix)
                max_error = max(max_error, abs(float(row[col]) - expected))
                if not _close(row[col], expected):
                    issues.append("table2 %s %s %r != %r"
                                  % (row["mode"], col, row[col], expected))
    # table3 direct columns
    specs = {"IEEE14-base": (EXP1 / "base"), "IEEE14-stress": (EXP1 / "stress"),
             "IEEE39-base": (EXP4 / "base"), "IEEE39-stress": (EXP4 / "stress")}
    for row in t3:
        study = specs[row["case"]]
        summary = mode_rows(study)[row["mode"]]
        rt = runtime_rows(study)[row["mode"]]
        for out_key, expected in (
                ("curtailment_mwh", fnum(summary["curtailment_mwh"])),
                ("emissions_t", fnum(summary["emissions_t"])),
                ("completion_pct", 100 * fnum(summary["batch_completion_rate"])),
                ("runtime_s", fnum(summary["runtime_s"])),
                ("ac_feedback_rounds", int(fnum(rt["ac_feedback_rounds"]))),
                ("milp_time_s", fnum(rt["milp_time_s"]))):
            max_error = max(max_error, abs(float(row[out_key]) - float(expected)))
            if not _close(row[out_key], expected):
                issues.append("table3 %s/%s %s %r != %r"
                              % (row["case"], row["mode"], out_key, row[out_key], expected))
    return {"n_issues": len(issues), "issues": issues[:30],
            "max_abs_error": float(max_error), "ok": not issues}


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def build_all(lang="zh"):
    global LANG, FIG_DIR, TAB_DIR
    LANG = "en" if str(lang).lower().startswith("en") else "zh"
    if LANG == "en":
        FIG_DIR = OUT / "figures_en"
        TAB_DIR = OUT / "tables_en"
    else:
        FIG_DIR = OUT / "figures"
        TAB_DIR = OUT / "tables"
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    TAB_DIR.mkdir(parents=True, exist_ok=True)
    figures = [("fig1_ieee14_regular", fig1_regular_day),
               ("fig2_ieee14_congested", fig2_congested_day),
               ("fig3_sensitivity", fig3_sensitivity),
               ("fig4_risk_50d", fig4_risk_distribution),
               ("fig5_ieee39", fig5_ieee39)]
    qa = {"lang": LANG, "figures": [], "tables": {}}
    for name, builder in figures:
        fig = builder()
        if LANG == "en":
            _anglicize(fig)
        png = FIG_DIR / (name + ".png")
        pdf = FIG_DIR / (name + ".pdf")
        info = _qa_figure(fig)
        info["name"] = name
        info["png"] = str(png)
        info["pdf"] = str(pdf)
        fig.savefig(png, dpi=300, bbox_inches="tight")
        fig.savefig(pdf, dpi=300, bbox_inches="tight")
        info["png_bytes"] = png.stat().st_size
        info["pdf_bytes"] = pdf.stat().st_size
        info["ok"] = bool(info["png_bytes"] > 20000 and info["pdf_bytes"] > 10000
                          and not info["n_text_overlaps"] and not info["n_text_outside"]
                          and (info["n_cjk_texts"] == 0 if LANG == "en" else True))
        qa["figures"].append(info)
        plt.close(fig)
        print("[fig] %-26s png=%dKB pdf=%dKB texts=%d overlaps=%d outside=%d cjk=%d"
              % (name, info["png_bytes"] // 1024, info["pdf_bytes"] // 1024,
                 info["n_texts"], info["n_text_overlaps"], info["n_text_outside"],
                 info["n_cjk_texts"]))
    t1 = table1_writer(table1_rows())
    t2 = table2_writer(table2_rows())
    t3 = table3_writer(table3_rows())
    qa["tables"] = qa_tables(t1, t2, t3)
    qa["ok"] = bool(all(f["ok"] for f in qa["figures"]) and qa["tables"]["ok"])
    (FIG_DIR / "qa_report.json").write_text(
        json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[tables] table1=%d rows table2=%d rows table3=%d rows | qa_ok=%s max_abs_error=%.3g"
          % (len(t1), len(t2), len(t3), qa["tables"]["ok"],
             qa["tables"].get("max_abs_error", float("nan"))))
    return qa


def _load_variant_5dc():
    """Import the 5-DC builder lazily so the 3-DC path never touches it."""
    try:
        from . import plot_paper_figs_5dc  # package context (python -m ...)
    except ImportError:  # direct script execution (python v70_lcc_v4/...)
        import plot_paper_figs_5dc  # type: ignore
    return plot_paper_figs_5dc


def main(argv=None):
    parser = argparse.ArgumentParser(description="Milestone-3 figures and tables")
    parser.add_argument("--lang", choices=["zh", "en"], default="zh",
                        help="figure/table language: zh (default) or en")
    parser.add_argument("--variant", choices=["3dc", "5dc"], default="3dc",
                        help="experiment variant: 3dc (default, results/paper_final) "
                             "or 5dc (results/paper_5dc)")
    parser.add_argument("--verify", action="store_true",
                        help="fail (exit 1) when figure/text/table QA finds issues")
    args = parser.parse_args(argv)
    if args.variant == "5dc":
        qa = _load_variant_5dc().build_all(args.lang)
        print(json.dumps({"variant": "5dc", "lang": args.lang,
                          "figures": len(qa["figures"]), "qa_ok": qa["ok"],
                          "table_issues": qa["tables"]["n_issues"]},
                         ensure_ascii=False))
    else:
        qa = build_all(args.lang)
        print(json.dumps({"lang": args.lang, "figures": len(qa["figures"]),
                          "qa_ok": qa["ok"], "table_issues": qa["tables"]["n_issues"]},
                         ensure_ascii=False))
    if args.verify and not qa["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
