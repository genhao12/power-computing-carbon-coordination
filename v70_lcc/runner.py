# -*- coding: utf-8 -*-
"""End-to-end experiment runner for the v70 electricity-computing-carbon model.

One command runs the whole study:

    python -m v70_lcc.runner --config v70_lcc/configs/v70_lcc/base.json --out results/v70_lcc/base

Stages
------
0. validation      : AC power flow vs. MATPOWER reference, carbon-flow conservation
1. benchmark       : Liu-style IEEE 14-bus checkpoint (OPF + carbon emission flow
                     with a conventional, non-flexible data-centre load)
2. day-ahead       : integer server-count capacity plan + first-pass schedule
3. intraday        : receding-horizon joint re-scheduling with dynamic nodal
                     carbon-intensity feedback, carbon budget and (for the
                     feedback arm) AC line-feedback constraints
4. ablations       : paired arms with the same seeds and final AC audit rule:
                     "linked", "no_line_feedback", "no_carbon_budget"
5. reporting       : CSV tables, solver/iteration logs, manifest and markdown report
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
import time
import traceback
from pathlib import Path

import numpy as np

from .config import (default_config, load_config, merge_config, parameter_registry,
                     RESULTS_ROOT)
from .scenario import build_scenario
from .model import SolveInputs, solve_horizon, solve_conventional_dispatch
from .carbon import carbon_emission_flow, green_attribute_flow, attribute_flow
from .ac_feedback import (ac_audit, required_reductions, feedback_from_audits,
                          security_fallback)
from .network14 import Network

LOGGER = logging.getLogger("v70_lcc")


# --------------------------------------------------------------------------- #
# small helpers
# --------------------------------------------------------------------------- #
def _json_default(obj):
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, Path):
        return str(obj)
    raise TypeError("not serializable: %r" % (obj,))


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, default=_json_default)


def write_csv(path, rows, columns=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    columns = columns or list(rows[0].keys())
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k) for k in columns})


def setup_logging(log_file: Path):
    LOGGER.handlers.clear()
    LOGGER.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s", "%H:%M:%S")
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(fmt)
    LOGGER.addHandler(stream)
    log_file.parent.mkdir(parents=True, exist_ok=True)
    fh = logging.FileHandler(log_file, mode="w", encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s"))
    LOGGER.addHandler(fh)
    return log_file


def _site_bus_indices(scenario):
    return np.array([scenario.net.idx[int(s["bus"])] for s in scenario.sites], dtype=int)


def _emission_factors(cfg):
    return np.asarray(cfg["generation"]["emission_factor_t_per_mwh"], dtype=float)


def cef_for_slot(cfg, scenario, slot, pg, ren_mw, site_net_mw, audit=None):
    """Compute CEF and green attribution for one executed slot."""
    net = scenario.net
    ef = _emission_factors(cfg)
    gen_bus = np.asarray(net.gen_idx, dtype=int)
    ren_bus = np.asarray([net.idx[r.bus] for r in scenario.renewables], dtype=int)
    load = scenario.base_load_mw[slot].copy()
    for s, b in enumerate([net.idx[int(x["bus"])] for x in scenario.sites]):
        load[b] += float(site_net_mw[s])
    ren_vec = np.zeros(net.nbus)
    for r, val in enumerate(ren_mw):
        ren_vec[ren_bus[r]] += float(val)
    if audit is not None and audit["converged"]:
        pf = audit["branch_p_from_mw"]
        pt = audit["branch_loss_mw"] - pf
        pg_used = audit["pg"]
    else:
        inj = _injection_vector(net, pg, ren_vec, load, site_net_mw, scenario)
        flows = net.ptdf_matrix() @ inj
        pf = flows
        pt = -flows
        pg_used = np.asarray(pg, float)
    load_bus = load
    cef = carbon_emission_flow(net, pg_used, gen_bus, ef, ren_vec, load_bus,
                               pf=pf, pt=pt)
    gen_by_bus = np.zeros(net.nbus)
    np.add.at(gen_by_bus, gen_bus, pg_used)
    green = green_attribute_flow(net, ren_vec, load_bus, gen_by_bus, pf=pf, pt=pt)
    site_buses = [net.idx[int(x["bus"])] for x in scenario.sites]
    dc_ci = cef["w"][site_buses]
    dc_carbon = float(sum(dc_ci[s] * float(site_net_mw[s]) for s in range(len(site_buses))))
    green_dc = float(sum(green["w"][site_buses[s]] * float(site_net_mw[s])
                         for s in range(len(site_buses))))
    total_dc = float(np.sum(site_net_mw))
    return {
        "cef": cef,
        "green": green,
        "dc_ci": dc_ci,
        "dc_carbon_t_per_h": dc_carbon,
        "green_dc_mwh_per_h": green_dc,
        "dc_load_mw": total_dc,
        "green_matching": float(green_dc / total_dc) if total_dc > 1e-9 else 0.0,
        "pg_ac": np.asarray(pg_used, float),
        "loss_carbon_t_per_h": float(cef["total_loss"]),
    }


def try_vset_fix(cfg, scenario, slot, pg, ren_mw, site_net_mw):
    """Try generator voltage set-point adjustments to clear AC violations.

    Lowering the set-points reduces reactive flows and therefore branch loading
    and over-voltage; raising them helps under-voltage.  Returns (audit, cap) or
    (None, None).  This is a grid-side operational lever used before any load
    shedding, both in the feedback loop and in the emergency fallback.
    """
    net = scenario.net
    for cap in (1.02, 1.01, 1.00, 0.99, 0.98, 1.04, 1.05):
        vset_try = (np.minimum(net.vset, cap) if cap <= 1.03
                    else np.maximum(net.vset, cap))
        audit = ac_audit(cfg, scenario, slot, pg, ren_mw, site_net_mw, vset=vset_try)
        if (audit["converged"] and audit["max_loading"] <= 1.0 + 1e-9
                and audit["min_vm"] >= float(net.vmin.min()) - 1e-9
                and audit["max_vm"] <= float(net.vmax.max()) + 1e-9):
            return audit, cap
    return None, None


def grid_redispatch_secure(cfg, scenario, slot, ren_mw, site_net_mw, max_iter=12):
    """Iteratively derate violated branches and solve a cost-min OPF until the AC
    audit is strictly secure.  Returns (audit, ok)."""
    net = scenario.net
    ratings = np.ones(net.nbranch)
    best = None
    for _ in range(max_iter):
        conv = solve_conventional_dispatch(cfg, scenario, slot, site_net_mw,
                                           log_file=cfg.get("_gurobi_log"),
                                           branch_ratings=ratings)
        if conv is None:
            break
        audit = ac_audit(cfg, scenario, slot, conv["pg"], ren_mw, site_net_mw)
        best = audit
        if (audit["converged"] and audit["max_loading"] <= 1.0 + 1e-9
                and audit["min_vm"] >= float(net.vmin.min()) - 1e-9
                and audit["max_vm"] <= float(net.vmax.max()) + 1e-9):
            return audit, True
        if not audit["branches_bad"]:
            # voltage-driven: try set-point adjustment with this dispatch
            for cap in (1.02, 1.01, 1.00, 0.99, 0.98, 1.04, 1.05):
                vset_try = (np.minimum(net.vset, cap) if cap <= 1.03
                            else np.maximum(net.vset, cap))
                audit2 = ac_audit(cfg, scenario, slot, conv["pg"], ren_mw,
                                  site_net_mw, vset=vset_try)
                if (audit2["converged"] and audit2["max_loading"] <= 1.0 + 1e-9
                        and audit2["min_vm"] >= float(net.vmin.min()) - 1e-9
                        and audit2["max_vm"] <= float(net.vmax.max()) + 1e-9):
                    return audit2, True
            break
        for l in audit["branches_bad"]:
            ratings[l] *= 0.93
    return best, False


def _injection_vector(net, pg, ren_vec, load, site_net_mw, scenario):
    inj = np.zeros(net.nbus)
    for g, bus in enumerate(net.gen_idx):
        inj[bus] += float(pg[g])
    inj += ren_vec
    inj -= load
    return inj


# --------------------------------------------------------------------------- #
# Stage 0: validation
# --------------------------------------------------------------------------- #
def validate_model(cfg, scenario):
    net = scenario.net
    pf = net.validate_standard_pf()
    # carbon-flow conservation on one representative slot (conventional dispatch)
    test_slot = min(12, scenario.slots - 1)
    res = solve_conventional_dispatch(cfg, scenario, test_slot, np.zeros(scenario.n_sites),
                                        log_file=cfg.get("_gurobi_log"))
    cef_check = None
    if res is not None:
        net_dummy = scenario.net
        ef = _emission_factors(cfg)
        gen_bus = np.asarray(net_dummy.gen_idx, dtype=int)
        ren_bus = np.asarray([net_dummy.idx[r.bus] for r in scenario.renewables], dtype=int)
        ren_vec = np.zeros(net_dummy.nbus)
        for r, val in enumerate(res["ren"]):
            ren_vec[ren_bus[r]] += val
        load = scenario.base_load_mw[test_slot].copy()
        # AC flows for the conventional dispatch
        pd = load - ren_vec
        ac = net_dummy.ac_power_flow(res["pg"], pd=pd, qd=scenario.base_q_mvar[test_slot])
        cef = carbon_emission_flow(net_dummy, ac["pg"], gen_bus, ef, ren_vec, load,
                                   pf=ac["branch_p_from_mw"],
                                   pt=ac["branch_loss_mw"] - ac["branch_p_from_mw"])
        cef_check = {
            "slot": test_slot,
            "total_emissions_t_per_h": cef["total_emissions"],
            "load_carbon_t_per_h": cef["total_load"],
            "loss_carbon_t_per_h": cef["total_loss"],
            "conservation_rel_error": cef["conservation_rel_error"],
            "matrix_condition": cef["matrix_condition"],
            "converged": ac["converged"],
        }
    checks = {
        "ac_power_flow_vs_matpower": pf,
        "carbon_flow_conservation": cef_check,
        "notes": [
            "AC PF is validated against a PYPOWER (MATPOWER port) run of the same "
            "case14 data; the Vm/Va columns embedded in case14.m are a rounded CDF "
            "state and differ by up to 1.3e-3 pu / 0.017 deg.",
            "Carbon flow follows the C-OPF proportional-sharing formulation; the "
            "conservation residual is checked per slot.",
        ],
    }
    return checks


# --------------------------------------------------------------------------- #
# Conventional benchmark (Liu-style checkpoint)
# --------------------------------------------------------------------------- #
def conventional_site_loads(cfg, scenario):
    """Fixed, non-flexible data-centre load: execute each batch task at its origin
    as early as possible, flattening within the arrival->deadline window."""
    nsites = scenario.n_sites
    T = scenario.slots
    dt = scenario.dt
    sites = scenario.sites
    server_lists = []
    it_jobs = [np.zeros(T) for _ in range(nsites)]
    for k, task in enumerate(scenario.tasks):
        s = task.origin_site
        slots = list(range(task.arrival, task.deadline + 1))
        if not slots:
            continue
        per = task.energy_mwh / len(slots)
        for t in slots:
            it_jobs[s][t] += per
    batch_it = [job.copy() for job in it_jobs]
    for s in range(nsites):
        if not scenario.sites[s].get("_benchmark_capacity"):
            pass
    cap_servers = []
    site_net = np.zeros((nsites, T))
    servers = np.zeros((nsites, T))
    for s, site in enumerate(sites):
        total_it = scenario.interactive_mwh[s] + batch_it[s]            # MWh per slot
        load_mw = total_it / dt
        p_load = site["p_load_kw_per_server"] / 1000.0
        need_servers = np.ceil(load_mw / p_load)
        need_servers = np.clip(need_servers, site["s_min"], site["s_max"])
        # spill over-capacity energy to later slots (as a simple queue)
        queue = 0.0
        done = np.zeros(T)
        for t in range(T):
            capacity_mwh = site["s_max"] * p_load * dt
            available = capacity_mwh - (scenario.interactive_mwh[s, t] + queue)
            served = min(available, batch_it[s][t] + queue)
            served = max(served, 0.0)
            done[t] = served
            queue = max(queue + batch_it[s][t] - served, 0.0)
        total_it = scenario.interactive_mwh[s] + done
        it_mw = total_it / dt
        idle = site["p_idle_kw_per_server"] / 1000.0 * need_servers
        it_load = idle + it_mw
        cooling = (site["pue"] - 1.0) * it_load
        site_net[s] = it_load + cooling
        servers[s] = need_servers
    return site_net, servers, batch_it


def run_benchmark(cfg, scenario):
    LOGGER.info("Stage 1/4: Liu-style IEEE14 benchmark (OPF + CEF, conventional DC load)")
    T = scenario.slots
    site_net, servers, batch_it = conventional_site_loads(cfg, scenario)
    rows = []
    dispatch_rows = []
    cef_rows = []
    total_curtail = 0.0
    total_emissions = 0.0
    total_cost = 0.0
    total_green = 0.0
    total_dc_energy = 0.0
    ac_viol_slots = 0
    ac_max_loading = 0.0
    for t in range(T):
        res = solve_conventional_dispatch(cfg, scenario, t, site_net[:, t],
                                          use_forecast=False,
                                          log_file=cfg.get("_gurobi_log"))
        if res is None:
            LOGGER.error("benchmark slot %d: conventional OPF infeasible", t)
            continue
        audit = ac_audit(cfg, scenario, t, res["pg"], res["ren"], site_net[:, t])
        info = cef_for_slot(cfg, scenario, t, res["pg"], res["ren"], site_net[:, t],
                            audit=audit if audit["converged"] else None)
        pg_use = audit["pg"] if audit["converged"] else res["pg"]
        curtail = res["curtailment_mwh"]
        emis = float(sum(_emission_factors(cfg)[g] * pg_use[g] for g in range(scenario.net.ngen)))
        gen_cost = float(sum(scenario.net.c2[g] * pg_use[g] ** 2
                             + scenario.net.c1[g] * pg_use[g] + scenario.net.c0[g]
                             for g in range(scenario.net.ngen)))
        cost = gen_cost + float(sum(servers[s, t] * scenario.sites[s]["server_cost_cny_per_server_h"]
                                    * scenario.dt for s in range(scenario.n_sites)))
        server_cost = float(sum(servers[s, t] * scenario.sites[s]["server_cost_cny_per_server_h"] * scenario.dt
                                for s in range(scenario.n_sites)))
        dc_load = float(site_net[:, t].sum())
        ac_viol_slots += int(audit["has_violation"] or not audit["converged"])
        ac_max_loading = max(ac_max_loading, audit["max_loading"])
        total_curtail += curtail
        total_emissions += emis * scenario.dt
        total_cost += cost
        total_green += info["green_dc_mwh_per_h"] * scenario.dt
        total_dc_energy += dc_load * scenario.dt
        dispatch_rows.append({
            "slot": t,
            "pg_bus1": res["pg"][0], "pg_bus2": res["pg"][1], "pg_bus3": res["pg"][2],
            "pg_bus6": res["pg"][3], "pg_bus8": res["pg"][4],
            "ren_total_mw": float(res["ren"].sum()),
            "curtail_mwh": curtail,
            "emissions_t": emis * scenario.dt,
            "gen_cost_cny": gen_cost,
            "server_cost_cny": server_cost,
            "dc_load_mw": dc_load,
            "ac_max_loading": audit["max_loading"],
            "ac_min_vm": audit["min_vm"],
            "ac_max_vm": audit["max_vm"],
            "ac_converged": audit["converged"],
            "ac_violations": audit["violation_count"],
        })
        for r, ren in enumerate(scenario.renewables):
            cef_rows.append({"slot": t, "bus": int(ren.bus),
                             "nodal_ci_t_per_mwh": float(info["dc_ci"][0])})
            break
        rows.append({"slot": t})
    avail = float(sum(r.available_mw.sum() for r in scenario.renewables)) * scenario.dt
    metrics = {
        "curtailment_mwh": total_curtail,
        "curtailment_rate": total_curtail / avail if avail else 0.0,
        "emissions_t": total_emissions,
        "generation_and_dispatch_cost_cny": total_cost,
        "dc_energy_mwh": total_dc_energy,
        "dc_green_energy_mwh": total_green,
        "dc_green_matching_rate": total_green / total_dc_energy if total_dc_energy else 0.0,
        "renewable_available_mwh": avail,
        "ac_violation_slots": ac_viol_slots,
        "ac_max_loading": ac_max_loading,
    }
    return {"metrics": metrics, "dispatch": dispatch_rows, "site_net": site_net,
            "servers": servers, "batch_it": batch_it}


# --------------------------------------------------------------------------- #
# data-centre load / task state helpers
# --------------------------------------------------------------------------- #
def new_task_state(scenario):
    return {task.task_id: {"remaining": float(task.energy_mwh),
                           "earliest": int(task.arrival),
                           "deadline": int(task.deadline),
                           "origin": int(task.origin_site),
                           "migratable": bool(task.migratable),
                           "data_gb": float(task.data_gb)}
            for task in scenario.tasks}


def init_soc(scenario):
    return {}


def run_arm(cfg, scenario, arm_name, carbon_cap=None, line_feedback=True,
            carbon_budget=True, verbose=False):
    """Run one day-ahead + intraday arm and return full records."""
    LOGGER.info("=" * 78)
    LOGGER.info("ARM %s | carbon_budget=%s cap=%s | line_feedback=%s",
                arm_name, carbon_budget, None if carbon_cap is None else round(carbon_cap, 1),
                line_feedback)
    t0 = time.time()
    net = scenario.net
    T, dt = scenario.slots, scenario.dt
    nsites = scenario.n_sites
    solver_cfg = cfg.get("solver", {})
    da_tl = float(solver_cfg.get("da_time_limit", 180.0))
    id_tl = float(solver_cfg.get("id_time_limit", 180.0))
    mip_gap = float(solver_cfg.get("mip_gap", 1e-4))
    ef = cfg["generation"]["emission_factor_t_per_mwh"]
    site_buses = _site_bus_indices(scenario)

    # ------------------------------------------------------------- day-ahead
    loss_fc = 0.03 * scenario.base_load_forecast_mw.sum(axis=1)
    signal = np.zeros((nsites, T))
    da_result = None
    da_cef_rows = []
    for da_iter in range(3):
        inp = SolveInputs(mode="da", horizon=list(range(T)),
                          task_remaining={t.task_id: t.energy_mwh for t in scenario.tasks},
                          task_earliest={t.task_id: t.arrival for t in scenario.tasks},
                          carbon_budget_remaining=carbon_cap if carbon_budget else None,
                          carbon_signal=signal, use_forecast=True,
                          loss_allowance_mw=loss_fc,
                          log_file=cfg.get("_gurobi_log"), time_limit=da_tl,
                          mip_gap=mip_gap, output_flag=1 if verbose else 0)
        da_result = solve_horizon(cfg, scenario, inp, verbose=verbose)
        if not da_result.feasible:
            LOGGER.error("DA infeasible for arm %s (iteration %d)", arm_name, da_iter + 1)
            break
        # update dynamic carbon intensity from the DA dispatch (forecast flows)
        new_signal = np.zeros((nsites, T))
        for t in range(T):
            info = cef_for_slot(cfg, scenario, t, da_result.pg[:, t],
                                da_result.ren[:, t], da_result.site_net_mw[:, t])
            new_signal[:, t] = info["dc_ci"]
            if da_iter == 2:
                da_cef_rows.append({"slot": t, **{("ci_site_%d" % (s + 1)): float(info["dc_ci"][s])
                                                   for s in range(nsites)}})
        delta = float(np.max(np.abs(new_signal - signal)))
        signal = 0.5 * signal + 0.5 * new_signal
        LOGGER.info("DA iteration %d: %s obj=%.3f curtail=%.1f MWh emissions=%.1f t "
                    "signal_change=%.4f tCO2/MWh", da_iter + 1, da_result.status,
                    da_result.objective, da_result.curtail_mwh.sum(),
                    da_result.emissions_t.sum(), delta)
        if delta < 1e-4:
            break
    if da_result is None or not da_result.feasible:
        return {"name": arm_name, "failed": True, "reason": "day-ahead infeasible"}
    capacity = da_result.server_count                       # (n_sites, T)
    # estimate AC losses for the DA plan (used as loss allowance in the ID model)
    loss_arr = np.zeros(T)
    for t in range(T):
        audit = ac_audit(cfg, scenario, t, da_result.pg[:, t], da_result.ren[:, t],
                         da_result.site_net_mw[:, t])
        loss_arr[t] = max(audit["total_loss_mw"], 0.0) if audit["converged"] else 0.03 * scenario.base_load_mw[t].sum()

    # --------------------------------------------------------------- intraday
    task_state = new_task_state(scenario)
    soc = {}   # (site, "battery"/"ice") fraction
    soc_terminal = {}
    for s, site in enumerate(scenario.sites):
        soc[(s, "battery")] = float(site["battery"]["soc_init"])
        soc[(s, "ice")] = float(site["ice"]["soc_init"])
        soc_terminal[(s, "battery")] = float(site["battery"]["soc_init"])
        soc_terminal[(s, "ice")] = float(site["ice"]["soc_init"])
    pg_prev = np.asarray(da_result.pg[:, 0], dtype=float) if T else None
    emitted = 0.0
    slots_records = []
    iteration_rows = []
    task_exec = {task.task_id: np.zeros((nsites, T)) for task in scenario.tasks}
    mig_charged = set()
    da_plan = {
        "capacity": capacity,
        "site_net": da_result.site_net_mw,
        "pg": da_result.pg,
        "ren": da_result.ren,
        "curtail": da_result.curtail_mwh,
        "emissions": da_result.emissions_t,
        "server_count": da_result.server_count,
        "terms": da_result.terms,
        "status": da_result.status,
        "objective": da_result.objective,
    }

    for t in range(T):
        horizon = list(range(t, T))
        Th = len(horizon)
        task_remaining = {}
        task_earliest = {}
        for tid, st in task_state.items():
            if st["remaining"] > 1e-9 and st["deadline"] >= t:
                task_remaining[tid] = st["remaining"]
                task_earliest[tid] = max(st["earliest"], t)
        cap_h = np.asarray(capacity[:, t:], dtype=float)
        signal_h = np.asarray(signal[:, t:], dtype=float)
        loss_h = np.asarray(loss_arr[t:], dtype=float)
        budget_remaining = None
        if carbon_budget and carbon_cap is not None:
            budget_remaining = max(carbon_cap - emitted, 0.0)
        site_upper = {}
        ren_upper = {}
        branch_factor = np.ones((net.nbranch, Th))
        accepted = None
        iterations = 0
        prev_audit = None
        slot_budget_relaxed = False
        vset_caps = {}
        feedback_log = []
        for it in range(int(cfg["ac_feedback"]["max_iterations"]) + 1):
            iterations = it + 1
            inp = SolveInputs(
                mode="id", horizon=horizon, capacity=cap_h,
                task_remaining=task_remaining, task_earliest=task_earliest,
                soc_init=soc, soc_terminal=soc_terminal,
                carbon_budget_remaining=budget_remaining,
                carbon_signal=signal_h, site_load_upper=site_upper,
                ren_upper=ren_upper, branch_limit_factor=branch_factor,
                loss_allowance_mw=loss_h, prev_pg=pg_prev,
                use_forecast=False, time_limit=id_tl, mip_gap=mip_gap,
                output_flag=1 if verbose else 0)
            inp.log_file = cfg.get("_gurobi_log")
            res = solve_horizon(cfg, scenario, inp, verbose=verbose)
            relaxations = []
            if not res.feasible:
                # staged relaxation: ramp boundary -> AC feedback bounds -> carbon budget
                for relax in ("prev_pg", "feedback", "budget", "drop"):
                    if relax == "prev_pg":
                        inp.prev_pg = None
                    elif relax == "feedback":
                        inp.site_load_upper = {}
                        inp.ren_upper = {}
                    elif relax == "budget":
                        inp.carbon_budget_remaining = None
                        slot_budget_relaxed = True
                    else:
                        inp.allow_task_drop = True
                    relaxations.append(relax)
                    res = solve_horizon(cfg, scenario, inp, verbose=verbose)
                    if res.feasible:
                        LOGGER.warning("slot %d iteration %d: ID infeasible, recovered by "
                                       "relaxing %s", t, it + 1, relax)
                        break
            if not res.feasible:
                LOGGER.error("slot %d iteration %d: ID infeasible (%s, relaxations=%s)",
                             t, it + 1, res.status, relaxations)
                feedback_log.append({"iteration": it + 1, "status": res.status})
                break
            # AC audit of the current slot (and next audit slots)
            audit_slots = [ts for ts in horizon[:int(cfg["time"]["ac_audit_slots"])]]
            dispatch_by_slot = {}
            audits = []
            for ts in audit_slots:
                pos = horizon.index(ts)
                audit = ac_audit(cfg, scenario, ts, res.pg[:, pos], res.ren[:, pos],
                                 res.site_net_mw[:, pos])
                audits.append(audit)
                dispatch_by_slot[ts] = {"pg": res.pg[:, pos], "ren": res.ren[:, pos],
                                        "site_net": res.site_net_mw[:, pos]}
                if audit["converged"]:
                    loss_h[pos] = 0.5 * loss_h[pos] + 0.5 * audit["total_loss_mw"]
                feedback_log.append({
                    "iteration": it + 1, "slot": ts,
                    "max_loading": audit["max_loading"],
                    "min_vm": audit["min_vm"], "max_vm": audit["max_vm"],
                    "violations": audit["violation_count"],
                    "converged": audit["converged"],
                })
            violation_slots = [a for a in audits if (not a["converged"]) or a["has_violation"]]
            if not violation_slots:
                accepted = res
                break
            if line_feedback:
                vset_ok = {}
                for a in violation_slots:
                    pos = horizon.index(a["slot"])
                    audit_fix, cap = try_vset_fix(cfg, scenario, a["slot"], res.pg[:, pos],
                                                  res.ren[:, pos], res.site_net_mw[:, pos])
                    if audit_fix is None:
                        vset_ok = {}
                        break
                    vset_ok[a["slot"]] = cap
                if vset_ok:
                    vset_caps.update(vset_ok)
                    accepted = res
                    LOGGER.info("slot %d: AC violations cleared by generator voltage "
                                "set-point adjustment %s (no load/curtailment change)",
                                t, vset_ok)
                    break
            if not line_feedback:
                accepted = res
                break
            fb = feedback_from_audits(cfg, scenario, audits, dispatch_by_slot)
            site_upper.update(fb["site_upper"])
            ren_upper.update(fb["ren_upper"])
            for (branch, slot) in fb["derated"]:
                pos = horizon.index(slot)
                branch_factor[branch, pos] *= (1.0 - float(cfg["ac_feedback"]["derate_factor"]))
            LOGGER.info("slot %d iter %d: %d violation slot(s); feedback bounds: "
                        "load=%d ren=%d derated=%d", t, it + 1, len(violation_slots),
                        len(fb["site_upper"]), len(fb["ren_upper"]), len(fb["derated"]))
            if it >= int(cfg["ac_feedback"]["max_iterations"]):
                accepted = res
                break
        failure_fallback = False
        if accepted is None:
            LOGGER.error("slot %d: no accepted schedule; using DA plan (failure fallback)", t)
            accepted = SolveResultFallback(da_result, t)
            failure_fallback = True
        # ----------------------------------------------------- execute slot t
        pos0 = 0
        site_net = accepted.site_net_mw[:, pos0].astype(float).copy()
        batt_ch = accepted.batt_ch_mw[:, pos0].astype(float).copy()
        ice_ch = accepted.ice_ch_mw[:, pos0].astype(float).copy()
        interactive = scenario.interactive_mwh[:, t].astype(float).copy()
        # task energies executed in this slot
        batch_tasks = {}
        for tid in task_remaining:
            arr = accepted.task_energy.get(tid)
            if arr is None:
                continue
            e = float(arr[:, pos0].sum())
            if e > 1e-9:
                sidx = int(np.argmax(arr[:, pos0]))
                batch_tasks[tid] = (sidx, e)
        pg_exec = accepted.pg[:, pos0].astype(float).copy()
        model_drop = float(sum((accepted.drop_mwh or {}).values()))
        ren_exec = accepted.ren[:, pos0].astype(float).copy()
        avail_vec = np.array([ren.available_mw[t] for ren in scenario.renewables], dtype=float)
        ren_exec = np.clip(ren_exec, 0.0, avail_vec)
        # candidate (pre-feedback) violation count for this slot
        cand_viol = -1
        for row in feedback_log:
            if row.get("slot") == t and "violations" in row:
                cand_viol = max(cand_viol, int(row["violations"]))
        vset_cap = vset_caps.get(t)
        if vset_cap is not None:
            net_vset = (np.minimum(net.vset, vset_cap) if vset_cap <= 1.03
                        else np.maximum(net.vset, vset_cap))
            audit_before = ac_audit(cfg, scenario, t, pg_exec, ren_exec, site_net,
                                    vset=net_vset)
        else:
            audit_before = ac_audit(cfg, scenario, t, pg_exec, ren_exec, site_net)
        if cand_viol < 0:
            cand_viol = audit_before["violation_count"]
        fallback = None
        grid_redispatch = False
        emergency_zero = None
        if (not audit_before["converged"]) or audit_before["has_violation"]:
            fb = security_fallback(
                cfg, scenario, t, audit_before["pg"], ren_exec, site_net,
                batt_ch=batt_ch, ice_ch=ice_ch,
                batch_energy_by_task=batch_tasks, interactive_mw=interactive)
            fallback = {k: v for k, v in fb.items()
                        if k not in ("final_audit", "batch_energy_by_task", "site_net",
                                     "batt_ch", "ice_ch", "interactive_mw", "ren")}
            fallback["final_max_loading"] = fb["final_audit"]["max_loading"]
            fallback["final_min_vm"] = fb["final_audit"]["min_vm"]
            fallback["final_max_vm"] = fb["final_audit"]["max_vm"]
            fallback["final_violations"] = fb["final_audit"]["violation_count"]
            fallback["failure_fallback"] = failure_fallback
            site_net = fb["site_net"]
            batt_ch = fb["batt_ch"]
            ice_ch = fb["ice_ch"]
            ren_exec = np.clip(fb["ren"], 0.0, avail_vec)
            batch_tasks = fb["batch_energy_by_task"]
            interactive = (interactive if fb["interactive_mw"] is None else fb["interactive_mw"])
            audit_exec = fb["final_audit"]
            pg_exec = audit_exec["pg"]
            # final grid-side re-dispatch: iteratively derate violated branches and
            # solve a cost-min OPF until the AC audit passes (or give up)
            if (not audit_exec["converged"]) or audit_exec["has_violation"]:
                ratings = np.ones(net.nbranch)
                best = None
                for attempt in range(8):
                    conv = solve_conventional_dispatch(
                        cfg, scenario, t, site_net, log_file=cfg.get("_gurobi_log"),
                        branch_ratings=ratings)
                    if conv is None:
                        break
                    audit2 = ac_audit(cfg, scenario, t, conv["pg"], ren_exec, site_net)
                    best = (conv, audit2)
                    if audit2["converged"] and not audit2["has_violation"]:
                        pg_exec = audit2["pg"]
                        audit_exec = audit2
                        grid_redispatch = True
                        break
                    if len(audit2["branches_bad"]) == 0:
                        break
                    for l in audit2["branches_bad"]:
                        ratings[l] *= 0.95
                if (not grid_redispatch) and best is not None:
                    pg_exec = best[1]["pg"]
                    audit_exec = best[1]
            # last resort: zero the data-centre load, then the renewables
            if (not audit_exec["converged"]) or audit_exec["has_violation"]:
                for zero_mode in ("site", "both"):
                    sn = np.zeros(nsites) if zero_mode in ("site", "both") else site_net
                    rn = np.zeros(len(ren_exec)) if zero_mode == "both" else ren_exec
                    audit3 = ac_audit(cfg, scenario, t, audit_exec["pg"], rn, sn)
                    if audit3["converged"] and not audit3["has_violation"]:
                        site_net = sn
                        ren_exec = rn
                        pg_exec = audit3["pg"]
                        audit_exec = audit3
                        emergency_zero = zero_mode
                        break
            fallback["grid_redispatch"] = grid_redispatch
            fallback["emergency_zero"] = emergency_zero
            if fb.get("vset_cap") is not None:
                vset_cap = fb["vset_cap"]
                fallback["vset_cap"] = vset_cap
            LOGGER.warning("slot %d: security fallback used (shed batch %.2f MWh, "
                           "interactive %.2f MWh, renewable %.2f MWh, steps=%d, "
                           "grid_redispatch=%s, final max loading %.3f, violations=%d)",
                           t, fallback["shed_batch_mwh"], fallback["shed_interactive_mwh"],
                           fallback["shed_renewable_mwh"], fallback["steps"],
                           grid_redispatch, fallback["final_max_loading"],
                           fallback["final_violations"])
        else:
            audit_exec = audit_before
            pg_exec = audit_exec["pg"] if audit_exec["converged"] else pg_exec
        # strict final AC feasibility: no tolerance is accepted in the delivered
        # checks.  Curtail renewables first, then reduce site load, until the
        # AC audit is strictly inside all limits.
        strict_steps = 0
        strict_ren = 0.0
        strict_site = 0.0
        vset_cap = None
        while strict_steps < 60:
            below = audit_exec["min_vm"] < float(net.vmin.min()) - 1e-9
            above = audit_exec["max_vm"] > float(net.vmax.max()) + 1e-9
            branch_bad = audit_exec["max_loading"] > 1.0 + 1e-9
            bad = ((not audit_exec["converged"]) or branch_bad or below or above)
            if not bad:
                break
            # grid-side lever first: generator voltage set-points
            fixed = False
            for cap in (1.02, 1.01, 1.00, 0.99, 0.98, 1.04, 1.05):
                vset_try = (np.minimum(net.vset, cap) if cap <= 1.03
                            else np.maximum(net.vset, cap))
                audit_try = ac_audit(cfg, scenario, t, audit_exec["pg"], ren_exec,
                                     site_net, vset=vset_try)
                if (audit_try["converged"]
                        and audit_try["max_loading"] <= 1.0 + 1e-9
                        and audit_try["min_vm"] >= float(net.vmin.min()) - 1e-9
                        and audit_try["max_vm"] <= float(net.vmax.max()) + 1e-9):
                    audit_exec = audit_try
                    pg_exec = audit_try["pg"]
                    vset_cap = cap
                    fixed = True
                    break
            if fixed:
                break
            audit_rd, ok_rd = grid_redispatch_secure(cfg, scenario, t, ren_exec, site_net)
            if ok_rd:
                audit_exec = audit_rd
                pg_exec = audit_rd["pg"]
                grid_redispatch = True
                break
            strict_steps += 1
            if float(np.sum(ren_exec)) > 1e-6:
                cut = np.minimum(np.maximum(ren_exec * 0.02, 0.02), ren_exec)
                ren_exec = ren_exec - cut
                strict_ren += float(cut.sum())
            elif float(np.sum(site_net)) > 1e-6:
                cut = site_net * 0.05
                site_net = np.maximum(site_net - cut, 0.0)
                strict_site += float(cut.sum())
            else:
                break
            audit_exec = ac_audit(cfg, scenario, t, audit_exec["pg"], ren_exec, site_net)
            pg_exec = audit_exec["pg"]
        if strict_steps:
            LOGGER.info("slot %d: strict AC adjustment required (renewable %.2f MWh, "
                        "site %.2f MWh, steps=%d, final max loading %.4f)",
                        t, strict_ren, strict_site, strict_steps,
                        audit_exec["max_loading"])
        final_bad = ((not audit_exec["converged"])
                     or audit_exec["max_loading"] > 1.0 + 1e-9
                     or audit_exec["min_vm"] < float(net.vmin.min()) - 1e-9
                     or audit_exec["max_vm"] > float(net.vmax.max()) + 1e-9)
        if final_bad:
            LOGGER.error("slot %d: final AC audit still infeasible (max loading %.4f, "
                         "V range [%.4f, %.4f])", t, audit_exec["max_loading"],
                         audit_exec["min_vm"], audit_exec["max_vm"])
        if fallback is not None:
            fallback["strict_renewable_mwh"] = strict_ren
            fallback["strict_site_mwh"] = strict_site
            fallback["final_secure"] = not final_bad
        # update task state
        dropped_here = []
        for tid, st in task_state.items():
            if st["remaining"] <= 1e-9:
                continue
            if tid in batch_tasks:
                _, e = batch_tasks[tid]
                task_exec[tid][batch_tasks[tid][0], t] += e
                st["remaining"] = max(st["remaining"] - e, 0.0)
                sidx = batch_tasks[tid][0]
                if sidx != st["origin"] and tid not in mig_charged:
                    mig_charged.add(tid)
            if st["remaining"] <= 1e-9:
                continue
            if st["deadline"] <= t:
                dropped_here.append({"task_id": tid, "dropped_mwh": st["remaining"]})
                st["remaining"] = 0.0
        # storage state and cost
        batt_soc_next = float(accepted.batt_soc[:, pos0 + 1][0]) if False else None
        soc_next = {}
        for s, site in enumerate(scenario.sites):
            batt = site["battery"]
            e_b = float(batt["energy_mwh"])
            soc0_b = float(accepted.batt_soc[s, pos0])
            soc_next[(s, "battery")] = float(np.clip(
                soc0_b + dt * (float(batt["eta_ch"]) * batt_ch[s]
                               - accepted.batt_dis_mw[s, pos0] / float(batt["eta_dis"])) / e_b,
                float(batt["soc_min"]), float(batt["soc_max"])))
            ice = site["ice"]
            e_i = float(ice["energy_mwh"])
            soc0_i = float(accepted.ice_soc[s, pos0])
            soc_next[(s, "ice")] = float(np.clip(
                soc0_i + dt * (float(ice["eta_ch"]) * ice_ch[s]
                               - accepted.ice_dis_mw[s, pos0] / float(ice["eta_dis"])) / e_i,
                float(ice["soc_min"]), float(ice["soc_max"])))
        soc = soc_next
        soc_end_batt = np.array([soc[(s, "battery")] for s in range(nsites)])
        soc_end_ice = np.array([soc[(s, "ice")] for s in range(nsites)])
        pg_prev = pg_exec
        # CEF / green attribution on the executed AC solution
        info = cef_for_slot(cfg, scenario, t, pg_exec, ren_exec, site_net,
                            audit=audit_exec if audit_exec["converged"] else None)
        emis_exec = float(sum(ef[g] * pg_exec[g] * dt for g in range(net.ngen)))
        emitted += emis_exec
        signal[:, t] = info["dc_ci"]
        gen_cost_exec = float(sum(net.c2[g] * pg_exec[g] ** 2 + net.c1[g] * pg_exec[g]
                                  + net.c0[g] for g in range(net.ngen)) * 1.0)
        server_cost_exec = float(sum(accepted.server_count[s, pos0]
                                     * scenario.sites[s]["server_cost_cny_per_server_h"] * dt
                                     for s in range(nsites)))
        storage_cost_exec = 0.0
        for s, site in enumerate(scenario.sites):
            c_b = site["battery"].get("cost_cny_per_mwh", 0.0)
            c_i = site["ice"].get("cost_cny_per_mwh", 0.0)
            storage_cost_exec += c_b * dt * (batt_ch[s] + accepted.batt_dis_mw[s, pos0])
            storage_cost_exec += c_i * dt * (ice_ch[s] + accepted.ice_dis_mw[s, pos0])
        # migration cost is charged once per migrated task (see summarize_arm)
        curtail_exec = float(sum(ren.available_mw[t] - ren_exec[r]
                                 for r, ren in enumerate(scenario.renewables)))
        avail_exec = float(sum(ren.available_mw[t] for ren in scenario.renewables))
        record = {
            "slot": t,
            "pg": pg_exec,
            "ren": ren_exec,
            "site_net": site_net,
            "site_net_da": da_result.site_net_mw[:, t] if t < da_result.site_net_mw.shape[1] else None,
            "interactive_mwh": interactive,
            "batt_ch": batt_ch, "ice_ch": ice_ch,
            "server_count": accepted.server_count[:, pos0],
            "curtail_mwh": curtail_exec,
            "avail_mwh": avail_exec,
            "emissions_t": emis_exec,
            "gen_cost_cny": gen_cost_exec,
            "server_cost_cny": server_cost_exec,
            "storage_cost_cny": storage_cost_exec,
            "ac_before": {k: audit_before[k] for k in
                          ("converged", "max_loading", "max_loading_branch", "min_vm",
                           "max_vm", "violation_count")},
            "ac_after": {k: audit_exec[k] for k in
                         ("converged", "max_loading", "max_loading_branch", "min_vm",
                          "max_vm", "violation_count")},
            "candidate_violations": int(cand_viol),
            "model_drop_mwh": model_drop,
            "strict_ac_steps": strict_steps,
            "vset_cap": vset_cap,
            "strict_renewable_mwh": strict_ren,
            "strict_site_mwh": strict_site,
            "final_secure": not final_bad,
            "budget_relaxed": bool(slot_budget_relaxed),
            "failure_fallback": bool(failure_fallback),
            "grid_redispatch": bool(grid_redispatch),
            "emergency_zero": emergency_zero,
            "fallback": fallback,
            "iterations": iterations,
            "feedback_log": feedback_log,
            "cef": info,
            "dropped_here": dropped_here,
            "batt_soc_end": soc_end_batt,
            "ice_soc_end": soc_end_ice,
            "emitted_cum": emitted,
            "budget_remaining": (carbon_cap - emitted) if carbon_cap is not None else None,
        }
        slots_records.append(record)
        for row in feedback_log:
            iteration_rows.append({"arm": arm_name, "slot": t, **row})
        LOGGER.info("slot %02d executed | load %.1f MW | curtail %.2f MWh | emis %.1f t | "
                    "AC before(maxL %.3f) after(maxL %.3f) | iters %d | budget left %s",
                    t, float(site_net.sum()), curtail_exec, emis_exec,
                    audit_before["max_loading"], audit_exec["max_loading"], iterations,
                    None if carbon_cap is None else round(carbon_cap - emitted, 1))

    # ------------------------------------------------------------- arm metrics
    metrics = summarize_arm(cfg, scenario, arm_name, slots_records, task_state,
                            task_exec, mig_charged, carbon_cap, da_plan, t0)
    return {
        "name": arm_name,
        "failed": False,
        "flags": {"line_feedback": line_feedback, "carbon_budget": carbon_budget},
        "cap": carbon_cap,
        "da": da_plan,
        "da_cef": da_cef_rows,
        "slots": slots_records,
        "task_state_final": task_state,
        "task_exec": task_exec,
        "mig_charged": sorted(mig_charged),
        "iterations": iteration_rows,
        "metrics": metrics,
        "runtime_s": time.time() - t0,
    }


class SolveResultFallback:
    """Shim that reuses a slot of the day-ahead plan when the ID solve fails."""

    def __init__(self, da_result, slot):
        self.pg = da_result.pg[:, slot:slot + 1]
        self.ren = da_result.ren[:, slot:slot + 1]
        self.task_energy = {tid: arr[:, slot:slot + 1] for tid, arr in da_result.task_energy.items()}
        self.site_net_mw = da_result.site_net_mw[:, slot:slot + 1]
        self.batt_ch_mw = da_result.batt_ch_mw[:, slot:slot + 1]
        self.batt_dis_mw = da_result.batt_dis_mw[:, slot:slot + 1]
        self.batt_soc = da_result.batt_soc[:, slot:slot + 2] if da_result.batt_soc.shape[1] > slot + 1 else da_result.batt_soc
        self.ice_ch_mw = da_result.ice_ch_mw[:, slot:slot + 1]
        self.ice_dis_mw = da_result.ice_dis_mw[:, slot:slot + 1]
        self.ice_soc = da_result.ice_soc[:, slot:slot + 2] if da_result.ice_soc.shape[1] > slot + 1 else da_result.ice_soc
        self.server_count = da_result.server_count[:, slot:slot + 1]


def summarize_arm(cfg, scenario, arm_name, slots, task_state, task_exec,
                  mig_charged, cap, da_plan, t0):
    net = scenario.net
    dt = scenario.dt
    T = scenario.slots
    curt = sum(s["curtail_mwh"] for s in slots)
    avail = sum(s["avail_mwh"] for s in slots)
    emis = sum(s["emissions_t"] for s in slots)
    gen_cost = sum(s["gen_cost_cny"] for s in slots)
    server_cost = sum(s["server_cost_cny"] for s in slots)
    storage_cost = sum(s["storage_cost_cny"] for s in slots)
    # migration cost from final task executions
    mig_cost = 0.0
    for task in scenario.tasks:
        arr = task_exec.get(task.task_id)
        if arr is None or arr.sum() <= 1e-9:
            continue
        if not task.migratable:
            continue
        origin_energy = arr[task.origin_site].sum()
        if task.task_id in mig_charged:
            mig_cost += task.data_gb * cfg["workload"]["migration_cost_cny_per_gb"]
    dc_energy = sum(float(np.sum(s["site_net"])) for s in slots) * dt
    dc_carbon = sum(s["cef"]["dc_carbon_t_per_h"] for s in slots) * dt
    green_dc = sum(s["cef"]["green_dc_mwh_per_h"] for s in slots) * dt
    green_rate = green_dc / dc_energy if dc_energy else 0.0
    planned_batch = sum(task.energy_mwh for task in scenario.tasks)
    executed_batch = float(sum(arr.sum() for arr in task_exec.values()))
    dropped = sum(sum(d["dropped_mwh"] for d in s["dropped_here"]) for s in slots)
    incomplete = sum(st["remaining"] for st in task_state.values())
    on_time = sum(1 for task in scenario.tasks
                  if task_exec.get(task.task_id) is not None
                  and task_exec[task.task_id].sum() >= task.energy_mwh - 1e-6)
    before_viol = sum(1 for s in slots if s["ac_before"]["violation_count"] > 0
                      or not s["ac_before"]["converged"])
    after_viol = sum(1 for s in slots if s["ac_after"]["violation_count"] > 0
                     or not s["ac_after"]["converged"])
    fallbacks = [s for s in slots if s["fallback"] is not None]
    shed_batch = sum(s["fallback"]["shed_batch_mwh"] for s in fallbacks if s["fallback"])
    shed_int = sum(s["fallback"]["shed_interactive_mwh"] for s in fallbacks if s["fallback"])
    shed_ren = sum(s["fallback"].get("shed_renewable_mwh", 0.0) for s in fallbacks if s["fallback"])
    model_drop = sum(s.get("model_drop_mwh", 0.0) for s in slots)
    strict_ren = sum(s.get("strict_renewable_mwh", 0.0) for s in slots)
    strict_site = sum(s.get("strict_site_mwh", 0.0) for s in slots)
    insecure_slots = sum(1 for s in slots if not s.get("final_secure", True))
    batt_soc_end = slots[-1].get("batt_soc_end", np.zeros(scenario.n_sites)) if slots else np.zeros(scenario.n_sites)
    ice_soc_end = slots[-1].get("ice_soc_end", np.zeros(scenario.n_sites)) if slots else np.zeros(scenario.n_sites)
    candidate_viol = sum(1 for s in slots if s.get("candidate_violations", 0) > 0)
    redispatch_slots = sum(1 for s in slots if s.get("grid_redispatch"))
    budget_relaxed_slots = sum(1 for s in slots if s.get("budget_relaxed"))
    failure_fallback_slots = sum(1 for s in slots if s.get("failure_fallback"))
    max_loading_after = max((s["ac_after"]["max_loading"] for s in slots), default=0.0)
    min_vm_after = min((s["ac_after"]["min_vm"] for s in slots), default=0.0)
    max_vm_after = max((s["ac_after"]["max_vm"] for s in slots), default=0.0)
    iterations = [s["iterations"] for s in slots]
    metrics = {
        "arm": arm_name,
        "curtailment_mwh": curt,
        "curtailment_rate": curt / avail if avail else 0.0,
        "renewable_available_mwh": avail,
        "renewable_accepted_mwh": avail - curt,
        "emissions_t": emis,
        "dc_carbon_responsibility_t": dc_carbon,
        "dc_energy_mwh": dc_energy,
        "dc_green_energy_mwh": green_dc,
        "dc_green_matching_rate": green_rate,
        "generation_cost_cny": gen_cost,
        "server_cost_cny": server_cost,
        "storage_cost_cny": storage_cost,
        "migration_cost_cny": mig_cost,
        "total_cost_cny": gen_cost + server_cost + storage_cost + mig_cost,
        "batch_planned_mwh": planned_batch,
        "batch_executed_mwh": executed_batch,
        "batch_completion_rate": min(executed_batch / planned_batch, 1.0) if planned_batch else 0.0,
        "batch_dropped_mwh": dropped,
        "model_planned_drop_mwh": model_drop,
        "batch_incomplete_end_mwh": incomplete,
        "tasks_on_time": on_time,
        "tasks_total": len(scenario.tasks),
        "interactive_shed_mwh": shed_int,
        "sla_penalty_cny": (dropped + shed_int) * float(cfg["workload"]["drop_penalty_cny_per_mwh"]),
        "fallback_count": len(fallbacks),
        "fallback_shed_batch_mwh": shed_batch,
        "fallback_shed_renewable_mwh": shed_ren,
        "ac_candidate_violation_slots": candidate_viol,
        "ac_resolved_by_feedback_slots": max(candidate_viol - len(fallbacks), 0),
        "ac_violation_slots_before": before_viol,
        "ac_violation_slots_after": after_viol,
        "ac_final_insecure_slots": insecure_slots,
        "strict_renewable_mwh": strict_ren,
        "strict_site_mwh": strict_site,
        "grid_redispatch_slots": redispatch_slots,
        "budget_relaxed_slots": budget_relaxed_slots,
        "failure_fallback_slots": failure_fallback_slots,
        "ac_max_loading_after": max_loading_after,
        "ac_min_vm_after": min_vm_after,
        "ac_max_vm_after": max_vm_after,
        "id_iterations_mean": float(np.mean(iterations)) if iterations else 0.0,
        "carbon_cap_t": cap,
        "carbon_budget_used_t": emis,
        "carbon_budget_overrun_t": (emis - cap) if cap is not None else 0.0,
        "batt_soc_end_init": [float(site["battery"]["soc_init"]) for site in scenario.sites],
        "batt_soc_end_final": [float(x) for x in batt_soc_end],
        "ice_soc_end_init": [float(site["ice"]["soc_init"]) for site in scenario.sites],
        "ice_soc_end_final": [float(x) for x in ice_soc_end],
        "runtime_s": time.time() - t0,
        "da_objective": da_plan["objective"],
        "da_status": da_plan["status"],
        "da_curtailment_mwh": float(np.sum(da_plan["curtail"])),
        "da_emissions_t": float(np.sum(da_plan["emissions"])),
        "da_capacity_total_server_h": float(np.sum(da_plan["server_count"])),
    }
    return metrics


# --------------------------------------------------------------------------- #
# comparison helpers
# --------------------------------------------------------------------------- #
def comparison_table(arms, left="linked", right="no_line_feedback"):
    a = arms.get(left)
    b = arms.get(right)
    if not a or not b or a.get("failed") or b.get("failed"):
        return []
    keys = ["curtailment_mwh", "curtailment_rate", "emissions_t", "total_cost_cny",
            "sla_penalty_cny", "dc_carbon_responsibility_t", "dc_green_matching_rate",
            "batch_completion_rate", "batch_dropped_mwh", "fallback_count",
            "fallback_shed_batch_mwh", "fallback_shed_renewable_mwh",
            "ac_candidate_violation_slots", "ac_resolved_by_feedback_slots",
            "ac_violation_slots_after", "ac_final_insecure_slots",
            "ac_max_loading_after", "id_iterations_mean"]
    rows = []
    for key in keys:
        va = a["metrics"].get(key)
        vb = b["metrics"].get(key)
        if va is None or vb is None:
            continue
        rows.append({"metric": key, left: va, right: vb, "delta": va - vb,
                     "relative_delta": ((va - vb) / abs(vb)) if vb not in (0, None) else None})
    return rows


# --------------------------------------------------------------------------- #
# top-level orchestration
# --------------------------------------------------------------------------- #
def run_study(cfg, output_dir, modes=None, arm_names=None, verbose=False,
              run_benchmark_flag=True):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    log_file = output_dir / "logs" / "run.log"
    setup_logging(log_file)
    cfg["_gurobi_log"] = str(output_dir / "logs" / "gurobi.log")
    start = time.time()
    LOGGER.info("v70 LCC study | config=%s | output=%s", cfg.get("case_name"), output_dir)
    scenario = build_scenario(cfg, "base", seed=cfg["seed"])
    write_json(output_dir / "scenario_metadata.json", scenario.metadata)
    write_json(output_dir / "config_used.json", cfg)
    write_csv(output_dir / "parameter_registry.csv", parameter_registry(cfg))

    # 0. validation
    LOGGER.info("Stage 0/4: validation (AC PF + carbon flow)")
    checks = validate_model(cfg, scenario)
    write_json(output_dir / "validation_checks.json", checks)
    LOGGER.info("AC PF reference check: %s", checks["ac_power_flow_vs_matpower"].get("tol_ok"))
    if checks["carbon_flow_conservation"]:
        LOGGER.info("CEF conservation rel. error: %.2e",
                    checks["carbon_flow_conservation"]["conservation_rel_error"])

    results = {"meta": {"config": cfg, "scenario": scenario.metadata,
                        "output_dir": str(output_dir),
                        "python": sys.version, "started": time.strftime("%Y-%m-%d %H:%M:%S")},
               "validation": checks, "arms": {}, "benchmark": None}

    # 1. benchmark
    if run_benchmark_flag:
        bench = run_benchmark(cfg, scenario)
        results["benchmark"] = bench
        write_json(output_dir / "benchmark" / "metrics.json", bench["metrics"])
        write_csv(output_dir / "benchmark" / "dispatch.csv", bench["dispatch"])
        LOGGER.info("Benchmark: curtail %.1f MWh (%.2f%%), emissions %.1f t, cost %.1f CNY",
                    bench["metrics"]["curtailment_mwh"],
                    100 * bench["metrics"]["curtailment_rate"],
                    bench["metrics"]["emissions_t"],
                    bench["metrics"]["generation_and_dispatch_cost_cny"])

    requested = modes or cfg["experiment"]["modes"]
    arm_specs = {
        "linked": dict(carbon_budget=True, line_feedback=True),
        "no_line_feedback": dict(carbon_budget=True, line_feedback=False),
        "no_carbon_budget": dict(carbon_budget=False, line_feedback=True),
    }
    order = [name for name in requested if name in arm_specs]
    if "linked" in order:
        order.remove("linked")
        order.insert(0, "linked")
    # run the no-budget arm first to size the carbon budget
    if "no_carbon_budget" in order:
        order.remove("no_carbon_budget")
        order.insert(0, "no_carbon_budget")

    arms = {}
    carbon_cap = None
    for name in order:
        spec = arm_specs[name]
        cap = None
        if spec["carbon_budget"]:
            if carbon_cap is None:
                LOGGER.warning("carbon cap not calibrated (no-budget arm missing); "
                               "using a default of 0.97 x benchmark emissions")
                cap = 0.97 * (results["benchmark"]["metrics"]["emissions_t"]
                              if results["benchmark"] else 1000.0)
            else:
                cap = carbon_cap
        arm = run_arm(cfg, scenario, name, carbon_cap=cap,
                      line_feedback=spec["line_feedback"],
                      carbon_budget=spec["carbon_budget"], verbose=verbose)
        arms[name] = arm
        if arm.get("failed"):
            LOGGER.error("arm %s failed: %s", name, arm.get("reason"))
            continue
        m = arm["metrics"]
        LOGGER.info("ARM %s results: curtail %.1f MWh (%.2f%%), emissions %.1f t, "
                    "cost %.1f CNY, DC carbon %.1f t, green %.1f%%, drop %.2f MWh, "
                    "fallbacks %d, AC violations before/after %d/%d",
                    name, m["curtailment_mwh"], 100 * m["curtailment_rate"],
                    m["emissions_t"], m["total_cost_cny"],
                    m["dc_carbon_responsibility_t"], 100 * m["dc_green_matching_rate"],
                    m["batch_dropped_mwh"], m["fallback_count"],
                    m["ac_violation_slots_before"], m["ac_violation_slots_after"])
        if name == "no_carbon_budget" and m["emissions_t"] > 0:
            reduction = float(cfg["carbon"]["budget_reduction"])
            carbon_cap = m["emissions_t"] * (1.0 - reduction)
            LOGGER.info("Carbon budget calibrated from no-budget arm: %.2f tCO2 "
                        "(reduction %.1f%%)", carbon_cap, 100 * reduction)
        # persist per-arm outputs
        arm_dir = output_dir / name
        arm_dir.mkdir(parents=True, exist_ok=True)
        write_json(arm_dir / "metrics.json", m)
        write_json(arm_dir / "da_plan.json", {
            "status": arm["da"]["status"], "objective": arm["da"]["objective"],
            "terms": arm["da"]["terms"],
            "capacity": arm["da"]["capacity"].tolist(),
            "server_count": arm["da"]["server_count"].tolist(),
            "curtailment_mwh": float(np.sum(arm["da"]["curtail"])),
            "emissions_t": float(np.sum(arm["da"]["emissions"])),
        })
        write_csv(arm_dir / "iterations.csv", arm["iterations"])
        write_csv(arm_dir / "slots.csv", _slot_rows(arm))
        write_csv(arm_dir / "tasks.csv", _task_rows(cfg, scenario, arm))
        write_csv(arm_dir / "nodal_ci.csv", _nodal_rows(arm))
        write_csv(arm_dir / "dispatch.csv", _dispatch_rows(arm))
        write_csv(arm_dir / "ac_checks.csv", _ac_rows(arm))

    # 3. comparisons
    LOGGER.info("Stage 3/4: paired ablations")
    line_cmp = comparison_table(arms, "linked", "no_line_feedback")
    carbon_cmp = comparison_table(arms, "linked", "no_carbon_budget")
    write_csv(output_dir / "comparison_line_feedback.csv", line_cmp)
    write_csv(output_dir / "comparison_carbon_budget.csv", carbon_cmp)
    summary_rows = []
    if results["benchmark"]:
        bench_m = results["benchmark"]["metrics"]
        summary_rows.append({
            "arm": "benchmark_conventional", "curtailment_mwh": bench_m["curtailment_mwh"],
            "curtailment_rate": bench_m["curtailment_rate"],
            "emissions_t": bench_m["emissions_t"],
            "total_cost_cny": bench_m["generation_and_dispatch_cost_cny"],
            "dc_green_matching_rate": bench_m["dc_green_matching_rate"],
            "batch_completion_rate": 1.0, "batch_dropped_mwh": 0.0,
            "fallback_count": 0, "ac_violation_slots_before": None,
            "ac_violation_slots_after": None,
        })
    for name, arm in arms.items():
        if arm.get("failed"):
            summary_rows.append({"arm": name, "failed": True})
            continue
        summary_rows.append(dict(arm["metrics"]))
    write_csv(output_dir / "summary.csv", summary_rows)

    # 4. report
    LOGGER.info("Stage 4/4: report + manifest")
    from .report import build_report
    report = build_report(cfg, output_dir, results, arms, line_cmp, carbon_cmp)
    (output_dir / "report.md").write_text(report, encoding="utf-8")
    manifest = {
        "run_id": output_dir.name,
        "started": results["meta"]["started"],
        "finished": time.strftime("%Y-%m-%d %H:%M:%S"),
        "runtime_s": time.time() - start,
        "config_path": str(cfg.get("_config_path", "")),
        "modes": order,
        "seed": cfg["seed"],
        "outputs": sorted(str(p.relative_to(output_dir)) for p in output_dir.rglob("*") if p.is_file()),
        "command": " ".join(sys.argv),
        "gurobi_version": _gurobi_version(),
        "python": sys.version,
        "status": "completed",
    }
    write_json(output_dir / "manifest.json", manifest)
    LOGGER.info("study finished in %.1f s -> %s", time.time() - start, output_dir)
    return {"output_dir": str(output_dir), "summary": summary_rows,
            "line_comparison": line_cmp, "carbon_comparison": carbon_cmp,
            "report": str(output_dir / "report.md")}


def _gurobi_version():
    try:
        import gurobipy as gp
        return ".".join(str(x) for x in gp.gurobi.version())
    except Exception:
        return "unknown"


def _slot_rows(arm):
    rows = []
    for s in arm["slots"]:
        row = {
            "slot": s["slot"],
            "dc_load_mw": float(np.sum(s["site_net"])),
            "curtail_mwh": s["curtail_mwh"],
            "emissions_t": s["emissions_t"],
            "gen_cost_cny": s["gen_cost_cny"],
            "server_cost_cny": s["server_cost_cny"],
            "storage_cost_cny": s["storage_cost_cny"],
            "dc_carbon_t": s["cef"]["dc_carbon_t_per_h"],
            "green_matching": s["cef"]["green_matching"],
            "emitted_cum_t": s["emitted_cum"],
            "budget_remaining_t": s["budget_remaining"],
            "ac_max_loading_before": s["ac_before"]["max_loading"],
            "ac_max_loading_after": s["ac_after"]["max_loading"],
            "ac_min_vm_after": s["ac_after"]["min_vm"],
            "ac_max_vm_after": s["ac_after"]["max_vm"],
            "ac_violations_before": s["ac_before"]["violation_count"],
            "ac_violations_after": s["ac_after"]["violation_count"],
            "fallback": s["fallback"] is not None,
            "candidate_violations": s.get("candidate_violations", 0),
            "budget_relaxed": s.get("budget_relaxed", False),
            "failure_fallback": s.get("failure_fallback", False),
            "grid_redispatch": s.get("grid_redispatch", False),
            "shed_batch_mwh": (s["fallback"] or {}).get("shed_batch_mwh", 0.0),
            "shed_interactive_mwh": (s["fallback"] or {}).get("shed_interactive_mwh", 0.0),
            "shed_renewable_mwh": (s["fallback"] or {}).get("shed_renewable_mwh", 0.0),
            "iterations": s["iterations"],
        }
        for r, ren in enumerate(arm["slots"][0]["ren"]):
            row["ren_%d_mw" % (r + 1)] = s["ren"][r]
        for g in range(len(s["pg"])):
            row["pg_%d_mw" % (g + 1)] = s["pg"][g]
        rows.append(row)
    return rows


def _task_rows(cfg, scenario, arm):
    rows = []
    exec_map = arm["task_exec"]
    for task in scenario.tasks:
        arr = exec_map.get(task.task_id)
        executed = float(arr.sum()) if arr is not None else 0.0
        sites = np.where(arr.sum(axis=1) > 1e-9)[0].tolist() if arr is not None else []
        completion = executed / task.energy_mwh if task.energy_mwh else 0.0
        rows.append({
            "task_id": task.task_id,
            "origin_site": task.origin_site,
            "arrival": task.arrival,
            "deadline": task.deadline,
            "energy_mwh": task.energy_mwh,
            "data_gb": task.data_gb,
            "migratable": task.migratable,
            "executed_mwh": executed,
            "completion_rate": completion,
            "executed_sites": str(sites),
            "migrated": bool(any(s != task.origin_site for s in sites)),
            "on_time": bool(completion >= 1.0 - 1e-6),
        })
    return rows


def _nodal_rows(arm):
    rows = []
    for s in arm["slots"]:
        cef = s["cef"]["cef"]
        for bus in range(len(cef["w"])):
            rows.append({"slot": s["slot"], "bus": bus + 1,
                         "nodal_ci_t_per_mwh": float(cef["w"][bus]),
                         "total_emissions_t_per_h": float(cef["total_emissions"])})
    return rows


def _dispatch_rows(arm):
    rows = []
    for s in arm["slots"]:
        row = {"slot": s["slot"], "curtail_mwh": s["curtail_mwh"],
               "emissions_t": s["emissions_t"]}
        for g in range(len(s["pg"])):
            row["pg_%d_mw" % (g + 1)] = s["pg"][g]
        for r in range(len(s["ren"])):
            row["ren_%d_mw" % (r + 1)] = s["ren"][r]
        for site in range(len(s["site_net"])):
            row["site_%d_net_mw" % (site + 1)] = s["site_net"][site]
            row["site_%d_batt_ch_mw" % (site + 1)] = s["batt_ch"][site]
            row["site_%d_ice_ch_mw" % (site + 1)] = s["ice_ch"][site]
            row["site_%d_servers" % (site + 1)] = s["server_count"][site]
        rows.append(row)
    return rows


def _ac_rows(arm):
    rows = []
    for s in arm["slots"]:
        row = {"slot": s["slot"], "iterations": s["iterations"]}
        for prefix, key in (("before", "ac_before"), ("after", "ac_after")):
            for k, v in s[key].items():
                row["%s_%s" % (prefix, k)] = v
        if s["fallback"]:
            row["fallback_steps"] = s["fallback"]["steps"]
            row["fallback_shed_batch_mwh"] = s["fallback"]["shed_batch_mwh"]
            row["fallback_shed_interactive_mwh"] = s["fallback"]["shed_interactive_mwh"]
        rows.append(row)
    return rows


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv=None):
    parser = argparse.ArgumentParser(description="v70 electricity-computing-carbon study")
    parser.add_argument("--config", default=None,
                        help="JSON config overriding the defaults (v70_lcc/configs/...json)")
    parser.add_argument("--stress", action="store_true", help="run the congested stress case")
    parser.add_argument("--out", default=None, help="output directory")
    parser.add_argument("--modes", default=None,
                        help="comma separated arms, e.g. linked,no_line_feedback")
    parser.add_argument("--no-benchmark", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--run-id", default=None)
    args = parser.parse_args(argv)
    cfg = load_config(args.config, stress=args.stress)
    if args.stress:
        cfg["case_name"] = cfg.get("case_name", "") + "_stress"
    if args.config:
        cfg["_config_path"] = str(Path(args.config))
    run_id = args.run_id or time.strftime("%Y%m%d_%H%M%S")
    case = "stress" if args.stress else "base"
    out = args.out or str(RESULTS_ROOT / ("%s_%s" % (case, run_id)))
    modes = None
    if args.modes:
        modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    result = run_study(cfg, out, modes=modes, verbose=args.verbose,
                       run_benchmark_flag=not args.no_benchmark)
    print(json.dumps({"output_dir": result["output_dir"],
                      "report": result["report"],
                      "summary": result["summary"]},
                     ensure_ascii=False, indent=2, default=_json_default))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

























