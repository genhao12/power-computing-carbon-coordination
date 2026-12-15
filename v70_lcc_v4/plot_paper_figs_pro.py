# -*- coding: utf-8 -*-
"""Journal-grade redraw of the five English paper figures (v3 design).

Rebuilt from the same frozen experiment outputs used by
:mod:`v70_lcc_v4.plot_paper_figs` (``exp1_main`` ... ``exp4_ieee39``); only the
visual layer changes, never a number.

Design rules
------------
* 17.5 cm double-column canvas, Times New Roman, 600 dpi PNG (RGB) + vector PDF.
* Two-tone palette taken from the user's "SCI 科研配色" reference sheets: a
  pastel *fill* plus a same-hue medium *accent* for every mode, so bars/boxes
  read soft while 1.5 pt strokes stay crisp.
* Typographic hierarchy: bold ``(a)`` panel tag + regular-weight caption,
  short ``M1 ... M4`` keys instead of long mode names, one small grey stat per
  panel at most.
* No legend blocks where a direct label will do; legends are frameless, 2-3
  entries, and parked in genuine white space.
* Dead space removed where it is structural: Fig. 1(a) uses a single broken
  y-axis (load ~20-65 MW, renewables ~90-140 MW share one panel) and Fig. 5
  becomes four dumbbell panels (BASE -> STRESS) instead of sparse bar/lollipop
  charts.

Usage
-----
    python -m v70_lcc_v4.plot_paper_figs_pro            # rebuild figures_en
    python -m v70_lcc_v4.plot_paper_figs_pro --verify   # exit 1 on QA failure

The first run copies the previous PNG/PDF set to
``results/paper_final/figures_en_legacy`` so the redesign stays reversible.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import numpy as np

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.ticker import (FuncFormatter, LogLocator,  # noqa: E402
                               NullFormatter)

from v70_lcc_v4 import plot_paper_figs as base  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "paper_final"
FIG_DIR = OUT / "figures_en"
LEGACY_DIR = OUT / "figures_en_legacy"

# --------------------------------------------------------------------------- #
# palette: pastel fill + same-hue accent, from the two "SCI 科研配色" sheets
# --------------------------------------------------------------------------- #
FILLS = {
    "M0_benchmark": "#E6E8EA",
    "M1_fixed_task": "#E4E7EA",
    "M2_no_carbon": "#FFD3B8",
    "M3_no_ac_fb": "#CFE3BC",
    "M4_linked": "#C6DDF7",
    "M5_risk_aware": "#B2DCCE",
}
ACCENT = {
    "M0_benchmark": "#7C848C",
    "M1_fixed_task": "#6C7885",
    "M2_no_carbon": "#CF7635",
    "M3_no_ac_fb": "#4A8B3F",
    "M4_linked": "#1C7AC6",
    "M5_risk_aware": "#2B8B77",
}
INK = "#1A1A1A"
MUTED = "#5F5F5F"
FAINT = "#9A9A9A"
GRID = "#EDEDED"

MARKER = {
    "M1_fixed_task": "o",
    "M2_no_carbon": "D",
    "M3_no_ac_fb": "s",
    "M4_linked": "^",
    "M5_risk_aware": "v",
}
DASH = (0, (4.5, 2.2))

CMAP_SEQ = LinearSegmentedColormap.from_list(
    "azure", ["#F6FAFE", "#DCE9F8", "#AACCF0", "#6FA3DA", "#2E6FB0", "#123A63"])

FIG_W = 17.5 / 2.54          # 17.5 cm in inches
FONT = "Times New Roman"

_MPL = tuple(int(p) for p in matplotlib.__version__.split(".")[:2] if p.isdigit())
MPL_OUTSIDE_LEGEND = _MPL >= (3, 7)


def set_style():
    base.LANG = "en"          # shared helpers default to the Chinese label set
    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": [FONT, "Times", "Nimbus Roman", "DejaVu Serif"],
        "mathtext.fontset": "stix",     # STIX pairs with Times for tCO2 / lambda_c
        "font.size": 8,
        "axes.labelsize": 7.8,
        "axes.labelcolor": INK,
        "axes.edgecolor": "#333333",
        "axes.linewidth": 0.6,
        "axes.labelpad": 2.0,
        "axes.unicode_minus": False,
        "xtick.labelsize": 7.4,
        "ytick.labelsize": 7.4,
        "xtick.color": "#333333",
        "ytick.color": "#333333",
        "xtick.direction": "out",
        "ytick.direction": "out",
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "xtick.major.size": 2.4,
        "ytick.major.size": 2.4,
        "xtick.minor.size": 1.2,
        "ytick.minor.size": 1.2,
        "legend.fontsize": 7.1,
        "legend.frameon": False,
        "legend.handlelength": 1.5,
        "legend.handletextpad": 0.45,
        "legend.labelspacing": 0.3,
        "legend.borderpad": 0.15,
        "legend.columnspacing": 0.9,
        "lines.linewidth": 1.5,
        "lines.markersize": 3.6,
        "lines.markeredgewidth": 0.0,
        "axes.grid": False,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "figure.dpi": 160,
        "savefig.dpi": 600,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "mathtext.default": "regular",
    })


def tighten(fig, w_pad=0.02, h_pad=0.03, wspace=0.04, hspace=0.07):
    engine = getattr(fig, "get_layout_engine", lambda: None)()
    if engine is not None and hasattr(engine, "set"):
        engine.set(w_pad=w_pad, h_pad=h_pad, wspace=wspace, hspace=hspace)
        return
    try:
        fig.set_constrained_layout_pads(w_pad=w_pad, h_pad=h_pad,
                                        wspace=wspace, hspace=hspace)
    except Exception:  # pragma: no cover
        pass


# --------------------------------------------------------------------------- #
# small drawing helpers
# --------------------------------------------------------------------------- #
def style_axes(ax, grid="y"):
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


def panel_tag(ax, letter, title=""):
    """Bold '(a)' tag + regular-weight caption, above the axes."""
    ax.annotate("(%s)" % letter, xy=(0.0, 1.0), xycoords="axes fraction",
                xytext=(0, 5), textcoords="offset points",
                ha="left", va="bottom", fontsize=8.4, fontweight="bold",
                color=INK, annotation_clip=False)
    if title:
        ax.annotate(title, xy=(0.0, 1.0), xycoords="axes fraction",
                    xytext=(18, 5), textcoords="offset points",
                    ha="left", va="bottom", fontsize=8.0, color=INK,
                    annotation_clip=False)


def stat(ax, text, loc="upper left", **kwargs):
    """One small grey statistic in an empty corner."""
    xy = {"upper left": (0.015, 0.97), "upper right": (0.985, 0.97),
          "lower left": (0.015, 0.04), "lower right": (0.985, 0.04)}[loc]
    ha = "left" if "left" in loc else "right"
    va = "top" if "upper" in loc else "bottom"
    opts = dict(fontsize=6.6, color=MUTED, ha=ha, va=va,
                transform=ax.transAxes, linespacing=1.25)
    opts.update(kwargs)
    return ax.text(xy[0], xy[1], text, **opts)


def mode_legend(ax, modes, loc="upper left", **kwargs):
    handles = [Line2D([0], [0], color=ACCENT[m], lw=1.5, marker=MARKER[m],
                      ms=3.2, label=mlabel(m)) for m in modes]
    opts = dict(frameon=False, loc=loc, borderaxespad=0.2, fontsize=6.9,
                handlelength=1.4, handletextpad=0.4)
    opts.update(kwargs)
    leg = ax.legend(handles=handles, **opts)
    for text in leg.get_texts():
        text.set_color(INK)
    return leg


def mlabel(mode):
    """Short key used inside the figures: M1 ... M5."""
    return base.mlabel(mode).split()[0]


def hours_axis(ax, label=True):
    ax.set_xticks(range(0, 24, 3))
    ax.set_xlim(-0.6, 24.4)
    if label:
        ax.set_xlabel("Slot / h")


def thousands(x, _pos=None):
    return "{:,.0f}".format(x)


def compact_value(value, unit=""):
    if not np.isfinite(value):
        return "n/a"
    if abs(value) >= 10000:
        return "%.1fk%s" % (value / 1000.0, unit)
    if abs(value) >= 100:
        return "%.0f%s" % (value, unit)
    if abs(value) >= 10:
        return "%.1f%s" % (value, unit)
    return "%.2f%s" % (value, unit)


def end_label(ax, x, y, text, color, dy=0):
    ax.annotate(text, (x, y), xytext=(4, dy), textcoords="offset points",
                ha="left", va="center", fontsize=6.9, color=color,
                annotation_clip=False, zorder=8)


def draw_bars(ax, xs, ys, mode, width, edge=None, **kwargs):
    opts = dict(width=width, color=FILLS[mode],
                edgecolor=edge or ACCENT[mode], linewidth=0.7, zorder=3)
    opts.update(kwargs)
    return ax.bar(xs, ys, **opts)


def break_marks(ax_top, ax_bot, dx=0.012, dy=0.022):
    """Diagonal ticks that signal a broken y-axis on the left spine."""
    kw = dict(transform=ax_top.transAxes, color="#333333", clip_on=False,
              lw=0.6)
    ax_top.plot((-dx, dx), (-dy, dy), **kw)
    kw.update(transform=ax_bot.transAxes)
    ax_bot.plot((-dx, dx), (1 - dy * 1.4, 1 + dy * 0.4), **kw)


def save(fig, name, dpi=600):
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    png = FIG_DIR / (name + ".png")
    pdf = FIG_DIR / (name + ".pdf")
    fig.savefig(png, dpi=dpi, bbox_inches="tight", pad_inches=0.02,
                facecolor="white")
    fig.savefig(pdf, dpi=dpi, bbox_inches="tight", pad_inches=0.02,
                facecolor="white")
    try:
        from PIL import Image
        with Image.open(png) as im:
            if im.mode != "RGB":
                im.convert("RGB").save(png, dpi=(dpi, dpi))
    except Exception:  # pragma: no cover
        pass
    return png, pdf


# --------------------------------------------------------------------------- #
# figure 1: IEEE 14-bus regular day, M1 vs M4
# --------------------------------------------------------------------------- #
def fig1_regular_day():
    study = base.EXP1 / "base"
    fig = plt.figure(figsize=(FIG_W, 5.15), layout="constrained")
    gs = fig.add_gridspec(2, 2)
    tighten(fig, w_pad=0.03, h_pad=0.04, wspace=0.10, hspace=0.16)
    sub = gs[0, 0].subgridspec(2, 1, height_ratios=[1.05, 1.0])
    ax_top = fig.add_subplot(sub[0])
    ax_bot = fig.add_subplot(sub[1], sharex=ax_top)
    ax_b = fig.add_subplot(gs[0, 1])
    ax_c = fig.add_subplot(gs[1, 0])
    ax_d = fig.add_subplot(gs[1, 1])

    data = {}
    for mode in ("M1_fixed_task", "M4_linked"):
        sl = base.slots(study, mode)
        data[mode] = dict(
            t=np.array([int(r["slot"]) for r in sl]),
            load=np.array([base.fnum(r["dc_load_mw"]) for r in sl]),
            ren=np.array([sum(base.fnum(r["ren_%d_mw" % i]) for i in range(1, 5))
                          for r in sl]),
            curt=np.array([base.fnum(r["curtail_mwh"]) for r in sl]),
            green=np.array([100 * base.fnum(r["green_matching"]) for r in sl]),
        )
    t = data["M1_fixed_task"]["t"]

    # ---- (a) broken y-axis: renewable band above, load band below ---------- #
    ren1, ren4 = data["M1_fixed_task"]["ren"], data["M4_linked"]["ren"]
    curt1, curt4 = data["M1_fixed_task"]["curt"], data["M4_linked"]["curt"]
    avail = np.maximum(ren1 + curt1, ren4 + curt4)

    ax_top.fill_between(t, 84, avail, color="#EEF1F4", linewidth=0, zorder=1)
    ax_top.plot(t, ren1, linestyle=DASH, color=ACCENT["M1_fixed_task"],
                lw=1.2, zorder=3)
    ax_top.plot(t, ren4, color=ACCENT["M4_linked"], lw=1.5, zorder=4)
    ax_top.set_ylim(84, 150)
    ax_top.set_yticks([90, 110, 130])
    ax_top.set_ylabel("Renewables / MW")
    ax_top.text(0.4, 89.0, "available (shaded)", fontsize=6.4, color=FAINT,
                ha="left", va="bottom")
    ax_top.spines["bottom"].set_visible(False)
    ax_top.tick_params(axis="x", bottom=False, labelbottom=False)
    style_axes(ax_top, grid="y")

    for mode in ("M1_fixed_task", "M4_linked"):
        ax_bot.plot(t, data[mode]["load"], color=ACCENT[mode], lw=1.6,
                    linestyle=DASH if mode == "M1_fixed_task" else "-", zorder=3)
    ax_bot.set_ylim(0, 68)
    ax_bot.set_yticks([20, 40, 60])
    ax_bot.set_ylabel("DC load / MW")
    hours_axis(ax_bot)
    style_axes(ax_bot, grid="y")
    break_marks(ax_top, ax_bot)

    mode_legend(ax_bot, ["M1_fixed_task", "M4_linked"], loc="upper left",
                bbox_to_anchor=(0.015, 0.99))
    panel_tag(ax_top, "a", "DC load and renewable consumption")

    # ---- (b) hourly curtailment (direct end labels) ------------------------ #
    for mode in ("M1_fixed_task", "M4_linked"):
        ax_b.plot(t, data[mode]["curt"], color=ACCENT[mode], lw=1.5,
                  linestyle=DASH if mode == "M1_fixed_task" else "-",
                  marker=MARKER[mode], ms=3.0, markevery=3, zorder=3)
    ax_b.fill_between(t, curt4, curt1, where=curt4 <= curt1,
                      color=FILLS["M4_linked"], linewidth=0, zorder=2)
    c1, c4 = curt1.sum(), curt4.sum()
    ax_b.set_xlim(-0.6, 23.6)
    ax_b.set_ylim(0, max(curt1.max(), curt4.max()) * 1.42)
    hours_axis(ax_b, label=False)
    ax_b.set_xticks(range(0, 24, 3))
    ax_b.set_ylabel("Curtailment / MWh")
    style_axes(ax_b, grid="y")
    end_label(ax_b, 23.4, curt1[-1] + 0.10, mlabel("M1_fixed_task"),
              ACCENT["M1_fixed_task"], dy=2)
    end_label(ax_b, 23.4, curt4[-1] - 0.06, mlabel("M4_linked"),
              ACCENT["M4_linked"], dy=-2)
    stat(ax_b, "%.1f $\\rightarrow$ %.1f MWh (%+.0f%%)"
         % (c1, c4, 100 * (c4 / c1 - 1)), loc="upper left")
    panel_tag(ax_b, "b", "Hourly curtailment")

    # ---- (c) cross-site migration energy ---------------------------------- #
    mig4 = base.migrated_by_slot(study, "M4_linked")
    mig1 = base.migrated_by_slot(study, "M1_fixed_task")
    vals = np.array([mig4.get(h, 0.0) for h in t])
    draw_bars(ax_c, t, vals, "M4_linked", 0.62)
    ax_c.set_xlim(-0.6, 23.6)
    ax_c.set_ylim(0, max(vals.max() * 1.30, 1.0))
    ax_c.set_yticks([0, 5, 10, 15])
    ax_c.set_ylabel("Migrated energy / MWh")
    hours_axis(ax_c)
    style_axes(ax_c, grid="y")
    peak_slot = int(t[int(np.argmax(vals))])
    stat(ax_c, "%.1f MWh migrated in total\npeak %.1f MWh at %02d h\n"
         "M1 fixed-task: none (%.1f MWh)"
         % (vals.sum(), vals.max(), peak_slot, sum(mig1.values())),
         loc="upper left")
    panel_tag(ax_c, "c", "Cross-site batch migration")

    # ---- (d) DC green matching ratio -------------------------------------- #
    g1, g4 = data["M1_fixed_task"]["green"], data["M4_linked"]["green"]
    for mode in ("M1_fixed_task", "M4_linked"):
        ax_d.plot(t, data[mode]["green"], color=ACCENT[mode], lw=1.5,
                  linestyle=DASH if mode == "M1_fixed_task" else "-",
                  marker=MARKER[mode], ms=3.0, markevery=3, zorder=3)
    ax_d.fill_between(t, g1, g4, where=g4 >= g1, color=FILLS["M4_linked"],
                      linewidth=0, zorder=2)
    ax_d.set_xlim(-0.6, 23.6)
    ax_d.set_ylim(min(g1.min(), g4.min()) - 6, max(g1.max(), g4.max()) + 5)
    ax_d.set_ylabel("Green matching / %")
    hours_axis(ax_d)
    style_axes(ax_d, grid="y")
    mode_legend(ax_d, ["M1_fixed_task", "M4_linked"], loc="upper left",
                bbox_to_anchor=(0.015, 0.99))
    stat(ax_d, "daily mean %.1f%% $\\rightarrow$ %.1f%% (%+.1f pp)"
         % (g1.mean(), g4.mean(), g4.mean() - g1.mean()), loc="lower right")
    panel_tag(ax_d, "d", "DC green matching ratio")
    return fig


# --------------------------------------------------------------------------- #
# figure 2: IEEE 14-bus congested day, M3 vs M4
# --------------------------------------------------------------------------- #
def fig2_congested_day():
    study = base.EXP1 / "stress"
    fig = plt.figure(figsize=(FIG_W, 4.95), layout="constrained")
    gs = fig.add_gridspec(2, 2)
    tighten(fig, w_pad=0.03, h_pad=0.04, wspace=0.11, hspace=0.14)
    ax_a = fig.add_subplot(gs[0, 0])
    ax_b = fig.add_subplot(gs[0, 1])
    ax_c = fig.add_subplot(gs[1, 0])
    ax_d = fig.add_subplot(gs[1, 1])

    load, shed, cum, fallback = {}, {}, {}, {}
    for mode in ("M3_no_ac_fb", "M4_linked"):
        ac = base.ac_checks(study, mode)
        load[mode] = (np.array([int(r["slot"]) for r in ac]),
                      np.array([base.fnum(r["after_max_loading"]) for r in ac]))
        sl = base.slots(study, mode)
        ts = np.array([int(r["slot"]) for r in sl])
        shed[mode] = (ts, np.array([base.fnum(r["shed_renewable_mwh"]) for r in sl]))
        plan = np.cumsum([base.fnum(r["batch_planned_slot_mwh"]) for r in sl])
        done = np.cumsum([base.fnum(r["batch_exec_mwh"]) for r in sl])
        cum[mode] = (ts, 100 * done / np.maximum(plan, 1e-9))
        fallback[mode] = int(sum(1 for r in sl
                                 if str(r.get("fallback", "")).lower() == "true"))

    # ---- (a) final maximum branch loading --------------------------------- #
    ax_a.axhline(1.0, color="#C0392B", lw=0.8, ls=(0, (1.0, 2.0)), zorder=2)
    ax_a.axhline(0.990, color=FAINT, lw=0.8, ls=(0, (3.5, 2.5)), zorder=2)
    for mode in ("M3_no_ac_fb", "M4_linked"):
        tt, yy = load[mode]
        ax_a.plot(tt, yy, color=ACCENT[mode], lw=1.5,
                  linestyle=DASH if mode == "M3_no_ac_fb" else "-",
                  marker=MARKER[mode], ms=3.0, markevery=3, zorder=3)
    ax_a.set_xlim(-0.6, 26.6)
    ax_a.set_ylim(0.9795, 1.0032)
    ax_a.set_yticks([0.980, 0.985, 0.990, 0.995, 1.000])
    ax_a.yaxis.set_major_formatter(FuncFormatter(lambda v, _p: "%.3f" % v))
    ax_a.set_ylabel("Max branch loading / p.u.")
    ax_a.set_xticks(range(0, 24, 3))
    style_axes(ax_a, grid="y")
    end_label(ax_a, 23.4, load["M3_no_ac_fb"][1][-1], mlabel("M3_no_ac_fb"),
              ACCENT["M3_no_ac_fb"], dy=0)
    end_label(ax_a, 23.4, load["M4_linked"][1][-1], mlabel("M4_linked"),
              ACCENT["M4_linked"], dy=0)
    ax_a.text(0.4, 0.9906, "0.990 ceiling", fontsize=6.1, color=FAINT,
              ha="left", va="bottom")
    ax_a.text(0.4, 1.0007, "1.000 limit", fontsize=6.1, color="#C0392B",
              ha="left", va="bottom")
    panel_tag(ax_a, "a", "Max branch loading (final)")

    # ---- (b) execution fallback shedding ---------------------------------- #
    ts, ys = shed["M3_no_ac_fb"]
    draw_bars(ax_b, ts, ys, "M3_no_ac_fb", 0.58, edge="#111111")
    ax_b.set_xlim(-0.6, 23.6)
    ax_b.set_ylim(0, max(ys.max() * 1.45, 0.5))
    ax_b.set_ylabel("Renewable shed / MWh")
    hours_axis(ax_b)
    style_axes(ax_b, grid="y")
    stat(ax_b, "M3: %d fallback slots, %.1f MWh shed\nM4: %d slots, %.1f MWh shed"
         % (fallback["M3_no_ac_fb"], ys.sum(), fallback["M4_linked"],
            shed["M4_linked"][1].sum()), loc="upper left")
    panel_tag(ax_b, "b", "Execution fallback shedding")

    # ---- (c) cumulative batch completion ---------------------------------- #
    for mode in ("M3_no_ac_fb", "M4_linked"):
        tt, yy = cum[mode]
        ax_c.step(tt, yy, where="post", color=ACCENT[mode], lw=1.5,
                  linestyle=DASH if mode == "M3_no_ac_fb" else "-", zorder=3)
    ax_c.axhline(100, color=FAINT, lw=0.7, ls=(0, (3.5, 2.5)), zorder=2)
    ax_c.set_xlim(-0.6, 23.6)
    ax_c.set_ylim(-4, 108)
    ax_c.set_yticks([0, 25, 50, 75, 100])
    ax_c.set_ylabel("Completion / %")
    hours_axis(ax_c)
    style_axes(ax_c, grid="y")
    mode_legend(ax_c, ["M3_no_ac_fb", "M4_linked"], loc="lower right",
                bbox_to_anchor=(0.99, 0.03))
    panel_tag(ax_c, "c", "Cumulative batch completion")

    # ---- (d) completion by origin site ------------------------------------ #
    comp = {mode: base.site_completion(study, mode)
            for mode in ("M3_no_ac_fb", "M4_linked")}
    sites = sorted(comp["M4_linked"])
    width, gap = 0.26, 0.045
    for k, mode in enumerate(("M3_no_ac_fb", "M4_linked")):
        vals = []
        for site in sites:
            planned, executed = comp[mode].get(site, (0.0, 0.0))
            vals.append(100 * executed / planned if planned else 0.0)
        xs = np.arange(len(sites)) + (k - 0.5) * (width + gap)
        draw_bars(ax_d, xs, vals, mode, width, edge="#111111")
        for x, v in zip(xs, vals):
            ax_d.annotate("%.1f" % v, (x, v), xytext=(0, 5.5),
                          textcoords="offset points", ha="center", va="bottom",
                          fontsize=6.2, color=INK, zorder=8,
                          bbox=dict(boxstyle="square",
                                    facecolor="white", edgecolor="none", pad=0.08))
    ax_d.axhline(100, color=FAINT, lw=0.7, ls=(0, (3.5, 2.5)), zorder=2)
    ax_d.set_xticks(range(len(sites)))
    ax_d.set_xticklabels(["Site %d" % (s + 1) for s in sites])
    ax_d.set_ylim(0, 123)
    ax_d.set_yticks([0, 25, 50, 75, 100])
    ax_d.set_xlim(-0.62, len(sites) - 0.38)
    ax_d.set_ylabel("Completion / %")
    style_axes(ax_d, grid="y")
    mode_legend(ax_d, ["M3_no_ac_fb", "M4_linked"], loc="upper left",
                bbox_to_anchor=(0.0, 0.99), ncol=2, columnspacing=0.8)
    panel_tag(ax_d, "d", "Completion by origin site")
    return fig


# --------------------------------------------------------------------------- #
# figure 3: four-dimensional sensitivity
# --------------------------------------------------------------------------- #
def fig3_sensitivity():
    frame = base.exp2_frame()
    modes = ["M1_fixed_task", "M3_no_ac_fb", "M4_linked"]
    fig = plt.figure(figsize=(FIG_W, 5.7), layout="constrained")
    gs = fig.add_gridspec(2, 2)
    tighten(fig, w_pad=0.03, h_pad=0.04, wspace=0.12, hspace=0.16)
    ax_a = fig.add_subplot(gs[0, 0])
    ax_b = fig.add_subplot(gs[0, 1])
    ax_c = fig.add_subplot(gs[1, 0])
    ax_d = fig.add_subplot(gs[1, 1])

    # ---- (a) south-corridor capacity limit -------------------------------- #
    factors = [1.0, 0.9, 0.8, 0.7, 0.6]
    xs = np.arange(len(factors))
    for mode in modes:
        ys = np.array([base.fnum(frame[("branch", f)][mode]["curtailment_mwh"])
                       for f in factors])
        ax_a.plot(xs, ys, color=ACCENT[mode], lw=1.5, marker=MARKER[mode],
                  ms=3.8, zorder=3)
    ax_a.annotate("%.1f" % 49.9, (xs[-1], 49.9), xytext=(5, 4.5),
                  textcoords="offset points", fontsize=6.6,
                  color=ACCENT["M3_no_ac_fb"], ha="left")
    ax_a.annotate("%.1f" % 48.1, (xs[-1], 48.1), xytext=(5, -4.5),
                  textcoords="offset points", fontsize=6.6,
                  color=ACCENT["M1_fixed_task"], ha="left")
    ax_a.annotate("%.1f" % 26.5, (xs[-1], 26.5), xytext=(5, 0),
                  textcoords="offset points", fontsize=6.6,
                  color=ACCENT["M4_linked"], ha="left", va="center")
    ax_a.set_xticks(xs)
    ax_a.set_xticklabels(["%.1f" % f for f in factors])
    ax_a.set_xlim(-0.28, len(factors) - 0.28)
    ax_a.set_xlabel("Capacity factor")
    ax_a.set_ylabel("Curtailment / MWh")
    style_axes(ax_a, grid="y")
    mode_legend(ax_a, modes, loc="upper left", bbox_to_anchor=(0.0, 0.97))
    panel_tag(ax_a, "a", "South-corridor capacity limit")

    # ---- (b) carbon price ------------------------------------------------- #
    prices = [0.0, 50.0, 100.0, 150.0, 200.0, 300.0]
    xs = np.arange(len(prices))
    for mode in modes:
        ys = np.array([base.fnum(frame[("price", p)][mode]["emissions_t"])
                       for p in prices])
        ax_b.plot(xs, ys, color=ACCENT[mode], lw=1.5, marker=MARKER[mode],
                  ms=3.8, zorder=3)
    base_idx = prices.index(150.0)
    ax_b.axvline(base_idx, color=FAINT, lw=0.8, ls=(0, (3.5, 2.5)), zorder=2)
    lo, hi = 1100, 3450
    ax_b.set_ylim(lo, hi)
    ax_b.text(base_idx - 0.12, lo + 0.5 * (hi - lo), "base 150 CNY/t",
              fontsize=6.2, color=FAINT, ha="right", va="center", rotation=90)
    ax_b.set_xticks(xs)
    ax_b.set_xticklabels(["%.0f" % p for p in prices])
    ax_b.set_xlim(-0.3, len(prices) - 0.55)
    ax_b.set_xlabel("Carbon price / (CNY/t)")
    ax_b.set_ylabel("Emissions / tCO$_2$")
    ax_b.yaxis.set_major_formatter(FuncFormatter(thousands))
    style_axes(ax_b, grid="y")
    mode_legend(ax_b, modes, loc="upper right", bbox_to_anchor=(0.99, 0.99))
    panel_tag(ax_b, "b", "Carbon price")

    # ---- (c) delay x migratable share heatmap ----------------------------- #
    delays = [2, 4, 6, 8]
    shares = [0, 20, 50, 80, 100]
    grid = np.array([[base.fnum(frame[("delay", d, s)]["M4_linked"]["emissions_t"])
                      if ("delay", d, s) in frame else np.nan
                      for s in shares] for d in delays])
    im = ax_c.imshow(grid, cmap=CMAP_SEQ, aspect="auto", origin="upper",
                     interpolation="nearest")
    vmin, vmax = float(np.nanmin(grid)), float(np.nanmax(grid))
    for i in range(len(delays)):
        for j in range(len(shares)):
            val = grid[i, j]
            if not np.isfinite(val):
                continue
            frac = (val - vmin) / max(vmax - vmin, 1e-9)
            ax_c.text(j, i, "%.0f" % val, ha="center", va="center",
                      fontsize=6.8, color="white" if frac > 0.60 else INK)
    ax_c.set_xticks(range(len(shares)))
    ax_c.set_xticklabels(["%d%%" % s for s in shares])
    ax_c.set_yticks(range(len(delays)))
    ax_c.set_yticklabels(["%d h" % d for d in delays])
    ax_c.set_xlabel("Migratable share")
    ax_c.set_ylabel("Max delay")
    # hairline cell separators
    ax_c.set_xticks(np.arange(-0.5, len(shares), 1), minor=True)
    ax_c.set_yticks(np.arange(-0.5, len(delays), 1), minor=True)
    ax_c.grid(which="minor", color="white", linewidth=1.1, zorder=4)
    ax_c.tick_params(which="minor", length=0)
    for side in ("top", "right", "left", "bottom"):
        ax_c.spines[side].set_visible(True)
        ax_c.spines[side].set_color("#333333")
        ax_c.spines[side].set_linewidth(0.6)
    ax_c.tick_params(length=0)
    cbar = fig.colorbar(im, ax=ax_c, fraction=0.045, pad=0.02)
    cbar.set_label("Emissions / tCO$_2$", fontsize=7, color=INK)
    cbar.ax.tick_params(labelsize=6.5, width=0.6, length=2)
    cbar.outline.set_linewidth(0.5)
    cbar.outline.set_edgecolor("#333333")
    panel_tag(ax_c, "c", "Delay $\\times$ migratable share (M4)")

    # ---- (d) renewable penetration ---------------------------------------- #
    pens = [20, 40, 60, 80]
    xs = np.arange(len(pens))
    for mode in modes:
        ys = np.array([base.fnum(frame[("penetration", p)][mode]["curtailment_mwh"])
                       for p in pens])
        ax_d.plot(xs, ys, color=ACCENT[mode], lw=1.5, marker=MARKER[mode],
                  ms=3.8, zorder=3)
    ax_d.set_xticks(xs)
    ax_d.set_xticklabels(["%d" % p for p in pens])
    ax_d.set_xlim(-0.28, len(pens) - 0.3)
    ax_d.set_xlabel("Renewable penetration / %")
    ax_d.set_ylabel("Curtailment / MWh")
    style_axes(ax_d, grid="y")
    mode_legend(ax_d, modes, loc="upper left", bbox_to_anchor=(0.0, 0.99))
    panel_tag(ax_d, "d", "Renewable penetration")

    fig.supxlabel(
        "Note: the 0 h / 1 h zero-window is day-ahead infeasible under the frozen "
        "server-capacity template and is\n"
        "recorded as an explicit probe; the scan covers the feasible 2-8 h delay "
        "range.",
        fontsize=6.1, color=FAINT, ha="center", x=0.5, linespacing=1.45)
    return fig


# --------------------------------------------------------------------------- #
# figure 4: 50-day risk distributions and CVaR95
# --------------------------------------------------------------------------- #
def fig4_risk_distribution():
    modes = ["M1_fixed_task", "M2_no_carbon", "M4_linked", "M5_risk_aware"]
    specs = [("a", "emissions_t", "Emissions / tCO$_2$", "Emissions"),
             ("b", "total_cost_cny", "Total cost / 10k CNY", "Cost"),
             ("c", "curtailment_mwh", "Curtailment / MWh", "Curtailment")]
    fig = plt.figure(figsize=(FIG_W, 3.05), layout="constrained")
    gs = fig.add_gridspec(1, 3)
    tighten(fig, w_pad=0.03, h_pad=0.04, wspace=0.12)
    axes = [fig.add_subplot(gs[0, i]) for i in range(3)]
    rng = np.random.default_rng(20261210)

    for ax, (letter, metric, ylabel, title) in zip(axes, specs):
        raw = base.exp3_values(metric)
        scale = 1e4 if metric == "total_cost_cny" else 1.0
        values = [np.asarray(raw[m], dtype=float) / scale for m in modes]
        lo = min(float(v.min()) for v in values)
        hi = max(float(v.max()) for v in values)
        span = hi - lo
        bottom = 0.0 if lo < 0.15 * hi else lo - 0.10 * span
        ax.set_ylim(bottom, hi + 0.22 * span)

        bp = ax.boxplot(values, widths=0.46, patch_artist=True, showfliers=True,
                        medianprops=dict(color=INK, lw=1.0),
                        whiskerprops=dict(color="#4A4A4A", lw=0.7),
                        capprops=dict(color="#4A4A4A", lw=0.7),
                        boxprops=dict(lw=0.8),
                        flierprops=dict(marker="o", ms=2.0, mfc="none",
                                        mec=FAINT, mew=0.5, alpha=0.85))
        for patch, mode in zip(bp["boxes"], modes):
            patch.set_facecolor(FILLS[mode])
            patch.set_edgecolor(ACCENT[mode])
            patch.set_linewidth(0.9)
        for k, (mode, vals) in enumerate(zip(modes, values), start=1):
            jitter = rng.uniform(-0.14, 0.14, size=vals.size)
            ax.scatter(np.full(vals.size, k) + jitter, vals, s=3.0,
                       color=ACCENT[mode], alpha=0.55, linewidths=0, zorder=2)
            cvar = base.cvar95(vals)
            ax.scatter([k], [cvar], marker="D", s=15, color=INK, zorder=6,
                       linewidths=0)
            ax.annotate("%.1f" % cvar if metric == "total_cost_cny" else "%.0f" % cvar,
                        (k, cvar), xytext=(0, 3.2), textcoords="offset points",
                        ha="center", va="bottom", fontsize=6.2, color=INK,
                        zorder=7)
        ax.set_xlim(0.5, len(modes) + 0.5)
        ax.set_xticks(range(1, len(modes) + 1))
        ax.set_xticklabels([mlabel(m) for m in modes], fontsize=7.2)
        ax.set_ylabel(ylabel)
        style_axes(ax, grid="y")
        panel_tag(ax, letter, title)
        ax.yaxis.set_major_formatter(FuncFormatter(
            (lambda v, _p: "%.1f" % v) if metric == "total_cost_cny"
            else thousands))

    fig.supxlabel(
        "Boxes: IQR and median; whiskers 1.5x IQR; dots: individual days "
        "(n = 50); diamonds: CVaR95 (mean of the worst 5%).",
        fontsize=6.1, color=FAINT, ha="center", x=0.5)
    return fig


# --------------------------------------------------------------------------- #
# figure 5: IEEE 39-bus base/stress scalability (dumbbell panels)
# --------------------------------------------------------------------------- #
def fig5_ieee39():
    modes = ["M1_fixed_task", "M3_no_ac_fb", "M4_linked"]
    cases = [("base", "Regular day"), ("stress", "Congested day")]
    rows = {(ck, m): base.mode_rows(base.EXP4 / ck)[m]
            for ck, _ in cases for m in modes}

    panels = [
        ("a", "curtailment_mwh", "Curtailment / MWh", 1.0, True,
         lambda v: compact_value(v)),
        ("b", "emissions_t", "Emissions / tCO$_2$", 1.0, False,
         lambda v: "%.1fk" % (v / 1000.0)),
        ("c", "batch_completion_rate", "Batch completion / %", 100.0, False,
         lambda v: "%.1f" % v),
        ("d", "runtime_s", "Solve time / s", 1.0, True,
         lambda v: compact_value(v)),
    ]

    fig = plt.figure(figsize=(FIG_W, 3.95), layout="constrained")
    gs = fig.add_gridspec(2, 2)
    tighten(fig, w_pad=0.04, h_pad=0.04, wspace=0.16, hspace=0.14)
    axes = [fig.add_subplot(gs[i // 2, i % 2]) for i in range(4)]

    for ax, (letter, metric, ylabel, scale, log, fmt) in zip(axes, panels):
        base_vals = [base.fnum(rows[("base", m)][metric]) * scale for m in modes]
        stress_vals = [base.fnum(rows[("stress", m)][metric]) * scale for m in modes]
        ys = np.arange(len(modes))[::-1]          # M1 on top

        for y, mode, v0, v1 in zip(ys, modes, base_vals, stress_vals):
            ax.plot([v0, v1], [y, y], color=ACCENT[mode], lw=1.6, alpha=0.85,
                    zorder=3, solid_capstyle="round")
            ax.plot([v0], [y], marker="o", ms=4.6, mfc="white",
                    mec=ACCENT[mode], mew=1.1, zorder=4, linestyle="none")
            ax.plot([v1], [y], marker="o", ms=4.6, mfc=ACCENT[mode],
                    mec=ACCENT[mode], mew=0, zorder=4, linestyle="none")
            ax.annotate(fmt(v0), (v0, y), xytext=(0, 5.5),
                        textcoords="offset points", ha="center", va="bottom",
                        fontsize=6.3, color=MUTED)
            ax.annotate(fmt(v1), (v1, y), xytext=(0, -6.5),
                        textcoords="offset points", ha="center", va="top",
                        fontsize=6.3, color=ACCENT[mode])

        ax.set_yticks(ys)
        ax.set_yticklabels([mlabel(m) for m in modes], fontsize=7.4)
        ax.set_ylim(-0.62, len(modes) - 0.28)
        ax.set_ylabel(ylabel)
        lo = min(min(base_vals), min(stress_vals))
        hi = max(max(base_vals), max(stress_vals))
        if log:
            ax.set_xscale("log")
            ax.set_xlim(lo * 0.55, hi * 2.4)
            ax.xaxis.set_major_locator(LogLocator(base=10, numticks=6))
            ax.xaxis.set_minor_formatter(NullFormatter())
        else:
            pad = (hi - lo) * 0.26 + abs(hi) * 0.02
            ax.set_xlim(lo - pad, hi + pad)
        ax.grid(True, axis="x", color=GRID, linewidth=0.6, zorder=0)
        ax.set_axisbelow(True)
        for side in ("top", "right", "left"):
            ax.spines[side].set_visible(False)
        ax.spines["bottom"].set_color("#333333")
        ax.spines["bottom"].set_linewidth(0.6)
        ax.tick_params(axis="y", length=0)
        panel_tag(ax, letter, {"curtailment_mwh": "Curtailment",
                               "emissions_t": "Emissions",
                               "batch_completion_rate": "Batch completion",
                               "runtime_s": "Solve time"}[metric])

    handles = [
        Line2D([0], [0], marker="o", ms=4.6, mfc="white", mec="#4A4A4A",
               mew=1.1, color="none", label="Regular day (BASE)"),
        Line2D([0], [0], marker="o", ms=4.6, mfc="#4A4A4A", mec="none",
               color="none", label="Congested day (STRESS)"),
    ]
    kw = dict(handles=handles, ncol=2, fontsize=6.9, handlelength=0.8,
              columnspacing=1.6)
    if MPL_OUTSIDE_LEGEND:
        fig.legend(loc="outside upper center", **kw)
    else:  # pragma: no cover - old matplotlib
        fig.legend(loc="lower center", bbox_to_anchor=(0.5, -0.03), **kw)
    return fig


# --------------------------------------------------------------------------- #
# QA / build
# --------------------------------------------------------------------------- #
BUILDERS = [("fig1_ieee14_regular", fig1_regular_day),
            ("fig2_ieee14_congested", fig2_congested_day),
            ("fig3_sensitivity", fig3_sensitivity),
            ("fig4_risk_50d", fig4_risk_distribution),
            ("fig5_ieee39", fig5_ieee39)]


def backup_legacy():
    LEGACY_DIR.mkdir(parents=True, exist_ok=True)
    moved = []
    for name, _ in BUILDERS:
        for suffix in (".png", ".pdf"):
            src = FIG_DIR / (name + suffix)
            dst = LEGACY_DIR / (name + suffix)
            if src.exists() and not dst.exists():
                shutil.copy2(src, dst)
                moved.append(dst.name)
    return moved


def build(verify=False):
    set_style()
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    moved = backup_legacy()
    if moved:
        print("[backup] %d previous file(s) -> %s" % (len(moved), LEGACY_DIR))

    report_path = FIG_DIR / "qa_report.json"
    tables_section = {}
    if report_path.exists():
        try:
            tables_section = json.loads(
                report_path.read_text(encoding="utf-8")).get("tables", {})
        except json.JSONDecodeError:
            tables_section = {}

    figures = []
    for name, builder in BUILDERS:
        fig = builder()
        info = base._qa_figure(fig)
        png, pdf = save(fig, name)
        info.update({"name": name, "png": str(png), "pdf": str(pdf),
                     "png_bytes": png.stat().st_size,
                     "pdf_bytes": pdf.stat().st_size})
        info["ok"] = bool(info["png_bytes"] > 20000 and info["pdf_bytes"] > 10000
                          and not info["n_text_overlaps"]
                          and not info["n_text_outside"]
                          and info["n_cjk_texts"] == 0)
        figures.append(info)
        plt.close(fig)
        print("[fig] %-26s png=%5dKB pdf=%3dKB texts=%3d overlaps=%d outside=%d cjk=%d ok=%s"
              % (name, info["png_bytes"] // 1024, info["pdf_bytes"] // 1024,
                 info["n_texts"], info["n_text_overlaps"], info["n_text_outside"],
                 info["n_cjk_texts"], info["ok"]))

    report = {"lang": "en", "figures": figures, "tables": tables_section,
              "style": {"canvas_cm": round(FIG_W * 2.54, 1), "font": FONT,
                        "dpi": 600,
                        "palette": "pastel fill + same-hue accent "
                                   "(SCI 科研配色 reference sheets)",
                        "generator": "v70_lcc_v4/plot_paper_figs_pro.py"}}
    report["ok"] = bool(all(f["ok"] for f in figures)
                        and tables_section.get("ok", True))
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                           encoding="utf-8")
    print("[qa] qa_report.json written | ok=%s" % report["ok"])
    if verify and not report["ok"]:
        return 1
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Redraw the five English paper figures")
    parser.add_argument("--verify", action="store_true",
                        help="exit 1 when the figure QA finds issues")
    args = parser.parse_args(argv)
    return build(verify=args.verify)


if __name__ == "__main__":
    raise SystemExit(main())
