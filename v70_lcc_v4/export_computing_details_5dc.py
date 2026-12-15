# -*- coding: utf-8 -*-
"""Five-data-centre (5-DC) computing-detail export for the IEEE 14-bus study.

This is the 5-DC counterpart of :mod:`v70_lcc_v4.export_computing_details`.  It
reads ONLY the frozen artefacts under
``results/paper_5dc/exp1_5dc/{base,stress}`` (no model re-run, no change to the
physical core) and writes:

``results/paper_5dc/computing_details/``
    SUMMARY_FOR_WRITING_5DC.md      condensed tables + key events + captions
    cost_breakdown_5dc.csv/.md      M0-M4 cost decomposition (base / stress)
    migration_matrix_5dc.csv        full 5x5 origin x execution matrix (MWh)
    migration_and_servers_5dc.md    matrix, task delay and server statistics
    servers_5dc.csv                 per-site mean / peak active servers, server-h
    storage_windows_5dc.csv         per-site battery / ice charging windows
    nodal_ci_extremes_5dc.csv       14-bus min / max / peak-valley per mode
    carbon_responsibility_5dc.csv   per-site carbon responsibility distribution
    hourly_dc_profile_base_5dc.csv  per-site hourly profile (base, M1 vs M4)
    field_provenance_5dc.csv        landed / derived / not-landed field status
    qa_details.json                 figure QA + data-identity validation record

``results/paper_5dc/figures_en/``
    fig6_5dc_spatiotemporal_dispatch.pdf/.png
    fig7_5dc_nodal_carbon_migration.pdf/.png

Site order follows the frozen configuration:
DC-NW (bus 3), DC-N (bus 4), DC-C (bus 9), DC-S (bus 13), DC-E (bus 14).

Definitions
-----------
* ``site net purchase``          landed ``dispatch.csv`` ``site_X_net_mw``
* ``attributed green energy``    ``slots.green_matching * site net purchase``
  (an exact system-total allocation: it reproduces ``metrics.dc_green_energy_mwh``)
* ``attributed wind / PV``       attributed green energy split by the system
  wind / PV production mix of the slot
* ``migration matrix``           ``task_schedule.csv`` joined to
  ``tasks.csv.origin_site``; the diagonal is the energy executed at the origin
  site (no migration), off-diagonal entries are cross-site migration (MWh)
* ``server-h``                   sum over slots of the online-server count
  (``dt = 1 h``); it equals ``metrics.da_capacity_total_server_h``
* ``DC carbon responsibility``   ``nodal_ci.csv`` at the site bus x net purchase;
  it reproduces ``slots.dc_carbon_t`` to machine precision

Usage
-----
    python -m v70_lcc_v4.export_computing_details_5dc            # write everything
    python -m v70_lcc_v4.export_computing_details_5dc --verify   # exit 1 on QA failure
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap, PowerNorm, TwoSlopeNorm, to_rgba  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import FancyArrowPatch, Patch  # noqa: E402
from matplotlib.path import Path as MPath  # noqa: E402
from matplotlib.ticker import MaxNLocator  # noqa: E402

from v70_lcc_v4 import plot_paper_figs as base  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
EXP_ROOT = ROOT / "results" / "paper_5dc" / "exp1_5dc"
OUT = ROOT / "results" / "paper_5dc" / "computing_details"
FIG_DIR = ROOT / "results" / "paper_5dc" / "figures_en"

CASES = ("base", "stress")
MODES = ("M0_benchmark", "M1_fixed_task", "M2_no_carbon", "M3_no_ac_fb", "M4_linked")
MAIN_MODES = ("M1_fixed_task", "M3_no_ac_fb", "M4_linked")
MODE_LABEL = {
    "M0_benchmark": "M0 benchmark",
    "M1_fixed_task": "M1 fixed-task",
    "M2_no_carbon": "M2 no-carbon",
    "M3_no_ac_fb": "M3 no-AC-feedback",
    "M4_linked": "M4 linked (proposed)",
}
MODE_SHORT = {
    "M0_benchmark": "M0",
    "M1_fixed_task": "M1",
    "M2_no_carbon": "M2",
    "M3_no_ac_fb": "M3",
    "M4_linked": "M4",
}
FIG6_NAME = "fig6_5dc_spatiotemporal_dispatch"
FIG7_NAME = "fig7_5dc_nodal_carbon_migration"
FIG_DPI = 300
NOT_LANDED = "not_landed"

# --------------------------------------------------------------------------- #
# figure style: the SAME visual language as the 5-DC fig1/fig2/fig5 set
# (``v70_lcc_v4/plot_paper_figs.py``: sans-serif, tab10 mode colours, 300 dpi).
# No Times / serif and no ``plot_paper_figs_pro`` palette is used here.
# --------------------------------------------------------------------------- #
FIG_W = 17.5 / 2.54          # 17.5 cm text width, same outer width as the 3-DC set
COLOR = base.COLOR
M1_COLOR = COLOR["M1_fixed_task"]          # #1f77b4 (M1 blue)
M2_COLOR = COLOR["M2_no_carbon"]           # #ff7f0e
M3_COLOR = COLOR["M3_no_ac_fb"]            # #2ca02c
M4_COLOR = COLOR["M4_linked"]              # #d62728 (M4 red)
M5_COLOR = COLOR["M5_risk_aware"]          # #9467bd
M0_COLOR = COLOR["M0_benchmark"]           # #6c757d
DASH = "--"

# derived-element palette: every non-mode fill is one of the tab10 colours above
WIND_FILL, WIND_INK = M1_COLOR, M1_COLOR
PV_FILL, PV_INK = M2_COLOR, M2_COLOR
NET_INK = M4_COLOR
BATT_FILL, BATT_INK = M3_COLOR, M3_COLOR
ICE_FILL, ICE_INK = M5_COLOR, M5_COLOR
M1_BATCH_INK, M1_SRV_INK = M1_COLOR, M1_COLOR
M4_BATCH_INK, M4_SRV_INK = M4_COLOR, M4_COLOR
PUE_INK = M0_COLOR
STAT_INK = "#333333"

CMAP_NODAL = LinearSegmentedColormap.from_list(
    "nodal_div", [(0.0, M1_COLOR), (0.50, "#F7F7F7"), (1.0, M4_COLOR)])
CMAP_CARBON = LinearSegmentedColormap.from_list("carbon_seq", ["#F7F7F7", M4_COLOR])


def set_style():
    """Reuse the 5-DC figure-module style; fall back to the same rcParams.

    ``plot_paper_figs`` applies its style at import time (it has no
    ``set_style`` function); the 5-DC figure module wraps that exact vocabulary
    into ``plot_paper_figs_5dc.set_style``.  Reusing it keeps fig6/fig7
    bit-identical in style to fig1/fig2/fig5.  The explicit dict below is only
    the fallback when that module is unavailable.
    """
    base.LANG = "en"
    try:
        from v70_lcc_v4 import plot_paper_figs_5dc as figs_5dc
    except Exception:  # pragma: no cover - defensive fallback
        figs_5dc = None
    if figs_5dc is not None and hasattr(figs_5dc, "set_style"):
        figs_5dc.set_style()
        return
    plt.rcParams.update({
        "font.family": "sans-serif",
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


def _tighten(fig, w_pad=0.02, h_pad=0.03, wspace=0.04, hspace=0.07):
    engine = getattr(fig, "get_layout_engine", lambda: None)()
    if engine is not None and hasattr(engine, "set"):
        engine.set(w_pad=w_pad, h_pad=h_pad, wspace=wspace, hspace=hspace)
        return
    try:  # pragma: no cover - only for old matplotlib
        fig.set_constrained_layout_pads(w_pad=w_pad, h_pad=h_pad,
                                        wspace=wspace, hspace=hspace)
    except Exception:
        pass


def _panel_title(ax, letter, title):
    ax.set_title("(%s) %s" % (letter, title), fontsize=10)


def _stat(ax, text, loc="upper left", fontsize=7.2, **kwargs):
    xy = {"upper left": (0.015, 0.97), "upper right": (0.985, 0.97),
          "lower left": (0.015, 0.04), "lower right": (0.985, 0.04)}[loc]
    ha = "left" if "left" in loc else "right"
    va = "top" if "upper" in loc else "bottom"
    opts = dict(fontsize=fontsize, color=STAT_INK, ha=ha, va=va,
                transform=ax.transAxes, linespacing=1.25)
    opts.update(kwargs)
    return ax.text(xy[0], xy[1], text, **opts)


# --------------------------------------------------------------------------- #
# frozen input access
# --------------------------------------------------------------------------- #
def case_dir(case: str, *parts: str) -> Path:
    return EXP_ROOT.joinpath(case, *parts)


def load_config(case: str) -> dict:
    return json.loads(case_dir(case, "config_used.json").read_text(encoding="utf-8"))


def json_metrics(case: str, mode: str) -> dict:
    d = case_dir(case, "benchmark") if mode == "M0_benchmark" else case_dir(case, mode)
    path = d / "metrics.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def load_case(case: str):
    """All frozen tables for one case (base / stress)."""
    cfg = load_config(case)
    sites = cfg["sites"]
    out = {
        "config": cfg,
        "sites": sites,
        "site_names": [s["name"] for s in sites],
        "site_buses": [int(s["bus"]) for s in sites],
        "n_sites": len(sites),
        "n_slots": int(cfg.get("time", {}).get("slots", 24)),
        "modes": {},
    }
    for mode in MODES:
        d = case_dir(case, "benchmark" if mode == "M0_benchmark" else mode)
        if not d.exists():
            continue

        def _csv(name, _d=d):
            path = _d / name
            return pd.read_csv(path) if path.exists() else pd.DataFrame()

        out["modes"][mode] = {
            "config": cfg,
            "slots": _csv("slots.csv"),
            "dispatch": _csv("dispatch.csv"),
            "tasks": _csv("tasks.csv"),
            "schedule": _csv("task_schedule.csv"),
            "nodal": _csv("nodal_ci.csv"),
            "metrics": json_metrics(case, mode),
        }
    out["summary"] = pd.read_csv(case_dir(case, "summary.csv"))
    out["scenario"] = json.loads(
        case_dir(case, "scenario_metadata.json").read_text(encoding="utf-8"))
    return out


# --------------------------------------------------------------------------- #
# shared derivations (definitional identities, validated in run_validation)
# --------------------------------------------------------------------------- #
def _n_slots(rec) -> int:
    return int(len(rec["slots"])) if not rec["slots"].empty else 24


def site_net_matrix(rec, n_sites: int) -> np.ndarray:
    return np.column_stack([rec["dispatch"]["site_%d_net_mw" % (s + 1)]
                            .to_numpy(dtype=float) for s in range(n_sites)])


def server_matrix(rec, n_sites: int) -> np.ndarray:
    return np.column_stack([rec["dispatch"]["site_%d_servers" % (s + 1)]
                            .to_numpy(dtype=float) for s in range(n_sites)])


def charge_matrix(rec, kind: str, n_sites: int) -> np.ndarray:
    col = "batt_ch_mw" if kind == "battery" else "ice_ch_mw"
    return np.column_stack([rec["dispatch"]["site_%d_%s" % (s + 1, col)]
                            .to_numpy(dtype=float) for s in range(n_sites)])


def batch_by_site_slot(rec, n_sites: int, n_slots: int) -> np.ndarray:
    grid = np.zeros((n_sites, n_slots))
    if rec["schedule"].empty:
        return grid
    grp = rec["schedule"].groupby(["site", "slot"])["executed_mwh"].sum()
    for (site, slot), val in grp.items():
        grid[int(site), int(slot)] = float(val)
    return grid


def migration_matrix(rec, n_sites: int) -> np.ndarray:
    """Full origin x execution matrix of batch energy (MWh); diagonal = local."""
    tasks, sched = rec["tasks"], rec["schedule"]
    mat = np.zeros((n_sites, n_sites))
    if tasks.empty or sched.empty:
        return mat
    origin = tasks.set_index("task_id")["origin_site"]
    df = sched.copy()
    df["origin"] = df["task_id"].map(origin)
    df = df[df["origin"].notna()]
    for (o, t), g in df.groupby(["origin", "site"]):
        mat[int(o), int(t)] += float(g["executed_mwh"].sum())
    return mat


def migration_io_by_slot(rec, n_sites: int, n_slots: int):
    inbound = np.zeros((n_sites, n_slots))
    outbound = np.zeros((n_sites, n_slots))
    sched, tasks = rec["schedule"], rec["tasks"]
    if sched.empty or tasks.empty:
        return inbound, outbound
    origin = tasks.set_index("task_id")["origin_site"]
    df = sched.copy()
    df["origin"] = df["task_id"].map(origin)
    df = df[df["origin"].notna()]
    for _, row in df.iterrows():
        site, org, slot = int(row["site"]), int(row["origin"]), int(row["slot"])
        val = float(row["executed_mwh"])
        if site != org:
            inbound[site, slot] += val
            outbound[org, slot] += val
    return inbound, outbound


def nodal_ci_at_bus(rec, bus: int, n_slots: int = 24) -> np.ndarray:
    sub = rec["nodal"].query("bus == @bus").sort_values("slot")
    return sub["nodal_ci_t_per_mwh"].to_numpy(dtype=float)[:n_slots]


def nodal_grid(rec) -> np.ndarray:
    """(n_bus, n_slots) nodal carbon intensity grid."""
    nodal = rec["nodal"]
    n_slots = int(nodal["slot"].max()) + 1
    n_bus = int(nodal["bus"].max())
    piv = nodal.pivot(index="bus", columns="slot", values="nodal_ci_t_per_mwh")
    return piv.reindex(index=range(1, n_bus + 1),
                       columns=range(n_slots)).to_numpy(dtype=float)


def per_site_carbon(rec, site_buses) -> np.ndarray:
    """(n_slots, n_sites) carbon responsibility = nodal CI x net purchase."""
    n = len(site_buses)
    net = site_net_matrix(rec, n)
    n_slots = net.shape[0]
    ci = np.column_stack([nodal_ci_at_bus(rec, b, n_slots) for b in site_buses])
    return net * ci


def per_site_green(rec, n_sites: int) -> np.ndarray:
    """Attributed green energy = system green-matching rate x site net purchase."""
    gm = rec["slots"]["green_matching"].to_numpy(dtype=float)
    return site_net_matrix(rec, n_sites) * gm[:, None]


def attributed_renewables(rec, n_sites: int):
    """Split attributed green energy into wind / PV by the system production mix."""
    cfg = rec["config"]
    disp = rec["dispatch"]
    wind_cols = ["ren_%d_mw" % (i + 1) for i, r in enumerate(cfg["renewables"])
                 if r["kind"] == "wind"]
    pv_cols = ["ren_%d_mw" % (i + 1) for i, r in enumerate(cfg["renewables"])
               if r["kind"] == "pv"]
    wind_cols = [c for c in wind_cols if c in disp.columns]
    pv_cols = [c for c in pv_cols if c in disp.columns]
    wind = disp[wind_cols].sum(axis=1).to_numpy(dtype=float)
    pv = disp[pv_cols].sum(axis=1).to_numpy(dtype=float)
    denom = wind + pv
    share = np.divide(wind, denom, out=np.zeros_like(wind), where=denom > 1e-12)
    green = per_site_green(rec, n_sites)
    return green * share[:, None], green * (1.0 - share)[:, None]


def task_timing(rec) -> pd.DataFrame:
    """Turnaround (finish - arrival) and lateness (finish - deadline) in hours."""
    tasks, sched = rec["tasks"], rec["schedule"]
    if tasks.empty or sched.empty:
        return pd.DataFrame(columns=["task_id", "origin_site", "arrival", "deadline",
                                     "finish_slot", "turnaround_h", "lateness_h"])
    finish = sched.groupby("task_id")["slot"].max()
    rows = []
    for _, task in tasks.iterrows():
        tid = task["task_id"]
        if tid not in finish:
            continue
        f = int(finish[tid])
        rows.append({"task_id": tid, "origin_site": int(task["origin_site"]),
                     "arrival": int(task["arrival"]), "deadline": int(task["deadline"]),
                     "finish_slot": f, "turnaround_h": f - int(task["arrival"]),
                     "lateness_h": max(0, f - int(task["deadline"]))})
    return pd.DataFrame(rows)


def slot_mask_ranges(mask) -> str:
    """Compress a boolean slot mask into a compact 'h02-h04, h21' string."""
    slots = np.flatnonzero(np.asarray(mask, dtype=bool))
    if slots.size == 0:
        return "-"
    runs = []
    start = prev = int(slots[0])
    for s in slots[1:]:
        s = int(s)
        if s == prev + 1:
            prev = s
        else:
            runs.append((start, prev))
            start = prev = s
    runs.append((start, prev))
    parts = []
    for a, b in runs:
        parts.append("h%02d" % a if a == b else "h%02d-h%02d" % (a, b))
    return ", ".join(parts)


def ci_percentile(ci: np.ndarray, mask) -> float:
    """Average percentile of the charging-hour nodal intensity within the day."""
    values = np.asarray(ci, dtype=float)
    mask = np.asarray(mask, dtype=bool)
    if not mask.any():
        return float("nan")
    return float(100.0 * np.mean([(values <= v).mean() for v in values[mask]]))


def _pct(a, b) -> str:
    if abs(float(b)) <= 1e-12:
        return "-"
    return "%+.1f%%" % (100.0 * (float(a) / float(b) - 1.0))


def md_table(header, rows) -> str:
    lines = ["| " + " | ".join(str(h) for h in header) + " |",
             "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# 1. cost decomposition
# --------------------------------------------------------------------------- #
def export_cost_breakdown(cases_data):
    rows = []
    for case in CASES:
        summary = cases_data[case]["summary"]
        for _, r in summary.iterrows():
            mode = r["mode"]
            if mode not in MODES:
                continue
            m = json_metrics(case, mode)
            gen = float(r["generation_cost_cny"])
            srv = float(r["server_cost_cny"])
            sto = float(r["storage_cost_cny"])
            mig = float(r["migration_cost_cny"])
            sla = float(r["sla_penalty_cny"])
            carbon = float(m.get("carbon_price_cost_cny") or 0.0)
            carbon_dc = float(m.get("carbon_price_dc_cost_cny") or 0.0)
            carbon_sys = float(m.get("carbon_price_system_cost_cny") or 0.0)
            landed = float(r["total_cost_cny"])
            landed_sla = float(r["total_cost_incl_sla_cny"])
            grand = landed_sla + carbon
            rows.append({
                "case": case, "mode": mode, "mode_label": MODE_LABEL[mode],
                "generation_cost_cny": gen, "server_cost_cny": srv,
                "storage_cost_cny": sto, "migration_cost_cny": mig,
                "landed_subtotal_cny": landed,
                "carbon_price_cost_cny": carbon,
                "carbon_price_dc_share_cny": carbon_dc,
                "carbon_price_system_share_cny": carbon_sys,
                "sla_penalty_cny": sla,
                "total_incl_sla_cny": landed_sla,
                "grand_total_incl_carbon_cny": grand,
                "share_generation_pct": 100.0 * gen / grand if grand else 0.0,
                "share_server_pct": 100.0 * srv / grand if grand else 0.0,
                "share_storage_pct": 100.0 * sto / grand if grand else 0.0,
                "share_migration_pct": 100.0 * mig / grand if grand else 0.0,
                "share_carbon_pct": 100.0 * carbon / grand if grand else 0.0,
                "share_sla_pct": 100.0 * sla / grand if grand else 0.0,
                "cost_per_dc_mwh_cny": landed / float(r["dc_energy_mwh"])
                if float(r["dc_energy_mwh"]) else 0.0,
                "curtailment_mwh": float(r["curtailment_mwh"]),
                "emissions_t": float(r["emissions_t"]),
                "dc_carbon_responsibility_t": float(r["dc_carbon_responsibility_t"]),
                "dc_green_matching_rate": float(r["dc_green_matching_rate"]),
                "batch_executed_mwh": float(r["batch_executed_mwh"]),
                "batch_completion_rate": float(r["batch_completion_rate"]),
                "tasks_on_time": int(r["tasks_on_time"]),
                "tasks_total": int(r["tasks_total"]),
                "runtime_s": float(r["runtime_s"]),
            })
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "cost_breakdown_5dc.csv", index=False, encoding="utf-8-sig")

    lines = ["# Cost breakdown of M0-M4 (5-DC base and stress cases)\n",
             "All cost items are the frozen `summary.csv` / `metrics.json` values. "
             "`landed_subtotal_cny` is the reported objective cost basis "
             "(generation + server + storage + migration); the carbon-price term is a "
             "derived accounting term (the model prices emissions ex ante rather than "
             "adding the price bill to the dispatch cost). `grand_total_incl_carbon_cny` "
             "= landed cost (with SLA) + carbon-price term and is labelled **derived**.\n"]
    for case in CASES:
        sub = df[df["case"] == case]
        if sub.empty:
            continue
        modes = [m for m in MODES if m in set(sub["mode"])]
        lines.append("## %s case\n" % case.capitalize())
        lines.append(md_table(
            ["Item"] + [MODE_LABEL[m] for m in modes],
            [[label] + [fmt % sub.loc[sub["mode"] == m, key].iloc[0] for m in modes]
             for key, label, fmt in (
                 ("generation_cost_cny", "Generation cost (CNY)", "%.0f"),
                 ("server_cost_cny", "Server cost (CNY)", "%.0f"),
                 ("storage_cost_cny", "Storage / cooling cost (CNY)", "%.1f"),
                 ("migration_cost_cny", "Migration overhead (CNY)", "%.1f"),
                 ("landed_subtotal_cny", "Landed subtotal (CNY)", "%.0f"),
                 ("carbon_price_cost_cny", "Carbon-price term, derived (CNY)", "%.0f"),
                 ("sla_penalty_cny", "SLA penalty (CNY)", "%.1f"),
                 ("grand_total_incl_carbon_cny", "Derived grand total (CNY)", "%.0f"),
                 ("share_generation_pct", "Generation share (%)", "%.1f"),
                 ("share_server_pct", "Server share (%)", "%.1f"),
                 ("share_storage_pct", "Storage share (%)", "%.2f"),
                 ("share_migration_pct", "Migration share (%)", "%.2f"),
                 ("share_carbon_pct", "Carbon-price share (%)", "%.1f"),
                 ("cost_per_dc_mwh_cny", "Cost per DC MWh (CNY/MWh)", "%.1f"))]))
        lines.append("")
    lines.append("Reading notes\n")
    lines.append("- M0 is the fixed-load benchmark: no storage dispatch, no migration and no "
                 "carbon price, so those columns are exactly zero.\n")
    lines.append("- The stress case runs M1 / M3 / M4 only (no M0 / M2), matching the 3-DC "
                 "stress study.\n")
    lines.append("- In the base case migration overhead stays below 0.3 % of the landed cost; "
                 "in the stress case it is ~0.06 % of the landed M4 cost.\n")
    (OUT / "cost_breakdown_5dc.md").write_text("\n".join(lines), encoding="utf-8")
    return df


# --------------------------------------------------------------------------- #
# 2. migration matrix + servers
# --------------------------------------------------------------------------- #
def export_migration_and_servers(cases_data):
    matrix_rows, server_rows, summary_rows = [], [], []
    detail = {}
    for case in CASES:
        data = cases_data[case]
        n, names = data["n_sites"], data["site_names"]
        buses = data["site_buses"]
        m1_servers = server_matrix(data["modes"]["M1_fixed_task"], n)
        for mode in ("M1_fixed_task", "M3_no_ac_fb", "M4_linked"):
            if mode not in data["modes"]:
                continue
            rec = data["modes"][mode]
            n_slots = _n_slots(rec)
            flow = migration_matrix(rec, n)
            intra = np.diag(flow).copy()
            off = flow.copy()
            np.fill_diagonal(off, 0.0)
            tasks = rec["tasks"]
            batch_total = float(tasks["energy_mwh"].sum()) if not tasks.empty else 0.0
            executed = float(tasks["executed_mwh"].sum()) if not tasks.empty else 0.0
            migrated = float(off.sum())
            migrated_tasks = int(tasks["migrated"].astype(bool).sum()) if "migrated" in tasks else 0
            m = json_metrics(case, mode)
            timing = task_timing(rec)
            servers = server_matrix(rec, n)
            inbound, outbound = migration_io_by_slot(rec, n, n_slots)
            by_origin = (tasks.groupby("origin_site")["executed_mwh"].sum()
                         if not tasks.empty else pd.Series(dtype=float))
            row = {
                "case": case, "mode": mode, "mode_label": MODE_LABEL[mode],
                "batch_mwh": batch_total, "batch_executed_mwh": executed,
                "migrated_mwh": migrated,
                "migrated_share_pct": 100.0 * migrated / batch_total if batch_total else 0.0,
                "migrated_tasks": migrated_tasks, "tasks_total": int(len(tasks)),
                "migration_overhead_mwh": float(m.get("migration_overhead_mwh", 0.0)),
                "migration_cost_cny": float(m.get("migration_cost_cny", 0.0)),
                "tasks_on_time": int(m.get("tasks_on_time", 0)),
                "turnaround_mean_h": float(timing["turnaround_h"].mean()) if len(timing) else 0.0,
                "turnaround_max_h": float(timing["turnaround_h"].max()) if len(timing) else 0.0,
                "lateness_max_h": float(timing["lateness_h"].max()) if len(timing) else 0.0,
                "server_h_system": float(servers.sum()),
                "servers_mean_system": float(servers.mean()),
                "servers_peak_system": float(servers.sum(axis=1).max()),
                "max_hourly_migration_mwh": float(np.abs(inbound - outbound).sum(axis=0).max()),
            }
            for i in range(n):
                for j in range(n):
                    matrix_rows.append({
                        "case": case, "mode": mode,
                        "origin_site": names[i], "origin_bus": buses[i],
                        "target_site": names[j], "target_bus": buses[j],
                        "energy_mwh": float(flow[i, j]),
                        "is_intra_site": bool(i == j),
                    })
                server_rows.append({
                    "case": case, "mode": mode, "site": names[i], "bus": buses[i],
                    "mean_servers": float(servers[:, i].mean()),
                    "min_servers": float(servers[:, i].min()),
                    "peak_servers": float(servers[:, i].max()),
                    "server_h": float(servers[:, i].sum()),
                    "peak_reduction_vs_M1_pct":
                        100.0 * (m1_servers[:, i].max() - servers[:, i].max())
                        / m1_servers[:, i].max() if m1_servers[:, i].max() else 0.0,
                    "mean_reduction_vs_M1_pct":
                        100.0 * (m1_servers[:, i].mean() - servers[:, i].mean())
                        / m1_servers[:, i].mean() if m1_servers[:, i].mean() else 0.0,
                })
            summary_rows.append(row)
            detail[(case, mode)] = {
                "flow": flow, "intra": intra, "off": off, "timing": timing,
                "servers": servers, "inbound": inbound, "outbound": outbound,
                "names": names, "buses": buses, "by_origin": by_origin,
                "n_slots": n_slots,
            }
    matrix_df = pd.DataFrame(matrix_rows)
    server_df = pd.DataFrame(server_rows)
    mig_df = pd.DataFrame(summary_rows)
    matrix_df.to_csv(OUT / "migration_matrix_5dc.csv", index=False, encoding="utf-8-sig")
    server_df.to_csv(OUT / "servers_5dc.csv", index=False, encoding="utf-8-sig")

    # ---- markdown -------------------------------------------------------- #
    lines = ["# 5-DC migration and server-side mechanism indicators (base / stress)\n",
             "The migration matrix joins the frozen `task_schedule.csv` (executed energy by "
             "site and slot) to `tasks.csv` (origin site). The diagonal is the energy executed "
             "at the origin site; off-diagonal entries are cross-site migration (MWh). "
             "`turnaround_h = finish slot - arrival slot`; "
             "`lateness_h = max(0, finish slot - deadline slot)`. No simulation is involved.\n"]
    for case in CASES:
        if (case, "M4_linked") not in detail:
            continue
        lines.append("## %s case\n" % case.capitalize())
        for mode in ("M1_fixed_task", "M4_linked"):
            if (case, mode) not in detail:
                continue
            d = detail[(case, mode)]
            names = d["names"]
            lines.append("### Migration matrix, %s (MWh)\n"
                         % MODE_LABEL[mode].replace(" (proposed)", ""))
            header = ["From \\ To"] + list(names) + ["Origin total"]
            rows = []
            for i, name in enumerate(names):
                rows.append([name] + ["%.2f" % d["flow"][i, j] for j in range(len(names))]
                            + ["%.2f" % d["flow"][i].sum()])
            rows.append(["**Destination total**"]
                        + ["%.2f" % d["flow"][:, j].sum() for j in range(len(names))]
                        + ["**%.2f**" % d["flow"].sum()])
            lines.append(md_table(header, rows))
            lines.append("")
        lines.append("### Task delay and throughput\n")
        lines.append(md_table(
            ["Mode", "Tasks", "Batch (MWh)", "Migrated (MWh)", "Migrated share",
             "Migrated tasks", "Turnaround mean / max (h)", "Max lateness (h)", "On time"],
            [[MODE_LABEL[r["mode"]], "%d" % r["tasks_total"], "%.2f" % r["batch_mwh"],
              "%.2f" % r["migrated_mwh"], "%.1f %%" % r["migrated_share_pct"],
              "%d / %d" % (r["migrated_tasks"], r["tasks_total"]),
              "%.2f / %.0f" % (r["turnaround_mean_h"], r["turnaround_max_h"]),
              "%.0f" % r["lateness_max_h"], "%d" % r["tasks_on_time"]]
             for _, r in mig_df[mig_df["case"] == case].iterrows()]))
        lines.append("")
        lines.append("### Active servers per site\n")
        site_rows = []
        for name in names:
            s1 = server_df[(server_df["case"] == case)
                           & (server_df["mode"] == "M1_fixed_task")
                           & (server_df["site"] == name)].iloc[0]
            s4 = server_df[(server_df["case"] == case)
                           & (server_df["mode"] == "M4_linked")
                           & (server_df["site"] == name)].iloc[0]
            site_rows.append([name, "%.1f" % s1["mean_servers"], "%.1f" % s4["mean_servers"],
                              "%+.1f%%" % (100.0 * (s4["mean_servers"] / s1["mean_servers"] - 1)),
                              "%.0f" % s1["peak_servers"], "%.0f" % s4["peak_servers"],
                              "%+.1f%%" % (100.0 * (s4["peak_servers"] / s1["peak_servers"] - 1)),
                              "%.0f" % s1["server_h"], "%.0f" % s4["server_h"],
                              "%+.1f%%" % (100.0 * (s4["server_h"] / s1["server_h"] - 1))])
        lines.append(md_table(
            ["Site", "M1 mean", "M4 mean", "Mean change", "M1 peak", "M4 peak",
             "Peak change", "M1 server-h", "M4 server-h", "server-h change"], site_rows))
        lines.append("")
    lines.append("Notes\n")
    base_m1 = detail[("base", "M1_fixed_task")]
    lines.append("- The fixed-task arm (M1) pins every batch job to its origin site, so its "
                 "migration matrix is diagonal by construction; the base case re-partitions "
                 "the daily batch into %d local jobs.\n" % len(base_m1["timing"]))
    lines.append("- The linked arm (M4) defers part of the batch demand but never misses a "
                 "deadline: max lateness is 0 h in every 5-DC arm.\n")
    (OUT / "migration_and_servers_5dc.md").write_text("\n".join(lines), encoding="utf-8")
    return mig_df, server_df, matrix_df, detail


# --------------------------------------------------------------------------- #
# 3. storage charging windows
# --------------------------------------------------------------------------- #
def export_storage_windows(cases_data):
    rows = []
    for case in CASES:
        data = cases_data[case]
        n = data["n_sites"]
        buses = data["site_buses"]
        for mode in ("M1_fixed_task", "M3_no_ac_fb", "M4_linked"):
            if mode not in data["modes"]:
                continue
            rec = data["modes"][mode]
            batt = charge_matrix(rec, "battery", n)
            ice = charge_matrix(rec, "ice", n)
            ci = np.column_stack([nodal_ci_at_bus(rec, b, batt.shape[0]) for b in buses])
            for i, name in enumerate(data["site_names"]):
                b, c = batt[:, i], ice[:, i]
                mb, mc = b > 1e-6, c > 1e-6
                both = mb | mc
                rows.append({
                    "case": case, "mode": mode, "site": name, "bus": buses[i],
                    "battery_charge_mwh": float(b.sum()),
                    "battery_peak_mw": float(b.max()) if b.size else 0.0,
                    "battery_peak_slot": int(np.argmax(b)) if b.size else -1,
                    "battery_windows": slot_mask_ranges(mb),
                    "battery_active_slots": int(mb.sum()),
                    "battery_ci_percentile": ci_percentile(ci[:, i], mb),
                    "ice_charge_mwh": float(c.sum()),
                    "ice_peak_mw": float(c.max()) if c.size else 0.0,
                    "ice_peak_slot": int(np.argmax(c)) if c.size else -1,
                    "ice_windows": slot_mask_ranges(mc),
                    "ice_active_slots": int(mc.sum()),
                    "ice_ci_percentile": ci_percentile(ci[:, i], mc),
                    "charging_ci_percentile": ci_percentile(ci[:, i], both),
                })
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "storage_windows_5dc.csv", index=False, encoding="utf-8-sig")
    return df


# --------------------------------------------------------------------------- #
# 4. nodal carbon extremes and per-site carbon responsibility
# --------------------------------------------------------------------------- #
def export_nodal_carbon(cases_data):
    nodal_rows, carbon_rows = [], []
    for case in CASES:
        data = cases_data[case]
        buses, names = data["site_buses"], data["site_names"]
        for mode in ("M1_fixed_task", "M3_no_ac_fb", "M4_linked"):
            if mode not in data["modes"]:
                continue
            rec = data["modes"][mode]
            grid = nodal_grid(rec)                      # (n_bus, n_slots)
            for b in range(grid.shape[0]):
                row = grid[b]
                nodal_rows.append({
                    "case": case, "mode": mode, "bus": b + 1,
                    "site": names[buses.index(b + 1)] if (b + 1) in buses else "",
                    "min_t_per_mwh": float(np.nanmin(row)),
                    "max_t_per_mwh": float(np.nanmax(row)),
                    "mean_t_per_mwh": float(np.nanmean(row)),
                    "peak_valley_t_per_mwh": float(np.nanmax(row) - np.nanmin(row)),
                    "argmin_slot": int(np.nanargmin(row)),
                    "argmax_slot": int(np.nanargmax(row)),
                    "n_negative_slots": int(np.sum(row < 0)),
                })
            carbon = per_site_carbon(rec, buses)
            green = per_site_green(rec, len(buses))
            net = site_net_matrix(rec, len(buses))
            total = float(carbon.sum())
            for i, name in enumerate(names):
                carbon_rows.append({
                    "case": case, "mode": mode, "site": name, "bus": buses[i],
                    "carbon_t": float(carbon[:, i].sum()),
                    "carbon_share_pct": 100.0 * float(carbon[:, i].sum()) / total
                    if total else 0.0,
                    "mean_ci_t_per_mwh": float(
                        np.nanmean([nodal_ci_at_bus(rec, buses[i])])),
                    "net_purchase_mwh": float(net[:, i].sum()),
                    "green_mwh": float(green[:, i].sum()),
                    "green_share_pct": 100.0 * float(green[:, i].sum()) / float(net[:, i].sum())
                    if float(net[:, i].sum()) else 0.0,
                })
    nodal_df = pd.DataFrame(nodal_rows)
    carbon_df = pd.DataFrame(carbon_rows)
    nodal_df.to_csv(OUT / "nodal_ci_extremes_5dc.csv", index=False, encoding="utf-8-sig")
    carbon_df.to_csv(OUT / "carbon_responsibility_5dc.csv", index=False,
                     encoding="utf-8-sig")
    return nodal_df, carbon_df


# --------------------------------------------------------------------------- #
# 5. hourly per-site profile (base case)
# --------------------------------------------------------------------------- #
def export_hourly_profile(cases_data):
    case = "base"
    data = cases_data[case]
    n = data["n_sites"]
    names, buses = data["site_names"], data["site_buses"]
    sites_cfg = data["sites"]
    frames = []
    for mode in ("M1_fixed_task", "M4_linked"):
        rec = data["modes"][mode]
        net = site_net_matrix(rec, n)
        batt = charge_matrix(rec, "battery", n)
        ice = charge_matrix(rec, "ice", n)
        servers = server_matrix(rec, n)
        batch = batch_by_site_slot(rec, n, net.shape[0])
        inbound, outbound = migration_io_by_slot(rec, n, net.shape[0])
        carbon = per_site_carbon(rec, buses)
        green = per_site_green(rec, n)
        wind, pv = attributed_renewables(rec, n)
        slots = rec["slots"]
        for i, (name, bus) in enumerate(zip(names, buses)):
            ci = nodal_ci_at_bus(rec, bus, net.shape[0])
            pue = float(sites_cfg[i]["pue"])
            p_idle = float(sites_cfg[i]["p_idle_kw_per_server"]) / 1000.0
            for t in range(net.shape[0]):
                frames.append({
                    "case": case, "mode": mode, "mode_label": MODE_LABEL[mode],
                    "site": name, "site_bus": bus, "slot": int(t),
                    "pue": pue,
                    "net_purchase_mw": float(net[t, i]),
                    "battery_charge_mw": float(batt[t, i]),
                    "ice_make_mw": float(ice[t, i]),
                    "active_servers": float(servers[t, i]),
                    "batch_exec_mwh": float(batch[i, t]),
                    "batch_migrated_in_mwh": float(inbound[i, t]),
                    "batch_migrated_out_mwh": float(outbound[i, t]),
                    "batch_net_migration_mwh": float(inbound[i, t] - outbound[i, t]),
                    "compute_load_mw": float(p_idle * servers[t, i] + batch[i, t]),
                    "pue_compute_load_mw": float(pue * (p_idle * servers[t, i] + batch[i, t])),
                    "attributed_green_mw": float(green[t, i]),
                    "attributed_wind_mw": float(wind[t, i]),
                    "attributed_pv_mw": float(pv[t, i]),
                    "green_matching_rate": float(slots["green_matching"].iloc[t]),
                    "nodal_ci_t_per_mwh": float(ci[t]),
                    "dc_carbon_resp_t": float(carbon[t, i]),
                    "system_curtail_mwh": float(slots["curtail_mwh"].iloc[t]),
                    "system_emissions_t": float(slots["emissions_t"].iloc[t]),
                })
    df = pd.DataFrame(frames)
    df.to_csv(OUT / "hourly_dc_profile_base_5dc.csv", index=False, encoding="utf-8-sig")
    return df


# --------------------------------------------------------------------------- #
# 6. field provenance
# --------------------------------------------------------------------------- #
def export_field_provenance(cases_data):
    rows = [
        ("site net grid purchase", "dispatch.csv `site_X_net_mw`", "landed",
         "exact export of the rolling-dispatch site net load"),
        ("battery charging power", "dispatch.csv `site_X_batt_ch_mw`", "landed",
         "charging variable only; discharge power is not written by the frozen run"),
        ("ice-storage making power", "dispatch.csv `site_X_ice_ch_mw`", "landed",
         "ice-making variable only; melting power is not written"),
        ("active servers", "dispatch.csv `site_X_servers`", "landed",
         "day-ahead capacity plan per site and slot"),
        ("batch execution by site", "task_schedule.csv", "landed",
         "per task, site and slot executed energy"),
        ("task origin", "tasks.csv `origin_site`", "landed",
         "origin site of every batch task"),
        ("cross-site migration matrix (5x5)", "tasks.csv + task_schedule.csv", "derived",
         "origin joined to execution site; diagonal is executed at home site; exact "
         "partition of the landed schedule"),
        ("batch turnaround / lateness", "tasks.csv + task_schedule.csv", "derived",
         "finish slot minus arrival / deadline slot"),
        ("nodal carbon intensity", "nodal_ci.csv", "landed",
         "bus-level tCO2/MWh per slot from the carbon-emission-flow module"),
        ("DC carbon responsibility", "nodal_ci.csv x site net purchase", "derived",
         "reproduces slots.dc_carbon_t to machine precision (validated)"),
        ("attributed green energy (per site)", "slots.green_matching x site net purchase",
         "derived", "system green-matching rate allocated to each site by net purchase; "
         "reproduces metrics.dc_green_energy_mwh (validated)"),
        ("attributed wind / PV split", "dispatch.csv `ren_X_mw` mix", "derived",
         "attributed green energy split by the system wind / PV production of the slot"),
        ("server-h", "dispatch.csv `site_X_servers` (dt = 1 h)", "derived",
         "sum of online servers over slots; equals metrics.da_capacity_total_server_h"),
        ("cost items", "summary.csv + metrics.json", "landed",
         "generation / server / storage / migration / SLA / carbon-price terms"),
        ("IT load (interactive + batch + cooling split)", "-", NOT_LANDED,
         "the frozen outputs write only total site net purchase; the per-site IT load is "
         "not stored (the `PUE x compute load` line is a definitional floor)"),
        ("battery / ice discharge power", "-", NOT_LANDED,
         "only charging power is exported"),
        ("battery / ice SOC trajectory", "-", NOT_LANDED,
         "SOC is a model variable but not written to disk; only terminal SOC values are "
         "kept in metrics.json"),
        ("per-site renewable generation", "-", NOT_LANDED,
         "dispatch.csv stores renewable output by unit (system level), not by contracting "
         "site; per-site wind / PV is an attribution"),
        ("per-site green matching (landed)", "-", NOT_LANDED,
         "only the system-level rate is stored in slots.csv (the per-site split is derived)"),
        ("branch flows / losses", "-", NOT_LANDED,
         "AC audit results are kept per slot only as loading / voltage aggregates"),
    ]
    df = pd.DataFrame(rows, columns=["field", "source", "status", "note"])
    df.to_csv(OUT / "field_provenance_5dc.csv", index=False, encoding="utf-8-sig")
    return df


# --------------------------------------------------------------------------- #
# 7. data-identity validation
# --------------------------------------------------------------------------- #
def run_validation(cases_data):
    records = []

    def check(name, value, expected, tol, detail=""):
        err = abs(float(value) - float(expected))
        ok = bool(err <= tol)
        records.append({"check": name, "value": float(value), "expected": float(expected),
                        "abs_error": err, "tolerance": float(tol), "ok": ok,
                        "detail": detail})

    for case in CASES:
        data = cases_data[case]
        n, buses = data["n_sites"], data["site_buses"]
        for mode in ("M1_fixed_task", "M3_no_ac_fb", "M4_linked"):
            if mode not in data["modes"]:
                continue
            rec = data["modes"][mode]
            n_slots = _n_slots(rec)
            carbon = per_site_carbon(rec, buses)
            check("carbon_responsibility[%s/%s]" % (case, mode),
                  carbon.sum(), rec["slots"]["dc_carbon_t"].sum(), 1e-6,
                  "sum(nodal CI x site net purchase) vs slots.dc_carbon_t")
            green = per_site_green(rec, n)
            check("green_attribution[%s/%s]" % (case, mode),
                  green.sum(), rec["metrics"].get("dc_green_energy_mwh", float("nan")), 1e-6,
                  "sum(green_matching x net purchase) vs metrics.dc_green_energy_mwh")
            servers = server_matrix(rec, n)
            check("server_hours[%s/%s]" % (case, mode),
                  servers.sum(), rec["metrics"].get("da_capacity_total_server_h", float("nan")),
                  1e-6, "sum(active servers) vs metrics.da_capacity_total_server_h")
            flow = migration_matrix(rec, n)
            tasks = rec["tasks"]
            by_origin = tasks.groupby("origin_site")["executed_mwh"].sum()
            check("migration_matrix_rows[%s/%s]" % (case, mode),
                  np.abs(flow.sum(axis=1) - by_origin.reindex(range(n), fill_value=0.0)
                         .to_numpy()).max(), 0.0, 1e-9,
                  "row sums vs tasks.executed_mwh by origin")
            by_site = rec["schedule"].groupby("site")["executed_mwh"].sum()
            check("migration_matrix_cols[%s/%s]" % (case, mode),
                  np.abs(flow.sum(axis=0) - by_site.reindex(range(n), fill_value=0.0)
                         .to_numpy()).max(), 0.0, 1e-9,
                  "column sums vs task_schedule.executed_mwh by site")
            check("batch_executed[%s/%s]" % (case, mode),
                  float(tasks["executed_mwh"].sum()),
                  float(rec["metrics"].get("batch_executed_mwh", float("nan"))), 1e-6,
                  "tasks.executed_mwh vs metrics.batch_executed_mwh")
            check("nodal_grid_shape[%s/%s]" % (case, mode),
                  float(nodal_grid(rec).shape[0] * nodal_grid(rec).shape[1]),
                  float((int(rec["nodal"]["bus"].max())) * n_slots), 0.0,
                  "nodal_ci.csv covers every bus and slot")
        summary = data["summary"]
        for _, r in summary.iterrows():
            mode = r["mode"]
            if mode not in MODES:
                continue
            landed = (float(r["generation_cost_cny"]) + float(r["server_cost_cny"])
                      + float(r["storage_cost_cny"]) + float(r["migration_cost_cny"]))
            check("cost_identity[%s/%s]" % (case, mode), landed,
                  float(r["total_cost_cny"]), 1e-3,
                  "generation + server + storage + migration vs total_cost_cny")

    return records


# --------------------------------------------------------------------------- #
# 8. figures
# --------------------------------------------------------------------------- #
def _save_figure(fig, name):
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    png = FIG_DIR / (name + ".png")
    pdf = FIG_DIR / (name + ".pdf")
    fig.savefig(png, dpi=FIG_DPI, bbox_inches="tight", pad_inches=0.02,
                facecolor="white")
    fig.savefig(pdf, dpi=FIG_DPI, bbox_inches="tight", pad_inches=0.02,
                facecolor="white")
    return png, pdf


def run_figure_qa(figs):
    records = []
    for name, fig in figs:
        fig.set_dpi(FIG_DPI)
        info = base._qa_figure(fig)
        png, pdf = _save_figure(fig, name)
        png_dpi = None
        png_size = None
        try:  # pragma: no cover - depends on PIL availability
            from PIL import Image
            with Image.open(png) as im:
                png_size = im.size
                dpi = im.info.get("dpi")
                if dpi:
                    png_dpi = [round(float(v), 1) for v in dpi]
        except Exception:
            pass
        rec = {
            "name": name,
            "png": str(png.relative_to(ROOT)),
            "pdf": str(pdf.relative_to(ROOT)),
            "dpi_requested": FIG_DPI,
            "png_dpi": png_dpi,
            "png_px": list(png_size) if png_size else None,
            "png_bytes": png.stat().st_size,
            "pdf_bytes": pdf.stat().st_size,
            "n_texts": info["n_texts"],
            "n_text_overlaps": info["n_text_overlaps"],
            "text_overlaps": info["text_overlaps"],
            "n_text_outside": info["n_text_outside"],
            "text_outside": info["text_outside"],
            "n_cjk_texts": info["n_cjk_texts"],
            "cjk_texts": info["cjk_texts"],
        }
        rec["ok"] = bool(rec["n_text_overlaps"] == 0 and rec["n_text_outside"] == 0
                         and rec["n_cjk_texts"] == 0 and rec["png_bytes"] > 20000
                         and rec["pdf_bytes"] > 10000
                         and png_dpi is not None
                         and all(abs(v - FIG_DPI) <= 1.0 for v in png_dpi))
        records.append(rec)
        plt.close(fig)
        print("[fig] %-42s png=%4dKB pdf=%4dKB texts=%3d overlaps=%d outside=%d "
              "cjk=%d dpi=%s ok=%s"
              % (name, rec["png_bytes"] // 1024, rec["pdf_bytes"] // 1024,
                 rec["n_texts"], rec["n_text_overlaps"], rec["n_text_outside"],
                 rec["n_cjk_texts"], png_dpi, rec["ok"]))
    return records


def fig6(cases_data):
    """Five rows (one per DC) x two columns: electricity balance / compute dispatch."""
    set_style()
    case = "base"
    data = cases_data[case]
    site_names = data["site_names"]
    sites_cfg = data["sites"]
    n = data["n_sites"]
    rec1 = data["modes"]["M1_fixed_task"]
    rec4 = data["modes"]["M4_linked"]
    n_slots = _n_slots(rec4)
    t = np.arange(n_slots)
    net4 = site_net_matrix(rec4, n)
    batt4 = charge_matrix(rec4, "battery", n)
    ice4 = charge_matrix(rec4, "ice", n)
    srv1, srv4 = server_matrix(rec1, n), server_matrix(rec4, n)
    batch1 = batch_by_site_slot(rec1, n, n_slots)
    batch4 = batch_by_site_slot(rec4, n, n_slots)
    inbound4, outbound4 = migration_io_by_slot(rec4, n, n_slots)
    wind4, pv4 = attributed_renewables(rec4, n)

    fig = plt.figure(figsize=(FIG_W, 9.10), layout="constrained")
    gs = fig.add_gridspec(n + 1, 2, height_ratios=[1.0] * n + [0.40])
    _tighten(fig, w_pad=0.03, h_pad=0.03, wspace=0.17, hspace=0.20)

    for i, name in enumerate(site_names):
        pue = float(sites_cfg[i]["pue"])
        p_idle = float(sites_cfg[i]["p_idle_kw_per_server"]) / 1000.0
        floor = pue * (p_idle * srv4[:, i] + batch4[i])

        # ---------------- left: electricity balance (M4) ------------------ #
        ax = fig.add_subplot(gs[i, 0])
        ax.fill_between(t, 0.0, wind4[:, i], color=WIND_FILL, alpha=0.30,
                        linewidth=0, zorder=2)
        ax.fill_between(t, wind4[:, i], wind4[:, i] + pv4[:, i], color=PV_FILL,
                        alpha=0.30, linewidth=0, zorder=2)
        ax.bar(t - 0.19, batt4[:, i], width=0.36, color=BATT_FILL, alpha=0.55,
               edgecolor=BATT_INK, linewidth=0.6, zorder=3)
        ax.bar(t + 0.19, ice4[:, i], width=0.36, color=ICE_FILL, alpha=0.55,
               edgecolor=ICE_INK, linewidth=0.6, zorder=3)
        ax.plot(t, floor, color=PUE_INK, lw=1.1, ls=DASH, zorder=4)
        ax.plot(t, net4[:, i], color=NET_INK, lw=1.5, zorder=5)
        ax.set_xlim(-0.6, n_slots - 0.4)
        ax.set_xticks(range(0, n_slots, 3))
        top = max(float(net4[:, i].max()), float((wind4[:, i] + pv4[:, i]).max()),
                  float(floor.max()), float(batt4[:, i].max()),
                  float(ice4[:, i].max()), 1e-3) * 1.30
        ax.set_ylim(0.0, top)
        ax.set_ylabel("Power / MW")
        if i == n - 1:
            ax.set_xlabel("Slot / h")
        _panel_title(ax, "abcdefghij"[2 * i],
                     "%s electricity balance (M4)" % name)

        # ---------------- right: compute dispatch M1 vs M4 ---------------- #
        axr = fig.add_subplot(gs[i, 1])
        mig_net = inbound4[i] - outbound4[i]
        axr.bar(t, mig_net, width=0.62, color=M4_COLOR, alpha=0.25,
                edgecolor=M4_COLOR, linewidth=0.7, zorder=2)
        axr.plot(t, batch1[i], color=M1_BATCH_INK, lw=1.5, ls=DASH, zorder=4)
        axr.plot(t, batch4[i], color=M4_BATCH_INK, lw=1.5, zorder=5)
        axr.set_xlim(-0.6, n_slots - 0.4)
        axr.set_xticks(range(0, n_slots, 3))
        lo = min(0.0, float(mig_net.min()))
        hi = max(float(batch1[i].max()), float(batch4[i].max()),
                 float(np.abs(mig_net).max()), 1e-3) * 1.55
        axr.set_ylim(lo * 1.25 if lo < 0 else 0.0, hi)
        axr.set_ylabel("Batch load / MWh", labelpad=8)
        axr.set_zorder(3)
        axr.patch.set_visible(False)
        for side in ("top", "right"):
            axr.spines[side].set_visible(False)
        axs = axr.twinx()
        axs.plot(t, srv1[:, i], color=M1_SRV_INK, lw=1.3, marker="o", ms=3.2,
                 markevery=3, alpha=0.95, label="M1 active servers")
        axs.plot(t, srv4[:, i], color=M4_SRV_INK, lw=1.3, marker="s", ms=3.2,
                 markevery=3, alpha=0.95, label="M4 active servers")
        axs.set_ylim(0.0, max(float(srv1[:, i].max()), float(srv4[:, i].max()),
                              1e-3) * 1.45)
        axs.set_ylabel("Active servers")
        axs.tick_params(axis="x", bottom=False, labelbottom=False)
        axs.xaxis.set_visible(False)
        axs.spines["top"].set_visible(False)
        axs.spines["right"].set_visible(True)
        axs.spines["right"].set_color("black")
        axs.spines["right"].set_linewidth(0.8)
        axs.tick_params(axis="y", labelsize=8)
        axs.yaxis.label.set_size(9)
        if i == n - 1:
            axr.set_xlabel("Slot / h")
        _panel_title(axr, "abcdefghij"[2 * i + 1],
                     "%s compute dispatch (M1 vs M4)" % name)
        _stat(axr, "in %.1f / out %.1f MWh\npeak servers %d -> %d"
              % (float(inbound4[i].sum()), float(outbound4[i].sum()),
                 int(srv1[:, i].max()), int(srv4[:, i].max())),
              loc="upper left", fontsize=7.2,
              bbox=dict(boxstyle="round,pad=0.15", facecolor="white",
                        edgecolor="none", alpha=0.80))

    handles = [
        Line2D([0], [0], color=NET_INK, lw=1.5,
               label="net grid purchase (%s)" % base.mlabel("M4_linked")),
        Patch(facecolor=WIND_FILL, alpha=0.30, edgecolor=WIND_INK,
              label="wind (attributed)"),
        Patch(facecolor=PV_FILL, alpha=0.30, edgecolor=PV_INK,
              label="PV (attributed)"),
        Patch(facecolor=BATT_FILL, alpha=0.55, edgecolor=BATT_INK,
              label="battery charge"),
        Patch(facecolor=ICE_FILL, alpha=0.55, edgecolor=ICE_INK,
              label="ice making"),
        Line2D([0], [0], color=PUE_INK, lw=1.1, ls=DASH,
               label="PUE x compute load"),
        Patch(facecolor=M4_COLOR, alpha=0.25, edgecolor=M4_COLOR,
              label="net migrated-in energy"),
        Line2D([0], [0], color=M1_BATCH_INK, lw=1.5, ls=DASH,
               label="%s batch load" % base.mlabel("M1_fixed_task")),
        Line2D([0], [0], color=M4_BATCH_INK, lw=1.5,
               label="%s batch load" % base.mlabel("M4_linked")),
        Line2D([0], [0], color=M1_SRV_INK, lw=1.3, marker="o", ms=3.2,
               label="%s active servers" % base.mlabel("M1_fixed_task")),
        Line2D([0], [0], color=M4_SRV_INK, lw=1.3, marker="s", ms=3.2,
               label="%s active servers" % base.mlabel("M4_linked")),
    ]
    ax_leg = fig.add_subplot(gs[n, :])
    ax_leg.axis("off")
    ax_leg.legend(handles=handles, ncol=3, loc="center", fontsize=8,
                  handlelength=1.6, columnspacing=1.0, handletextpad=0.4,
                  frameon=False)
    return fig


def _bezier_point(p0, c, p1, t):
    p0, c, p1 = np.asarray(p0, float), np.asarray(c, float), np.asarray(p1, float)
    return (1 - t) ** 2 * p0 + 2 * (1 - t) * t * c + t ** 2 * p1


def fig7(cases_data):
    """(a) 14-bus nodal CI heatmap, (b) five-site carbon responsibility, (c) flows."""
    set_style()
    case = "base"
    data = cases_data[case]
    site_names = data["site_names"]
    site_buses = data["site_buses"]
    n = data["n_sites"]
    rec4 = data["modes"]["M4_linked"]
    nodal = nodal_grid(rec4)                       # (14, 24)
    n_bus, n_slots = nodal.shape

    # ---------------- carbon responsibility (b) --------------------------- #
    cols = (("base", "M1_fixed_task"), ("base", "M4_linked"),
            ("stress", "M1_fixed_task"), ("stress", "M4_linked"))
    carbon_mat = np.zeros((n, len(cols)))
    for j, (cs, mode) in enumerate(cols):
        rec = cases_data[cs]["modes"][mode]
        carbon_mat[:, j] = per_site_carbon(rec, site_buses).sum(axis=0)

    # ---------------- migration flows (c) -------------------------------- #
    flow = migration_matrix(rec4, n)
    off = flow.copy()
    np.fill_diagonal(off, 0.0)
    batch_total = float(rec4["tasks"]["energy_mwh"].sum())
    migrated = float(off.sum())
    migrated_tasks = int(rec4["tasks"]["migrated"].astype(bool).sum())
    timing = task_timing(rec4)
    max_lateness = float(timing["lateness_h"].max()) if len(timing) else 0.0

    fig = plt.figure(figsize=(FIG_W, 6.75))

    # ---------------- (a) nodal carbon intensity heatmap ------------------ #
    ax_a = fig.add_axes([0.085, 0.490, 0.300, 0.400])
    cax_a = fig.add_axes([0.392, 0.490, 0.011, 0.400])
    vmin = float(np.nanmin(nodal))
    vmax = float(np.nanmax(nodal))
    if vmin >= 0:
        vmin = -1e-3
    norm_a = TwoSlopeNorm(vcenter=0.0, vmin=vmin, vmax=vmax)
    im = ax_a.imshow(nodal, aspect="auto", cmap=CMAP_NODAL, origin="upper",
                     interpolation="nearest", norm=norm_a)
    ax_a.set_xticks(range(0, n_slots, 3))
    ax_a.set_xticklabels(["%d" % h for h in range(0, n_slots, 3)])
    ax_a.set_yticks(range(n_bus))
    labels = []
    for b in range(1, n_bus + 1):
        if b in site_buses:
            labels.append("%d %s" % (b, site_names[site_buses.index(b)].replace("DC-", "")))
        else:
            labels.append("%d" % b)
    ax_a.set_yticklabels(labels)
    for b in site_buses:
        lab = ax_a.get_yticklabels()[b - 1]
        lab.set_color(M4_COLOR)
        lab.set_fontweight("bold")
    ax_a.set_xlabel("Slot / h")
    ax_a.set_ylabel("Bus")
    ax_a.grid(False)
    ax_a.set_xticks(np.arange(-0.5, n_slots, 1), minor=True)
    ax_a.set_yticks(np.arange(-0.5, n_bus, 1), minor=True)
    ax_a.grid(which="minor", color="white", linewidth=0.5)
    ax_a.tick_params(which="minor", length=0)
    ax_a.tick_params(length=0)
    cbar = fig.colorbar(im, cax=cax_a,
                        ticks=[-1.5, -1.0, -0.5, 0.0, 0.1, 0.2, 0.3])
    cbar.set_label("Nodal CI / (tCO$_2$/MWh)", fontsize=9)
    cbar.ax.tick_params(labelsize=8)
    cbar.outline.set_linewidth(0.5)
    _panel_title(ax_a, "a", "Nodal carbon intensity (M4, base)")

    # ---------------- (b) five-site carbon responsibility ----------------- #
    ax_b = fig.add_axes([0.585, 0.530, 0.310, 0.290])
    cax_b = fig.add_axes([0.905, 0.530, 0.011, 0.290])
    vmax_b = float(carbon_mat.max())
    norm_b = PowerNorm(gamma=0.60, vmin=0.0, vmax=vmax_b)
    im_b = ax_b.imshow(carbon_mat, aspect="auto", cmap=CMAP_CARBON, origin="upper",
                       interpolation="nearest", norm=norm_b)
    ax_b.set_xticks(range(len(cols)))
    ax_b.set_xticklabels(["base\nM1", "base\nM4", "stress\nM1", "stress\nM4"],
                         fontsize=8)
    ax_b.set_yticks(range(n))
    ax_b.set_yticklabels(site_names)
    ax_b.grid(False)
    ax_b.set_xticks(np.arange(-0.5, len(cols), 1), minor=True)
    ax_b.set_yticks(np.arange(-0.5, n, 1), minor=True)
    ax_b.grid(which="minor", color="white", linewidth=0.8)
    ax_b.tick_params(which="minor", length=0)
    ax_b.tick_params(length=0, labelsize=8)
    for i in range(n):
        for j in range(len(cols)):
            val = carbon_mat[i, j]
            frac = (val / vmax_b) ** 0.60 if vmax_b else 0.0
            ax_b.text(j, i, "%.1f" % val, ha="center", va="center", fontsize=7.5,
                      color="white" if frac > 0.55 else "black")
    cb_b = fig.colorbar(im_b, cax=cax_b, ticks=MaxNLocator(nbins=5))
    cb_b.set_label("Carbon responsibility / (tCO$_2$/day)", fontsize=9)
    cb_b.ax.tick_params(labelsize=8)
    cb_b.outline.set_linewidth(0.5)
    _panel_title(ax_b, "b", "Five-site carbon responsibility")

    # ---------------- (c) migration flow map ------------------------------ #
    ax_f = fig.add_axes([0.050, 0.030, 0.900, 0.355])
    ax_f.set_xlim(0.0, 6.2)
    ax_f.set_ylim(0.0, 2.52)
    ax_f.set_xticks([])
    ax_f.set_yticks([])
    for side in ("top", "right", "left", "bottom"):
        ax_f.spines[side].set_visible(False)
    pos = np.array([[0.95, 1.74], [2.35, 2.13], [3.55, 1.28],
                    [2.45, 0.44], [5.42, 1.40]])
    label_offsets = [(-0.10, 0.14, "center", "bottom"), (0.00, 0.15, "center", "bottom"),
                     (0.00, 0.13, "center", "bottom"), (0.00, -0.16, "center", "top"),
                     (0.00, 0.15, "center", "bottom")]
    throughput = flow.sum(axis=1) + flow.sum(axis=0) - 2.0 * np.diag(flow)
    tmax = max(float(throughput.max()), 1e-9)
    fmax = max(float(off.max()), 1e-9)
    for i in range(n):
        for j in range(n):
            if i == j or flow[i, j] <= 1e-6:
                continue
            p0, p1 = pos[i], pos[j]
            d = p1 - p0
            dist = float(np.hypot(*d))
            normal = np.array([-d[1], d[0]]) / dist
            bend = min(0.16 * dist, 0.44)
            control = (p0 + p1) / 2.0 + bend * normal
            path = MPath([tuple(p0), tuple(control), tuple(p1)],
                         [MPath.MOVETO, MPath.CURVE3, MPath.CURVE3])
            frac = flow[i, j] / fmax
            arrow = FancyArrowPatch(path=path, arrowstyle="-|>",
                                    mutation_scale=6.0 + 11.0 * frac,
                                    linewidth=0.6 + 2.6 * frac,
                                    color=M4_COLOR,
                                    alpha=0.55, zorder=3)
            ax_f.add_patch(arrow)
            t_lab = 0.5 + (0.16 if (i + j) % 2 == 0 else -0.16)
            mid = _bezier_point(p0, control, p1, t_lab) + 0.11 * normal
            ax_f.annotate("%.1f" % flow[i, j], tuple(mid), ha="center", va="center",
                          fontsize=7.2, color="black", zorder=6,
                          bbox=dict(boxstyle="round,pad=0.10", facecolor="white",
                                    edgecolor="none", alpha=0.88))
    for i, name in enumerate(site_names):
        x, y = pos[i]
        ax_f.scatter([x], [y], s=180.0 + 620.0 * throughput[i] / tmax,
                     facecolors=to_rgba(M4_COLOR, 0.18), edgecolor=M4_COLOR,
                     linewidth=1.2, zorder=7)
        dx, dy, ha, va = label_offsets[i]
        ax_f.annotate("%s (bus %d)" % (name, site_buses[i]), (x + dx, y + dy),
                      ha=ha, va=va, fontsize=9.0, color="black",
                      fontweight="bold", zorder=8)
    ax_f.text(3.00, 0.04,
              "total shifted %.1f MWh (%.1f%% of the\n"
              "%.1f MWh daily batch); %d / %d tasks\n"
              "migrated, max lateness %.0f h; arrow width = flow"
              % (migrated, 100.0 * migrated / batch_total,
                 batch_total, migrated_tasks, len(rec4["tasks"]), max_lateness),
              ha="left", va="bottom", fontsize=7.2, color=STAT_INK, zorder=9,
              linespacing=1.30)
    _panel_title(ax_f, "c", "Cross-site batch migration flows, base M4 (MWh)")
    return fig


# --------------------------------------------------------------------------- #
# 9. writing summary
# --------------------------------------------------------------------------- #
def _summary_site_table(data):
    sites = data["sites"]
    rows = []
    for i, s in enumerate(sites):
        rows.append([s["name"], "%d" % s["bus"], s.get("region", "-"),
                     "%.2f" % s["pue"], "%.1f" % s["p_idle_kw_per_server"],
                     "%d / %d" % (s["s_min"], s["s_max"]),
                     "%d" % s["task_count"],
                     "%.2f / %.1f" % (s["battery"]["power_mw"], s["battery"]["energy_mwh"]),
                     "%.2f / %.1f" % (s["ice"]["power_mw"], s["ice"]["energy_mwh"])])
    return md_table(["Site", "Bus", "Region", "PUE", "Idle kW/server",
                     "Servers min / max", "Tasks", "Battery MW / MWh",
                     "Ice MW / MWh"], rows)


def build_key_events(cases_data, carbon_df, storage_df):
    base = cases_data["base"]
    stress = cases_data["stress"]
    names = base["site_names"]
    buses = base["site_buses"]
    rec4 = base["modes"]["M4_linked"]
    rec1 = base["modes"]["M1_fixed_task"]
    nodal = rec4["nodal"].pivot(index="bus", columns="slot",
                                values="nodal_ci_t_per_mwh")
    sys_ci = nodal.mean(axis=0)
    low_slot, high_slot = int(sys_ci.idxmin()), int(sys_ci.idxmax())
    flow = migration_matrix(rec4, base["n_sites"])
    off = flow.copy()
    np.fill_diagonal(off, 0.0)
    order = np.dstack(np.unravel_index(np.argsort(off, axis=None)[::-1], off.shape))[0]
    pairs = [(int(i), int(j), float(off[i, j])) for i, j in order if off[i, j] > 1e-9]
    top = pairs[0] if pairs else (0, 1, 0.0)
    ci_mean = {b: float(nodal.loc[b].mean()) for b in buses}
    srv1 = server_matrix(rec1, base["n_sites"])
    srv4 = server_matrix(rec4, base["n_sites"])
    carbon1 = per_site_carbon(rec1, buses)
    carbon4 = per_site_carbon(rec4, buses)
    events = []

    # 1. carbon window
    events.append(
        "**Lowest-carbon window (base, M4).** The system-average nodal intensity "
        "bottoms out at slot %02d (%.4f tCO2/MWh) and peaks at slot %02d "
        "(%.4f tCO2/MWh), an intra-day peak-to-valley spread of %.4f tCO2/MWh "
        "(%.1fx the daily minimum); the five DC buses span %.3f-%.3f tCO2/MWh on a "
        "daily mean."
        % (low_slot, sys_ci[low_slot], high_slot, sys_ci[high_slot],
           float(sys_ci[high_slot] - sys_ci[low_slot]),
           float(sys_ci[high_slot] / sys_ci[low_slot]),
           min(ci_mean[b] for b in buses), max(ci_mean[b] for b in buses)))

    # 2. largest shift
    avoided = top[2] * (ci_mean[buses[top[0]]] - ci_mean[buses[top[1]]])
    events.append(
        "**Largest spatiotemporal shift (base, M4).** %s -> %s carries %.1f MWh of "
        "batch energy (%.1f%% of the %.1f MWh shifted that day). The destination bus "
        "runs at %.4f tCO2/MWh on average versus %.4f tCO2/MWh at the origin, so the "
        "shift alone avoids roughly %.1f tCO2 relative to executing it at the origin "
        "(indicative, not an exact counterfactual)."
        % (names[top[0]], names[top[1]], top[2],
           100.0 * top[2] / max(float(off.sum()), 1e-9), float(off.sum()),
           ci_mean[buses[top[1]]], ci_mean[buses[top[0]]], avoided))

    # 3. capacity shaving
    events.append(
        "**Capacity shaving (base).** Mean online servers fall from %.0f to %.0f "
        "(%.1f%%) and total capacity from %.0f to %.0f server-h (%.1f%%), while the "
        "simultaneous five-site peak falls less, from %.0f to %.0f servers (%.1f%%). "
        "The per-site mean changes are %s."
        % (srv1.mean(), srv4.mean(), 100.0 * (srv4.mean() / srv1.mean() - 1.0),
           srv1.sum(), srv4.sum(), 100.0 * (srv4.sum() / srv1.sum() - 1.0),
           srv1.sum(axis=1).max(), srv4.sum(axis=1).max(),
           100.0 * (srv4.sum(axis=1).max() / srv1.sum(axis=1).max() - 1.0),
           ", ".join("%s %+.1f%%" % (names[i],
                                     100.0 * (srv4[:, i].mean() / srv1[:, i].mean() - 1.0))
                     for i in range(base["n_sites"]))))

    # 4. carbon responsibility
    drop_idx = int(np.argmax(carbon1.sum(axis=0) - carbon4.sum(axis=0)))
    events.append(
        "**DC carbon responsibility (base).** Weighting each site's net purchase by its "
        "nodal intensity gives %.1f tCO2 for M1 and %.1f tCO2 for M4 (%.1f%%). The "
        "largest absolute drop is at %s (%.1f -> %.1f tCO2); the low-carbon central "
        "site %s (bus %d, %.4f tCO2/MWh mean) keeps the smallest footprint despite "
        "absorbing more load."
        % (carbon1.sum(), carbon4.sum(), 100.0 * (carbon4.sum() / carbon1.sum() - 1.0),
           names[drop_idx], carbon1.sum(axis=0)[drop_idx], carbon4.sum(axis=0)[drop_idx],
           names[int(np.argmin([ci_mean[b] for b in buses]))],
           buses[int(np.argmin([ci_mean[b] for b in buses]))],
           min(ci_mean[b] for b in buses)))

    # 5. storage windows
    sto = storage_df[(storage_df["case"] == "base")
                     & (storage_df["mode"] == "M4_linked")]
    parts = []
    for _, r in sto.iterrows():
        if r["battery_charge_mwh"] <= 1e-6 and r["ice_charge_mwh"] <= 1e-6:
            parts.append("%s: no charging" % r["site"])
            continue
        parts.append("%s: battery %.2f MWh at %s (P%.0f of its own intensity), ice "
                     "%.2f MWh at %s (P%.0f)"
                     % (r["site"], r["battery_charge_mwh"],
                        r["battery_windows"] if r["battery_charge_mwh"] > 1e-6 else "-",
                        r["battery_ci_percentile"] if np.isfinite(r["battery_ci_percentile"]) else 0,
                        r["ice_charge_mwh"],
                        r["ice_windows"] if r["ice_charge_mwh"] > 1e-6 else "-",
                        r["ice_ci_percentile"] if np.isfinite(r["ice_ci_percentile"]) else 0))
    events.append(
        "**Storage timing (base, M4).** Charging is sparse and only partly aligned with "
        "the cleanest hours - " + "; ".join(parts) + ". The daily charging energy is "
        "%.1f MWh battery + %.1f MWh ice, so storage trims local peaks rather than "
        "carrying the carbon-aware shifting."
        % (float(sto["battery_charge_mwh"].sum()), float(sto["ice_charge_mwh"].sum())))

    # 6. stress trade-off
    s1 = stress["summary"].set_index("mode")
    s3 = s1.loc["M3_no_ac_fb"]
    s4 = s1.loc["M4_linked"]
    base_s1 = base["summary"].set_index("mode")
    b1 = base_s1.loc["M1_fixed_task"]
    b4 = base_s1.loc["M4_linked"]
    events.append(
        "**Congested (stress) case trade-off.** With the four south corridors tightened, "
        "M4 reduces curtailment by %.1f%% versus M1 (%.2f vs %.2f MWh) and cost by %.1f%% "
        "(%.0f vs %.0f CNY) while keeping 30/30 tasks on time; emissions rise %.1f%% "
        "(%.0f vs %.0f tCO2) and DC carbon responsibility rises %.1f%% (%.1f vs %.1f t). "
        "Against M3 (no AC feedback) M4 cuts emissions by %.1f%%, curtailment by %.1f%% "
        "and avoids the %.0f CNY SLA penalty that M3 pays."
        % (100.0 * (1.0 - float(s4["curtailment_mwh"]) / float(s1.loc["M1_fixed_task", "curtailment_mwh"])),
           float(s4["curtailment_mwh"]), float(s1.loc["M1_fixed_task", "curtailment_mwh"]),
           100.0 * (1.0 - float(s4["total_cost_incl_sla_cny"]) / float(s1.loc["M1_fixed_task", "total_cost_incl_sla_cny"])),
           float(s4["total_cost_incl_sla_cny"]), float(s1.loc["M1_fixed_task", "total_cost_incl_sla_cny"]),
           100.0 * (float(s4["emissions_t"]) / float(s1.loc["M1_fixed_task", "emissions_t"]) - 1.0),
           float(s4["emissions_t"]), float(s1.loc["M1_fixed_task", "emissions_t"]),
           100.0 * (float(s4["dc_carbon_responsibility_t"]) / float(s1.loc["M1_fixed_task", "dc_carbon_responsibility_t"]) - 1.0),
           float(s4["dc_carbon_responsibility_t"]), float(s1.loc["M1_fixed_task", "dc_carbon_responsibility_t"]),
           100.0 * (1.0 - float(s4["emissions_t"]) / float(s3["emissions_t"])),
           100.0 * (1.0 - float(s4["curtailment_mwh"]) / float(s3["curtailment_mwh"])),
           float(s3["sla_penalty_cny"])))
    # 7. green matching
    events.append(
        "**Green matching (base).** The DC green-matching rate moves from %.2f%% (M1) to "
        "%.2f%% (M4); the shift is small because the same renewable fleet serves the same "
        "total DC energy, but the per-site attribution moves load toward the low-carbon "
        "central bus. System curtailment falls by %.1f%% (%.2f -> %.2f MWh) and system "
        "emissions by %.1f%% (%.0f -> %.0f tCO2)."
        % (100.0 * float(b1["dc_green_matching_rate"]), 100.0 * float(b4["dc_green_matching_rate"]),
           100.0 * (1.0 - float(b4["curtailment_mwh"]) / float(b1["curtailment_mwh"])),
           float(b1["curtailment_mwh"]), float(b4["curtailment_mwh"]),
           100.0 * (1.0 - float(b4["emissions_t"]) / float(b1["emissions_t"])),
           float(b1["emissions_t"]), float(b4["emissions_t"])))
    return events


def export_summary(cases_data, cost_df, mig_df, server_df, matrix_df, storage_df,
                   nodal_df, carbon_df, qa_records, validation):
    base_data = cases_data["base"]
    stress_data = cases_data["stress"]
    n = base_data["n_sites"]
    names = base_data["site_names"]
    rec4 = base_data["modes"]["M4_linked"]
    rec1 = base_data["modes"]["M1_fixed_task"]
    flow4 = migration_matrix(rec4, n)
    L = []

    L.append("# 5-DC writing summary - computing-side and per-site mechanism detail\n")
    L.append("Generated by `v70_lcc_v4/export_computing_details_5dc.py` from the frozen "
             "`results/paper_5dc/exp1_5dc/{base,stress}` outputs only (no model re-run, no "
             "change to `results/paper_final` or `paper/`). The five data centres are "
             "DC-NW (bus 3), DC-N (bus 4), DC-C (bus 9), DC-S (bus 13) and DC-E (bus 14). "
             "Every number below is either landed in those files or derived by an exact "
             "identity that reproduces a landed total; see Section 0, "
             "`field_provenance_5dc.csv` and `qa_details.json`.\n")

    # ---------------- 0. data scope --------------------------------------- #
    L.append("## 0. Data scope and gaps\n")
    prov = pd.read_csv(OUT / "field_provenance_5dc.csv")
    L.append(md_table(["Field", "Status", "Source / note"],
                      [[r["field"], r["status"], "%s - %s" % (r["source"], r["note"])]
                       for _, r in prov.iterrows()]))
    L.append("\nNot-landed fields are **not reconstructed**: the frozen run writes site net "
             "purchase and storage *charging* power, but not the IT/cooling split, storage "
             "discharge, per-site renewable output or SOC trajectories. Figures 6-7 "
             "therefore show landed quantities plus the definitional derivations listed "
             "above (`PUE x compute load`, per-site carbon responsibility, attributed green "
             "energy split into wind / PV, and the migration matrix built from the landed "
             "task schedule).\n")

    # ---------------- 1. case and site setup ------------------------------- #
    L.append("## 1. Case and site setup\n")
    L.append(md_table(
        ["Item", "base", "stress"],
        [["Frozen config", "`configs/base_5dc.json`", "`configs/stress_5dc.json`"],
         ["Case name", base_data["config"]["case_name"], stress_data["config"]["case_name"]],
         ["Slots x dt", "24 x 1 h", "24 x 1 h"],
         ["Daily system load (MWh)", "%.0f" % float(base_data["scenario"]["total_system_load_mwh"]),
          "%.0f" % float(stress_data["scenario"]["total_system_load_mwh"])],
         ["Renewable available (MWh)",
          "%.1f" % float(base_data["scenario"]["total_renewable_available_mwh"]),
          "%.1f" % float(stress_data["scenario"]["total_renewable_available_mwh"])],
         ["Batch energy (MWh)", "%.1f" % float(base_data["scenario"]["total_batch_mwh"]),
          "%.1f" % float(stress_data["scenario"]["total_batch_mwh"])],
         ["Interactive energy (MWh)", "%.0f" % float(base_data["scenario"]["total_interactive_mwh"]),
          "%.0f" % float(stress_data["scenario"]["total_interactive_mwh"])],
         ["Carbon mechanism / price",
          "%s, %.0f CNY/t" % (base_data["config"]["carbon"]["mechanism"],
                              base_data["config"]["carbon"]["carbon_price_cny_per_t"]),
          "%s, %.0f CNY/t" % (stress_data["config"]["carbon"]["mechanism"],
                              stress_data["config"]["carbon"]["carbon_price_cny_per_t"])],
         ["Carbon scope", base_data["config"]["carbon"]["scope"],
          stress_data["config"]["carbon"]["scope"]],
         ["Modes run", "M0 / M1 / M2 / M3 / M4", "M1 / M3 / M4"]]))
    L.append("")
    L.append(_summary_site_table(base_data))
    L.append("\nBoth cases keep identical sites, renewable fleet, workload shape and carbon "
             "price; the stress case only tightens the south corridors (branch ratings "
             "changed on 5 branches) so the difference is network-driven.\n")

    # ---------------- 2. cost decomposition -------------------------------- #
    L.append("## 2. Itemised cost decomposition (CNY)\n")
    cost = {(r["case"], r["mode"]): r for _, r in cost_df.iterrows()}
    header = ["Item"] + ["%s %s" % (case, MODE_SHORT[m])
                         for case in CASES for m in MODES
                         if (case, m) in cost]
    rows = []
    for key, label, fmt in (
            ("generation_cost_cny", "Generation", "%.0f"),
            ("server_cost_cny", "Servers", "%.0f"),
            ("storage_cost_cny", "Storage / cooling", "%.1f"),
            ("migration_cost_cny", "Migration", "%.1f"),
            ("landed_subtotal_cny", "Landed subtotal", "%.0f"),
            ("carbon_price_cost_cny", "Carbon-price term (derived)", "%.0f"),
            ("sla_penalty_cny", "SLA penalty", "%.1f"),
            ("total_incl_sla_cny", "Total incl. SLA", "%.0f"),
            ("grand_total_incl_carbon_cny", "Derived grand total", "%.0f")):
        vals = []
        for case in CASES:
            for m in MODES:
                if (case, m) in cost:
                    vals.append(fmt % cost[(case, m)][key])
        rows.append([label] + vals)
    L.append(md_table(header, rows))
    L.append("")
    L.append(md_table(
        ["Share of derived grand total", "base M1", "base M3", "base M4",
         "stress M1", "stress M3", "stress M4"],
        [[label] + ["%.1f %%" % cost[(case, m)][key]
                    for case in CASES for m in MAIN_MODES if (case, m) in cost]
         for key, label in (
             ("share_generation_pct", "Generation"),
             ("share_server_pct", "Servers"),
             ("share_storage_pct", "Storage / cooling"),
             ("share_migration_pct", "Migration"),
             ("share_carbon_pct", "Carbon-price term"),
             ("share_sla_pct", "SLA penalty"))]))
    L.append("")
    L.append("Notes: the landed subtotal is generation + servers + storage + migration; the "
             "carbon-price term is an ex-ante accounting term (system + DC emissions x "
             "lambda_c) and is reported separately, so the **derived** grand total adds it "
             "to the landed cost with SLA. M0 is the fixed-load benchmark (no storage, no "
             "migration, no carbon price); M2 (base only) is the no-carbon arm. The stress "
             "case has no M0/M2, mirroring the 3-DC stress study.\n")
    # M4 vs M1 marginal rows
    marg = []
    for case in CASES:
        if (case, "M1_fixed_task") not in cost or (case, "M4_linked") not in cost:
            continue
        a = cost[(case, "M1_fixed_task")]
        b = cost[(case, "M4_linked")]
        marg.append([case, "%.0f" % a["landed_subtotal_cny"],
                     "%.0f" % b["landed_subtotal_cny"],
                     "%+.1f%%" % (100.0 * (b["landed_subtotal_cny"] / a["landed_subtotal_cny"] - 1.0)),
                     "%.0f" % a["total_incl_sla_cny"], "%.0f" % b["total_incl_sla_cny"],
                     "%+.1f%%" % (100.0 * (b["total_incl_sla_cny"] / a["total_incl_sla_cny"] - 1.0))])
    L.append(md_table(["Case", "M1 landed subtotal", "M4 landed subtotal", "Change",
                       "M1 total incl. SLA", "M4 total incl. SLA", "Change"], marg))
    L.append("")

    # ---------------- 3. migration matrix ---------------------------------- #
    L.append("## 3. Cross-site batch migration matrix (MWh)\n")
    L.append("The full 5x5 origin x execution matrix. The diagonal is the energy executed "
             "at the **origin** site (no migration); off-diagonal entries are cross-site "
             "migration. Row sums are executed energy by origin, column sums are executed "
             "energy by execution site. All entries are derived from the landed "
             "`task_schedule.csv` joined to `tasks.csv` (origin site).\n")
    mig_rows = {}
    for case in CASES:
        recm = cases_data[case]["modes"]["M4_linked"]
        fm = migration_matrix(recm, n)
        mig_rows[case] = fm
    for case in CASES:
        fm = mig_rows[case]
        L.append("### %s case, M4 linked\n" % case.capitalize())
        rows = []
        for i, name in enumerate(names):
            rows.append([name] + ["%.2f" % fm[i, j] for j in range(n)]
                        + ["%.2f" % fm[i].sum()])
        rows.append(["**Destination total**"] + ["%.2f" % fm[:, j].sum() for j in range(n)]
                    + ["**%.2f**" % fm.sum()])
        L.append(md_table(["From \\ To"] + list(names) + ["Origin total"], rows))
        off = fm.copy()
        np.fill_diagonal(off, 0.0)
        L.append("\nShifted (off-diagonal) energy = **%.2f MWh = %.1f%%** of the %.2f MWh "
                 "daily batch; the origin-site (diagonal) share is %.1f%%.\n"
                 % (off.sum(), 100.0 * off.sum() / fm.sum(), fm.sum(),
                    100.0 * np.trace(fm) / fm.sum()))
        site_rows = []
        for i, name in enumerate(names):
            exported = off[i].sum()
            imported = off[:, i].sum()
            site_rows.append([name, "%.2f" % fm[i].sum(), "%.2f" % fm[i, i],
                              "%.2f" % exported, "%.2f" % imported,
                              "%.2f" % (imported - exported),
                              "%.2f" % (100.0 * exported / fm[i].sum() if fm[i].sum() else 0.0)])
        L.append(md_table(["Site", "Originated", "Executed locally", "Exported",
                           "Imported", "Net import", "Export share of origin (%)"],
                          site_rows))
        L.append("")
    # fixed-task note
    f1 = migration_matrix(rec1, n)
    L.append("M1 fixed-task matrix: diagonal = %s MWh; off-diagonal = %.2f MWh. M1 "
             "re-partitions the daily batch into %d local fixed jobs pinned to their "
             "origin site, so migration is structurally zero.\n"
             % (" / ".join("%.2f" % f1[i, i] for i in range(n)),
                float(f1.sum() - np.trace(f1)), len(rec1["tasks"])))

    # task delay table
    L.append("### Task delay and throughput\n")
    rows = []
    for case in CASES:
        for mode in MAIN_MODES:
            r = mig_df[(mig_df["case"] == case) & (mig_df["mode"] == mode)]
            if r.empty:
                continue
            r = r.iloc[0]
            rows.append([case, MODE_LABEL[mode], "%d" % r["tasks_total"],
                         "%.2f" % r["batch_mwh"], "%.2f" % r["migrated_mwh"],
                         "%.1f %%" % r["migrated_share_pct"],
                         "%d / %d" % (r["migrated_tasks"], r["tasks_total"]),
                         "%.2f / %.0f" % (r["turnaround_mean_h"], r["turnaround_max_h"]),
                         "%.0f" % r["lateness_max_h"], "%d" % r["tasks_on_time"],
                         "%.2f" % r["migration_overhead_mwh"],
                         "%.1f" % r["migration_cost_cny"]])
    L.append(md_table(["Case", "Mode", "Tasks", "Batch (MWh)", "Migrated (MWh)",
                       "Migrated share", "Migrated tasks", "Turnaround mean / max (h)",
                       "Max lateness (h)", "On time", "Overhead (MWh)", "Cost (CNY)"],
                      rows))
    L.append("")

    # ---------------- 4. servers ------------------------------------------ #
    L.append("## 4. Active-server statistics (server-h and server counts)\n")
    L.append("`server-h` is the sum of online servers over the 24 one-hour slots; the mean "
             "and peak columns are server counts. The M4 column is the proposed linked "
             "policy, M1 the fixed-task reference.\n")
    rows = []
    for case in CASES:
        for name in names:
            s1 = server_df[(server_df["case"] == case) & (server_df["mode"] == "M1_fixed_task")
                           & (server_df["site"] == name)].iloc[0]
            s4 = server_df[(server_df["case"] == case) & (server_df["mode"] == "M4_linked")
                           & (server_df["site"] == name)].iloc[0]
            rows.append([case, name, "%.1f" % s1["mean_servers"], "%.1f" % s4["mean_servers"],
                         _pct(s4["mean_servers"], s1["mean_servers"]),
                         "%.0f" % s1["peak_servers"], "%.0f" % s4["peak_servers"],
                         _pct(s4["peak_servers"], s1["peak_servers"]),
                         "%.0f" % s1["server_h"], "%.0f" % s4["server_h"],
                         _pct(s4["server_h"], s1["server_h"])])
        sys_rows = mig_df[(mig_df["case"] == case)
                          & (mig_df["mode"].isin(["M1_fixed_task", "M4_linked"]))].set_index("mode")
        if len(sys_rows) == 2:
            a, b = sys_rows.loc["M1_fixed_task"], sys_rows.loc["M4_linked"]
            rows.append([case, "**System**", "%.1f" % a["servers_mean_system"],
                         "%.1f" % b["servers_mean_system"],
                         _pct(b["servers_mean_system"], a["servers_mean_system"]),
                         "%.0f" % a["servers_peak_system"], "%.0f" % b["servers_peak_system"],
                         _pct(b["servers_peak_system"], a["servers_peak_system"]),
                         "%.0f" % a["server_h_system"], "%.0f" % b["server_h_system"],
                         _pct(b["server_h_system"], a["server_h_system"])])
    L.append(md_table(["Case", "Site", "M1 mean", "M4 mean", "Mean change", "M1 peak",
                       "M4 peak", "Peak change", "M1 server-h", "M4 server-h",
                       "server-h change"], rows))
    L.append("\nM3 (no AC feedback) uses the same day-ahead capacity plan as M4 in both "
             "cases, so its server-h totals coincide with M4; the difference between M3 "
             "and M4 is the AC-feasible redispatch, not the capacity plan.\n")

    # ---------------- 5. storage windows ---------------------------------- #
    L.append("## 5. Storage charging windows per site\n")
    L.append("Windows list the slots with positive charging power (`h02-h04` = slots 2-4). "
             "`P` is the average percentile of the charging-hour nodal intensity inside "
             "that site's own daily distribution (P0 = the cleanest hour of the day).\n")
    rows = []
    for case in CASES:
        for name in names:
            r = storage_df[(storage_df["case"] == case)
                           & (storage_df["mode"] == "M4_linked")
                           & (storage_df["site"] == name)]
            if r.empty:
                continue
            r = r.iloc[0]
            rows.append([case, name,
                         "%.2f" % r["battery_charge_mwh"],
                         r["battery_windows"],
                         "%.2f @ h%02d" % (r["battery_peak_mw"], r["battery_peak_slot"])
                         if r["battery_charge_mwh"] > 1e-6 else "-",
                         "%.2f" % r["ice_charge_mwh"], r["ice_windows"],
                         "%.2f @ h%02d" % (r["ice_peak_mw"], r["ice_peak_slot"])
                         if r["ice_charge_mwh"] > 1e-6 else "-",
                         ("P%.0f" % r["charging_ci_percentile"])
                         if np.isfinite(r["charging_ci_percentile"]) else "-"])
    L.append(md_table(["Case", "Site", "Battery charge (MWh)", "Battery windows",
                       "Battery peak (MW @ h)", "Ice charge (MWh)", "Ice windows",
                       "Ice peak (MW @ h)", "Charging CI percentile"], rows))
    L.append("")
    # M1 comparison sentence
    m1_batt = float(storage_df[(storage_df["case"] == "base")
                               & (storage_df["mode"] == "M1_fixed_task")]["battery_charge_mwh"].sum())
    m4_batt = float(storage_df[(storage_df["case"] == "base")
                               & (storage_df["mode"] == "M4_linked")]["battery_charge_mwh"].sum())
    m1_ice = float(storage_df[(storage_df["case"] == "base")
                              & (storage_df["mode"] == "M1_fixed_task")]["ice_charge_mwh"].sum())
    m4_ice = float(storage_df[(storage_df["case"] == "base")
                              & (storage_df["mode"] == "M4_linked")]["ice_charge_mwh"].sum())
    dc_energy = float(base_data["modes"]["M4_linked"]["metrics"].get("dc_energy_mwh", 1.0))
    charge_share = 100.0 * (m4_batt + m4_ice) / dc_energy if dc_energy else 0.0
    L.append("Base-case charging totals: M1 %.2f MWh battery + %.2f MWh ice; M4 %.2f MWh "
             "battery + %.2f MWh ice. M1 windows are in `storage_windows_5dc.csv`. The "
             "M4 charging energy is %.1f%% of the daily DC electric energy, so storage "
             "trims peaks and fills local valleys rather than carrying the carbon-aware "
             "shifting.\n"
             % (m1_batt, m1_ice, m4_batt, m4_ice, charge_share))

    # ---------------- 6. nodal carbon extremes + responsibility ----------- #
    L.append("## 6. Nodal carbon intensity and five-site carbon responsibility\n")
    L.append("### 6.1 Fourteen-node extremes (base and stress, M4)\n")
    rows = []
    for b in range(1, 15):
        rb = nodal_df[(nodal_df["case"] == "base") & (nodal_df["mode"] == "M4_linked")
                      & (nodal_df["bus"] == b)].iloc[0]
        rs = nodal_df[(nodal_df["case"] == "stress") & (nodal_df["mode"] == "M4_linked")
                      & (nodal_df["bus"] == b)].iloc[0]
        tag = rb["site"] if isinstance(rb["site"], str) and rb["site"] else "-"
        rows.append(["%d" % b, tag,
                     "%.4f" % rb["min_t_per_mwh"], "%.4f" % rb["max_t_per_mwh"],
                     "%.4f" % rb["peak_valley_t_per_mwh"],
                     "%.4f" % rs["min_t_per_mwh"], "%.4f" % rs["max_t_per_mwh"],
                     "%.4f" % rs["peak_valley_t_per_mwh"]])
    L.append(md_table(["Bus", "Site", "base min", "base max", "base peak-valley",
                       "stress min", "stress max", "stress peak-valley"], rows))
    L.append("")
    # system level extremes
    grid4 = nodal_grid(rec4)
    sys4 = np.nanmean(grid4, axis=0)
    gmin_i = np.unravel_index(np.nanargmin(grid4), grid4.shape)
    gmax_i = np.unravel_index(np.nanargmax(grid4), grid4.shape)
    storec4 = cases_data["stress"]["modes"]["M4_linked"]
    grids = nodal_grid(storec4)
    syss = np.nanmean(grids, axis=0)
    gmin_s = np.unravel_index(np.nanargmin(grids), grids.shape)
    gmax_s = np.unravel_index(np.nanargmax(grids), grids.shape)
    L.append("**System-level extremes.**\n")
    L.append(md_table(
        ["Quantity", "base M4", "stress M4"],
        [["Global minimum (tCO2/MWh)", "%.4f (bus %d, slot %02d)"
          % (grid4[gmin_i], gmin_i[0] + 1, gmin_i[1]),
          "%.4f (bus %d, slot %02d)" % (grids[gmin_s], gmin_s[0] + 1, gmin_s[1])],
         ["Global maximum (tCO2/MWh)", "%.4f (bus %d, slot %02d)"
          % (grid4[gmax_i], gmax_i[0] + 1, gmax_i[1]),
          "%.4f (bus %d, slot %02d)" % (grids[gmax_s], gmax_s[0] + 1, gmax_s[1])],
         ["System-average minimum (tCO2/MWh)", "%.4f @ slot %02d"
          % (sys4.min(), int(np.argmin(sys4))),
          "%.4f @ slot %02d" % (syss.min(), int(np.argmin(syss)))],
         ["System-average maximum (tCO2/MWh)", "%.4f @ slot %02d"
          % (sys4.max(), int(np.argmax(sys4))),
          "%.4f @ slot %02d" % (syss.max(), int(np.argmax(syss)))],
         ["System-average peak-valley (tCO2/MWh)", "%.4f" % (sys4.max() - sys4.min()),
          "%.4f" % (syss.max() - syss.min())],
         ["Largest bus peak-valley (tCO2/MWh)",
          "%.4f (bus %d)" % (
              nodal_df[(nodal_df["case"] == "base") & (nodal_df["mode"] == "M4_linked")]
              ["peak_valley_t_per_mwh"].max(),
              int(nodal_df[(nodal_df["case"] == "base") & (nodal_df["mode"] == "M4_linked")]
                  .sort_values("peak_valley_t_per_mwh")["bus"].iloc[-1])),
          "%.4f (bus %d)" % (
              nodal_df[(nodal_df["case"] == "stress") & (nodal_df["mode"] == "M4_linked")]
              ["peak_valley_t_per_mwh"].max(),
              int(nodal_df[(nodal_df["case"] == "stress") & (nodal_df["mode"] == "M4_linked")]
                  .sort_values("peak_valley_t_per_mwh")["bus"].iloc[-1]))]]))
    neg = nodal_df[(nodal_df["case"] == "base") & (nodal_df["mode"] == "M4_linked")
                   & (nodal_df["n_negative_slots"] > 0)]
    L.append("\nCaveat: bus 1 is the slack bus with zero load. Reverse-flow allocation gives "
             "it negative nodal intensities on %d slot(s) in base M4 (minimum %.4f "
             "tCO2/MWh). These entries do not enter any DC carbon responsibility (bus 1 is "
             "not a site bus) and must not be read as physical negative emissions; the "
             "heatmap of Fig. 7a uses a diverging scale centred at zero for exactly this "
             "reason.\n"
             % (int(neg["n_negative_slots"].sum()) if len(neg) else 0,
                float(neg["min_t_per_mwh"].min()) if len(neg) else 0.0))

    L.append("### 6.2 Five-site carbon responsibility distribution (tCO2/day)\n")
    rows = []
    for i, name in enumerate(names):
        vals = {}
        for case in CASES:
            for mode in ("M1_fixed_task", "M4_linked"):
                r = carbon_df[(carbon_df["case"] == case) & (carbon_df["mode"] == mode)
                              & (carbon_df["site"] == name)].iloc[0]
                vals[(case, mode)] = r
        rows.append([name,
                     "%.2f" % vals[("base", "M1_fixed_task")]["carbon_t"],
                     "%.2f" % vals[("base", "M4_linked")]["carbon_t"],
                     _pct(vals[("base", "M4_linked")]["carbon_t"],
                          vals[("base", "M1_fixed_task")]["carbon_t"]),
                     "%.2f" % vals[("stress", "M1_fixed_task")]["carbon_t"],
                     "%.2f" % vals[("stress", "M4_linked")]["carbon_t"],
                     _pct(vals[("stress", "M4_linked")]["carbon_t"],
                          vals[("stress", "M1_fixed_task")]["carbon_t"]),
                     "%.4f" % vals[("base", "M4_linked")]["mean_ci_t_per_mwh"],
                     "%.1f %%" % vals[("base", "M4_linked")]["carbon_share_pct"]])
    totals = {}
    for case in CASES:
        for mode in ("M1_fixed_task", "M4_linked"):
            totals[(case, mode)] = float(
                carbon_df[(carbon_df["case"] == case) & (carbon_df["mode"] == mode)]["carbon_t"].sum())
    rows.append(["**Total**", "%.2f" % totals[("base", "M1_fixed_task")],
                 "%.2f" % totals[("base", "M4_linked")],
                 _pct(totals[("base", "M4_linked")], totals[("base", "M1_fixed_task")]),
                 "%.2f" % totals[("stress", "M1_fixed_task")],
                 "%.2f" % totals[("stress", "M4_linked")],
                 _pct(totals[("stress", "M4_linked")], totals[("stress", "M1_fixed_task")]),
                 "-", "100.0 %"])
    L.append(md_table(["Site", "base M1", "base M4", "base change", "stress M1",
                       "stress M4", "stress change", "base M4 mean CI (t/MWh)",
                       "base M4 share"], rows))
    L.append("\nThe distribution follows the nodal signal: the central site on bus 9 has "
             "the lowest daily mean intensity, so the linked policy loads it more while "
             "cutting the north-western site; total responsibility falls in the base case "
             "and stays essentially flat in the congested stress case, where the gain is "
             "cost and SLA rather than carbon.\n")

    # ---------------- 7. hourly extremes and key events -------------------- #
    L.append("## 7. Hourly window extremes and key events\n")
    hourly = pd.read_csv(OUT / "hourly_dc_profile_base_5dc.csv")
    h4 = hourly[hourly["mode"] == "M4_linked"]
    per_slot = h4.groupby("slot").agg(net=("net_purchase_mw", "sum"),
                                      carbon=("dc_carbon_resp_t", "sum"),
                                      mig=("batch_migrated_in_mwh", "sum"))
    L.append(md_table(
        ["Quantity (base, M4)", "Minimum", "Maximum"],
        [["Total DC net purchase (MW)", "%.2f @ slot %02d" % (per_slot["net"].min(),
                                                              int(per_slot["net"].idxmin())),
          "%.2f @ slot %02d" % (per_slot["net"].max(), int(per_slot["net"].idxmax()))],
         ["Total DC carbon responsibility (t/h)",
          "%.2f @ slot %02d" % (per_slot["carbon"].min(), int(per_slot["carbon"].idxmin())),
          "%.2f @ slot %02d" % (per_slot["carbon"].max(), int(per_slot["carbon"].idxmax()))],
         ["Hourly cross-site migration (MWh)", "%.2f @ slot %02d"
          % (per_slot["mig"].min(), int(per_slot["mig"].idxmin())),
          "%.2f @ slot %02d" % (per_slot["mig"].max(), int(per_slot["mig"].idxmax()))]]))
    L.append("")
    L.append("### Key events ready to write\n")
    for i, ev in enumerate(build_key_events(cases_data, carbon_df, storage_df),
                           start=1):
        L.append("%d. %s\n" % (i, ev))

    # ---------------- 8. draft sentences ----------------------------------- #
    L.append("## 8. Draft sentences (numbers ready to paste)\n")
    sbase = base_data["summary"].set_index("mode")
    sstress = stress_data["summary"].set_index("mode")
    b1r, b4r = sbase.loc["M1_fixed_task"], sbase.loc["M4_linked"]
    st1, st4 = sstress.loc["M1_fixed_task"], sstress.loc["M4_linked"]
    off4 = flow4.copy()
    np.fill_diagonal(off4, 0.0)
    L.append("- Across the frozen 5-DC base case the linked policy relocates %.1f MWh "
             "(%.1f%% of the %.1f MWh daily batch) across the five sites, with a mean "
             "turnaround of %.1f h and no deadline violation (%d/%d tasks on time)."
             % (off4.sum(), 100.0 * off4.sum() / flow4.sum(), flow4.sum(),
                float(mig_df[(mig_df["case"] == "base")
                             & (mig_df["mode"] == "M4_linked")]["turnaround_mean_h"].iloc[0]),
                int(b4r["tasks_on_time"]), int(b4r["tasks_total"])))
    L.append("- Mean online servers fall from %.0f to %.0f (%.1f%%) and capacity from "
             "%.0f to %.0f server-h (%.1f%%), while the simultaneous five-site peak falls "
             "less, from %.0f to %.0f servers (%.1f%%): the plan harvests temporal "
             "diversity rather than shedding capacity."
             % (mig_df[(mig_df["case"] == "base") & (mig_df["mode"] == "M1_fixed_task")]
                ["servers_mean_system"].iloc[0],
                mig_df[(mig_df["case"] == "base") & (mig_df["mode"] == "M4_linked")]
                ["servers_mean_system"].iloc[0],
                100.0 * (float(mig_df[(mig_df["case"] == "base")
                                      & (mig_df["mode"] == "M4_linked")]
                               ["servers_mean_system"].iloc[0])
                         / float(mig_df[(mig_df["case"] == "base")
                                        & (mig_df["mode"] == "M1_fixed_task")]
                                 ["servers_mean_system"].iloc[0]) - 1.0),
                float(mig_df[(mig_df["case"] == "base") & (mig_df["mode"] == "M1_fixed_task")]
                      ["server_h_system"].iloc[0]),
                float(mig_df[(mig_df["case"] == "base") & (mig_df["mode"] == "M4_linked")]
                      ["server_h_system"].iloc[0]),
                100.0 * (float(mig_df[(mig_df["case"] == "base")
                                      & (mig_df["mode"] == "M4_linked")]["server_h_system"].iloc[0])
                         / float(mig_df[(mig_df["case"] == "base")
                                        & (mig_df["mode"] == "M1_fixed_task")]
                                 ["server_h_system"].iloc[0]) - 1.0),
                float(mig_df[(mig_df["case"] == "base") & (mig_df["mode"] == "M1_fixed_task")]
                      ["servers_peak_system"].iloc[0]),
                float(mig_df[(mig_df["case"] == "base") & (mig_df["mode"] == "M4_linked")]
                      ["servers_peak_system"].iloc[0]),
                100.0 * (float(mig_df[(mig_df["case"] == "base")
                                      & (mig_df["mode"] == "M4_linked")]
                               ["servers_peak_system"].iloc[0])
                         / float(mig_df[(mig_df["case"] == "base")
                                        & (mig_df["mode"] == "M1_fixed_task")]
                                 ["servers_peak_system"].iloc[0]) - 1.0)))
    L.append("- DC carbon responsibility falls from %.1f to %.1f tCO2 (%.1f%%), a larger "
             "relative drop than the %.1f%% fall in system emissions, because the shifted "
             "load also lands on lower-intensity buses."
             % (float(b1r["dc_carbon_responsibility_t"]),
                float(b4r["dc_carbon_responsibility_t"]),
                100.0 * (float(b4r["dc_carbon_responsibility_t"])
                         / float(b1r["dc_carbon_responsibility_t"]) - 1.0),
                100.0 * (float(b4r["emissions_t"]) / float(b1r["emissions_t"]) - 1.0)))
    L.append("- In the congested stress case the linked policy keeps 30/30 tasks on time "
             "at %.0f CNY (-%.1f%% versus M1) at the price of %+.1f%% emissions and "
             "%+.1f%% DC carbon responsibility; against M3 it avoids the %.0f CNY SLA "
             "penalty and cuts emissions by %.1f%%."
             % (float(st4["total_cost_incl_sla_cny"]),
                100.0 * (1.0 - float(st4["total_cost_incl_sla_cny"])
                         / float(st1["total_cost_incl_sla_cny"])),
                100.0 * (float(st4["emissions_t"]) / float(st1["emissions_t"]) - 1.0),
                100.0 * (float(st4["dc_carbon_responsibility_t"])
                         / float(st1["dc_carbon_responsibility_t"]) - 1.0),
                float(sstress.loc["M3_no_ac_fb", "sla_penalty_cny"]),
                100.0 * (1.0 - float(st4["emissions_t"])
                         / float(sstress.loc["M3_no_ac_fb", "emissions_t"]))))
    L.append("- The central bus 9 site is the carbon sink of the fleet (daily mean %.4f "
             "tCO2/MWh versus %.4f at the north-western site); its carbon responsibility "
             "share rises from %.1f%% (M1) to %.1f%% (M4) in the base case even though the "
             "total falls."
             % (float(carbon_df[(carbon_df["case"] == "base") & (carbon_df["mode"] == "M4_linked")
                                & (carbon_df["site"] == "DC-C")]["mean_ci_t_per_mwh"].iloc[0]),
                float(carbon_df[(carbon_df["case"] == "base") & (carbon_df["mode"] == "M4_linked")
                                & (carbon_df["site"] == "DC-NW")]["mean_ci_t_per_mwh"].iloc[0]),
                float(carbon_df[(carbon_df["case"] == "base") & (carbon_df["mode"] == "M1_fixed_task")
                                & (carbon_df["site"] == "DC-C")]["carbon_share_pct"].iloc[0]),
                float(carbon_df[(carbon_df["case"] == "base") & (carbon_df["mode"] == "M4_linked")
                                & (carbon_df["site"] == "DC-C")]["carbon_share_pct"].iloc[0])))

    # ---------------- 9. figure QA and captions ---------------------------- #
    L.append("")
    L.append("## 9. Figure QA record and captions\n")
    L.append(md_table(
        ["Figure", "DPI", "PNG px", "Texts", "Overlaps", "Outside", "CJK", "OK"],
        [[r["name"], "%d" % r["dpi_requested"],
          "%dx%d" % tuple(r["png_px"]) if r["png_px"] else "-",
          "%d" % r["n_texts"], "%d" % r["n_text_overlaps"],
          "%d" % r["n_text_outside"], "%d" % r["n_cjk_texts"], str(r["ok"])]
         for r in qa_records]))
    L.append("\nFigure QA: overlaps=0 and outside=0 required; data-identity validation "
             "%d/%d checks passed. Full record: `qa_details.json`.\n"
             % (sum(1 for v in validation if v["ok"]), len(validation)))
    L.append("Figure files: `results/paper_5dc/figures_en/fig6_5dc_spatiotemporal_dispatch"
             ".{png,pdf}` and `results/paper_5dc/figures_en/fig7_5dc_nodal_carbon_migration"
             ".{png,pdf}`, both 300 dpi.\n")
    L.append("**Fig. 6 caption draft.** Five-site spatiotemporal dispatch in the base case: "
             "for each data centre (rows), the left column shows the hourly electricity "
             "balance under M4 (net grid purchase, wind and PV energy attributed to the "
             "site, battery and ice-storage charging, and the PUE x compute load), and the "
             "right column compares the M1 and M4 compute schedules (batch execution, net "
             "migrated-in energy and online servers).\n")
    L.append("**Fig. 7 caption draft.** Carbon-aware spatiotemporal coordination: (a) "
             "nodal carbon intensity of the 14 IEEE buses over the day under M4, with the "
             "five site buses highlighted (a diverging scale centred at zero keeps the "
             "slack-bus reverse-flow values visible); (b) daily carbon responsibility of "
             "the five data centres under M1 and M4 in the base and stress cases; (c) "
             "cross-site batch migration flows under M4 in the base case, with arrow width "
             "and labels in MWh.\n")

    (OUT / "SUMMARY_FOR_WRITING_5DC.md").write_text("\n".join(L), encoding="utf-8")
    return OUT / "SUMMARY_FOR_WRITING_5DC.md"


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def build(verify=False, with_figures=True):
    OUT.mkdir(parents=True, exist_ok=True)
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    cases_data = {case: load_case(case) for case in CASES}

    cost_df = export_cost_breakdown(cases_data)
    mig_df, server_df, matrix_df, mig_detail = export_migration_and_servers(cases_data)
    storage_df = export_storage_windows(cases_data)
    nodal_df, carbon_df = export_nodal_carbon(cases_data)
    export_hourly_profile(cases_data)
    export_field_provenance(cases_data)
    validation = run_validation(cases_data)

    set_style()
    qa_records = []
    if with_figures:
        qa_records = run_figure_qa([(FIG6_NAME, fig6(cases_data)),
                                    (FIG7_NAME, fig7(cases_data))])
    ok_fig = all(r["ok"] for r in qa_records) if qa_records else True
    ok_val = all(v["ok"] for v in validation)
    qa_payload = {
        "generated_by": "v70_lcc_v4/export_computing_details_5dc.py",
        "reference": "v70_lcc_v4/export_computing_details.py (3-DC version)",
        "source": "results/paper_5dc/exp1_5dc/{base,stress}",
        "figure_dir": "results/paper_5dc/figures_en",
        "dpi": FIG_DPI,
        "figures": qa_records,
        "validation": validation,
        "checks": {
            "dpi_300": all((r.get("png_dpi") and all(abs(v - FIG_DPI) <= 1.0
                                                     for v in r["png_dpi"]))
                           for r in qa_records) if qa_records else None,
            "text_overlaps_zero": all(r["n_text_overlaps"] == 0 for r in qa_records)
            if qa_records else None,
            "text_outside_zero": all(r["n_text_outside"] == 0 for r in qa_records)
            if qa_records else None,
            "cjk_texts_zero": all(r["n_cjk_texts"] == 0 for r in qa_records)
            if qa_records else None,
            "data_identities": ok_val,
        },
        "ok": bool(ok_fig and ok_val),
    }
    (OUT / "qa_details.json").write_text(
        json.dumps(qa_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = export_summary(cases_data, cost_df, mig_df, server_df, matrix_df,
                             storage_df, nodal_df, carbon_df, qa_records, validation)

    files = sorted(p.relative_to(ROOT) for p in OUT.iterdir() if p.is_file())
    files += sorted(p.relative_to(ROOT) for p in FIG_DIR.glob("fig6_5dc_*"))
    files += sorted(p.relative_to(ROOT) for p in FIG_DIR.glob("fig7_5dc_*"))
    print("[export] %d files" % len(files))
    for f in files:
        print("   ", f)
    print("[qa] figures ok=%s | data identities ok=%s | summary=%s"
          % (ok_fig, ok_val, summary.relative_to(ROOT)))
    if verify and not (ok_fig and ok_val):
        return 1
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true",
                        help="exit 1 when figure QA or a data identity fails")
    parser.add_argument("--no-figures", action="store_true",
                        help="skip figure generation (data/summary only, for debugging)")
    args = parser.parse_args(argv)
    return build(verify=args.verify, with_figures=not args.no_figures)


if __name__ == "__main__":
    sys.exit(main())
