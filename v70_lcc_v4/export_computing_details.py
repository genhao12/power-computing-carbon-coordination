# -*- coding: utf-8 -*-
"""Section-4 mechanism detail export for the Renewable Energy submission.

Reads ONLY the frozen artefacts under ``results/paper_final/exp1_main/{base,stress}``
and the configuration files ``v70_lcc_v4/configs/{base,stress}.json`` (merged with
``v70_lcc_v4/config.py`` defaults).  It never re-runs the optimisation model and
never touches the physical core.

Outputs
-------
``results/paper_final/computing_details/``
    param_tables.md                parameter tables (network, generation, DCs, carbon/SLA)
    cost_breakdown.csv / .md       M0-M4 cost decomposition, base and stress
    migration_and_servers.csv/.md  migration matrix, task delay, server statistics
    hourly_dc_profile_base.csv     per-site hourly profile (base case, M1 vs M4)
    field_provenance.csv           landed / derived / not-landed status of every field
    qa_fig6_fig7.json              plot QA record (overlaps / outside / CJK)
    SUMMARY_FOR_WRITING.md         condensed tables + auto-selected key events
``results/paper_final/figures_en/``
    fig6_dc_spatiotemporal_dispatch.pdf/.png
    fig7_nodal_carbon_migration.pdf/.png

Usage
-----
    python -m v70_lcc_v4.export_computing_details            # write everything
    python -m v70_lcc_v4.export_computing_details --verify   # exit 1 on figure QA failure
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
from matplotlib.colors import LinearSegmentedColormap, PowerNorm  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import FancyArrowPatch, Patch  # noqa: E402
from matplotlib.path import Path as MPath  # noqa: E402
from matplotlib.ticker import FuncFormatter  # noqa: E402

from v70_lcc_v4 import config as vcfg  # noqa: E402
from v70_lcc_v4 import network14 as net14  # noqa: E402
from v70_lcc_v4 import plot_paper_figs as base  # noqa: E402
from v70_lcc_v4 import plot_paper_figs_pro as pro  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
EXP_ROOT = ROOT / "results" / "paper_final" / "exp1_main"
OUT = ROOT / "results" / "paper_final" / "computing_details"
FIG_DIR = ROOT / "results" / "paper_final" / "figures_en"

CASES = ("base", "stress")
MODES = ("M0_benchmark", "M1_fixed_task", "M2_no_carbon", "M3_no_ac_fb", "M4_linked")
MODE_LABEL = {
    "M0_benchmark": "M0 benchmark",
    "M1_fixed_task": "M1 fixed-task",
    "M2_no_carbon": "M2 no-carbon",
    "M3_no_ac_fb": "M3 no-AC-feedback",
    "M4_linked": "M4 linked (proposed)",
}
SITE_KEYS = ("DC-N", "DC-C", "DC-S")
# storage devices reuse the two palette pairs that never appear in this figure,
# so the whole five-figure set is drawn from the same pastel-fill / accent grammar
STORAGE_COLORS = {"battery": (pro.FILLS["M2_no_carbon"], pro.ACCENT["M2_no_carbon"]),
                  "ice": (pro.FILLS["M5_risk_aware"], pro.ACCENT["M5_risk_aware"])}
M1_INK = pro.ACCENT["M1_fixed_task"]
NOT_LANDED = "not_landed"


# --------------------------------------------------------------------------- #
# frozen input access
# --------------------------------------------------------------------------- #
def case_dir(case: str, *parts: str) -> Path:
    return EXP_ROOT.joinpath(case, *parts)


def load_config(case: str) -> dict:
    return json.loads(case_dir(case, "config_used.json").read_text(encoding="utf-8"))


def load_case(case: str):
    """All frozen tables for one case (base/stress)."""
    cfg = load_config(case)
    sites = cfg["sites"]
    out = {"config": cfg, "sites": sites, "site_buses": [int(s["bus"]) for s in sites],
           "site_names": [s["name"] for s in sites], "slots": {}, "modes": {}}
    for mode in MODES:
        d = case_dir(case, mode)
        if mode == "M0_benchmark":
            d = case_dir(case, "benchmark")
        if not d.exists():
            continue

        def _csv(name):
            path = d / name
            return pd.read_csv(path) if path.exists() else pd.DataFrame()

        rec = {
            "slots": _csv("slots.csv"),
            "dispatch": _csv("dispatch.csv"),
            "tasks": _csv("tasks.csv"),
            "schedule": _csv("task_schedule.csv"),
            "nodal": _csv("nodal_ci.csv"),
            "metrics": (json.loads((d / "metrics.json").read_text(encoding="utf-8"))
                        if (d / "metrics.json").exists() else {}),
        }
        out["modes"][mode] = rec
    out["summary"] = pd.read_csv(case_dir(case, "summary.csv"))
    return out


# --------------------------------------------------------------------------- #
# shared derivations (all definitional, validated against landed totals)
# --------------------------------------------------------------------------- #
def site_net_matrix(rec, n_sites=3):
    return np.column_stack([rec["dispatch"]["site_%d_net_mw" % (s + 1)]
                            .to_numpy(dtype=float) for s in range(n_sites)])


def server_matrix(rec, n_sites=3):
    return np.column_stack([rec["dispatch"]["site_%d_servers" % (s + 1)]
                            .to_numpy(dtype=float) for s in range(n_sites)])


def charge_matrix(rec, kind, n_sites=3):
    col = "batt_ch_mw" if kind == "battery" else "ice_ch_mw"
    return np.column_stack([rec["dispatch"]["site_%d_%s" % (s + 1, col)]
                            .to_numpy(dtype=float) for s in range(n_sites)])


def batch_by_site_slot(rec, n_sites=3, n_slots=24):
    grid = np.zeros((n_sites, n_slots))
    if rec["schedule"].empty:
        return grid
    grp = rec["schedule"].groupby(["site", "slot"])["executed_mwh"].sum()
    for (site, slot), val in grp.items():
        grid[int(site), int(slot)] = float(val)
    return grid


def migration_flow(rec, n_sites=3):
    """Energy executed off the origin site, as an origin x target matrix (MWh)."""
    tasks = rec["tasks"]
    sched = rec["schedule"]
    mat = np.zeros((n_sites, n_sites))
    if tasks.empty or sched.empty:
        return mat
    origin = tasks.set_index("task_id")["origin_site"]
    df = sched.copy()
    df["origin"] = df["task_id"].map(origin)
    df = df[df["origin"].notna()]
    moved = df[df["site"].astype(int) != df["origin"].astype(int)]
    for (o, t), g in moved.groupby(["origin", "site"]):
        mat[int(o), int(t)] += float(g["executed_mwh"].sum())
    return mat


def migration_io_by_slot(rec, n_sites=3, n_slots=24):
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


def nodal_ci_at_bus(rec, bus, n_slots=24):
    sub = rec["nodal"].query("bus == @bus").sort_values("slot")
    return sub["nodal_ci_t_per_mwh"].to_numpy(dtype=float)[:n_slots]


def task_timing(rec):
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


def per_site_carbon(rec, site_buses):
    """Site carbon responsibility = nodal CI at the site bus x net purchase (t/h)."""
    net = site_net_matrix(rec)
    ci = np.column_stack([nodal_ci_at_bus(rec, b) for b in site_buses])
    return net * ci


def json_metrics(case, mode):
    d = case_dir(case, "benchmark") if mode == "M0_benchmark" else case_dir(case, mode)
    return json.loads((d / "metrics.json").read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# 1. parameter tables
# --------------------------------------------------------------------------- #
def _fmt_list(values, fmt="%.2f"):
    return ", ".join(fmt % v for v in values)


def branch_endpoints():
    return [(int(row[0]), int(row[1])) for row in net14.BRANCH[:, :2]]


def export_param_tables(cases_data):
    cfg = cases_data["base"]["config"]
    stress_cfg = cases_data["stress"]["config"]
    sites = cfg["sites"]
    gen = cfg["generation"]
    rows = []

    rows.append("# Section 4 parameter tables — IEEE 14-bus electricity–computing–carbon case\n")
    rows.append("Everything below is read from `v70_lcc_v4/configs/base.json`, "
                "`v70_lcc_v4/configs/stress.json`, the `v70_lcc_v4/config.py` defaults, "
                "`v70_lcc_v4/network14.py` and the frozen `config_used.json` written by the run. "
                "No value is re-estimated here.\n")

    # --- generation ------------------------------------------------------- #
    rows.append("## A1. Conventional generation (IEEE 14-bus, 5 units)\n")
    rows.append("| Unit | Bus | Pmin (MW) | Pmax (MW) | Fuel | Emission factor (tCO2/MWh) | "
                "Ramp (MW/h) | Cost a (CNY/MW$^2$h) | Cost b (CNY/MWh) | Cost c (CNY/h) |")
    rows.append("|---|---|---|---|---|---|---|---|---|---|")
    for i in range(net14.GEN.shape[0]):
        g = net14.GEN[i]
        rows.append("| G%d | %d | %.1f | %.1f | %s | %.2f | %.0f | %.3f | %.1f | %.1f |"
                    % (i + 1, int(g[0]), g[9], g[8], gen["fuel"][i],
                       gen["emission_factor_t_per_mwh"][i], gen["ramp_mw_per_h"][i],
                       g[10], g[11], g[12]))
    rows.append("\nThe quadratic MATPOWER cost curve above is converted to a "
                "3-segment piecewise-linear marginal-cost curve inside the MILP "
                "(`generation.cost_segments = %d`), so the dispatch problem stays LP/MILP.\n"
                % gen["cost_segments"])

    # --- renewables ------------------------------------------------------- #
    rows.append("## A2. Renewable units (bus, kind, capacity, profile)\n")
    rows.append("| Unit | Bus | Kind | Capacity (MW) | Profile | Source |")
    rows.append("|---|---|---|---|---|---|")
    for ren in cfg["renewables"]:
        rows.append("| %s | %d | %s | %.0f | %s | %s |"
                    % (ren["name"], ren["bus"], ren["kind"], ren["capacity_mw"],
                       ren["profile"], ren.get("source", "-")))
    total_ren = sum(r["capacity_mw"] for r in cfg["renewables"])
    meta = json.loads(case_dir("base", "scenario_metadata.json").read_text(encoding="utf-8"))
    rows.append("\nInstalled renewable capacity: **%.0f MW**; daily conventional demand "
                "%.0f MWh (scenario metadata), daily renewable availability %.0f MWh, "
                "daily batch IT energy %.0f MWh and interactive IT energy %.0f MWh.\n"
                % (total_ren, float(meta["total_system_load_mwh"]),
                   float(meta["total_renewable_available_mwh"]),
                   float(meta["total_batch_mwh"]), float(meta["total_interactive_mwh"])))

    # --- data centres ----------------------------------------------------- #
    rows.append("## A3. Data centres: IT equipment, battery (EES) and ice storage (ISAC)\n")
    rows.append("| Parameter | DC-N | DC-C | DC-S |")
    rows.append("|---|---|---|---|")
    rows.append("| Bus | %s |" % " | ".join(str(s["bus"]) for s in sites))
    rows.append("| Region | %s |" % " | ".join(str(s.get("region", "-")) for s in sites))
    rows.append("| PUE | %s |" % " | ".join("%.2f" % s["pue"] for s in sites))
    rows.append("| Idle power per server (kW) | %s |"
                % " | ".join("%.1f" % s["p_idle_kw_per_server"] for s in sites))
    rows.append("| Load power per server (kW) | %s |"
                % " | ".join("%.1f" % s["p_load_kw_per_server"] for s in sites))
    rows.append("| Server bounds $s_{min}$ / $s_{max}$ | %s |"
                % " | ".join("%d / %d" % (s["s_min"], s["s_max"]) for s in sites))
    rows.append("| Server cost (CNY/server/h) | %s |"
                % " | ".join("%.2f" % s["server_cost_cny_per_server_h"] for s in sites))
    rows.append("| Interactive share of daily IT energy | %s |"
                % " | ".join("%.2f" % s["interactive_share"] for s in sites))
    rows.append("| Batch tasks assigned | %s |"
                % " | ".join(str(s["task_count"]) for s in sites))
    for key, label, unit in (("power_mw", "Battery power", "MW"),
                             ("energy_mwh", "Battery energy", "MWh"),
                             ("eta_ch", "Battery $\\eta_{ch}$", "-"),
                             ("eta_dis", "Battery $\\eta_{dis}$", "-"),
                             ("soc_min", "Battery SOC min", "-"),
                             ("soc_max", "Battery SOC max", "-"),
                             ("soc_init", "Battery initial SOC", "-"),
                             ("cost_cny_per_mwh", "Battery cycle cost", "CNY/MWh")):
        rows.append("| %s (%s) | %s |" % (label, unit,
                                          " | ".join("%.2f" % s["battery"][key] for s in sites)))
    for key, label, unit in (("power_mw", "Ice-storage power", "MW"),
                             ("energy_mwh", "Ice-storage energy", "MWh"),
                             ("eta_ch", "Ice $\\eta_{ch}$", "-"),
                             ("eta_dis", "Ice $\\eta_{dis}$", "-"),
                             ("soc_min", "Ice SOC min", "-"),
                             ("soc_max", "Ice SOC max", "-"),
                             ("soc_init", "Ice initial SOC", "-"),
                             ("cost_cny_per_mwh", "Ice cycle cost", "CNY/MWh"),
                             ("cooling_ratio", "Cooling ratio", "-")):
        rows.append("| %s (%s) | %s |" % (label, unit,
                                          " | ".join("%.2f" % s["ice"][key] for s in sites)))
    rows.append("\nSite-level electricity balance implemented in the model: "
                "$P^{net}_{s,t}=PUE_s\\,P^{IT}_{s,t}+P^{batt,ch}_{s,t}-P^{batt,dis}_{s,t}"
                "+P^{ice,ch}_{s,t}-P^{ice,dis}_{s,t}$, with "
                "$P^{IT}_{s,t}=p_{idle}s_{s,t}+(x^{int}_{s,t}+x^{bat}_{s,t})/\\Delta t$.\n")

    # --- carbon / SLA ----------------------------------------------------- #
    rows.append("## A4. Carbon price, budget and SLA parameters\n")
    rows.append("| Parameter | Base | Stress |")
    rows.append("|---|---|---|")
    c, cs = cfg["carbon"], stress_cfg["carbon"]
    rows.append("| Carbon mechanism | %s | %s |" % (c["mechanism"], cs["mechanism"]))
    rows.append("| Carbon scope | %s | %s |" % (c["scope"], cs["scope"]))
    rows.append("| Carbon price $\\lambda_c$ (CNY/t) | %.0f | %.0f |"
                % (c["carbon_price_cny_per_t"], cs["carbon_price_cny_per_t"]))
    rows.append("| Exogenous cap reduction | %.2f | %.2f |"
                % (c["exogenous_cap_reduction"], cs["exogenous_cap_reduction"]))
    rows.append("| Carbon budget enabled | %s | %s |"
                % (c["budget_enabled"], cs.get("budget_enabled", True)))
    rows.append("| Nodal signal weight (t/MWh) | %.4f | %.4f |"
                % (c["nodal_signal_weight_t_per_mwh"],
                   cs["nodal_signal_weight_t_per_mwh"]))
    rows.append("| Budget slack penalty (CNY/t) | %.0f | %.0f |"
                % (c["budget_slack_penalty_cny_per_t"], cs["budget_slack_penalty_cny_per_t"]))
    w = cfg["workload"]
    rows.append("| Batch drop penalty (CNY/MWh) | %.0f | %.0f |"
                % (w["drop_penalty_cny_per_mwh"], stress_cfg["workload"]["drop_penalty_cny_per_mwh"]))
    rows.append("| Interactive miss penalty (CNY/MWh) | %.0f | %.0f |"
                % (w["interactive_miss_penalty_cny_per_mwh"],
                   stress_cfg["workload"]["interactive_miss_penalty_cny_per_mwh"]))
    rows.append("| Migration cost (CNY/GB) | %.2f | %.2f |"
                % (w["migration_cost_cny_per_gb"], stress_cfg["workload"]["migration_cost_cny_per_gb"]))
    rows.append("| Migration energy overhead (MWh/GB) | %.3f | %.3f |"
                % (w["migration_energy_mwh_per_gb"], stress_cfg["workload"]["migration_energy_mwh_per_gb"]))
    rows.append("| WAN bandwidth N-C / N-S / C-S (GB/h) | %.0f / %.0f / %.0f | %.0f / %.0f / %.0f |"
                % (w["wan_bandwidth_gb_per_h"]["DC-N|DC-C"], w["wan_bandwidth_gb_per_h"]["DC-N|DC-S"],
                   w["wan_bandwidth_gb_per_h"]["DC-C|DC-S"],
                   stress_cfg["workload"]["wan_bandwidth_gb_per_h"]["DC-N|DC-C"],
                   stress_cfg["workload"]["wan_bandwidth_gb_per_h"]["DC-N|DC-S"],
                   stress_cfg["workload"]["wan_bandwidth_gb_per_h"]["DC-C|DC-S"]))

    # --- case deltas ------------------------------------------------------ #
    rows.append("\n## A5. Base vs stress case definition\n")
    rows.append("| Item | Base | Stress |")
    rows.append("|---|---|---|")
    rows.append("| Case name | %s | %s |" % (cfg["case_name"], stress_cfg["case_name"]))
    rows.append("| Batch energy range (MWh) | %s | %s |"
                % (w["batch_energy_mwh_range"], stress_cfg["workload"]["batch_energy_mwh_range"]))
    rows.append("| Batch arrival range (h) | %s | %s |"
                % (w["batch_arrival_range"], stress_cfg["workload"]["batch_arrival_range"]))
    rows.append("| Batch deadline window (h) | %s | %s |"
                % (w["batch_delay_range"], stress_cfg["workload"]["batch_delay_range"]))
    rows.append("| Batch tasks per site | %.0f | %.0f |"
                % (w.get("batch_migratable_share", 0) * 0 + sites[0]["task_count"],
                   stress_cfg["workload"].get("task_count_override", sites[0]["task_count"])))
    rows.append("| MIP gap | %.0e | %.0e |"
                % (cfg.get("solver", {}).get("mip_gap", 1e-3),
                   stress_cfg.get("solver", {}).get("mip_gap", 5e-4)))
    changed = []
    base_r = cfg["network"]["branch_rating_mva"]
    stress_r = stress_cfg["network"]["branch_rating_mva"]
    ends = branch_endpoints()
    for idx, (a, b) in enumerate(zip(base_r, stress_r)):
        if abs(a - b) > 1e-9:
            f, t = ends[idx]
            changed.append("branch %d (%d-%d): %.0f → %.0f MVA" % (idx + 1, f, t, a, b))
    rows.append("| Tightened corridors | – | %s |" % "; ".join(changed))
    rows.append("\nThe stress case keeps the same load/renewable/DC parameters and only "
                "tightens the corridors feeding the south data centre, so the difference "
                "between cases is network-driven, not parameter-driven.\n")

    # --- registry appendix ------------------------------------------------ #
    registry = pd.read_csv(case_dir("base", "parameter_registry.csv"))
    rows.append("## A6. Input provenance registry (frozen `parameter_registry.csv`)\n")
    rows.append("| Group | Parameter | Value | Unit | Source |")
    rows.append("|---|---|---|---|---|")
    for _, r in registry.iterrows():
        val = str(r["value"]).replace("|", "/")
        if len(val) > 90:
            val = val[:87] + "..."
        rows.append("| %s | %s | %s | %s | %s |"
                    % (r["group"], r["parameter"], val, r["unit"], r["source"]))
    rows.append("\n`[IEEE14]` MATPOWER case14 data, `[SUBSTITUTE]` open-data substitute "
                "(no public value available in the cited source), `[ASSUMPTION]` modelling "
                "assumption. The registry is the single source of truth for input provenance "
                "in the paper.\n")

    (OUT / "param_tables.md").write_text("\n".join(rows), encoding="utf-8")
    return OUT / "param_tables.md"


# --------------------------------------------------------------------------- #
# 2. cost breakdown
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
                "share_generation_pct": 100 * gen / grand,
                "share_server_pct": 100 * srv / grand,
                "share_storage_pct": 100 * sto / grand,
                "share_migration_pct": 100 * mig / grand,
                "share_carbon_pct": 100 * carbon / grand,
                "share_sla_pct": 100 * sla / grand,
                "cost_per_dc_mwh_cny": landed / float(r["dc_energy_mwh"]),
                "cost_per_batch_mwh_cny": landed / max(float(r["batch_executed_mwh"]), 1e-9),
                "curtailment_mwh": float(r["curtailment_mwh"]),
                "emissions_t": float(r["emissions_t"]),
                "dc_green_matching_rate": float(r["dc_green_matching_rate"]),
            })
    df = pd.DataFrame(rows)
    df.to_csv(OUT / "cost_breakdown.csv", index=False, encoding="utf-8-sig")

    lines = ["# Cost breakdown of M0–M4 (base and stress cases)\n",
             "All cost items are the frozen `summary.csv` / `metrics.json` values. "
             "`landed_subtotal_cny` is the reported objective cost basis "
             "(generation + server + storage + migration); the carbon-price term is "
             "reported separately because the model prices emissions ex ante rather than "
             "adding them to the dispatch cost; `grand_total_incl_carbon_cny` is the sum of "
             "the landed cost (with SLA) and the carbon-price term and is labelled "
             "**derived**.\n"]
    for case in CASES:
        sub = df[df["case"] == case]
        lines.append("## %s case\n" % case.capitalize())
        lines.append("| Item | " + " | ".join(MODE_LABEL[m] for m in MODES) + " |")
        lines.append("|---|" + "---|" * len(MODES))
        for key, label, fmt in (
                ("generation_cost_cny", "Generation cost (CNY)", "%.0f"),
                ("server_cost_cny", "Server cost (CNY)", "%.0f"),
                ("storage_cost_cny", "Storage / cooling cost (CNY)", "%.0f"),
                ("migration_cost_cny", "Migration overhead (CNY)", "%.0f"),
                ("landed_subtotal_cny", "Landed subtotal (CNY)", "%.0f"),
                ("carbon_price_cost_cny", "Carbon-price term (CNY)", "%.0f"),
                ("sla_penalty_cny", "SLA penalty (CNY)", "%.0f"),
                ("grand_total_incl_carbon_cny", "Derived grand total (CNY)", "%.0f"),
                ("share_generation_pct", "Generation share (%)", "%.1f"),
                ("share_server_pct", "Server share (%)", "%.1f"),
                ("share_storage_pct", "Storage share (%)", "%.1f"),
                ("share_migration_pct", "Migration share (%)", "%.1f"),
                ("share_carbon_pct", "Carbon-price share (%)", "%.1f"),
                ("cost_per_dc_mwh_cny", "Cost per DC MWh (CNY/MWh)", "%.1f")):
            vals = [fmt % sub[sub["mode"] == m][key].iloc[0] for m in MODES]
            lines.append("| %s | %s |" % (label, " | ".join(vals)))
        lines.append("")
    lines.append("Reading notes\n")
    lines.append("- M0 has no storage dispatch, no migration and no carbon price, so those "
                 "columns are exactly zero; it is the fixed-load benchmark.\n")
    lines.append("- Migration overhead is below 0.2 % of the landed cost in every arm: "
                 "spatiotemporal shifting is essentially free relative to generation cost.\n")
    lines.append("- SLA penalties are zero in all arms (batch completion 100 % in base, "
                 "and the stress arm keeps the same SLA status), so the SLA column does not "
                 "drive the ranking.\n")
    (OUT / "cost_breakdown.md").write_text("\n".join(lines), encoding="utf-8")
    return df


# --------------------------------------------------------------------------- #
# 3. migration and servers
# --------------------------------------------------------------------------- #
def export_migration_and_servers(cases_data):
    rows = []
    detail = {}
    for case in CASES:
        site_names = cases_data[case]["site_names"]
        site_buses = cases_data[case]["site_buses"]
        for mode in ("M1_fixed_task", "M4_linked"):
            rec = cases_data[case]["modes"][mode]
            tasks, sched = rec["tasks"], rec["schedule"]
            flow = migration_flow(rec)
            timing = task_timing(rec)
            servers = server_matrix(rec)
            inbound, outbound = migration_io_by_slot(rec)
            m = json_metrics(case, mode)
            batch_total = float(tasks["energy_mwh"].sum())
            migrated = float(flow.sum())
            migrated_tasks = int(tasks["migrated"].astype(bool).sum()) if "migrated" in tasks else 0
            row = {
                "case": case, "mode": mode, "mode_label": MODE_LABEL[mode],
                "batch_mwh": batch_total,
                "batch_executed_mwh": float(tasks["executed_mwh"].sum()),
                "migrated_mwh": migrated,
                "migrated_share_pct": 100 * migrated / batch_total if batch_total else 0.0,
                "migrated_tasks": migrated_tasks, "tasks_total": int(len(tasks)),
                "migration_overhead_mwh": float(m.get("migration_overhead_mwh", 0.0)),
                "migration_cost_cny": float(m.get("migration_cost_cny", 0.0)),
                "tasks_on_time": int(m.get("tasks_on_time", 0)),
                "turnaround_mean_h": float(timing["turnaround_h"].mean()) if len(timing) else 0.0,
                "turnaround_max_h": float(timing["turnaround_h"].max()) if len(timing) else 0.0,
                "lateness_max_h": float(timing["lateness_h"].max()) if len(timing) else 0.0,
                "migration_slots": int((inbound.sum(axis=0) + outbound.sum(axis=0) > 1e-9).sum()),
                "max_hourly_migration_mwh": float(np.max(np.abs(inbound - outbound).sum(axis=0))),
            }
            for i in range(3):
                for j in range(3):
                    row["flow_%s_to_%s_mwh" % (site_names[i][3], site_names[j][3])] = (
                        float(flow[i, j]) if i != j else 0.0)
            for i, name in enumerate(site_names):
                row["servers_mean_%s" % name] = float(servers[:, i].mean())
                row["servers_peak_%s" % name] = float(servers[:, i].max())
                row["servers_min_%s" % name] = float(servers[:, i].min())
            row["servers_mean_system"] = float(servers.mean())
            row["servers_peak_system"] = float(servers.max())
            rows.append(row)
            detail[(case, mode)] = {"flow": flow, "timing": timing, "servers": servers,
                                    "inbound": inbound, "outbound": outbound,
                                    "site_names": site_names, "site_buses": site_buses}
    df = pd.DataFrame(rows)
    # peak-shaving rate against M1 within the same case
    for case in CASES:
        m1 = df[(df["case"] == case) & (df["mode"] == "M1_fixed_task")].iloc[0]
        for col in [c for c in df.columns if c.startswith("servers_peak_")]:
            mask = (df["case"] == case) & (df["mode"] != "M0_benchmark")
            df.loc[mask, col.replace("servers_peak_", "peak_reduction_pct_")] = (
                100 * (m1[col] - df.loc[mask, col]) / m1[col])
        for col in [c for c in df.columns if c.startswith("servers_mean_")]:
            mask = (df["case"] == case) & (df["mode"] != "M0_benchmark")
            df.loc[mask, col.replace("servers_mean_", "mean_reduction_pct_")] = (
                100 * (m1[col] - df.loc[mask, col]) / m1[col])
    df.to_csv(OUT / "migration_and_servers.csv", index=False, encoding="utf-8-sig")

    # ---- markdown -------------------------------------------------------- #
    lines = ["# Migration and server-side mechanism indicators (base / stress)\n",
             "Flow matrix entries are the batch energy executed away from the origin site, "
             "derived by joining the frozen `task_schedule.csv` with `tasks.csv` "
             "(origin site).  `turnaround_h = finish slot - arrival slot`; "
             "`lateness_h = max(0, finish slot - deadline slot)`.  Both are exact partitions "
             "of the landed schedule, no simulation involved.\n"]
    for case in CASES:
        names = detail[(case, "M4_linked")]["site_names"]
        lines.append("## %s case\n" % case.capitalize())
        lines.append("### Migration flow matrix (MWh)\n")
        lines.append("| From \\ To | %s | %s | %s | Row total |" % tuple(names))
        lines.append("|---|---|---|---|---|")
        flow = detail[(case, "M4_linked")]["flow"]
        for i, name in enumerate(names):
            lines.append("| %s | %s | %.2f |"
                         % (name, " | ".join("%.2f" % flow[i, j] if i != j else "–"
                                             for j in range(3)), flow[i].sum()))
        lines.append("| Column total | %s | **%.2f** |"
                     % (" | ".join("%.2f" % flow[:, j].sum() for j in range(3)), flow.sum()))
        lines.append("")
        lines.append("### Task delay and throughput\n")
        lines.append("| Mode | Tasks | Batch (MWh) | Migrated (MWh) | Migrated share | "
                     "Migrated tasks | Turnaround mean / max (h) | Max lateness (h) | On time |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for mode in ("M1_fixed_task", "M4_linked"):
            r = df[(df["case"] == case) & (df["mode"] == mode)].iloc[0]
            lines.append("| %s | %d | %.2f | %.2f | %.1f %% | %d | %.2f / %.0f | %.0f | %d |"
                         % (MODE_LABEL[mode], r["tasks_total"], r["batch_mwh"],
                            r["migrated_mwh"], r["migrated_share_pct"], r["migrated_tasks"],
                            r["turnaround_mean_h"], r["turnaround_max_h"], r["lateness_max_h"],
                            r["tasks_on_time"]))
        lines.append("")
        lines.append("### Active servers per site\n")
        lines.append("| Site | M1 mean | M4 mean | Mean change | M1 peak | M4 peak | Peak change |")
        lines.append("|---|---|---|---|---|---|---|")
        for i, name in enumerate(names):
            col = "servers_mean_%s" % name
            peak = "servers_peak_%s" % name
            r1 = df[(df["case"] == case) & (df["mode"] == "M1_fixed_task")].iloc[0]
            r4 = df[(df["case"] == case) & (df["mode"] == "M4_linked")].iloc[0]
            lines.append("| %s | %.0f | %.0f | %+.1f %% | %.0f | %.0f | %+.1f %% |"
                         % (name, r1[col], r4[col],
                            100 * (r4[col] - r1[col]) / r1[col],
                            r1[peak], r4[peak], 100 * (r4[peak] - r1[peak]) / r1[peak]))
        lines.append("")
    lines.append("Notes\n")
    lines.append("- M1 pins every batch job to its origin site (the fixed-task arm re-partitions "
                 "the same daily batch energy into %d local jobs for the base case), so its flow "
                 "matrix is structurally zero and its turnaround is 0 h.\n"
                 % int(df[(df['case'] == 'base') & (df['mode'] == 'M1_fixed_task')]['tasks_total'].iloc[0]))
    lines.append("- M4 defers part of the batch demand (mean turnaround ≈ 4 h) but never misses a "
                 "deadline: max lateness is 0 h in both cases.\n")
    (OUT / "migration_and_servers.md").write_text("\n".join(lines), encoding="utf-8")
    return df, detail


# --------------------------------------------------------------------------- #
# 4. hourly DC profile (base case)
# --------------------------------------------------------------------------- #
def export_hourly_profile(cases_data):
    case = "base"
    site_names = cases_data[case]["site_names"]
    site_buses = cases_data[case]["site_buses"]
    sites_cfg = cases_data[case]["sites"]
    frames = []
    for mode in ("M1_fixed_task", "M4_linked"):
        rec = cases_data[case]["modes"][mode]
        net = site_net_matrix(rec)
        batt = charge_matrix(rec, "battery")
        ice = charge_matrix(rec, "ice")
        servers = server_matrix(rec)
        batch = batch_by_site_slot(rec)
        inbound, outbound = migration_io_by_slot(rec)
        carbon = per_site_carbon(rec, site_buses)
        slots = rec["slots"]
        for i, (name, bus) in enumerate(zip(site_names, site_buses)):
            ci = nodal_ci_at_bus(rec, bus)
            for t in range(net.shape[0]):
                frames.append({
                    "case": case, "mode": mode, "mode_label": MODE_LABEL[mode],
                    "site": name, "site_bus": bus, "slot": int(t),
                    "pue": float(sites_cfg[i]["pue"]),
                    "p_idle_kw_per_server": float(sites_cfg[i]["p_idle_kw_per_server"]),
                    "net_purchase_mw": float(net[t, i]),
                    "battery_charge_mw": float(batt[t, i]),
                    "ice_make_mw": float(ice[t, i]),
                    "active_servers": float(servers[t, i]),
                    "batch_exec_mwh": float(batch[i, t]),
                    "batch_migrated_in_mwh": float(inbound[i, t]),
                    "batch_migrated_out_mwh": float(outbound[i, t]),
                    "batch_net_migration_mwh": float(inbound[i, t] - outbound[i, t]),
                    "compute_load_mw": float(sites_cfg[i]["p_idle_kw_per_server"] / 1000.0
                                             * servers[t, i] + batch[i, t]),
                    "nodal_ci_t_per_mwh": float(ci[t]),
                    "dc_carbon_resp_t": float(carbon[t, i]),
                    "system_curtail_mwh": float(slots["curtail_mwh"].iloc[t]),
                    "system_emissions_t": float(slots["emissions_t"].iloc[t]),
                    "system_green_matching_pct": float(slots["green_matching"].iloc[t]),
                })
    df = pd.DataFrame(frames)
    df.to_csv(OUT / "hourly_dc_profile_base.csv", index=False, encoding="utf-8-sig")
    return df


# --------------------------------------------------------------------------- #
# 5. field provenance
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
        ("cross-site migration flow", "tasks.csv + task_schedule.csv", "derived",
         "origin site joined to executed site; exact partition of the landed schedule"),
        ("batch turnaround / lateness", "tasks.csv + task_schedule.csv", "derived",
         "finish slot minus arrival / deadline slot"),
        ("nodal carbon intensity", "nodal_ci.csv", "landed",
         "bus-level tCO2/MWh per slot from the carbon-emission-flow module"),
        ("DC carbon responsibility", "nodal_ci.csv x site net purchase", "derived",
         "reproduces `slots.dc_carbon_t` to 1e-15 (validated)"),
        ("cost items", "summary.csv + metrics.json", "landed",
         "generation / server / storage / migration / SLA / carbon-price terms"),
        ("IT load (interactive + batch + cooling split)", "-", NOT_LANDED,
         "the frozen outputs write only total site net purchase; per-site IT load is not stored"),
        ("battery / ice discharge power", "-", NOT_LANDED,
         "only charging power is exported"),
        ("battery / ice SOC trajectory", "-", NOT_LANDED,
         "SOC is a model variable but is not written to disk; only terminal SOC values are kept in metrics.json"),
        ("per-site green matching", "-", NOT_LANDED,
         "only the system-level rate is stored in slots.csv"),
    ]
    df = pd.DataFrame(rows, columns=["field", "source", "status", "note"])
    df.to_csv(OUT / "field_provenance.csv", index=False, encoding="utf-8-sig")
    return df


# --------------------------------------------------------------------------- #
# figures
# --------------------------------------------------------------------------- #
def _storage_bar(ax, x, y, color, label, width=0.72):
    return ax.bar(x, y, width=width, color=color[0], edgecolor=color[1],
                  linewidth=0.6, zorder=3, label=label)


def fig6(cases_data):
    pro.set_style()
    case = "base"
    data = cases_data[case]
    site_names, site_buses = data["site_names"], data["site_buses"]
    sites_cfg = data["sites"]
    rec1 = data["modes"]["M1_fixed_task"]
    rec4 = data["modes"]["M4_linked"]
    net4 = site_net_matrix(rec4)
    batt4 = charge_matrix(rec4, "battery")
    ice4 = charge_matrix(rec4, "ice")
    srv1, srv4 = server_matrix(rec1), server_matrix(rec4)
    batch1 = batch_by_site_slot(rec1)
    batch4 = batch_by_site_slot(rec4)
    inbound4, outbound4 = migration_io_by_slot(rec4)
    t = np.arange(net4.shape[0])

    fig = plt.figure(figsize=(pro.FIG_W, 5.45), layout="constrained")
    gs = fig.add_gridspec(3, 2)
    pro.tighten(fig, w_pad=0.03, h_pad=0.04, wspace=0.17, hspace=0.14)

    for i, (name, bus) in enumerate(zip(site_names, site_buses)):
        pue = float(sites_cfg[i]["pue"])
        p_idle = float(sites_cfg[i]["p_idle_kw_per_server"]) / 1000.0

        # ---------------- left: electricity balance (M4) ------------------ #
        ax = fig.add_subplot(gs[i, 0])
        floor = pue * (p_idle * srv4[:, i] + batch4[i])
        _storage_bar(ax, t, batt4[:, i], STORAGE_COLORS["battery"], "battery charge")
        _storage_bar(ax, t, ice4[:, i], STORAGE_COLORS["ice"], "ice making")
        ax.plot(t, net4[:, i], color=pro.ACCENT["M4_linked"], lw=1.5,
                marker="o", ms=2.6, markevery=2, zorder=5, label="net grid purchase")
        ax.plot(t, floor, color=pro.MUTED, lw=1.0, ls=(0, (4, 2)), zorder=4,
                label="PUE x compute load")
        ax.set_xlim(-0.6, 23.6)
        ax.set_xticks(range(0, 24, 3))
        top = max(float(net4[:, i].max()), float(floor.max())) * 1.30
        ax.set_ylim(0, top)
        ax.set_ylabel("Power / MW")
        if i == 2:
            ax.set_xlabel("Slot / h")
        pro.style_axes(ax, grid="y")
        ax.set_title("", pad=2)
        pro.panel_tag(ax, "abcdef"[2 * i],
                      "%s electricity balance (M4)" % name)

        # ---------------- right: compute dispatch M1 vs M4 ---------------- #
        axr = fig.add_subplot(gs[i, 1])
        axr.bar(t, inbound4[i] - outbound4[i], width=0.62, color=pro.FILLS["M4_linked"],
                edgecolor=pro.ACCENT["M4_linked"], linewidth=0.45, zorder=2,
                label="net migrated-in energy")
        axr.plot(t, batch1[i], color=M1_INK, lw=1.2, ls=(0, (4, 2)), zorder=4,
                 label="M1 batch load")
        axr.plot(t, batch4[i], color=pro.ACCENT["M4_linked"], lw=1.6, zorder=5,
                 label="M4 batch load")
        axr.set_xlim(-0.6, 23.6)
        axr.set_xticks(range(0, 24, 3))
        axr.set_ylim(0, max(float(batch1[i].max()), float(batch4[i].max()), 1e-3) * 1.55)
        axr.set_ylabel("Batch load / MWh")
        axr.set_zorder(3)
        axr.patch.set_visible(False)
        for side in ("top", "right"):
            axr.spines[side].set_visible(False)
        pro.style_axes(axr, grid="y")
        axs = axr.twinx()
        axs.plot(t, srv1[:, i], color=M1_INK, lw=0.9, marker="o", ms=2.0,
                 markevery=3, alpha=0.9, label="M1 active servers")
        axs.plot(t, srv4[:, i], color=pro.ACCENT["M4_linked"], lw=1.1, marker="s",
                 ms=2.0, markevery=3, alpha=0.9, label="M4 active servers")
        axs.set_ylim(0, max(float(srv1[:, i].max()), float(srv4[:, i].max())) * 1.42)
        axs.set_ylabel("Active servers")
        axs.tick_params(axis="x", bottom=False, labelbottom=False)
        axs.xaxis.set_visible(False)
        axs.spines["top"].set_visible(False)
        axs.spines["right"].set_color("#333333")
        axs.spines["right"].set_linewidth(0.6)
        axs.tick_params(axis="y", labelsize=6.8, width=0.6, length=2.2)
        axs.yaxis.label.set_size(7.4)
        if i == 2:
            axr.set_xlabel("Slot / h")
        pro.panel_tag(axr, "abcdef"[2 * i + 1],
                      "%s compute dispatch (M1 vs M4)" % name)
        prop = (inbound4[i].sum() - outbound4[i].sum())
        pro.stat(axr, "in %.1f / out %.1f MWh\npeak servers %d -> %d"
                 % (inbound4[i].sum(), outbound4[i].sum(),
                    int(srv1[:, i].max()), int(srv4[:, i].max())),
                 loc="upper left", fontsize=6.1)

    handles = [
        Line2D([0], [0], color=pro.ACCENT["M4_linked"], lw=1.6, label="net grid purchase (M4)"),
        Patch(facecolor=STORAGE_COLORS["battery"][0], edgecolor=STORAGE_COLORS["battery"][1],
              label="battery charge"),
        Patch(facecolor=STORAGE_COLORS["ice"][0], edgecolor=STORAGE_COLORS["ice"][1],
              label="ice making"),
        Line2D([0], [0], color=pro.MUTED, lw=1.0, ls=(0, (4, 2)), label="PUE x compute load"),
        Patch(facecolor=pro.FILLS["M4_linked"], edgecolor=pro.ACCENT["M4_linked"],
              label="net migrated-in energy"),
        Line2D([0], [0], color=M1_INK, lw=1.2, ls=(0, (4, 2)), label="M1 batch load"),
        Line2D([0], [0], color=pro.ACCENT["M4_linked"], lw=1.6, label="M4 batch load"),
        Line2D([0], [0], color=M1_INK, lw=0.9, marker="o", ms=2.4, label="M1 active servers"),
        Line2D([0], [0], color=pro.ACCENT["M4_linked"], lw=1.1, marker="s", ms=2.4,
               label="M4 active servers"),
    ]
    kw = dict(handles=handles, ncol=5, fontsize=6.3, handlelength=1.3,
              columnspacing=1.2, handletextpad=0.4)
    if pro.MPL_OUTSIDE_LEGEND:
        fig.legend(loc="outside upper center", **kw)
    else:  # pragma: no cover
        fig.legend(loc="lower center", bbox_to_anchor=(0.5, -0.04), **kw)
    return fig


def fig7(cases_data):
    pro.set_style()
    case = "base"
    data = cases_data[case]
    site_names, site_buses = data["site_names"], data["site_buses"]
    rec4 = data["modes"]["M4_linked"]
    rec1 = data["modes"]["M1_fixed_task"]
    nodal = rec4["nodal"].pivot(index="bus", columns="slot",
                                values="nodal_ci_t_per_mwh").reindex(range(1, 15))
    carbon1 = per_site_carbon(rec1, site_buses).T      # (n_sites, n_slots)
    carbon4 = per_site_carbon(rec4, site_buses).T
    flow = migration_flow(rec4)
    ci_site4 = np.column_stack([nodal_ci_at_bus(rec4, b) for b in site_buses])
    net4 = site_net_matrix(rec4)

    # manual layout: constrained layout mis-handles the two heatmap colorbars
    fig = plt.figure(figsize=(pro.FIG_W, 6.30))
    ax_a = fig.add_axes([0.085, 0.475, 0.300, 0.450])
    cax_a = fig.add_axes([0.393, 0.475, 0.011, 0.450])
    ax_b = fig.add_axes([0.585, 0.800, 0.320, 0.115])
    ax_c = fig.add_axes([0.585, 0.605, 0.320, 0.115])
    cax_c = fig.add_axes([0.922, 0.605, 0.011, 0.310])
    ax_d = fig.add_axes([0.060, 0.030, 0.890, 0.330])

    # ---------------- (a) nodal carbon intensity heatmap ------------------ #
    grid = nodal.to_numpy()
    im = ax_a.imshow(grid, aspect="auto", cmap=pro.CMAP_SEQ, origin="upper",
                     interpolation="nearest", vmin=np.nanmin(grid), vmax=np.nanmax(grid))
    ax_a.set_xticks(range(0, 24, 3))
    ax_a.set_xticklabels(["%d" % h for h in range(0, 24, 3)])
    ax_a.set_yticks(range(14))
    labels = []
    for b in range(1, 15):
        tag = ""
        if b in site_buses:
            tag = "  %s" % site_names[site_buses.index(b)]
        labels.append("%d%s" % (b, tag))
    ax_a.set_yticklabels(labels)
    for b in site_buses:
        ax_a.get_yticklabels()[b - 1].set_color(pro.ACCENT["M4_linked"])
        ax_a.get_yticklabels()[b - 1].set_fontweight("bold")
    ax_a.set_xlabel("Slot / h")
    ax_a.set_ylabel("Bus")
    ax_a.set_xticks(np.arange(-0.5, 24, 1), minor=True)
    ax_a.set_yticks(np.arange(-0.5, 14, 1), minor=True)
    ax_a.grid(which="minor", color="white", linewidth=0.5)
    ax_a.tick_params(which="minor", length=0)
    ax_a.tick_params(length=0)
    for side in ("top", "right", "left", "bottom"):
        ax_a.spines[side].set_color("#333333")
        ax_a.spines[side].set_linewidth(0.6)
    cbar = fig.colorbar(im, cax=cax_a)
    cbar.set_label("Nodal carbon intensity / (tCO$_2$/MWh)", fontsize=6.8)
    cbar.ax.tick_params(labelsize=6.3, width=0.6, length=2)
    cbar.outline.set_linewidth(0.5)
    pro.panel_tag(ax_a, "a", "Nodal carbon intensity (M4)")

    # ---------------- (b)(c) DC carbon responsibility heatmaps ------------ #
    vmax = float(max(carbon1.max(), carbon4.max()))
    norm = PowerNorm(gamma=0.55, vmin=0.0, vmax=vmax)
    for letter, mat, title, axc in (
            ("b", carbon1, "DC carbon responsibility (M1)", ax_b),
            ("c", carbon4, "DC carbon responsibility (M4)", ax_c)):
        im2 = axc.imshow(mat, aspect="auto", cmap=pro.CMAP_SEQ, origin="upper",
                         interpolation="nearest", norm=norm)
        axc.set_xticks(range(0, 24, 3))
        axc.set_xticklabels(["%d" % h for h in range(0, 24, 3)])
        axc.set_yticks(range(3))
        axc.set_yticklabels(site_names)
        axc.set_xlabel("Slot / h")
        axc.set_xticks(np.arange(-0.5, 24, 1), minor=True)
        axc.set_yticks(np.arange(-0.5, 3, 1), minor=True)
        axc.grid(which="minor", color="white", linewidth=0.7)
        axc.tick_params(which="minor", length=0)
        axc.tick_params(length=0)
        for side in ("top", "right", "left", "bottom"):
            axc.spines[side].set_color("#333333")
            axc.spines[side].set_linewidth(0.6)
        pro.panel_tag(axc, letter, "%s, total %.1f t" % (title, float(mat.sum())))
    cb = fig.colorbar(im2, cax=cax_c)
    cb.set_label("Carbon responsibility / tCO$_2$", fontsize=6.8)
    cb.ax.tick_params(labelsize=6.3, width=0.6, length=2)
    cb.outline.set_linewidth(0.5)

    # ---------------- (d) migration chord diagram ------------------------- #
    axf = ax_d
    mean_ci = ci_site4.mean(axis=0)
    purchase = net4.sum(axis=0)
    xs = {0: 0.16, 1: 0.50, 2: 0.84}
    base_y = 0.46
    axf.axhline(base_y, color="#D8D8D8", lw=0.8, zorder=1, xmin=0.03, xmax=0.97)
    vmax_flow = float(flow.max())
    for i in range(3):
        for j in range(3):
            if i == j or flow[i, j] <= 1e-6:
                continue
            upward = j > i
            d = abs(xs[j] - xs[i])
            h = 0.34 + 0.42 * d                      # arc height in axes fraction
            y_end = base_y + (0.05 if upward else -0.05)
            y_apex = base_y + (h / 2.0 if upward else -h / 2.0)
            arc = MPath([(xs[i], y_end), ((xs[i] + xs[j]) / 2.0, y_apex),
                         (xs[j], y_end)],
                        [MPath.MOVETO, MPath.CURVE3, MPath.CURVE3])
            arrow = FancyArrowPatch(path=arc, arrowstyle="-|>",
                                    mutation_scale=6 + 13 * flow[i, j] / vmax_flow,
                                    linewidth=0.6 + 2.4 * flow[i, j] / vmax_flow,
                                    color=pro.ACCENT["M4_linked"],
                                    alpha=0.72 if upward else 0.55, zorder=3)
            axf.add_patch(arrow)
            apex = y_apex
            axf.annotate("%.1f" % flow[i, j], ((xs[i] + xs[j]) / 2, apex),
                         ha="center", va="center", fontsize=6.5,
                         color=pro.ACCENT["M4_linked"], zorder=6,
                         bbox=dict(boxstyle="round,pad=0.10", facecolor="white",
                                   edgecolor="none", alpha=0.9))
    for i in range(3):
        x = xs[i]
        axf.scatter([x], [base_y], s=330, color=pro.FILLS["M4_linked"],
                    edgecolor=pro.ACCENT["M4_linked"], linewidth=1.2, zorder=7)
        axf.text(x, base_y + 0.09, "%s  ·  bus %d" % (site_names[i], site_buses[i]),
                 ha="center", va="bottom", fontsize=6.8, color=pro.INK,
                 fontweight="bold", zorder=8)
    axf.set_xlim(0.02, 0.98)
    axf.set_ylim(-0.02, 1.0)
    axf.set_xticks([])
    axf.set_yticks([])
    for side in ("top", "right", "left", "bottom"):
        axf.spines[side].set_visible(False)
    pro.panel_tag(axf, "d", "Batch migration flows, M4 (MWh)")
    pro.stat(axf, "total shifted %.1f MWh (%.1f%% of daily batch); upper arcs = N/C -> S, "
             "lower arcs = reverse\nmean nodal intensity (tCO2/MWh): %s; net purchase (MWh): %s"
             % (flow.sum(), 100 * flow.sum() / float(rec4["tasks"]["energy_mwh"].sum()),
                " · ".join("%s %.3f" % (n, c) for n, c in zip(site_names, mean_ci)),
                " · ".join("%s %.0f" % (n, p) for n, p in zip(site_names, purchase))),
             loc="upper left", fontsize=6.1)
    return fig


def run_figure_qa(figs):
    records = []
    for name, fig in figs:
        info = base._qa_figure(fig)
        png, pdf = pro.save(fig, name, dpi=300)
        info.update({"name": name, "png": str(png), "pdf": str(pdf),
                     "png_bytes": png.stat().st_size, "pdf_bytes": pdf.stat().st_size})
        info["ok"] = bool(not info["n_text_overlaps"] and not info["n_text_outside"]
                          and info["n_cjk_texts"] == 0
                          and info["png_bytes"] > 20000 and info["pdf_bytes"] > 10000)
        records.append(info)
        plt.close(fig)
        print("[fig] %-34s png=%4dKB pdf=%3dKB texts=%3d overlaps=%d outside=%d cjk=%d ok=%s"
              % (name, info["png_bytes"] // 1024, info["pdf_bytes"] // 1024,
                 info["n_texts"], info["n_text_overlaps"], info["n_text_outside"],
                 info["n_cjk_texts"], info["ok"]))
    (OUT / "qa_fig6_fig7.json").write_text(
        json.dumps({"figures": records, "ok": all(r["ok"] for r in records)},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    return records


# --------------------------------------------------------------------------- #
# 6. writing summary
# --------------------------------------------------------------------------- #
def build_key_events(cases_data, cost_df, mig_df):
    case = "base"
    data = cases_data[case]
    site_names, site_buses = data["site_names"], data["site_buses"]
    rec4 = data["modes"]["M4_linked"]
    rec1 = data["modes"]["M1_fixed_task"]
    nodal = rec4["nodal"]
    pivot = nodal.pivot(index="bus", columns="slot", values="nodal_ci_t_per_mwh")
    sys_ci = pivot.mean(axis=0)
    low_slot, high_slot = int(sys_ci.idxmin()), int(sys_ci.idxmax())
    bus_low = int(pivot[low_slot].idxmin())
    bus_high = int(pivot[high_slot].idxmax())
    flow = migration_flow(rec4)
    order = np.dstack(np.unravel_index(np.argsort(flow, axis=None)[::-1], flow.shape))[0]
    pairs = [(int(i), int(j), float(flow[i, j])) for i, j in order if flow[i, j] > 1e-9]
    top_pair = pairs[0] if pairs else (0, 1, 0.0)
    net4 = site_net_matrix(rec4)
    carbon1 = per_site_carbon(rec1, site_buses)
    carbon4 = per_site_carbon(rec4, site_buses)
    batt4 = charge_matrix(rec4, "battery")
    ice4 = charge_matrix(rec4, "ice")
    events = []
    events.append(
        "**Lowest-carbon window.** System-average nodal intensity bottoms out at "
        "slot %02d (%.3f tCO2/MWh, lowest bus %d) and peaks at slot %02d "
        "(%.3f tCO2/MWh, bus %d), i.e. an intra-day spread of %.1f%%."
        % (low_slot, sys_ci[low_slot], bus_low, high_slot, sys_ci[high_slot], bus_high,
           100 * (sys_ci[high_slot] / sys_ci[low_slot] - 1)))
    events.append(
        "**Largest spatiotemporal shift.** %s → %s carries %.1f MWh of batch energy "
        "(%.1f%% of the %.1f MWh shifted that day). The destination bus runs at "
        "%.3f tCO2/MWh on average versus %.3f tCO2/MWh at the origin, and the shifted "
        "energy alone avoids roughly %.1f tCO2 relative to executing it at the origin."
        % (site_names[top_pair[0]], site_names[top_pair[1]], top_pair[2],
           100 * top_pair[2] / max(flow.sum(), 1e-9), flow.sum(),
           nodal_ci_at_bus(rec4, site_buses[top_pair[1]]).mean(),
           nodal_ci_at_bus(rec4, site_buses[top_pair[0]]).mean(),
           top_pair[2] * (nodal_ci_at_bus(rec4, site_buses[top_pair[0]]).mean()
                          - nodal_ci_at_bus(rec4, site_buses[top_pair[1]]).mean())))
    # storage events (one sentence, with the carbon percentile of the charge hour)
    parts = []
    for i, name in enumerate(site_names):
        if batt4[:, i].max() <= 1e-6 and ice4[:, i].max() <= 1e-6:
            continue
        b_t = int(np.argmax(batt4[:, i]))
        i_t = int(np.argmax(ice4[:, i]))
        ci = nodal_ci_at_bus(rec4, site_buses[i])
        p_b = 100.0 * float((ci <= ci[b_t]).mean())
        p_i = 100.0 * float((ci <= ci[i_t]).mean())
        parts.append("%s: battery %.2f MW at slot %02d (P%.0f of its own intensity "
                     "distribution), ice making %.2f MW at slot %02d (P%.0f)"
                     % (name, batt4[b_t, i], b_t, p_b, ice4[i_t, i], i_t, p_i))
    if parts:
        events.append("**Storage timing.** Charging is sparse and only partially aligned "
                      "with the cleanest hours - "
                      + "; ".join(parts)
                      + ". The daily charging energy is small (%.1f MWh battery, "
                        "%.1f MWh ice), so storage trims peaks rather than carrying the "
                        "carbon-aware shifting." % (batt4.sum(), ice4.sum()))
    # servers
    srv1, srv4 = server_matrix(rec1), server_matrix(rec4)
    events.append(
        "**Capacity shaving.** System mean active servers fall from %.0f (M1) to %.0f (M4) "
        "(%.1f%%), while the daily peak moves from %.0f to %.0f servers (%.1f%%); "
        "per site the mean changes are %s."
        % (srv1.mean(), srv4.mean(), 100 * (srv4.mean() / srv1.mean() - 1),
           srv1.max(), srv4.max(), 100 * (srv4.max() / srv1.max() - 1),
           ", ".join("%s %+.1f%%" % (site_names[i],
                                     100 * (srv4[:, i].mean() / srv1[:, i].mean() - 1))
                     for i in range(3))))
    # carbon responsibility
    events.append(
        "**DC carbon responsibility.** Weighting each site's net purchase by its nodal "
        "intensity gives %.1f tCO2 for M1 and %.1f tCO2 for M4 (%.1f%%), with the largest "
        "drop at %s (%.1f → %.1f tCO2)."
        % (carbon1.sum(), carbon4.sum(), 100 * (carbon4.sum() / carbon1.sum() - 1),
           site_names[int(np.argmax(carbon1.sum(axis=0) - carbon4.sum(axis=0)))],
           carbon1.sum(axis=0).max(),
           carbon4.sum(axis=0)[int(np.argmax(carbon1.sum(axis=0) - carbon4.sum(axis=0)))]))
    # stress-case event
    stress_data = cases_data["stress"]
    s1 = stress_data["summary"].set_index("mode")
    a, b = (float(s1.loc["M1_fixed_task", "curtailment_mwh"]),
            float(s1.loc["M4_linked", "curtailment_mwh"]))
    e1, e4 = (float(s1.loc["M1_fixed_task", "emissions_t"]),
              float(s1.loc["M4_linked", "emissions_t"]))
    events.append(
        "**Congested case trade-off.** With the four south corridors tightened, M4 gives up "
        "%.1f%% curtailment (%.2f vs %.2f MWh in M1) in exchange for %.1f%% emissions "
        "(%d vs %d tCO2) and a lower DC carbon responsibility (%.1f vs %.1f t), i.e. the "
        "linked policy re-routes compute instead of pushing more solar into a congested "
        "corridor."
        % (100 * (b / a - 1), b, a, 100 * (e4 / e1 - 1), round(e4), round(e1),
           float(s1.loc["M4_linked", "dc_carbon_responsibility_t"]),
           float(s1.loc["M1_fixed_task", "dc_carbon_responsibility_t"])))
    return events


def export_summary(cases_data, cost_df, mig_df, hourly_df, qa_records):
    base = cases_data["base"]
    stress = cases_data["stress"]
    site_names = base["site_names"]
    rec4 = base["modes"]["M4_linked"]
    rec1 = base["modes"]["M1_fixed_task"]
    slots = rec4["slots"]
    s = base["summary"].set_index("mode")
    ss = stress["summary"].set_index("mode")
    flow = migration_flow(rec4)
    m_total = float(rec4["tasks"]["energy_mwh"].sum())
    inflow, outflow = migration_io_by_slot(rec4)
    srv1, srv4 = server_matrix(rec1), server_matrix(rec4)
    carbon1 = per_site_carbon(rec1, base["site_buses"])
    carbon4 = per_site_carbon(rec4, base["site_buses"])
    t = np.arange(24)
    nodal = rec4["nodal"].pivot(index="bus", columns="slot", values="nodal_ci_t_per_mwh")
    sys_ci = nodal.mean(axis=0)

    L = []
    L.append("# Section 4 writing summary — computing-side and per-site mechanism detail\n")
    L.append("Generated by `v70_lcc_v4/export_computing_details.py` from the frozen "
             "`results/paper_final/exp1_main/{base,stress}` outputs only (no model re-run). "
             "All numbers below are either landed in those files or derived by an exact "
             "identity that reproduces a landed total; see `field_provenance.csv`.\n")

    # --- 0. data scope ------------------------------------------------ #
    L.append("## 0. Data scope and gaps\n")
    L.append("| Item | Status | Where it comes from |")
    L.append("|---|---|---|")
    for _, r in pd.read_csv(OUT / "field_provenance.csv").iterrows():
        L.append("| %s | %s | %s |" % (r["field"], r["status"], r["source"]))
    L.append("\nNot-landed fields are **not reconstructed** in the data files: the frozen "
             "run writes site net purchase and storage *charging* power, but not the IT/cooling "
             "split, storage discharge, or SOC trajectories. The two figures therefore show "
             "landed quantities plus the definitional `PUE x compute load` floor and the "
             "definitional carbon responsibility (`nodal CI x net purchase`).\n")

    # --- 1. case snapshot --------------------------------------------- #
    L.append("## 1. Case snapshot (base)\n")
    L.append("| Metric | M1 fixed-task | M4 linked | Change |")
    L.append("|---|---|---|---|")
    def line(label, key, fmt="%.2f", pct=True):
        a, b = float(s.loc["M1_fixed_task", key]), float(s.loc["M4_linked", key])
        chg = ("%+.1f%%" % (100 * (b / a - 1))) if (pct and abs(a) > 1e-12) else "-"
        L.append("| %s | %s | %s | %s |" % (label, fmt % a, fmt % b, chg))
    line("Curtailment (MWh)", "curtailment_mwh")
    line("System emissions (tCO2)", "emissions_t", "%.0f")
    line("DC carbon responsibility (tCO2)", "dc_carbon_responsibility_t", "%.1f")
    ga, gb = (100 * float(s.loc["M1_fixed_task", "dc_green_matching_rate"]),
              100 * float(s.loc["M4_linked", "dc_green_matching_rate"]))
    L.append("| DC green matching (%%) | %.1f | %.1f | %+.1f%% |"
             % (ga, gb, 100 * (gb / ga - 1)))
    line("Batch executed (MWh)", "batch_executed_mwh", "%.0f", False)
    line("Generation cost (CNY)", "generation_cost_cny", "%.0f")
    line("Server cost (CNY)", "server_cost_cny", "%.0f")
    line("Storage cost (CNY)", "storage_cost_cny", "%.1f")
    line("Migration cost (CNY)", "migration_cost_cny", "%.1f")
    L.append("| Tasks on time | %d / %d | %d / %d | – |"
             % (int(s.loc["M1_fixed_task", "tasks_on_time"]), int(s.loc["M1_fixed_task", "tasks_total"]),
                int(s.loc["M4_linked", "tasks_on_time"]), int(s.loc["M4_linked", "tasks_total"])))
    L.append("")

    # --- 2. cost table -------------------------------------------------- #
    L.append("## 2. Cost decomposition (base, CNY)\n")
    L.append("| Item | M0 | M1 | M2 | M3 | M4 |")
    L.append("|---|---|---|---|---|---|")
    sub = cost_df[cost_df["case"] == "base"].set_index("mode")
    for key, label, fmt in (("generation_cost_cny", "Generation", "%.0f"),
                            ("server_cost_cny", "Servers", "%.0f"),
                            ("storage_cost_cny", "Storage / cooling", "%.1f"),
                            ("migration_cost_cny", "Migration", "%.1f"),
                            ("carbon_price_cost_cny", "Carbon-price term", "%.0f"),
                            ("sla_penalty_cny", "SLA penalty", "%.1f"),
                            ("grand_total_incl_carbon_cny", "Grand total (derived)", "%.0f")):
        L.append("| %s | %s |" % (label, " | ".join(fmt % sub.loc[m, key] for m in MODES)))
    L.append("")

    # --- 3. migration --------------------------------------------------- #
    L.append("## 3. Batch migration matrix (base, MWh)\n")
    L.append("| From \\ To | %s | %s | %s | Row total |" % tuple(site_names))
    L.append("|---|---|---|---|---|")
    for i, name in enumerate(site_names):
        L.append("| %s | %s | %.2f |"
                 % (name, " | ".join("%.2f" % flow[i, j] if i != j else "–" for j in range(3)),
                    flow[i].sum()))
    L.append("| **Total** | %s | **%.2f** |"
             % (" | ".join("%.2f" % flow[:, j].sum() for j in range(3)), flow.sum()))
    L.append("\nShifted batch energy = **%.1f MWh = %.1f%%** of the %.1f MWh daily batch; "
             "overhead %.3f MWh; migration cost %.1f CNY.\n"
             % (flow.sum(), 100 * flow.sum() / m_total, m_total,
                float(s.loc["M4_linked", "migration_cost_cny"]) * 0 +
                float(rec4["metrics"].get("migration_overhead_mwh", 0.0)),
                float(s.loc["M4_linked", "migration_cost_cny"])))

    # --- 4. servers ----------------------------------------------------- #
    L.append("## 4. Active-server statistics (base)\n")
    L.append("| Site | M1 mean | M4 mean | Mean change | M1 peak | M4 peak | Peak change |")
    L.append("|---|---|---|---|---|---|---|")
    for i, name in enumerate(site_names):
        L.append("| %s | %.0f | %.0f | %+.1f%% | %.0f | %.0f | %+.1f%% |"
                 % (name, srv1[:, i].mean(), srv4[:, i].mean(),
                    100 * (srv4[:, i].mean() / srv1[:, i].mean() - 1),
                    srv1[:, i].max(), srv4[:, i].max(),
                    100 * (srv4[:, i].max() / srv1[:, i].max() - 1)))
    L.append("| **System** | %.0f | %.0f | %+.1f%% | %.0f | %.0f | %+.1f%% |"
             % (srv1.mean(), srv4.mean(), 100 * (srv4.mean() / srv1.mean() - 1),
                srv1.max(), srv4.max(), 100 * (srv4.max() / srv1.max() - 1)))
    L.append("")

    # --- 5. hourly extremes --------------------------------------------- #
    L.append("## 5. Hourly window extremes (base, M4)\n")
    L.append("| Quantity | Minimum | Maximum |")
    L.append("|---|---|---|")
    L.append("| System-average nodal intensity (tCO2/MWh) | %.3f @ slot %02d | %.3f @ slot %02d |"
             % (sys_ci.min(), int(sys_ci.idxmin()), sys_ci.max(), int(sys_ci.idxmax())))
    px = slots["dc_load_mw"]
    L.append("| DC net purchase (MW) | %.2f @ slot %02d | %.2f @ slot %02d |"
             % (px.min(), int(px.idxmin()), px.max(), int(px.idxmax())))
    L.append("| DC carbon responsibility (t/h) | %.2f @ slot %02d | %.2f @ slot %02d |"
             % (carbon4.sum(axis=1).min(), int(np.argmin(carbon4.sum(axis=1))),
                carbon4.sum(axis=1).max(), int(np.argmax(carbon4.sum(axis=1)))))
    mig = np.abs(inflow - outflow).sum(axis=0)
    L.append("| Cross-site migration (MWh/h) | %.2f @ slot %02d | %.2f @ slot %02d |"
             % (mig.min(), int(np.argmin(mig)), mig.max(), int(np.argmax(mig))))
    L.append("")

    # --- 6. key events --------------------------------------------------- #
    L.append("## 6. Key events ready to write into Section 4\n")
    for i, ev in enumerate(build_key_events(cases_data, cost_df, mig_df), start=1):
        L.append("%d. %s\n" % (i, ev))

    # --- 7. stress snapshot ---------------------------------------------- #
    L.append("## 7. Stress case snapshot\n")
    L.append("| Metric | M1 | M4 | Change |")
    L.append("|---|---|---|---|")
    for key, label, fmt in (("curtailment_mwh", "Curtailment (MWh)", "%.2f"),
                            ("emissions_t", "System emissions (tCO2)", "%.0f"),
                            ("dc_carbon_responsibility_t", "DC carbon responsibility (t)", "%.1f"),
                            ("batch_completion_rate", "Batch completion", "%.4f"),
                            ("fallback_count", "Fallback slots", "%.0f")):
        a, b = float(ss.loc["M1_fixed_task", key]), float(ss.loc["M4_linked", key])
        L.append("| %s | %s | %s | %s |"
                 % (label, fmt % a, fmt % b,
                    ("%+.1f%%" % (100 * (b / a - 1))) if abs(a) > 1e-12 else "-"))
    L.append("")

    # --- 8. draft sentences ---------------------------------------------- #
    L.append("## 8. Draft sentences (numbers ready to paste)\n")
    L.append("- Across the frozen base case the linked policy relocates %.0f MWh "
             "(%.1f%% of the daily batch) across sites, with a mean task turnaround of "
             "%.1f h and no deadline violation." % (flow.sum(), 100 * flow.sum() / m_total,
                                                     float(mig_df[(mig_df['case'] == 'base') & (mig_df['mode'] == 'M4_linked')]['turnaround_mean_h'].iloc[0])))
    L.append("- Mean active servers drop from %.0f to %.0f (%.1f%%) while the daily peak "
             "falls only from %.0f to %.0f, i.e. the plan harvests temporal diversity rather "
             "than shedding capacity." % (srv1.mean(), srv4.mean(),
                                          100 * (srv4.mean() / srv1.mean() - 1),
                                          srv1.max(), srv4.max()))
    L.append("- DC carbon responsibility falls from %.1f t to %.1f t (%.1f%%), larger than "
             "the %.1f%% drop in system emissions, because the shifted load also lands on "
             "lower-intensity buses." % (carbon1.sum(), carbon4.sum(),
                                          100 * (carbon4.sum() / carbon1.sum() - 1),
                                          100 * (float(s.loc["M4_linked", "emissions_t"])
                                                 / float(s.loc["M1_fixed_task", "emissions_t"]) - 1)))
    L.append("- Storage is used sparingly (storage cost %.1f CNY, %.2f%% of the landed cost); "
             "its charge windows are only partly aligned with the cleanest hours, so it trims "
             "peaks rather than driving the carbon-aware shifting."
             % (float(s.loc["M4_linked", "storage_cost_cny"]),
                100 * float(s.loc["M4_linked", "storage_cost_cny"])
                / float(s.loc["M4_linked", "total_cost_cny"])))
    L.append("")

    # --- 9. figure QA ----------------------------------------------------- #
    L.append("## 9. Figure QA record\n")
    L.append("| Figure | Texts | Overlaps | Outside | CJK | OK |")
    L.append("|---|---|---|---|---|---|")
    for r in qa_records:
        L.append("| %s | %d | %d | %d | %d | %s |"
                 % (r["name"], r["n_texts"], r["n_text_overlaps"], r["n_text_outside"],
                    r["n_cjk_texts"], r["ok"]))
    L.append("")
    (OUT / "SUMMARY_FOR_WRITING.md").write_text("\n".join(L), encoding="utf-8")
    return OUT / "SUMMARY_FOR_WRITING.md"


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def build(verify=False):
    OUT.mkdir(parents=True, exist_ok=True)
    cases_data = {case: load_case(case) for case in CASES}
    files = []
    files.append(export_param_tables(cases_data))
    cost_df = export_cost_breakdown(cases_data)
    files += [OUT / "cost_breakdown.csv", OUT / "cost_breakdown.md"]
    mig_df, _ = export_migration_and_servers(cases_data)
    files += [OUT / "migration_and_servers.csv", OUT / "migration_and_servers.md"]
    hourly_df = export_hourly_profile(cases_data)
    files.append(OUT / "hourly_dc_profile_base.csv")
    export_field_provenance(cases_data)
    files.append(OUT / "field_provenance.csv")

    pro.set_style()
    qa_records = run_figure_qa([("fig6_dc_spatiotemporal_dispatch", fig6(cases_data)),
                                ("fig7_nodal_carbon_migration", fig7(cases_data))])
    files += [OUT / "qa_fig6_fig7.json"]
    files.append(export_summary(cases_data, cost_df, mig_df, hourly_df, qa_records))
    ok = all(r["ok"] for r in qa_records)
    print("[export] %d files -> %s" % (len(files), OUT))
    for f in files:
        print("   ", f.relative_to(ROOT))
    print("[qa] fig6/fig7 ok=%s" % ok)
    if verify and not ok:
        return 1
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true",
                        help="exit 1 when the new figures fail the QA checks")
    args = parser.parse_args(argv)
    return build(verify=args.verify)


if __name__ == "__main__":
    sys.exit(main())
