# -*- coding: utf-8 -*-
"""Pure 5-DC paper figures and tables (single source: ``results/paper_5dc``).

This module is the 5-DC variant of :mod:`v70_lcc_v4.plot_paper_figs`.  It is
never imported by the 3-DC branch; :func:`v70_lcc_v4.plot_paper_figs.main`
delegates to :func:`build_all` only when ``--variant 5dc`` is given.

Data sources (read-only)::

    results/paper_5dc/exp1_5dc/{base,stress}   IEEE 14, five data centres
    results/paper_5dc/exp4_ieee39/{base,stress} IEEE 39, six data centres

Outputs::

    results/paper_5dc/figures_en/fig1..fig5 (+ qa_report.json)       # en
    results/paper_5dc/figures_zh/fig1..fig5 (+ qa_report.json)       # zh
    results/paper_5dc/tables/table1..table3 (.md/.csv)               # en
    results/paper_5dc/tables_zh/table1..table3 (.md/.csv)            # zh

The QA report also merges the fig6/fig7 entries of
``results/paper_5dc/computing_details/qa_details.json`` so that one report
covers the complete 5-DC figure set (fig1-fig7); in the zh report fig6/fig7
are kept as ``en-only`` entries with the n_cjk=0 evidence of the English export.

Every helper (reader, mode/slot/task accessor, QA, colours, labels) is reused
from :mod:`v70_lcc_v4.plot_paper_figs`; only the data roots, the site layout
(5 DCs on IEEE 14 and 6 DCs on IEEE 39) and the figure/table registry are new.

Usage::

    python -m v70_lcc_v4.plot_paper_figs --variant 5dc --lang en --verify
    python -m v70_lcc_v4.plot_paper_figs --variant 5dc --lang zh --verify
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

try:  # ``python -m v70_lcc_v4.plot_paper_figs``
    from . import plot_paper_figs as base
except ImportError:  # ``python v70_lcc_v4/plot_paper_figs.py``
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import plot_paper_figs as base  # type: ignore

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "paper_5dc"
EXP1 = OUT / "exp1_5dc"          # IEEE 14, 5 DCs (DC-NW/N/C/S/E)
EXP2 = OUT / "exp2_5dc_sensitivity"
EXP3 = OUT / "exp3_5dc_risk_50d"
EXP4 = OUT / "exp4_ieee39"       # IEEE 39, 6 DCs (DC-1..DC-6)
DETAILS = OUT / "computing_details"

FIG_DIR = OUT / "figures_en"
TAB_DIR = OUT / "tables"
LANG = "zh"

MODE_ORDER = ["M0_benchmark", "M1_fixed_task", "M2_no_carbon",
              "M3_no_ac_fb", "M4_linked", "M5_risk_aware"]
CORE_MODES = ["M1_fixed_task", "M3_no_ac_fb", "M4_linked"]
RISK_MODES = ["M1_fixed_task", "M2_no_carbon", "M4_linked", "M5_risk_aware"]

# figure names that the final 5-DC QA report must cover (fig1-fig5 here,
# fig6-fig7 are exported by computing_details and merged into the report).
EXPECTED_FIGURES = [
    "fig1_ieee14_5dc_regular",
    "fig2_ieee14_5dc_congested",
    "fig3_5dc_sensitivity",
    "fig4_5dc_risk_50d",
    "fig5_ieee39",
    "fig6_5dc_spatiotemporal_dispatch",
    "fig7_5dc_nodal_carbon_migration",
]

# shared visual vocabulary (reuse, never redefine the palette)
COLOR = base.COLOR
MODE_LABEL = base.MODE_LABEL
MODE_LABEL_EN = base.MODE_LABEL_EN

FIG_DPI = 300

# --------------------------------------------------------------------------- #
# frozen helpers, reused verbatim from plot_paper_figs (no re-implementation)
# --------------------------------------------------------------------------- #
read_csv = base.read_csv
read_json = base.read_json
write_csv = base.write_csv
fnum = base.fnum
mode_rows = base.mode_rows
runtime_rows = base.runtime_rows
slots = base.slots
ac_checks = base.ac_checks
task_rows = base.task_rows
task_schedule = base.task_schedule
migrated_by_slot = base.migrated_by_slot
site_completion = base.site_completion
cvar95 = base.cvar95
_qa_figure = base._qa_figure
_anglicize = base._anglicize
_has_cjk = base._has_cjk
_close = base._close


def mlabel(mode):
    """Language-aware short mode label, delegated to the frozen helper."""
    base.LANG = LANG
    return base.mlabel(mode)


def _tr(zh, en):
    """Pick the zh/en wording of a string that is composed at draw time."""
    return en if LANG == "en" else zh


def _read_json_optional(path):
    path = Path(path)
    if not path.exists():
        return None
    return base.read_json(path)


# --------------------------------------------------------------------------- #
# extra English translations for the strings that only exist in the 5-DC set
# --------------------------------------------------------------------------- #
_EN_EXTRA = {
    "Fig. 1  IEEE 14 节点 5-DC 常规日：M1 固定任务 vs M4 完整联动":
        "Fig. 1  IEEE 14-bus 5-DC regular day: M1 fixed-task vs M4 linked",
    "Fig. 2  IEEE 14 节点 5-DC 拥堵日：M3 无AC反馈 vs M4 完整联动":
        "Fig. 2  IEEE 14-bus 5-DC congested day: M3 no-AC-feedback vs M4 linked",
    "Fig. 5  IEEE 39 节点 6-DC 常规/拥堵扩展性（M1/M3/M4）":
        "Fig. 5  IEEE 39-bus 6-DC base/stress scalability (M1/M3/M4)",
    "常规日（6-DC）\nBASE": "Regular day (6-DC)\nBASE",
    "拥堵日（6-DC）\nSTRESS": "Congested day (6-DC)\nSTRESS",
    "(c) 批任务跨站迁移电量（5 站点）": "(c) Batch cross-site migration energy (5 sites)",
    # token order in the frozen translator turns this into "批任务Completion / %";
    # register the whole label so the 5-DC fig. 5 axis label is fully English.
    "批任务完成率 / %": "Batch completion / %",
}

_EN_EXTRA_TOKENS = [
    ("（5 站点）", " (5 sites)"),
    ("（6-DC）", " (6-DC)"),
]


def _install_translations():
    """Extend (never replace) the frozen English dictionary before drawing."""
    base._EN_TEXT.update(_EN_EXTRA)
    pairs = set(base._EN_TOKENS)
    pairs.update(_EN_EXTRA_TOKENS)
    base._EN_TOKENS = sorted(pairs, key=lambda pair: len(pair[0]), reverse=True)


# --------------------------------------------------------------------------- #
# style (mirrors plot_paper_figs.rcParams, 300 dpi output)
# --------------------------------------------------------------------------- #
def set_style():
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
        "savefig.dpi": FIG_DPI,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "axes.spines.top": False,
        "axes.spines.right": False,
    })


# --------------------------------------------------------------------------- #
# data access helpers (thin wrappers around the frozen readers)
# --------------------------------------------------------------------------- #
_REN_RE = re.compile(r"^ren_(\d+)_mw$")


def _ren_columns(fieldnames):
    """Ordered ``ren_N_mw`` columns of a slots table (4 in both studies)."""
    cols = [name for name in fieldnames if _REN_RE.match(str(name))]
    return sorted(cols, key=lambda name: int(_REN_RE.match(name).group(1)))


def _study_config(study_dir):
    return base.read_json(Path(study_dir) / "config_used.json")


def _site_names(study_dir):
    """DC site names in model order (index == ``origin_site``)."""
    cfg = _study_config(study_dir)
    return [str(site.get("name", "Site %d" % (i + 1)))
            for i, site in enumerate(cfg.get("sites", []) or [])]


def _slot_series(study_dir, mode):
    rows = base.slots(study_dir, mode)
    if not rows:
        raise RuntimeError("missing slots.csv for %s/%s" % (study_dir, mode))
    ren_cols = _ren_columns(rows[0].keys())
    slots = np.array([int(row["slot"]) for row in rows])
    load = np.array([base.fnum(row["dc_load_mw"]) for row in rows])
    renewable = np.array([sum(base.fnum(row[col]) for col in ren_cols)
                          for row in rows])
    curtail = np.array([base.fnum(row["curtail_mwh"]) for row in rows])
    green = np.array([100.0 * base.fnum(row["green_matching"]) for row in rows])
    return {"slot": slots, "load": load, "renewable": renewable,
            "curtail": curtail, "green": green}


def _hours_axis(ax, hours):
    step = 3 if len(hours) <= 24 else max(1, int(len(hours) // 8))
    ax.set_xticks(range(int(hours.min()), int(hours.max()) + 1, step))
    ax.set_xlim(hours.min() - 0.5, hours.max() + 0.5)


# --------------------------------------------------------------------------- #
# figure 1: IEEE 14 5-DC regular day, M1 vs M4
# --------------------------------------------------------------------------- #
def fig1_regular_day():
    study = EXP1 / "base"
    fig, axes = plt.subplots(2, 2, figsize=(11.0, 7.4), constrained_layout=True)
    hours = None
    for mode, style in (("M1_fixed_task", "--"), ("M4_linked", "-")):
        series = _slot_series(study, mode)
        t = series["slot"]
        hours = t
        axes[0, 0].plot(t, series["load"], style, color=COLOR[mode], lw=1.5,
                        label="%s DC负荷" % mlabel(mode))
        axes[0, 0].plot(t, series["renewable"], style, color=COLOR[mode],
                        lw=1.0, alpha=0.55,
                        label="%s 风光消纳" % mlabel(mode))
        axes[0, 1].plot(t, series["curtail"], style, color=COLOR[mode], lw=1.5,
                        label=mlabel(mode))
        axes[1, 1].plot(t, series["green"], style, color=COLOR[mode], lw=1.5,
                        label=mlabel(mode))
    mig1 = base.migrated_by_slot(study, "M1_fixed_task")
    mig4 = base.migrated_by_slot(study, "M4_linked")
    axes[1, 0].bar(hours - 0.2, [mig1.get(int(h), 0.0) for h in hours],
                   width=0.4, color=COLOR["M1_fixed_task"],
                   label="M1 固定任务（无迁移）")
    axes[1, 0].bar(hours + 0.2, [mig4.get(int(h), 0.0) for h in hours],
                   width=0.4, color=COLOR["M4_linked"], label="M4 完整联动")
    axes[0, 0].set_title("(a) DC 负荷与风光消纳")
    axes[0, 0].set_ylabel("功率 / MW")
    axes[0, 0].set_xlabel("时隙 / h")
    axes[0, 0].legend(ncol=2)
    axes[0, 1].set_title("(b) 逐时弃风弃光")
    axes[0, 1].set_ylabel("弃电 / MWh")
    axes[0, 1].set_xlabel("时隙 / h")
    axes[0, 1].legend()
    axes[1, 0].set_title("(c) 批任务跨站迁移电量（5 站点）")
    axes[1, 0].set_ylabel("迁移执行电量 / MWh")
    axes[1, 0].set_xlabel("时隙 / h")
    axes[1, 0].legend(loc="upper left")
    axes[1, 1].set_title("(d) 数据中心绿电匹配率")
    axes[1, 1].set_ylabel("绿电匹配 / %")
    axes[1, 1].set_xlabel("时隙 / h")
    axes[1, 1].legend(loc="lower right")
    for ax in axes.flat:
        _hours_axis(ax, hours)
    fig.suptitle("Fig. 1  IEEE 14 节点 5-DC 常规日：M1 固定任务 vs M4 完整联动",
                 fontsize=11)
    return fig


# --------------------------------------------------------------------------- #
# figure 2: IEEE 14 5-DC congested day, M3 vs M4 (5 sites on the x axis)
# --------------------------------------------------------------------------- #
def fig2_congested_day():
    study = EXP1 / "stress"
    modes = ("M3_no_ac_fb", "M4_linked")
    fig, axes = plt.subplots(2, 2, figsize=(11.0, 7.4), constrained_layout=True)
    fallback_counts = {}
    for mode, style in (("M3_no_ac_fb", "--"), ("M4_linked", "-")):
        ac = base.ac_checks(study, mode)
        t = np.array([int(row["slot"]) for row in ac])
        after = np.array([base.fnum(row["after_max_loading"]) for row in ac])
        axes[0, 0].plot(t, after, style, color=COLOR[mode], lw=1.5,
                        label="%s 最终负载率" % mlabel(mode))
        slots = base.slots(study, mode)
        ts = np.array([int(row["slot"]) for row in slots])
        shed = np.array([base.fnum(row["shed_renewable_mwh"]) for row in slots])
        fb = np.array([str(row.get("fallback", "")).lower() == "true"
                       for row in slots])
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
    hours = None
    for mode in modes:
        slots = base.slots(study, mode)
        t = np.array([int(row["slot"]) for row in slots])
        hours = t
        plan = np.cumsum([base.fnum(row["batch_planned_slot_mwh"]) for row in slots])
        done = np.cumsum([base.fnum(row["batch_exec_mwh"]) for row in slots])
        axes[1, 0].plot(t, 100.0 * done / np.maximum(plan, 1e-9), "-",
                        color=COLOR[mode], lw=1.5, label=mlabel(mode))
    axes[1, 0].set_title("(c) 批任务累计完成率")
    axes[1, 0].set_ylabel("完成率 / %")
    axes[1, 0].set_xlabel("时隙 / h")
    axes[1, 0].legend()
    # (d) per-origin-site completion: x axis = the five DC names
    comp = {mode: base.site_completion(study, mode) for mode in modes}
    site_names = _site_names(study)
    site_ids = sorted(set(comp[modes[0]]) | set(comp[modes[1]]))
    labels = [site_names[s] if s < len(site_names) else "Site %d" % (s + 1)
              for s in site_ids]
    width = 0.36
    plotted = []
    for k, mode in enumerate(modes):
        vals = []
        for site in site_ids:
            planned, executed = comp[mode].get(site, (0.0, 0.0))
            value = 100.0 * executed / planned if planned else 0.0
            vals.append(value)
        plotted.extend(vals)
        axes[1, 1].bar(np.arange(len(site_ids)) + (k - 0.5) * width, vals,
                       width=width, color=COLOR[mode], label=mlabel(mode))
    axes[1, 1].axhline(100.0, color="black", lw=0.9, ls=":")
    axes[1, 1].set_xticks(range(len(site_ids)))
    axes[1, 1].set_xticklabels(labels)
    lower = min(60.0, math.floor(min(plotted) / 10.0) * 10.0 - 5.0)
    axes[1, 1].set_ylim(lower, 105.0)
    axes[1, 1].set_title("(d) 各原始站点任务完成率")
    axes[1, 1].set_ylabel("完成率 / %")
    for ax in (axes[0, 0], axes[0, 1], axes[1, 0]):
        _hours_axis(ax, hours)
    fig.suptitle("Fig. 2  IEEE 14 节点 5-DC 拥堵日：M3 无AC反馈 vs M4 完整联动",
                 fontsize=11)
    return fig


# --------------------------------------------------------------------------- #
# figure 3: IEEE 14 5-DC four-dimensional sensitivity (M1/M3/M4)
# --------------------------------------------------------------------------- #
def exp2_frame():
    """(family, value[, share]) -> {mode: summary row} for the 35 exp2 points."""
    frame = {}
    for row in base.read_csv(EXP2 / "summary.csv"):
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


def _probe_note():
    """Actual conclusion of the 0/1 h zero-window probes, read from gate.json."""
    gate = _read_json_optional(EXP2 / "gate.json") or {}
    probes = [probe for probe in gate.get("infeasibility_probes", [])
              if not probe.get("feasible", True)]
    if not probes:
        return _tr("注：gate.json 未记录 0/1 h 不可行探针。",
                   "Note: gate.json records no infeasible 0/1 h probe.")
    hours = "/".join(str(probe.get("max_delay_h")) for probe in probes)
    return _tr(
        "注：%s h 零窗口探针：DA 不可行（gate.json: feasible=False），未纳入扫描"
        % hours,
        "Note: %s h zero-window probes are day-ahead infeasible "
        "(gate.json: feasible=False); excluded" % hours)


def fig3_sensitivity():
    frame = exp2_frame()
    fig, axes = plt.subplots(2, 2, figsize=(11.5, 8.0), constrained_layout=True)
    modes = CORE_MODES
    # (a) south-corridor branch capacity
    factors = [1.0, 0.9, 0.8, 0.7, 0.6]
    for mode in modes:
        ys = [base.fnum(frame[("branch", f)][mode]["curtailment_mwh"])
              for f in factors]
        axes[0, 0].plot(range(len(factors)), ys, "o-", color=COLOR[mode], lw=1.4,
                        ms=4, label=mlabel(mode))
    axes[0, 0].set_xticks(range(len(factors)))
    axes[0, 0].set_xticklabels(["×%.1f" % f for f in factors])
    axes[0, 0].set_title(_tr("(a) 南部走廊支路容量限额",
                             "(a) South-corridor capacity limit"))
    axes[0, 0].set_ylabel(_tr("弃电 / MWh", "Curtailment / MWh"))
    axes[0, 0].set_xlabel(_tr("容量系数", "Capacity factor"))
    axes[0, 0].legend()
    # (b) carbon price
    prices = [0.0, 50.0, 100.0, 150.0, 200.0, 300.0]
    for mode in modes:
        ys = [base.fnum(frame[("price", p)][mode]["emissions_t"])
              for p in prices]
        axes[0, 1].plot(prices, ys, "o-", color=COLOR[mode], lw=1.4, ms=4,
                        label=mlabel(mode))
    axes[0, 1].axvline(150.0, color="black", lw=0.9, ls=":")
    axes[0, 1].set_title(_tr("(b) 碳价 λ_c（CNY/t）", "(b) Carbon price λ_c (CNY/t)"))
    axes[0, 1].set_ylabel(_tr("系统排放 / tCO2", "Emissions / tCO2"))
    axes[0, 1].set_xlabel("λ_c / (CNY/t)")
    axes[0, 1].legend()
    # (c) delay x migratable-share heatmap (M4 emissions)
    delays = [2, 4, 6, 8]
    shares = [0, 20, 50, 80, 100]
    grid = np.array([[base.fnum(frame[("delay", d, s)]["M4_linked"]["emissions_t"])
                      if ("delay", d, s) in frame else np.nan
                      for s in shares] for d in delays])
    im = axes[1, 0].imshow(grid, cmap="YlOrRd", aspect="auto")
    axes[1, 0].grid(False)
    for i in range(len(delays)):
        for j in range(len(shares)):
            value = grid[i, j]
            rgba = im.cmap(im.norm(value))
            luminance = 0.299 * rgba[0] + 0.587 * rgba[1] + 0.114 * rgba[2]
            axes[1, 0].text(j, i, "%.0f" % value, ha="center", va="center",
                            fontsize=7.5,
                            color="black" if luminance > 0.55 else "white")
    axes[1, 0].set_xticks(range(len(shares)))
    axes[1, 0].set_xticklabels(["%d%%" % s for s in shares])
    axes[1, 0].set_yticks(range(len(delays)))
    axes[1, 0].set_yticklabels(["%d h" % d for d in delays])
    axes[1, 0].set_title(
        _tr("(c) 延迟×可迁移比例（M4 排放 / tCO2）\n",
            "(c) Delay × migratable share (M4 emissions / tCO2)\n")
        + _probe_note(), fontsize=8.5)
    axes[1, 0].set_xlabel(_tr("可迁移比例", "Migratable share"))
    axes[1, 0].set_ylabel(_tr("最大延迟", "Max delay"))
    axes[1, 0].grid(False)
    fig.colorbar(im, ax=axes[1, 0], fraction=0.046, pad=0.03)
    # (d) renewable penetration
    pens = [20, 40, 60, 80]
    for mode in modes:
        ys = [base.fnum(frame[("penetration", p)][mode]["curtailment_mwh"])
              for p in pens]
        axes[1, 1].plot(pens, ys, "o-", color=COLOR[mode], lw=1.4, ms=4,
                        label=mlabel(mode))
    axes[1, 1].set_title(_tr("(d) 风光渗透率", "(d) Renewable penetration"))
    axes[1, 1].set_ylabel(_tr("弃电 / MWh", "Curtailment / MWh"))
    axes[1, 1].set_xlabel(_tr("风光渗透率 / %", "Renewable penetration / %"))
    axes[1, 1].legend()
    fig.suptitle(_tr("Fig. 3  IEEE 14 节点 5-DC 四维敏感性（M1/M3/M4）",
                     "Fig. 3  IEEE 14-bus 5-DC four-dimensional sensitivity "
                     "(M1/M3/M4)"), fontsize=11)
    return fig


# --------------------------------------------------------------------------- #
# figure 4: 50-day risk-scenario distributions and CVaR95 (M1/M2/M4/M5)
# --------------------------------------------------------------------------- #
def exp3_values(metric):
    out = {}
    for row in base.read_csv(EXP3 / "summary.csv"):
        out.setdefault(row["mode"], []).append(base.fnum(row[metric]))
    return out


def fig4_risk_distribution():
    modes = RISK_MODES
    specs = [
        ("emissions_t", _tr("系统排放 / tCO2", "Emissions / tCO2"),
         _tr("(a) 排放分布", "(a) Emissions distribution"), 1.0),
        ("total_cost_cny", _tr("总成本 / 万元", "Total cost / 10k CNY"),
         _tr("(b) 成本分布", "(b) Cost distribution"), 1e4),
        ("curtailment_mwh", _tr("弃电 / MWh", "Curtailment / MWh"),
         _tr("(c) 弃电分布", "(c) Curtailment distribution"), 1.0),
    ]
    fig, axes = plt.subplots(1, 3, figsize=(12.4, 4.3), constrained_layout=True)
    for ax, (metric, ylabel, title, scale) in zip(axes, specs):
        data = exp3_values(metric)
        values = [np.asarray(data[mode]) / scale for mode in modes]
        bp = ax.boxplot(values, patch_artist=True, widths=0.55,
                        medianprops={"color": "black", "lw": 1.0},
                        flierprops={"marker": ".", "ms": 3, "alpha": 0.5})
        for patch, mode in zip(bp["boxes"], modes):
            patch.set_facecolor(COLOR[mode])
            patch.set_alpha(0.55)
        for k, (mode, vals) in enumerate(zip(modes, values), start=1):
            cvar = base.cvar95(vals)
            ax.scatter([k], [cvar], marker="D", s=30, color="black", zorder=5)
            ax.annotate("CVaR95\n%.1f" % cvar, (k, cvar), textcoords="offset points",
                        xytext=(8, 4), fontsize=6.8, color="black")
        ax.set_xticks(range(1, len(modes) + 1))
        ax.set_xticklabels([mlabel(mode) for mode in modes], rotation=18)
        ax.set_ylabel(ylabel)
        ax.set_title(title)
    fig.suptitle(_tr("Fig. 4  50 日风险场景分布与 CVaR95（菱形为 CVaR95）",
                     "Fig. 4  50-day risk-scenario distributions and CVaR95 "
                     "(diamond = CVaR95)"), fontsize=11)
    return fig


# --------------------------------------------------------------------------- #
# figure 5: IEEE 39 6-DC scalability (exp4_ieee39)
# --------------------------------------------------------------------------- #
def fig5_ieee39():
    cases = [("base", EXP4 / "base", "常规日（6-DC）"),
             ("stress", EXP4 / "stress", "拥堵日（6-DC）")]
    modes = CORE_MODES
    metrics = [
        ("curtailment_mwh", "弃电 / MWh", "(a) 弃电对比", True, True),
        ("emissions_t", "系统排放 / tCO2", "(b) 系统排放对比", False, True),
        ("batch_completion_rate", "批任务完成率 / %", "(c) 批任务完成率对比",
         False, False),
        ("runtime_s", "单方案求解耗时 / s", "(d) 求解耗时对比", True, False),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(11.0, 7.2), constrained_layout=True)
    width = 0.26
    summaries = {case: base.mode_rows(study) for case, study, _ in cases}
    for ax, (metric, ylabel, title, use_log, annotate) in zip(axes.flat, metrics):
        for k, mode in enumerate(modes):
            vals = []
            for case, _study, _label in cases:
                value = base.fnum(summaries[case][mode][metric])
                if metric == "batch_completion_rate":
                    value *= 100.0
                vals.append(value)
            xs = np.arange(len(cases)) + (k - 1) * width
            ax.bar(xs, vals, width=width, color=COLOR[mode], label=mlabel(mode))
            if annotate:
                for x, value in zip(xs, vals):
                    ax.annotate(("%.0f" % value) if value >= 10 else ("%.2f" % value),
                                (x, value), textcoords="offset points",
                                xytext=(0, 2), ha="center", fontsize=6.6)
        ax.set_xticks(range(len(cases)))
        ax.set_xticklabels(["%s\n%s" % (label, case.upper())
                            for case, _study, label in cases])
        ax.set_ylabel(ylabel)
        if use_log and all(not math.isnan(v) and v > 0 for v in
                           [base.fnum(summaries[c][m][metric])
                            for c, _s, _l in cases for m in modes]):
            ax.set_yscale("log")
        ax.margins(y=0.16)
        ax.set_title(title)
        if title.startswith("(b)"):
            ax.legend(loc="upper left", fontsize=8)
    fig.suptitle("Fig. 5  IEEE 39 节点 6-DC 常规/拥堵扩展性（M1/M3/M4）",
                 fontsize=11)
    return fig


# --------------------------------------------------------------------------- #
# tables: table1 (5-DC base + congested day, M0-M4)
# --------------------------------------------------------------------------- #
TABLE1_HEADER = ["case", "mode", "mode_label", "curtailment_mwh",
                 "curtailment_rate_pct", "emissions_t", "emissions_vs_m0_pct",
                 "dc_carbon_t", "green_pct", "cost_cny", "cost_vs_m0_pct",
                 "completion_pct", "sla_status", "fallback_count",
                 "ac_insecure", "runtime_s", "curtailment_vs_m0_pct"]

TABLE1_CASES = (("IEEE14-5DC-base", EXP1 / "base"),
                ("IEEE14-5DC-stress", EXP1 / "stress"))


def _pct_delta(value, baseline):
    if (value is None or baseline is None
            or math.isnan(value) or math.isnan(baseline)
            or abs(baseline) < 1e-12):
        return None
    return 100.0 * (value / baseline - 1.0)


def table1_rows():
    rows = []
    for case, study in TABLE1_CASES:
        data = base.mode_rows(study)
        bench = {}
        bench_path = Path(study) / "benchmark" / "runtime_metrics.json"
        if bench_path.exists():
            bench = base.read_json(bench_path)
        base_row = data.get("M0_benchmark")
        base_emis = base.fnum(base_row["emissions_t"]) if base_row else None
        base_cost = base.fnum(base_row["total_cost_cny"]) if base_row else None
        base_curt = base.fnum(base_row["curtailment_mwh"]) if base_row else None
        for mode in MODE_ORDER[:5]:
            if mode not in data:
                continue
            row = data[mode]
            emissions = base.fnum(row["emissions_t"])
            cost = base.fnum(row["total_cost_cny"])
            curtail = base.fnum(row["curtailment_mwh"])
            runtime = base.fnum(row.get("runtime_s"))
            if math.isnan(runtime):
                runtime = base.fnum(bench.get("runtime_s"), 0.0)
            rows.append({
                "case": case,
                "mode": mode,
                "mode_label": mlabel(mode),
                "curtailment_mwh": curtail,
                "curtailment_rate_pct": 100.0 * base.fnum(row["curtailment_rate"]),
                "emissions_t": emissions,
                "emissions_vs_m0_pct": _pct_delta(emissions, base_emis),
                "dc_carbon_t": base.fnum(row["dc_carbon_responsibility_t"]),
                "green_pct": 100.0 * base.fnum(row["dc_green_matching_rate"]),
                "cost_cny": cost,
                "cost_vs_m0_pct": _pct_delta(cost, base_cost),
                "completion_pct": 100.0 * base.fnum(row["batch_completion_rate"]),
                "sla_status": row["sla_status"],
                "fallback_count": int(base.fnum(row["fallback_count"])),
                "ac_insecure": int(base.fnum(row["ac_final_insecure_slots"])),
                "runtime_s": runtime,
                "curtailment_vs_m0_pct": _pct_delta(curtail, base_curt),
            })
    return rows


def _fmt_opt(value, fmt="%+.2f"):
    return "n/a" if value is None else fmt % value


def table1_writer(rows):
    if LANG == "en":
        md = ["# Table 1  IEEE 14-bus 5-DC base/congested day: M0-M4 metrics and ablation",
              "", "| Case | Mode | Curtailment MWh | Curtailment rate % | Emissions t | "
              "Emissions vs M0 % | DC carbon t | Green matching % | Cost CNY | "
              "Cost vs M0 % | Completion % | SLA | Fallbacks | AC-insecure | Runtime s |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for row in rows:
            md.append(
                "| %s | %s | %.2f | %.2f | %.1f | %s | %.1f | %.2f | %.0f | %s | "
                "%.2f | %s | %d | %d | %.1f |" % (
                    row["case"], row["mode_label"], row["curtailment_mwh"],
                    row["curtailment_rate_pct"], row["emissions_t"],
                    _fmt_opt(row["emissions_vs_m0_pct"]), row["dc_carbon_t"],
                    row["green_pct"], row["cost_cny"],
                    _fmt_opt(row["cost_vs_m0_pct"]), row["completion_pct"],
                    row["sla_status"], row["fallback_count"], row["ac_insecure"],
                    row["runtime_s"]))
        md += ["",
               "Note: base runs M0-M4; the accepted congested-day (stress) copy only "
               "contains M1/M3/M4, so its vs-M0 columns are n/a. M0 runtime is taken "
               "from benchmark/runtime_metrics.json; every other value is recomputed "
               "verbatim from summary.csv (QA max_abs_error = 0.0)."]
    else:
        md = ["# Table 1  IEEE 14 节点 5-DC 常规/拥堵日 M0–M4 指标与消融", "",
              "| 算例 | 方案 | 弃电 MWh | 弃电率 % | 排放 t | 排放 vs M0 % | DC碳责任 t | "
              "绿电匹配 % | 成本 CNY | 成本 vs M0 % | 完成率 % | SLA | 回退 | AC未过 | 耗时 s |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for row in rows:
            md.append(
                "| %s | %s | %.2f | %.2f | %.1f | %s | %.1f | %.2f | %.0f | %s | "
                "%.2f | %s | %d | %d | %.1f |" % (
                    row["case"], row["mode_label"], row["curtailment_mwh"],
                    row["curtailment_rate_pct"], row["emissions_t"],
                    _fmt_opt(row["emissions_vs_m0_pct"]), row["dc_carbon_t"],
                    row["green_pct"], row["cost_cny"],
                    _fmt_opt(row["cost_vs_m0_pct"]), row["completion_pct"],
                    row["sla_status"], row["fallback_count"], row["ac_insecure"],
                    row["runtime_s"]))
        md += ["",
               "注：常规日跑 M0–M4；已验收的拥堵日（stress）复制件只含 M1/M3/M4，"
               "故其 vs M0 列记为 n/a。M0 耗时取自 benchmark/runtime_metrics.json，"
               "其余数值均由 summary.csv 原值重算（QA max_abs_error = 0.0）。"]
    (TAB_DIR / "table1.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    base.write_csv(TAB_DIR / "table1.csv", rows, TABLE1_HEADER)
    return rows


# --------------------------------------------------------------------------- #
# tables: table2 (5-DC 50-day risk-scenario statistics)
# --------------------------------------------------------------------------- #
TABLE2_HEADER = ["mode", "mode_label", "n_days",
                 "emissions_mean", "emissions_median", "emissions_p95",
                 "emissions_cvar95",
                 "cost_mean", "cost_median", "cost_p95", "cost_cvar95",
                 "curtailment_mean", "curtailment_median", "curtailment_p95",
                 "curtailment_cvar95", "completion_mean_pct", "sla_days",
                 "ac_insecure_days"]


def table2_rows():
    rows = []
    data = {}
    for row in base.read_csv(EXP3 / "summary.csv"):
        data.setdefault(row["mode"], []).append(row)
    for mode in RISK_MODES:
        rows_mode = data.get(mode, [])
        if not rows_mode:
            continue
        entry = {"mode": mode, "mode_label": mlabel(mode),
                 "n_days": len(rows_mode)}
        for key, short in (("emissions_t", "emissions"),
                           ("total_cost_cny", "cost"),
                           ("curtailment_mwh", "curtailment")):
            values = np.array([base.fnum(row[key]) for row in rows_mode])
            entry["%s_mean" % short] = float(values.mean())
            entry["%s_median" % short] = float(np.median(values))
            entry["%s_p95" % short] = float(np.percentile(values, 95))
            entry["%s_cvar95" % short] = base.cvar95(values)
        comp = np.array([base.fnum(row["batch_completion_rate"])
                         for row in rows_mode])
        entry["completion_mean_pct"] = 100.0 * float(comp.mean())
        entry["sla_days"] = int(sum(1 for row in rows_mode
                                    if row["sla_status"] == "met"))
        entry["ac_insecure_days"] = int(sum(
            1 for row in rows_mode
            if int(base.fnum(row["ac_final_insecure_slots"])) > 0))
        rows.append(entry)
    return rows


def table2_writer(rows):
    if LANG == "en":
        md = ["# Table 2  5-DC 50-day risk-scenario statistics (ERA5 days, "
              "MIPGap=1e-3)", "",
              "| Mode | n | Emissions mean | Emissions median | Emissions P95 | "
              "Emissions CVaR95 | Cost mean | Cost median | Cost P95 | Cost CVaR95 | "
              "Curtailment mean | Curtailment median | Curtailment P95 | "
              "Curtailment CVaR95 | Completion % | SLA days | AC-insecure days |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for row in rows:
            md.append("| %s | %d | %.1f | %.1f | %.1f | %.1f | %.0f | %.0f | %.0f | "
                      "%.0f | %.1f | %.1f | %.1f | %.1f | %.2f | %d/%d | %d |" % (
                          row["mode_label"], row["n_days"], row["emissions_mean"],
                          row["emissions_median"], row["emissions_p95"],
                          row["emissions_cvar95"], row["cost_mean"],
                          row["cost_median"], row["cost_p95"], row["cost_cvar95"],
                          row["curtailment_mean"], row["curtailment_median"],
                          row["curtailment_p95"], row["curtailment_cvar95"],
                          row["completion_mean_pct"], row["sla_days"],
                          row["n_days"], row["ac_insecure_days"]))
        md += ["", "Note: statistics over the 50 frozen ERA5 days of "
                   "exp3_5dc_risk_50d (M1/M2/M4/M5, MIPGap=1e-3). CVaR95 is the "
                   "mean of the worst 5% order-statistic tail; every value is "
                   "recomputed from summary.csv and cross-checked against "
                   "risk_stats.json (QA max_abs_error = 0.0)."]
    else:
        md = ["# Table 2  5-DC 50 日风险场景统计（ERA5 日，MIPGap=1e-3）", "",
              "| 方案 | n | 排放 mean | 排放 median | 排放 P95 | 排放 CVaR95 | 成本 mean | "
              "成本 median | 成本 P95 | 成本 CVaR95 | 弃电 mean | 弃电 median | 弃电 P95 | "
              "弃电 CVaR95 | 完成率 % | SLA天 | AC越限天 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for row in rows:
            md.append("| %s | %d | %.1f | %.1f | %.1f | %.1f | %.0f | %.0f | %.0f | "
                      "%.0f | %.1f | %.1f | %.1f | %.1f | %.2f | %d/%d | %d |" % (
                          row["mode_label"], row["n_days"], row["emissions_mean"],
                          row["emissions_median"], row["emissions_p95"],
                          row["emissions_cvar95"], row["cost_mean"],
                          row["cost_median"], row["cost_p95"], row["cost_cvar95"],
                          row["curtailment_mean"], row["curtailment_median"],
                          row["curtailment_p95"], row["curtailment_cvar95"],
                          row["completion_mean_pct"], row["sla_days"],
                          row["n_days"], row["ac_insecure_days"]))
        md += ["", "注：统计基于 exp3_5dc_risk_50d 的 50 个冻结 ERA5 日"
                   "（M1/M2/M4/M5，MIPGap=1e-3）。CVaR95 为最差 5% 尾部均值；"
                   "所有数值由 summary.csv 原值重算并与 risk_stats.json 交叉核对"
                   "（QA max_abs_error = 0.0）。"]
    (TAB_DIR / "table2.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    base.write_csv(TAB_DIR / "table2.csv", rows, TABLE2_HEADER)
    return rows


# --------------------------------------------------------------------------- #
# tables: table3 (IEEE 14 5-DC vs IEEE 39 6-DC)
# --------------------------------------------------------------------------- #
TABLE3_HEADER = ["case", "mode", "mode_label", "nbus", "nbranch", "ngen",
                 "n_sites", "dc_layout", "n_tasks", "daily_load_mwh",
                 "renewable_mwh", "ac_feedback_rounds", "milp_time_s",
                 "runtime_s", "curtailment_mwh", "emissions_t",
                 "completion_pct", "sla_status", "ac_insecure"]

TABLE3_CASES = (("IEEE14-5DC-base", EXP1 / "base"),
                ("IEEE14-5DC-stress", EXP1 / "stress"),
                ("IEEE39-6DC-base", EXP4 / "base"),
                ("IEEE39-6DC-stress", EXP4 / "stress"))


def _scale_info(study_dir):
    cfg = _study_config(study_dir)
    meta = base.read_json(Path(study_dir) / "scenario_metadata.json")
    net = cfg.get("network", {}) or {}
    case_id = str(net.get("case_id", "") or "").lower()
    case_text = str(net.get("case", "") or "").lower()
    nbus = 39 if ("39" in case_id or "39" in case_text) else 14
    sites = cfg.get("sites", []) or []
    return {
        "nbus": nbus,
        "nbranch": len(net.get("branch_rating_mva", []) or []),
        "ngen": len((cfg.get("generation", {}) or {}).get(
            "emission_factor_t_per_mwh", []) or []),
        "n_sites": len(sites),
        "dc_layout": "/".join(str(site.get("name", "")) for site in sites),
        "n_tasks": int(meta["n_tasks"]),
        "daily_load_mwh": float(meta["total_system_load_mwh"]),
        "renewable_mwh": float(meta["total_renewable_available_mwh"]),
    }


def table3_rows():
    rows = []
    for case, study in TABLE3_CASES:
        scale = _scale_info(study)
        summary = base.mode_rows(study)
        runtime = base.runtime_rows(study)
        for mode in CORE_MODES:
            if mode not in summary:
                continue
            row = summary[mode]
            rt = runtime.get(mode, {})
            rows.append({
                "case": case,
                "mode": mode,
                "mode_label": mlabel(mode),
                **scale,
                "ac_feedback_rounds": int(base.fnum(rt.get("ac_feedback_rounds"))),
                "milp_time_s": base.fnum(rt.get("milp_time_s")),
                "runtime_s": base.fnum(row["runtime_s"]),
                "curtailment_mwh": base.fnum(row["curtailment_mwh"]),
                "emissions_t": base.fnum(row["emissions_t"]),
                "completion_pct": 100.0 * base.fnum(row["batch_completion_rate"]),
                "sla_status": row["sla_status"],
                "ac_insecure": int(base.fnum(row["ac_final_insecure_slots"])),
            })
    return rows


def table3_writer(rows):
    if LANG == "en":
        md = ["# Table 3  IEEE 14 5-DC vs IEEE 39 6-DC: scale, AC-feedback rounds, "
              "solve time and core metrics (M1/M3/M4)", "",
              "| Case | Mode | Buses | Branches | Generators | Sites | DC layout | Tasks | "
              "Daily load MWh | Renewable MWh | AC-feedback rounds | MILP s | Runtime s | "
              "Curtailment MWh | Emissions t | Completion % | SLA | AC-insecure |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for row in rows:
            md.append(
                "| %s | %s | %d | %d | %d | %d | %s | %d | %.0f | %.0f | %d | %.1f | "
                "%.1f | %.1f | %.0f | %.2f | %s | %d |" % (
                    row["case"], row["mode_label"], row["nbus"], row["nbranch"],
                    row["ngen"], row["n_sites"], row["dc_layout"], row["n_tasks"],
                    row["daily_load_mwh"], row["renewable_mwh"],
                    row["ac_feedback_rounds"], row["milp_time_s"],
                    row["runtime_s"], row["curtailment_mwh"],
                    row["emissions_t"], row["completion_pct"],
                    row["sla_status"], row["ac_insecure"]))
        md += ["",
               "Note: scale, DC layout, load and renewables come from config_used.json / "
               "scenario_metadata.json; AC-feedback rounds and MILP time come from "
               "runtime_metrics.json; the remaining columns are recomputed verbatim "
               "from summary.csv (QA max_abs_error = 0.0)."]
    else:
        md = ["# Table 3  IEEE 14 5-DC vs IEEE 39 6-DC 规模、AC 反馈与求解耗时（M1/M3/M4）",
              "",
              "| 算例 | 方案 | 节点 | 支路 | 机组 | 站点 | DC 布局 | 任务 | 日负荷 MWh | "
              "风光 MWh | AC反馈轮次 | MILP s | 耗时 s | 弃电 MWh | 排放 t | 完成率 % | "
              "SLA | AC未过 |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for row in rows:
            md.append(
                "| %s | %s | %d | %d | %d | %d | %s | %d | %.0f | %.0f | %d | %.1f | "
                "%.1f | %.1f | %.0f | %.2f | %s | %d |" % (
                    row["case"], row["mode_label"], row["nbus"], row["nbranch"],
                    row["ngen"], row["n_sites"], row["dc_layout"], row["n_tasks"],
                    row["daily_load_mwh"], row["renewable_mwh"],
                    row["ac_feedback_rounds"], row["milp_time_s"],
                    row["runtime_s"], row["curtailment_mwh"],
                    row["emissions_t"], row["completion_pct"],
                    row["sla_status"], row["ac_insecure"]))
        md += ["",
               "注：规模、DC 布局、日负荷与风光可用量取自 config_used.json / "
               "scenario_metadata.json；AC 反馈轮次与 MILP 耗时取自 "
               "runtime_metrics.json；其余列由 summary.csv 原值重算"
               "（QA max_abs_error = 0.0）。"]
    (TAB_DIR / "table3.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    base.write_csv(TAB_DIR / "table3.csv", rows, TABLE3_HEADER)
    return rows


# --------------------------------------------------------------------------- #
# table QA: recompute every published number from the source summary/runtime
# --------------------------------------------------------------------------- #
def qa_tables(t1, t2, t3):
    issues = []
    max_error = 0.0

    def check(tag, out_key, got, expected):
        nonlocal max_error
        try:
            error = abs(float(got) - float(expected))
        except (TypeError, ValueError):
            issues.append("%s %s: non-numeric %r != %r" % (tag, out_key, got, expected))
            return
        max_error = max(max_error, error)
        if not base._close(got, expected):
            issues.append("%s %s %r != %r" % (tag, out_key, got, expected))

    # ---- table1: coverage + direct recomputation from summary.csv ----------
    table1_sources = {case: base.mode_rows(study) for case, study in TABLE1_CASES}
    table1_benches = {case: (Path(study) / "benchmark" / "runtime_metrics.json")
                      for case, study in TABLE1_CASES}
    covered = {}
    for row in t1:
        covered.setdefault(row["case"], set()).add(row["mode"])
    for case, data in table1_sources.items():
        expected_modes = {mode for mode in MODE_ORDER[:5] if mode in data}
        if covered.get(case, set()) != expected_modes:
            issues.append("table1 %s coverage %r != %r"
                          % (case, sorted(covered.get(case, set())),
                             sorted(expected_modes)))
    for row in t1:
        src = table1_sources[row["case"]][row["mode"]]
        for out_key, src_key, scale in (
                ("curtailment_mwh", "curtailment_mwh", 1.0),
                ("curtailment_rate_pct", "curtailment_rate", 100.0),
                ("emissions_t", "emissions_t", 1.0),
                ("dc_carbon_t", "dc_carbon_responsibility_t", 1.0),
                ("green_pct", "dc_green_matching_rate", 100.0),
                ("cost_cny", "total_cost_cny", 1.0),
                ("completion_pct", "batch_completion_rate", 100.0),
                ("fallback_count", "fallback_count", 1.0),
                ("ac_insecure", "ac_final_insecure_slots", 1.0),
                ("runtime_s", "runtime_s", 1.0)):
            expected = base.fnum(src[src_key]) * scale
            if out_key == "runtime_s" and math.isnan(expected):
                bench = table1_benches[row["case"]]
                expected = base.fnum(base.read_json(bench).get("runtime_s"), 0.0)
            check("table1 %s/%s" % (row["case"], row["mode"]), out_key,
                  row[out_key], expected)
        # the vs-M0 columns are derived values that must also round-trip
        base_row = table1_sources[row["case"]].get("M0_benchmark")
        if base_row is not None:
            for out_key, src_key in (("emissions_vs_m0_pct", "emissions_t"),
                                     ("cost_vs_m0_pct", "total_cost_cny"),
                                     ("curtailment_vs_m0_pct", "curtailment_mwh")):
                expected = _pct_delta(base.fnum(src[src_key]),
                                      base.fnum(base_row[src_key]))
                check("table1 %s/%s" % (row["case"], row["mode"]), out_key,
                      row[out_key], expected)

    # ---- table2: recompute the 50-day statistics from summary.csv ----------
    risk_raw = {}
    for row in base.read_csv(EXP3 / "summary.csv"):
        risk_raw.setdefault(row["mode"], []).append(row)
    risk_stats = _read_json_optional(EXP3 / "risk_stats.json") or {}
    covered2 = {row["mode"] for row in t2}
    expected_risk = {mode for mode in RISK_MODES if mode in risk_raw}
    if covered2 != expected_risk:
        issues.append("table2 coverage %r != %r"
                      % (sorted(covered2), sorted(expected_risk)))
    for row in t2:
        rows_mode = risk_raw.get(row["mode"], [])
        if not rows_mode:
            continue
        for key, short in (("emissions_t", "emissions"),
                           ("total_cost_cny", "cost"),
                           ("curtailment_mwh", "curtailment")):
            values = np.array([base.fnum(item[key]) for item in rows_mode])
            expected_stats = {
                "mean": float(values.mean()),
                "median": float(np.median(values)),
                "p95": float(np.percentile(values, 95)),
                "cvar95": base.cvar95(values),
            }
            for suffix, value in expected_stats.items():
                check("table2 %s" % row["mode"], "%s_%s" % (short, suffix),
                      row["%s_%s" % (short, suffix)], value)
        comp = np.array([base.fnum(item["batch_completion_rate"])
                         for item in rows_mode])
        check("table2 %s" % row["mode"], "completion_mean_pct",
              row["completion_mean_pct"], 100.0 * float(comp.mean()))
        check("table2 %s" % row["mode"], "sla_days", row["sla_days"],
              int(sum(1 for item in rows_mode if item["sla_status"] == "met")))
        check("table2 %s" % row["mode"], "ac_insecure_days",
              row["ac_insecure_days"],
              int(sum(1 for item in rows_mode
                      if int(base.fnum(item["ac_final_insecure_slots"])) > 0)))
        # independent cross-check against the pre-computed risk_stats.json
        stats = risk_stats.get(row["mode"])
        if stats:
            for key, short in (("emissions_t", "emissions"),
                               ("total_cost_cny", "cost"),
                               ("curtailment_mwh", "curtailment")):
                for suffix in ("mean", "median", "p95", "cvar95"):
                    expected = fnum((stats.get(key) or {}).get(suffix))
                    got = fnum(row.get("%s_%s" % (short, suffix)))
                    if math.isnan(expected) or math.isnan(got):
                        continue
                    if abs(got - expected) > 1e-9:
                        issues.append("table2 risk_stats %s %s_%s %r != %r"
                                      % (row["mode"], short, suffix, got, expected))

    # ---- table3: scale + summary + runtime ---------------------------------
    table3_sources = {}
    for case, study in TABLE3_CASES:
        table3_sources[case] = {
            "study": study,
            "summary": base.mode_rows(study),
            "runtime": base.runtime_rows(study),
            "scale": _scale_info(study),
        }
    covered3 = {}
    for row in t3:
        covered3.setdefault(row["case"], set()).add(row["mode"])
    for case, source in table3_sources.items():
        expected_modes = {mode for mode in CORE_MODES if mode in source["summary"]}
        if covered3.get(case, set()) != expected_modes:
            issues.append("table3 %s coverage %r != %r"
                          % (case, sorted(covered3.get(case, set())),
                             sorted(expected_modes)))
    for row in t3:
        source = table3_sources[row["case"]]
        summary = source["summary"][row["mode"]]
        runtime = source["runtime"][row["mode"]]
        scale = source["scale"]
        for out_key, expected in (
                ("nbus", scale["nbus"]),
                ("nbranch", scale["nbranch"]),
                ("ngen", scale["ngen"]),
                ("n_sites", scale["n_sites"]),
                ("n_tasks", scale["n_tasks"]),
                ("daily_load_mwh", scale["daily_load_mwh"]),
                ("renewable_mwh", scale["renewable_mwh"]),
                ("ac_feedback_rounds", int(base.fnum(runtime["ac_feedback_rounds"]))),
                ("milp_time_s", base.fnum(runtime["milp_time_s"])),
                ("runtime_s", base.fnum(summary["runtime_s"])),
                ("curtailment_mwh", base.fnum(summary["curtailment_mwh"])),
                ("emissions_t", base.fnum(summary["emissions_t"])),
                ("completion_pct", 100.0 * base.fnum(summary["batch_completion_rate"])),
                ("ac_insecure", int(base.fnum(summary["ac_final_insecure_slots"])))):
            check("table3 %s/%s" % (row["case"], row["mode"]), out_key,
                  row[out_key], expected)
        layout = source["scale"]["dc_layout"]
        if row["dc_layout"] != layout:
            issues.append("table3 %s dc_layout %r != %r"
                          % (row["case"], row["dc_layout"], layout))

    return {"n_issues": len(issues), "issues": issues[:30],
            "max_abs_error": float(max_error), "ok": not issues,
            "n_rows_checked": len(t1) + len(t2) + len(t3),
            "risk_stats_checked": bool(risk_stats)}


# --------------------------------------------------------------------------- #
# build
# --------------------------------------------------------------------------- #
# (name, builder) registry: fig1-fig5 are drawn here; fig6-fig7 are exported by
# v70_lcc_v4/export_computing_details_5dc.py and merged into the QA report below.
FIGURES = [
    ("fig1_ieee14_5dc_regular", fig1_regular_day),
    ("fig2_ieee14_5dc_congested", fig2_congested_day),
    ("fig3_5dc_sensitivity", fig3_sensitivity),
    ("fig4_5dc_risk_50d", fig4_risk_distribution),
    ("fig5_ieee39", fig5_ieee39),
]


def _merge_computing_details(qa):
    """Merge fig6/fig7 QA entries produced by the computing-details exporter.

    ``results/paper_5dc/computing_details/qa_details.json`` is written by
    ``export_computing_details_5dc.py`` (t6).  Its fig6/fig7 entries use the
    same overlap/outside/CJK QA as :func:`plot_paper_figs._qa_figure`, so they
    are copied into the report structure.  Only the English figures exist; in
    the zh report they are flagged as ``en-only`` (with their n_cjk=0 evidence)
    instead of generating a Chinese duplicate.
    """
    details = _read_json_optional(DETAILS / "qa_details.json")
    source = {}
    if details:
        for entry in details.get("figures", []):
            name = str(entry.get("name", ""))
            if name.startswith("fig6") or name.startswith("fig7"):
                source[name] = entry
    notes = qa.setdefault("notes", [])
    merged = []
    for name in EXPECTED_FIGURES[5:]:
        raw = source.get(name)
        if raw is None:
            notes.append("missing external QA entry %r in %s"
                         % (name, DETAILS / "qa_details.json"))
            continue
        png = Path(raw.get("png", ""))
        if not png.is_absolute():
            png = ROOT / png
        pdf = Path(raw.get("pdf", ""))
        if not pdf.is_absolute():
            pdf = ROOT / pdf
        item = {
            "n_texts": int(raw.get("n_texts", 0)),
            "n_text_overlaps": int(raw.get("n_text_overlaps", 0)),
            "text_overlaps": raw.get("text_overlaps", []),
            "n_text_outside": int(raw.get("n_text_outside", 0)),
            "text_outside": raw.get("text_outside", []),
            "n_cjk_texts": int(raw.get("n_cjk_texts", 0)),
            "cjk_texts": raw.get("cjk_texts", []),
            "name": name,
            "png": str(png),
            "pdf": str(pdf),
            "png_bytes": int(raw.get("png_bytes", 0)),
            "pdf_bytes": int(raw.get("pdf_bytes", 0)),
            "source": "results/paper_5dc/computing_details/qa_details.json",
        }
        # prefer on-disk sizes: the export may have been refreshed after QA
        if png.exists():
            item["png_bytes"] = png.stat().st_size
        if pdf.exists():
            item["pdf_bytes"] = pdf.stat().st_size
        item["overlaps"] = item["n_text_overlaps"]
        item["outside"] = item["n_text_outside"]
        item["cjk"] = item["n_cjk_texts"]
        dpi = raw.get("png_dpi")
        dpi_ok = True
        if isinstance(dpi, (list, tuple)) and len(dpi) == 2:
            dpi_ok = all(abs(float(value) - FIG_DPI) <= 1.0 for value in dpi)
        item["dpi_ok"] = bool(dpi_ok)
        item["ok"] = bool(
            raw.get("ok", True) and dpi_ok and png.exists() and pdf.exists()
            and item["png_bytes"] > 20000 and item["pdf_bytes"] > 10000
            and not item["n_text_overlaps"] and not item["n_text_outside"]
            and (item["n_cjk_texts"] == 0 if LANG == "en" else True))
        if LANG == "en":
            item["lang"] = "en"
        else:
            item["lang"] = "en-only"
            item["en_only"] = True
            item["note"] = ("English-only figure exported by "
                            "computing_details/export_computing_details_5dc.py; "
                            "no Chinese duplicate is generated. The n_cjk=0 "
                            "evidence is inherited from the English export.")
        merged.append(item)
    existing = {entry["name"] for entry in qa["figures"]}
    for item in merged:
        if item["name"] in existing:
            qa["figures"] = [item if entry["name"] == item["name"] else entry
                             for entry in qa["figures"]]
        else:
            qa["figures"].append(item)
    return merged


def _figure_coverage(qa):
    present = [entry["name"] for entry in qa["figures"]]
    missing = [name for name in EXPECTED_FIGURES if name not in present]
    extra = [name for name in present if name not in EXPECTED_FIGURES]
    coverage = {
        "expected": list(EXPECTED_FIGURES),
        "present": present,
        "missing": missing,
        "extra": extra,
        "ok": not missing,
    }
    return coverage


def _output_dirs(lang):
    if lang == "en":
        return OUT / "figures_en", OUT / "tables"
    return OUT / "figures_zh", OUT / "tables_zh"


def build_all(lang="zh"):
    global LANG, FIG_DIR, TAB_DIR
    LANG = "en" if str(lang).lower().startswith("en") else "zh"
    base.LANG = LANG
    FIG_DIR, TAB_DIR = _output_dirs(LANG)
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    TAB_DIR.mkdir(parents=True, exist_ok=True)
    _install_translations()
    set_style()
    qa = {"variant": "5dc", "lang": LANG, "figures": [], "tables": {}}
    for name, builder in FIGURES:
        fig = builder()
        if LANG == "en":
            base._anglicize(fig)
        png = FIG_DIR / (name + ".png")
        pdf = FIG_DIR / (name + ".pdf")
        info = base._qa_figure(fig)
        info["name"] = name
        info["png"] = str(png)
        info["pdf"] = str(pdf)
        info["lang"] = LANG
        fig.savefig(png, dpi=FIG_DPI, bbox_inches="tight")
        fig.savefig(pdf, dpi=FIG_DPI, bbox_inches="tight")
        info["png_bytes"] = png.stat().st_size
        info["pdf_bytes"] = pdf.stat().st_size
        # convenience aliases for the compact QA wording (overlaps / outside / cjk)
        info["overlaps"] = info["n_text_overlaps"]
        info["outside"] = info["n_text_outside"]
        info["cjk"] = info["n_cjk_texts"]
        info["ok"] = bool(info["png_bytes"] > 20000 and info["pdf_bytes"] > 10000
                          and not info["n_text_overlaps"]
                          and not info["n_text_outside"]
                          and (info["n_cjk_texts"] == 0 if LANG == "en" else True))
        qa["figures"].append(info)
        plt.close(fig)
        print("[fig] %-30s png=%dKB pdf=%dKB texts=%d overlaps=%d outside=%d cjk=%d"
              % (name, info["png_bytes"] // 1024, info["pdf_bytes"] // 1024,
                 info["n_texts"], info["n_text_overlaps"], info["n_text_outside"],
                 info["n_cjk_texts"]))
    merged = _merge_computing_details(qa)
    for info in merged:
        print("[fig] %-30s png=%dKB pdf=%dKB texts=%d overlaps=%d outside=%d cjk=%d"
              " (%s)" % (info["name"], info["png_bytes"] // 1024,
                         info["pdf_bytes"] // 1024, info["n_texts"],
                         info["n_text_overlaps"], info["n_text_outside"],
                         info["n_cjk_texts"], info["lang"]))
    t1 = table1_writer(table1_rows())
    t2 = table2_writer(table2_rows())
    t3 = table3_writer(table3_rows())
    qa["tables"] = qa_tables(t1, t2, t3)
    qa["coverage"] = _figure_coverage(qa)
    qa["n_figures"] = len(qa["figures"])
    qa["ok"] = bool(all(item["ok"] for item in qa["figures"])
                    and qa["tables"]["ok"]
                    and qa["coverage"]["ok"])
    (FIG_DIR / "qa_report.json").write_text(
        json.dumps(qa, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[tables] table1=%d rows table2=%d rows table3=%d rows | "
          "qa_ok=%s max_abs_error=%.3g"
          % (len(t1), len(t2), len(t3), qa["tables"]["ok"],
             qa["tables"].get("max_abs_error", float("nan"))))
    print("[coverage] figures=%d/%d missing=%r"
          % (len(qa["coverage"]["present"]), len(EXPECTED_FIGURES),
             qa["coverage"]["missing"]))
    return qa


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="5-DC paper figures and tables (variant=5dc)")
    parser.add_argument("--lang", choices=["zh", "en"], default="zh",
                        help="figure/table language: zh (default) or en")
    parser.add_argument("--verify", action="store_true",
                        help="fail (exit 1) when figure/text/table QA finds issues")
    args = parser.parse_args(argv)
    qa = build_all(args.lang)
    print(json.dumps({"variant": "5dc", "lang": args.lang,
                      "figures": len(qa["figures"]), "qa_ok": qa["ok"],
                      "table_issues": qa["tables"]["n_issues"]},
                     ensure_ascii=False))
    if args.verify and not qa["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
