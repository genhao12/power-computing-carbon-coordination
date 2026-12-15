# -*- coding: utf-8 -*-
"""End-to-end experiment runner for the v70 electricity-computing-carbon model.

One command runs the whole study:

    python -m v70_lcc_v4.runner --config v70_lcc_v4/configs/base.json \
        --out results/paper_final/exp1/main

Stages
------
0. validation      : AC power flow vs. MATPOWER reference, carbon-flow conservation
1. M0_benchmark    : pure cost-minimising fixed-load benchmark (no migration, no
                     storage dispatch) under the same strict final AC check
2. day-ahead       : integer server-count capacity plan + first-pass schedule
3. intraday        : receding-horizon joint re-scheduling with the dynamic nodal
                     carbon-intensity signal, the configured carbon mechanism
                     (price_driven or exogenous_cap) and AC line feedback
4. M1–M5 arms      : fixed-task, no-carbon, no-AC-feedback, linked and
                     risk-aware modes with the same seeds and final AC audit rule
5. reporting       : CSV tables, solver/iteration logs, runtime_metrics.json,
                     manifest and markdown report
"""
from __future__ import annotations

import copy

import argparse
import csv
import json
import logging
import os
import sys
import time
import traceback
from pathlib import Path

import numpy as np

from .config import (MODE_SEQUENCE, MODE_SPECS, ROOT, default_config, load_config,
                     merge_config, mode_specs, normalize_mode, parameter_registry,
                     RESULTS_ROOT)
from .scenario import BatchTask, build_scenario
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


# --------------------------------------------------------------------------- #
# runtime / convergence instrumentation and carbon-mechanism resolution
# --------------------------------------------------------------------------- #
class SolveMeter:
    """Accumulate MILP wall/Gurobi time and solver statuses for one stage."""

    def __init__(self, stage=""):
        self.stage = stage
        self.calls = 0
        self.wall_s = 0.0
        self.gurobi_s = 0.0
        self.status_counts = {}

    def add(self, result):
        self.calls += 1
        self.wall_s += float(getattr(result, "runtime", 0.0) or 0.0)
        self.gurobi_s += float(getattr(result, "gurobi_runtime", 0.0) or 0.0)
        status = str(getattr(result, "status", "") or "UNKNOWN")
        self.status_counts[status] = self.status_counts.get(status, 0) + 1
        return result

    def add_conv(self, result):
        """Record one conventional cost-min OPF solve (dict result)."""
        if result is None:
            self.calls += 1
            self.status_counts["INFEASIBLE"] = self.status_counts.get("INFEASIBLE", 0) + 1
            return result
        self.calls += 1
        runtime = float(result.get("runtime_s", 0.0) or 0.0)
        self.wall_s += runtime
        self.gurobi_s += runtime
        status = str(result.get("status", "") or "UNKNOWN")
        self.status_counts[status] = self.status_counts.get(status, 0) + 1
        return result

    def as_dict(self):
        return {
            "stage": self.stage,
            "calls": int(self.calls),
            "wall_s": float(self.wall_s),
            "gurobi_s": float(self.gurobi_s),
            "status_counts": dict(self.status_counts),
        }


def _merge_status_counts(*mappings):
    merged = {}
    for mapping in mappings:
        for key, value in (mapping or {}).items():
            merged[key] = merged.get(key, 0) + int(value)
    return merged


def resolve_carbon_plan(cfg, m0_emissions_t=None, use_carbon=True):
    """Resolve the carbon mechanism applied to one arm.

    ``price_driven``  : lambda_c prices emissions ex ante.  ``carbon_scope``
                        selects ``system_plus_dc`` (whole-system generation
                        emissions + DC consumption-side nodal carbon; default) or
                        ``dc_only`` (legacy DC-only pricing).  There is NO system
                        carbon cap and no ex-post "97% of the no-budget arm"
                        calibration.
    ``exogenous_cap`` : hard cap = (1 - reduction) x M0 benchmark emissions, with
                        the reduction ratio given exogenously in the config.
    """
    carbon_cfg = cfg.get("carbon", {}) or {}
    mechanism = str(cfg.get("carbon_mechanism")
                    or carbon_cfg.get("mechanism", "price_driven")).strip().lower()
    scope = str(cfg.get("carbon_scope")
                or carbon_cfg.get("scope", "system_plus_dc")).strip().lower()
    if scope not in ("system_plus_dc", "dc_only"):
        raise ValueError("unknown carbon_scope=%r (expected system_plus_dc|dc_only)"
                         % scope)
    plan = {
        "mechanism": mechanism,
        "scope": scope,
        "carbon_price_cny_per_t": 0.0,
        "cap_t": None,
        "cap_reduction_vs_m0": None,
        "m0_reference_emissions_t": (None if m0_emissions_t is None
                                     else float(m0_emissions_t)),
        "cap_source": "",
    }
    if not use_carbon:
        plan["mechanism"] = "none"
        plan["cap_source"] = ("no dynamic nodal carbon signal and no carbon "
                              "constraint in this mode")
        return plan
    if mechanism == "price_driven":
        plan["carbon_price_cny_per_t"] = float(
            carbon_cfg.get("carbon_price_cny_per_t", 150.0))
        plan["cap_source"] = (
            "price_driven(%s): lambda_c=%.2f CNY/t priced ex ante in the objective; "
            "no system cap and no ex-post calibration"
            % (scope, plan["carbon_price_cny_per_t"]))
        return plan
    if mechanism == "exogenous_cap":
        reduction = float(carbon_cfg.get("exogenous_cap_reduction",
                                         carbon_cfg.get("budget_reduction", 0.03)))
        if m0_emissions_t is None:
            raise ValueError("carbon.mechanism=exogenous_cap requires the M0 benchmark "
                             "emissions as the exogenous reference")
        m0 = float(m0_emissions_t)
        if m0 <= 0.0:
            raise ValueError("M0 benchmark emissions must be positive for exogenous_cap")
        plan["cap_t"] = (1.0 - reduction) * m0
        plan["cap_reduction_vs_m0"] = reduction
        plan["cap_source"] = (
            "exogenous_cap: (1 - %.4f) x M0 benchmark emissions (%.3f tCO2) = "
            "%.3f tCO2; no ex-post calibration"
            % (reduction, m0, plan["cap_t"]))
        return plan
    raise ValueError("unknown carbon.mechanism=%r (expected price_driven|exogenous_cap)"
                     % mechanism)


def apply_risk_aware_reserve(cfg, scenario):
    """Tighten the renewable input with the WGAN-guided risk-aware reserve (M5).

    The reserve is the one-sided layer implemented in ``dro_reserve.py``: the
    day-ahead renewable forecast is derated by the WGAN alpha-quantile
    daily-energy factor ``Q_alpha(E)/E_mean``, while the intraday rolling stage
    executes against the realised availability (``risk_aware.apply_to`` can be
    set to ``both`` to derate the realised profile as well).  It is deliberately
    named ``risk_aware`` — it is NOT a full two-stage Wasserstein DRO, and
    nothing here should be reported as such.
    """
    from .dro_reserve import apply_energy_reserve, energy_tightness, load_profiles

    ra_cfg = cfg.get("risk_aware", {}) or {}
    rel = str(ra_cfg.get("profiles_path", "data_processed/wgan_scenarios_v4.npz"))
    path = Path(rel)
    if not path.is_absolute():
        path = ROOT / rel
    if not path.exists():
        raise FileNotFoundError(
            "M5_risk_aware needs the WGAN scenario file %s; it is missing, so the "
            "risk-aware reserve cannot be applied honestly" % path)
    source = str(ra_cfg.get("profile_source", "empirical")).strip().lower()
    profiles = load_profiles(str(path), empirical=(source != "wgan"))
    alpha = float(ra_cfg.get("reserve_alpha", 0.10))
    epsilon = float(ra_cfg.get("reserve_epsilon", 0.0))
    apply_to = str(ra_cfg.get("apply_to", "forecast")).strip().lower()
    forecast_only = (apply_to != "both")
    factors = energy_tightness(profiles, alpha=alpha, epsilon=epsilon)
    tightened = apply_energy_reserve(scenario, profiles, alpha=alpha, epsilon=epsilon,
                                     forecast_only=forecast_only)
    tightened.metadata["risk_aware"] = {
        "label": str(ra_cfg.get("label", "WGAN-guided risk-aware reserve")),
        "alpha": alpha,
        "epsilon": epsilon,
        "profile_source": source,
        "profiles_path": str(path),
        "apply_to": "forecast" if forecast_only else "both",
        "method": ("renewable forecast x Q_alpha(daily pu energy)/mean(daily pu "
                   "energy) from the WGAN ensemble"),
        "energy_tightness_factors": factors,
        "note": "one-sided reserve layer; not a full two-stage Wasserstein DRO",
    }
    LOGGER.info("risk_aware reserve applied | alpha=%.3f epsilon=%.3f source=%s "
                "apply_to=%s | energy tightness %s", alpha, epsilon, source,
                ("forecast" if forecast_only else "both"),
                {key: round(float(value), 3) for key, value in factors.items()})
    return tightened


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
        if np.size(audit["branches_bad"]) == 0:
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
def _strict_secure(cfg, scenario, audit):
    """Strict final AC acceptance: zero tolerance on loading and voltage."""
    net = scenario.net
    return bool(audit is not None and audit["converged"]
                and audit["max_loading"] <= 1.0 + 1e-9
                and audit["min_vm"] >= float(net.vmin.min()) - 1e-9
                and audit["max_vm"] <= float(net.vmax.max()) + 1e-9)


def _try_vset_strict(cfg, scenario, slot, pg, ren, site_net):
    """Try generator voltage set-point adjustments; return (audit, cap) or (None, None)."""
    net = scenario.net
    for cap in (1.02, 1.01, 1.00, 0.99, 0.98, 1.04, 1.05):
        vset = (np.minimum(net.vset, cap) if cap <= 1.03
                else np.maximum(net.vset, cap))
        audit = ac_audit(cfg, scenario, slot, pg, ren, site_net, vset=vset)
        if _strict_secure(cfg, scenario, audit):
            return audit, cap
    return None, None


def _constraint_detail(cfg, scenario, audit):
    """Record the constrained branches/buses for infeasible fixed-load slots."""
    if audit is None:
        return None
    net = scenario.net
    branches = []
    for l in audit["branches_bad"]:
        branches.append({"branch": int(l) + 1,
                         "from_bus": int(net.f[l]) + 1,
                         "to_bus": int(net.t[l]) + 1,
                         "loading": float(audit["loading"][l]),
                         "rating_mva": float(net.rate[l])})
    buses = []
    for b in audit["buses_bad"]:
        buses.append({"bus": int(b) + 1,
                      "vm_pu": float(audit["vm"][b]),
                      "vmin_pu": float(net.vmin[b]),
                      "vmax_pu": float(net.vmax[b])})
    return {"max_loading": float(audit["max_loading"]),
            "min_vm": float(audit["min_vm"]),
            "max_vm": float(audit["max_vm"]),
            "branches": branches, "buses": buses}


def fixed_load_profile(cfg, scenario):
    """Fixed-load benchmark policy.

    Each batch task is scheduled at its **origin site** and flattened over
    ``[arrival, deadline]``.  The site serves compute energy up to its
    ``s_max`` server capacity; any overflow is carried forward as a queue and
    may remain unfinished at the end of the day.  No migration, no battery/ice
    dispatch and no compute-load shedding are used: this is the "fixed compute
    load" benchmark required by the task book.  Task-level completion is
    reported by allocating the site-level served energy in proportion to each
    task's planned energy (documented approximation; the fixed policy spills
    energy at site level).
    """
    net = scenario.net
    nsites, T, dt = scenario.n_sites, scenario.slots, scenario.dt
    planned = np.zeros((nsites, T))
    for task in scenario.tasks:
        slots = list(range(int(task.arrival), int(task.deadline) + 1))
        if not slots:
            continue
        per = float(task.energy_mwh) / len(slots)
        for t in slots:
            planned[int(task.origin_site), t] += per
    site_net = np.zeros((nsites, T))
    servers = np.zeros((nsites, T))
    served = np.zeros((nsites, T))
    for s, site in enumerate(scenario.sites):
        p_load = float(site["p_load_kw_per_server"]) / 1000.0
        cap_mwh = float(site["s_max"]) * p_load * dt
        queue = 0.0
        for t in range(T):
            avail_batch = max(cap_mwh - float(scenario.interactive_mwh[s, t]), 0.0)
            want = planned[s, t] + queue
            done = min(avail_batch, want)
            served[s, t] = done
            queue = max(want - done, 0.0)
            total_it = float(scenario.interactive_mwh[s, t]) + done
            need = np.ceil((total_it / dt) / p_load)
            need = np.clip(need, float(site["s_min"]), float(site["s_max"]))
            servers[s, t] = need
            idle = float(site["p_idle_kw_per_server"]) / 1000.0 * need
            it_load = idle + total_it / dt
            base_cooling = (float(site["pue"]) - 1.0) * it_load
            heat_cfg = site.get("heat", {})
            if heat_cfg.get("enabled", True):
                abs_cool = min(float(heat_cfg.get("cop_abs", 0.7)) *
                               float(heat_cfg.get("eta_heat", 0.9)) * it_load,
                               base_cooling)
            else:
                abs_cool = 0.0
            cooling = base_cooling - abs_cool
            site_net[s, t] = it_load + cooling
    planned_site = planned.sum(axis=1)
    served_site = served.sum(axis=1)
    ratio = np.ones(nsites)
    for s in range(nsites):
        if planned_site[s] > 1e-9:
            ratio[s] = min(served_site[s] / planned_site[s], 1.0)
    task_rows = []
    for task in scenario.tasks:
        s = int(task.origin_site)
        r = float(ratio[s])
        planned_t = float(task.energy_mwh)
        served_t = planned_t * r
        task_rows.append({
            "task_id": task.task_id,
            "origin_site": s,
            "planned_mwh": planned_t,
            "served_mwh": served_t,
            "completion": r,
            "on_time": bool(r >= 1.0 - 1e-6),
            "unfinished_mwh": planned_t - served_t,
            "migrated": False,
            "arrival": int(task.arrival),
            "deadline": int(task.deadline),
            "note": "fixed-load benchmark; site-level spill allocated proportionally",
        })
    return {
        "site_net": site_net,
        "servers": servers,
        "planned": planned,
        "served": served,
        "per_site_completion": ratio,
        "task_rows": task_rows,
        "batch_planned_mwh": float(planned_site.sum()),
        "batch_served_mwh": float(served_site.sum()),
        "batch_completion_rate": (float(served_site.sum()) / float(planned_site.sum())
                                  if planned_site.sum() > 1e-9 else 1.0),
    }


def secure_fixed_load_slot(cfg, scenario, slot, site_net_mw, log_file=None, meter=None):
    """Solve the fixed-load benchmark slot under the same final AC rule as the
    flexible arms, using only **grid-side** corrective actions.

    Allowed actions (compute load is never shed):
      1. generator voltage set-point adjustment;
      2. iterative grid re-dispatch with derated violated branches;
      3. renewable curtailment (grid-side) with re-dispatch.
    Returns a dict with final executed generation ``pg``, renewable ``ren``,
    the base (pre-action) AC audit, final audit, actions and infeasibility
    details.  ``meter`` optionally records the OPF solve time for
    ``runtime_metrics.json``.
    """
    net = scenario.net
    avail = np.asarray([float(r.available_mw[slot]) for r in scenario.renewables])
    actions = []
    base_audit = None

    def pack(feasible, audit, pg, ren, status, vset_cap=None, extra_curtail=0.0):
        return {
            "feasible": bool(feasible),
            "status": status,
            "audit": audit,
            "base_audit": base_audit,
            "pg": np.asarray(pg, float),
            "ren": np.asarray(ren, float),
            "actions": list(actions),
            "vset_cap": vset_cap,
            "extra_curtail_mwh": float(extra_curtail),
            "constrained": _constraint_detail(cfg, scenario, audit),
        }

    conv = solve_conventional_dispatch(cfg, scenario, slot, site_net_mw,
                                       log_file=log_file)
    if meter is not None:
        meter.add_conv(conv)
    if conv is None:
        return {"feasible": False, "status": "CONVENTIONAL_OPF_INFEASIBLE",
                "audit": None, "base_audit": None,
                "pg": None, "ren": np.zeros(len(avail)), "actions": ["conventional_opf_infeasible"],
                "vset_cap": None, "extra_curtail_mwh": 0.0,
                "constrained": None}
    pg = np.asarray(conv["pg"], float)
    ren = np.asarray(conv["ren"], float)
    status = conv["status"]
    base_curtail = float(avail.sum() - ren.sum())
    base_audit = ac_audit(cfg, scenario, slot, pg, ren, site_net_mw)
    if _strict_secure(cfg, scenario, base_audit):
        return pack(True, base_audit, base_audit["pg"], ren, status)

    audit, cap = _try_vset_strict(cfg, scenario, slot, pg, ren, site_net_mw)
    if audit is not None:
        actions.append("vset=%.2f" % cap)
        return pack(True, audit, audit["pg"], ren, status, vset_cap=cap)

    # iterative grid re-dispatch with branch derating (compute load fixed)
    ratings = np.ones(net.nbranch)
    cur_audit, cur_pg, cur_ren, cur_status = base_audit, pg, ren, status
    best = (cur_audit, cur_pg, cur_ren, cur_status)
    redispatch_used = False
    for _ in range(12):
        if len(cur_audit["branches_bad"]) == 0:
            break
        for l in cur_audit["branches_bad"]:
            ratings[l] *= 0.93
        conv2 = solve_conventional_dispatch(cfg, scenario, slot, site_net_mw,
                                            log_file=log_file, branch_ratings=ratings)
        if meter is not None:
            meter.add_conv(conv2)
        if conv2 is None:
            break
        redispatch_used = True
        cur_pg = np.asarray(conv2["pg"], float)
        cur_ren = np.asarray(conv2["ren"], float)
        cur_status = conv2["status"]
        cur_audit = ac_audit(cfg, scenario, slot, cur_pg, cur_ren, site_net_mw)
        best = (cur_audit, cur_pg, cur_ren, cur_status)
        if _strict_secure(cfg, scenario, cur_audit):
            actions.append("grid_redispatch_derate")
            return pack(True, cur_audit, cur_audit["pg"], cur_ren, cur_status,
                        extra_curtail=float(avail.sum() - cur_ren.sum()) - base_curtail)
        audit, cap = _try_vset_strict(cfg, scenario, slot, cur_pg, cur_ren, site_net_mw)
        if audit is not None:
            actions.extend(["grid_redispatch_derate", "vset=%.2f" % cap])
            return pack(True, audit, audit["pg"], cur_ren, cur_status, vset_cap=cap,
                        extra_curtail=float(avail.sum() - cur_ren.sum()) - base_curtail)

    # grid-side renewable curtailment with re-dispatch
    ren_cap = np.array(avail, float)
    for _ in range(20):
        ren_cap = np.maximum(ren_cap * 0.90, 0.0)
        conv3 = solve_conventional_dispatch(cfg, scenario, slot, site_net_mw,
                                            log_file=log_file, branch_ratings=ratings,
                                            ren_upper=ren_cap)
        if meter is not None:
            meter.add_conv(conv3)
        if conv3 is None:
            break
        redispatch_used = True
        cur_pg = np.asarray(conv3["pg"], float)
        cur_ren = np.asarray(conv3["ren"], float)
        cur_status = conv3["status"]
        cur_audit = ac_audit(cfg, scenario, slot, cur_pg, cur_ren, site_net_mw)
        best = (cur_audit, cur_pg, cur_ren, cur_status)
        if _strict_secure(cfg, scenario, cur_audit):
            actions.append("renewable_curtail")
            return pack(True, cur_audit, cur_audit["pg"], cur_ren, cur_status,
                        extra_curtail=float(avail.sum() - cur_ren.sum()) - base_curtail)
        audit, cap = _try_vset_strict(cfg, scenario, slot, cur_pg, cur_ren, site_net_mw)
        if audit is not None:
            actions.extend(["renewable_curtail", "vset=%.2f" % cap])
            return pack(True, audit, audit["pg"], cur_ren, cur_status, vset_cap=cap,
                        extra_curtail=float(avail.sum() - cur_ren.sum()) - base_curtail)
        if float(ren_cap.sum()) <= 1e-9:
            break

    best_audit, best_pg, best_ren, best_status = best
    actions.append("infeasible_fixed_load")
    return pack(False, best_audit, best_pg, best_ren,
                "AC_INFEASIBLE_WITH_FIXED_LOAD", extra_curtail=float(avail.sum() - best_ren.sum()) - base_curtail)


def benchmark_task_rows(cfg, scenario, profile):
    return profile["task_rows"]


def run_benchmark(cfg, scenario, mode_name="M0_benchmark"):
    """Stage 1 (M0): fixed-compute-load benchmark with the same final AC
    acceptance rule, renewable input and grid limits as the flexible arms."""
    LOGGER.info("Stage 1/4: AC-secure fixed-load benchmark (OPF + CEF + grid-side fallback)")
    t_bench = time.time()
    meter = SolveMeter(mode_name)
    net = scenario.net
    T, dt = scenario.slots, scenario.dt
    nsites = scenario.n_sites
    profile = fixed_load_profile(cfg, scenario)
    site_net = profile["site_net"]
    servers = profile["servers"]
    ef = _emission_factors(cfg)
    slot_rows = []
    dispatch_rows = []
    ac_rows = []
    infeasible_rows = []
    total_curtail = 0.0
    total_emissions = 0.0
    total_cost = 0.0
    total_gen_cost = 0.0
    total_server_cost = 0.0
    total_green = 0.0
    total_dc_energy = 0.0
    total_dc_carbon = 0.0
    total_avail = 0.0
    before_viol = 0
    after_viol = 0
    fallback_slots = 0
    fallback_ren = 0.0
    redispatch_slots = 0
    vset_slots = 0
    max_loading_after = 0.0
    min_vm_after = 9.9
    max_vm_after = 0.0
    for t in range(T):
        sol = secure_fixed_load_slot(cfg, scenario, t, site_net[:, t],
                                     log_file=cfg.get("_gurobi_log"), meter=meter)
        audit = sol["audit"]
        pg_final = (audit["pg"] if audit is not None and audit["converged"]
                    else (sol["pg"] if sol["pg"] is not None else np.zeros(net.ngen)))
        ren_final = sol["ren"]
        base_audit = sol["base_audit"]
        if base_audit is not None and (base_audit["has_violation"] or not base_audit["converged"]):
            before_viol += 1
        if sol["actions"]:
            fallback_slots += 1
        if "grid_redispatch_derate" in sol["actions"]:
            redispatch_slots += 1
        if any(str(a).startswith("vset=") for a in sol["actions"]):
            vset_slots += 1
        fallback_ren += max(float(sol.get("extra_curtail_mwh", 0.0)), 0.0)
        info = cef_for_slot(cfg, scenario, t, pg_final, ren_final, site_net[:, t],
                            audit=audit if (audit is not None and audit["converged"]) else None)
        avail_mw = np.asarray([float(r.available_mw[t]) for r in scenario.renewables])
        curtail = float(avail_mw.sum() - ren_final.sum())
        emis = float(sum(ef[g] * pg_final[g] for g in range(net.ngen))) * dt
        gen_cost = float(sum(net.c2[g] * pg_final[g] ** 2 + net.c1[g] * pg_final[g]
                             + net.c0[g] for g in range(net.ngen)))
        server_cost = float(sum(servers[s, t] * scenario.sites[s]["server_cost_cny_per_server_h"] * dt
                                for s in range(nsites)))
        total_cost += gen_cost + server_cost
        total_gen_cost += gen_cost
        total_server_cost += server_cost
        total_curtail += curtail
        total_avail += float(avail_mw.sum()) * dt
        total_emissions += emis
        total_green += info["green_dc_mwh_per_h"] * dt
        total_dc_energy += float(site_net[:, t].sum()) * dt
        total_dc_carbon += info["dc_carbon_t_per_h"] * dt
        if audit is not None:
            max_loading_after = max(max_loading_after, float(audit["max_loading"]))
            min_vm_after = min(min_vm_after, float(audit["min_vm"]))
            max_vm_after = max(max_vm_after, float(audit["max_vm"]))
            if not _strict_secure(cfg, scenario, audit):
                after_viol += 1
        else:
            after_viol += 1
        feasible = bool(sol["feasible"])
        if not feasible:
            infeasible_rows.append({
                "slot": t,
                "status": sol["status"],
                "base_max_loading": (base_audit["max_loading"] if base_audit else None),
                "final_max_loading": (audit["max_loading"] if audit else None),
                "final_min_vm": (audit["min_vm"] if audit else None),
                "final_max_vm": (audit["max_vm"] if audit else None),
                "constrained_branches": json.dumps((sol["constrained"] or {}).get("branches", [])),
                "constrained_buses": json.dumps((sol["constrained"] or {}).get("buses", [])),
                "actions": ";".join(sol["actions"]),
                "solver_status": sol["status"],
            })
        slot_rows.append({
            "slot": t,
            "dc_load_mw": float(site_net[:, t].sum()),
            "batch_planned_mwh": float(profile["planned"][:, t].sum()),
            "batch_served_mwh": float(profile["served"][:, t].sum()),
            "curtail_mwh": curtail,
            "avail_mwh": float(avail_mw.sum()),
            "emissions_t": emis,
            "gen_cost_cny": gen_cost,
            "server_cost_cny": server_cost,
            "storage_cost_cny": 0.0,
            "total_cost_cny": gen_cost + server_cost,
            "green_dc_mwh": info["green_dc_mwh_per_h"] * dt,
            "dc_carbon_t": info["dc_carbon_t_per_h"] * dt,
            "ac_before_max_loading": (base_audit["max_loading"] if base_audit else None),
            "ac_before_violations": (base_audit["violation_count"] if base_audit else None),
            "ac_after_max_loading": (audit["max_loading"] if audit else None),
            "ac_after_min_vm": (audit["min_vm"] if audit else None),
            "ac_after_max_vm": (audit["max_vm"] if audit else None),
            "ac_feasible": feasible,
            "fallback_actions": ";".join(sol["actions"]),
            "fallback_shed_renewable_mwh": max(float(sol.get("extra_curtail_mwh", 0.0)), 0.0),
            "grid_redispatch": "grid_redispatch_derate" in sol["actions"],
            "vset_cap": sol.get("vset_cap"),
        })
        dispatch_rows.append({
            "slot": t,
            "pg_bus1": float(pg_final[0]), "pg_bus2": float(pg_final[1]),
            "pg_bus3": float(pg_final[2]), "pg_bus6": float(pg_final[3]),
            "pg_bus8": float(pg_final[4]),
            "ren_total_mw": float(ren_final.sum()),
            "curtail_mwh": curtail,
            "emissions_t": emis,
            "gen_cost_cny": gen_cost,
            "server_cost_cny": server_cost,
            "dc_load_mw": float(site_net[:, t].sum()),
            "ac_max_loading": (audit["max_loading"] if audit else None),
            "ac_min_vm": (audit["min_vm"] if audit else None),
            "ac_max_vm": (audit["max_vm"] if audit else None),
            "ac_converged": (audit["converged"] if audit else False),
            "ac_violations": (audit["violation_count"] if audit else None),
        })
        ac_rows.append({
            "slot": t,
            "before_max_loading": (base_audit["max_loading"] if base_audit else None),
            "before_max_loading_branch": (base_audit["max_loading_branch"] if base_audit else None),
            "before_violation_count": (base_audit["violation_count"] if base_audit else None),
            "after_max_loading": (audit["max_loading"] if audit else None),
            "after_max_loading_branch": (audit["max_loading_branch"] if audit else None),
            "after_min_vm": (audit["min_vm"] if audit else None),
            "after_max_vm": (audit["max_vm"] if audit else None),
            "after_violation_count": (audit["violation_count"] if audit else None),
            "strict_secure": feasible,
            "actions": ";".join(sol["actions"]),
        })
    planned_batch = float(profile["batch_planned_mwh"])
    served_batch = float(profile["batch_served_mwh"])
    completion = served_batch / planned_batch if planned_batch > 1e-9 else 1.0
    sla_penalty = (planned_batch - served_batch) * float(cfg["workload"]["drop_penalty_cny_per_mwh"])
    metrics = {
        "arm": mode_name,
        "mode": mode_name,
        "package_version": cfg.get("package_version", ""),
        "policy": "fixed compute load (no migration, no storage dispatch, no load shedding)",
        "curtailment_mwh": total_curtail,
        "curtailment_rate": total_curtail / total_avail if total_avail else 0.0,
        "renewable_available_mwh": total_avail,
        "renewable_accepted_mwh": total_avail - total_curtail,
        "emissions_t": total_emissions,
        "emissions_method": "sum(emission_factor * final AC power-flow generation) * dt; external purchase = 0",
        "external_purchase_mwh": 0.0,
        "generation_cost_cny": total_gen_cost,
        "server_cost_cny": total_server_cost,
        "storage_cost_cny": 0.0,
        "migration_cost_cny": 0.0,
        "total_cost_cny": total_cost,
        "total_cost_incl_sla_cny": total_cost + sla_penalty,
        "cost_basis": "generation+server+storage(0)+migration(0); excludes SLA penalty",
        "dc_energy_mwh": total_dc_energy,
        "dc_green_energy_mwh": total_green,
        "dc_green_matching_rate": total_green / total_dc_energy if total_dc_energy else 0.0,
        "dc_carbon_responsibility_t": total_dc_carbon,
        "batch_planned_mwh": planned_batch,
        "batch_served_mwh": served_batch,
        "batch_completion_rate": min(completion, 1.0),
        "batch_dropped_mwh": max(planned_batch - served_batch, 0.0),
        "tasks_on_time": int(sum(1 for r in profile["task_rows"] if r["on_time"])),
        "tasks_total": len(profile["task_rows"]),
        "sla_penalty_cny": sla_penalty,
        "batt_soc_end_init": [0.5] * nsites,
        "batt_soc_end_final": [0.5] * nsites,
        "ice_soc_end_init": [0.5] * nsites,
        "ice_soc_end_final": [0.5] * nsites,
        "storage_note": "fixed-load benchmark does not dispatch storage; SOC kept at initial 0.5",
        "fallback_count": fallback_slots,
        "fallback_shed_renewable_mwh": fallback_ren,
        "grid_redispatch_slots": redispatch_slots,
        "vset_slots": vset_slots,
        "ac_violation_slots_before": before_viol,
        "ac_violation_slots_after": after_viol,
        "ac_final_insecure_slots": after_viol,
        "ac_max_loading_after": max_loading_after,
        "ac_min_vm_after": min_vm_after if after_viol or max_loading_after else min_vm_after,
        "ac_max_vm_after": max_vm_after,
        "infeasible_slots": len(infeasible_rows),
        "executed_emissions_t": total_emissions,
        "sla_met": bool(served_batch >= planned_batch - 1e-6),
        "sla_status": ("met" if served_batch >= planned_batch - 1e-6 else "unmet"),
        "carbon_cap_t": None,
        "carbon_cap_status": "not_applicable",
        "carbon_cap_source": ("M0 reference: fixed-load cost-min benchmark without a "
                              "carbon mechanism"),
        "carbon_mechanism": "none",
        "carbon_price_cny_per_t": 0.0,
        "carbon_price_cost_cny": 0.0,
        "heat_enabled": bool(cfg.get("heat", {}).get("enabled", True)),
        "storage_dispatch": False,
        "migration": False,
        "line_feedback": False,
        "risk_aware": False,
        "carbon_budget_overrun_t": 0.0,
        "carbon_tolerance_t": 0.0,
        "ac_feasible": bool(after_viol == 0),
    }
    runtime = {
        "arm": mode_name,
        "mode": mode_name,
        "runtime_s": time.time() - t_bench,
        "day_ahead_time_s": 0.0,
        "intraday_time_s": 0.0,
        "milp_time_s": float(meter.wall_s),
        "gurobi_time_s": float(meter.gurobi_s),
        "da_milp_time_s": 0.0,
        "id_milp_time_s": 0.0,
        "milp_solves": int(meter.calls),
        "da_solves": 0,
        "id_solves": int(meter.calls),
        "ac_feedback_rounds": 0,
        "ac_feedback_rounds_max": 0,
        "ac_audit_rounds": 0,
        "fallback_count": int(fallback_slots),
        "infeasible_solves": int(meter.status_counts.get("INFEASIBLE", 0)),
        "solver_status_counts": dict(meter.status_counts),
    }
    return {
        "metrics": metrics,
        "slots": slot_rows,
        "dispatch": dispatch_rows,
        "ac_checks": ac_rows,
        "infeasible": infeasible_rows,
        "tasks": profile["task_rows"],
        "site_net": site_net,
        "servers": servers,
        "profile": profile,
        "runtime": runtime,
    }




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


def fixed_task_scenario(cfg, scenario):
    """Pin the v2 fixed-load site/slot batch schedule as one-slot tasks.

    The fixed-task same-objective arm keeps the grid-side levers, AC feedback,
    carbon budget and objective of the linked arm, but removes task migration
    and temporal deferral.  The fixed-load profile is therefore converted into
    site-level one-slot task blocks; this preserves the fixed *site/slot* plan
    while allowing the MILP/AC loop to dispatch the grid and storage.
    """
    profile = fixed_load_profile(cfg, scenario)
    served = profile["served"]
    fixed = copy.copy(scenario)
    fixed.metadata = dict(scenario.metadata)
    tasks = []
    for s in range(scenario.n_sites):
        for t in range(scenario.slots):
            e = float(served[s, t])
            if e <= 1e-9:
                continue
            tasks.append(BatchTask(
                task_id="FIX-%s-%02d" % (scenario.sites[s]["name"], t),
                origin_site=s, arrival=t, deadline=t, energy_mwh=e,
                data_gb=0.0, migratable=False,
                origin_bus=int(scenario.sites[s]["bus"]),
            ))
    fixed.tasks = tasks
    fixed.metadata["fixed_task_schedule"] = "site/slot served energy from fixed_load_profile"
    fixed.metadata["n_tasks"] = len(tasks)
    fixed.metadata["total_batch_mwh"] = float(sum(x.energy_mwh for x in tasks))
    return fixed


def run_arm(cfg, scenario, arm_name, carbon_cap=None, line_feedback=True,
            carbon_budget=True, verbose=False, fixed_tasks=False,
            carbon_signal=True, carbon_price_cny_per_t=0.0,
            carbon_scope=None, risk_reserve=False, mode_name=None,
            carbon_meta=None, flags=None, controls=None):
    """Run one day-ahead + intraday arm and return full records.

    The M0–M5 protocol is expressed through the keyword switches:
    ``fixed_tasks`` (pin the site/slot plan), ``line_feedback`` (AC sensitivity
    feedback), ``carbon_signal`` (dynamic nodal carbon intensity in the
    objective), ``carbon_price_cny_per_t`` (ex-ante lambda_c price, price_driven
    mechanism), ``carbon_cap`` (exogenous hard cap) and ``risk_reserve``
    (WGAN-guided risk-aware reserve on the renewable input).
    """
    mode_name = mode_name or arm_name
    flags = dict(flags or {})
    flags.setdefault("fixed_tasks", bool(fixed_tasks))
    flags.setdefault("line_feedback", bool(line_feedback))
    flags.setdefault("carbon_signal", bool(carbon_signal))
    flags.setdefault("risk_aware", bool(risk_reserve))
    flags.setdefault("storage_dispatch", True)
    flags.setdefault("migration", not bool(fixed_tasks))
    LOGGER.info("=" * 78)
    LOGGER.info("ARM %s | carbon_signal=%s carbon_price=%.2f cap=%s | "
                "line_feedback=%s | fixed_tasks=%s | risk_aware=%s",
                arm_name, carbon_signal, float(carbon_price_cny_per_t or 0.0),
                None if carbon_cap is None else round(carbon_cap, 1),
                line_feedback, fixed_tasks, risk_reserve)
    t0 = time.time()
    if risk_reserve:
        scenario = apply_risk_aware_reserve(cfg, scenario)
    if fixed_tasks:
        scenario = fixed_task_scenario(cfg, scenario)
    net = scenario.net
    T, dt = scenario.slots, scenario.dt
    nsites = scenario.n_sites
    solver_cfg = cfg.get("solver", {})
    da_tl = float(solver_cfg.get("da_time_limit", 180.0))
    id_tl = float(solver_cfg.get("id_time_limit", 180.0))
    mip_gap = float(solver_cfg.get("mip_gap", 1e-4))
    threads = int(solver_cfg.get("threads", 0) or 0)
    ef = cfg["generation"]["emission_factor_t_per_mwh"]
    site_buses = _site_bus_indices(scenario)
    carbon_price = float(carbon_price_cny_per_t or 0.0)
    carbon_scope = str(carbon_scope
                       or (carbon_meta or {}).get("scope")
                       or cfg.get("carbon_scope")
                       or cfg.get("carbon", {}).get("scope", "system_plus_dc")).strip().lower()
    da_meter = SolveMeter("day_ahead")
    id_meter = SolveMeter("intraday")

    # ------------------------------------------------------------- day-ahead
    t_da = time.time()
    loss_fc = 0.03 * scenario.base_load_forecast_mw.sum(axis=1)
    signal = np.zeros((nsites, T))
    da_result = None
    da_cef_rows = []
    n_da_iter = 3 if carbon_signal else 1
    for da_iter in range(n_da_iter):
        inp = SolveInputs(mode="da", horizon=list(range(T)), controls=controls,
                          task_remaining={t.task_id: t.energy_mwh for t in scenario.tasks},
                          task_earliest={t.task_id: t.arrival for t in scenario.tasks},
                          carbon_budget_remaining=carbon_cap if carbon_budget else None,
                          carbon_signal=signal,
                          carbon_price_cny_per_t=carbon_price,
                          carbon_scope=carbon_scope,
                          use_forecast=True,
                          loss_allowance_mw=loss_fc,
                          log_file=cfg.get("_gurobi_log"), time_limit=da_tl,
                          mip_gap=mip_gap, threads=threads,
                          output_flag=1 if verbose else 0)
        da_result = da_meter.add(solve_horizon(cfg, scenario, inp, verbose=verbose))
        if not da_result.feasible:
            LOGGER.error("DA infeasible for arm %s (iteration %d)", arm_name, da_iter + 1)
            break
        if not carbon_signal:
            LOGGER.info("DA iteration 1: %s obj=%.3f curtail=%.1f MWh emissions=%.1f t "
                        "(dynamic carbon signal disabled)", da_result.status,
                        da_result.objective, da_result.curtail_mwh.sum(),
                        da_result.emissions_t.sum())
            break
        # update dynamic carbon intensity from the DA dispatch (forecast flows)
        new_signal = np.zeros((nsites, T))
        for t in range(T):
            info = cef_for_slot(cfg, scenario, t, da_result.pg[:, t],
                                da_result.ren[:, t], da_result.site_net_mw[:, t])
            new_signal[:, t] = info["dc_ci"]
            if da_iter == n_da_iter - 1:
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
    da_wall = time.time() - t_da
    if da_result is None or not da_result.feasible:
        return {"name": arm_name, "mode": mode_name, "failed": True,
                "reason": "day-ahead infeasible",
                "runtime": {"arm": arm_name, "mode": mode_name,
                            "runtime_s": time.time() - t0,
                            "day_ahead_time_s": da_wall, "intraday_time_s": 0.0,
                            "milp_time_s": da_meter.wall_s,
                            "gurobi_time_s": da_meter.gurobi_s,
                            "da_solves": da_meter.calls, "id_solves": 0,
                            "milp_solves": da_meter.calls,
                            "ac_feedback_rounds": 0, "fallback_count": 0,
                            "solver_status_counts": dict(da_meter.status_counts),
                            "failed": True}}
    capacity = da_result.server_count                       # (n_sites, T)
    # estimate AC losses for the DA plan (used as loss allowance in the ID model)
    loss_arr = np.zeros(T)
    for t in range(T):
        audit = ac_audit(cfg, scenario, t, da_result.pg[:, t], da_result.ren[:, t],
                         da_result.site_net_mw[:, t])
        loss_arr[t] = max(audit["total_loss_mw"], 0.0) if audit["converged"] else 0.03 * scenario.base_load_mw[t].sum()

    # --------------------------------------------------------------- intraday
    t_id = time.time()
    feedback_rounds = 0
    audit_rounds = 0
    feedback_rounds_max = 0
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
    assigned_sites = {}
    da_batch_by_slot = np.zeros(T)
    for _arr in da_result.task_energy.values():
        if _arr.shape[1] >= T:
            da_batch_by_slot += np.asarray(_arr[:, :T]).sum(axis=0)
    da_plan = {
        "capacity": capacity,
        "batch_by_slot": da_batch_by_slot.tolist(),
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
            if st["remaining"] > 1e-12 and st["deadline"] >= t:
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
        candidate_curtail = None
        for it in range(int(cfg["ac_feedback"]["max_iterations"]) + 1):
            iterations = it + 1
            inp = SolveInputs(
                mode="id", horizon=horizon, capacity=cap_h,
                controls=controls, assigned_sites=assigned_sites,
                task_remaining=task_remaining, task_earliest=task_earliest,
                soc_init=soc, soc_terminal=soc_terminal,
                carbon_budget_remaining=budget_remaining,
                carbon_signal=signal_h, site_load_upper=site_upper,
                carbon_price_cny_per_t=carbon_price,
                carbon_scope=carbon_scope,
                ren_upper=ren_upper, branch_limit_factor=branch_factor,
                loss_allowance_mw=loss_h, prev_pg=pg_prev,
                use_forecast=False, time_limit=id_tl, mip_gap=mip_gap,
                threads=threads, output_flag=1 if verbose else 0)
            inp.log_file = cfg.get("_gurobi_log")
            res = id_meter.add(solve_horizon(cfg, scenario, inp, verbose=verbose))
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
                    res = id_meter.add(solve_horizon(cfg, scenario, inp, verbose=verbose))
                    if res.feasible:
                        LOGGER.warning("slot %d iteration %d: ID infeasible, recovered by "
                                       "relaxing %s", t, it + 1, relax)
                        break
            if not res.feasible:
                LOGGER.error("slot %d iteration %d: ID infeasible (%s, relaxations=%s)",
                             t, it + 1, res.status, relaxations)
                feedback_log.append({"iteration": it + 1, "status": res.status})
                break
            if candidate_curtail is None:
                candidate_curtail = float(res.curtail_mwh[:, 0].sum() * dt)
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
        feedback_rounds += max(int(iterations) - 1, 0)
        audit_rounds += int(iterations)
        feedback_rounds_max = max(feedback_rounds_max, max(int(iterations) - 1, 0))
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
            if e > 1e-12:
                sidx = int(np.argmax(arr[:, pos0]))
                batch_tasks[tid] = (sidx, e)
        pg_exec = accepted.pg[:, pos0].astype(float).copy()
        model_drop = float(sum((accepted.drop_mwh or {}).values()))
        ren_exec = accepted.ren[:, pos0].astype(float).copy()
        avail_vec = np.array([ren.available_mw[t] for ren in scenario.renewables], dtype=float)
        ren_exec = np.clip(ren_exec, 0.0, avail_vec)
        feedback_curtail = float((avail_vec - ren_exec).sum() * dt) if not failure_fallback else None
        transfer_mwh = 0.0
        if controls is not None:
            chosen = da_result.task_site if failure_fallback else accepted.task_site
            for task in scenario.tasks:
                if task.arrival == t and task.task_id in chosen:
                    dest = chosen[task.task_id]
                    if dest < 0:
                        raise ValueError("missing destination for %s" % task.task_id)
                    assigned_sites[task.task_id] = dest
                    if dest != task.origin_site:
                        mig_charged.add(task.task_id)
                        transfer_mwh += task.data_gb * cfg["workload"]["migration_energy_mwh_per_gb"]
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
        # Execution-period safety fallback is triggered by the *strict* final AC
        # criterion (zero tolerance), not by the 0.5% feedback tolerance: a
        # marginal overload that the feedback loop tolerates must still be
        # cleared before the slot is delivered.
        if not _strict_secure(cfg, scenario, audit_before):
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
            # Keep the pre-shed amounts here. The state update below deducts
            # shed_batch_by_task once; fb's batch_energy_by_task is already net.
            interactive = (interactive if fb["interactive_mw"] is None else fb["interactive_mw"])
            audit_exec = fb["final_audit"]
            pg_exec = audit_exec["pg"]
            # final grid-side re-dispatch: iteratively derate violated branches and
            # solve a cost-min OPF until the strict AC audit passes (or give up)
            if not _strict_secure(cfg, scenario, audit_exec):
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
                    if _strict_secure(cfg, scenario, audit2):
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
            # Absolute last resort: NEVER silently zero the data-centre load to
            # make the AC check pass -- that would deliver energy that was never
            # served.  If the strict violation survives the safety fallback and
            # the grid-side re-dispatch, flag the slot as a failure fallback so
            # the final check reports it honestly (and acceptance.py fails it).
            if not _strict_secure(cfg, scenario, audit_exec):
                failure_fallback = True
                LOGGER.error("slot %d: strict AC still insecure after the safety "
                             "fallback and grid-side re-dispatch (max loading %.4f, "
                             "V [%.4f, %.4f])", t, audit_exec["max_loading"],
                             audit_exec["min_vm"], audit_exec["max_vm"])
            fallback["failure_fallback"] = failure_fallback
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
        # update task state (respect emergency batch shedding: shed energy is
        # deferred to later slots when the deadline allows, otherwise dropped)
        shed_by_task = {}
        if fallback is not None:
            shed_by_task = dict(fallback.get("shed_batch_by_task", {}) or {})
        batch_planned_now = 0.0
        batch_exec_now = 0.0
        batch_shed_now = 0.0
        dropped_here = []
        for tid, st in task_state.items():
            if st["remaining"] <= 1e-12:
                continue
            if tid in batch_tasks:
                sidx, e = batch_tasks[tid]
                batch_planned_now += e
                shed_t = float(shed_by_task.get(tid, 0.0))
                e_exec = max(float(e) - shed_t, 0.0)
                batch_shed_now += min(shed_t, float(e))
                batch_exec_now += e_exec
                task_exec[tid][sidx, t] += e_exec
                st["remaining"] = max(st["remaining"] - e_exec, 0.0)
                if sidx != st["origin"] and tid not in mig_charged:
                    mig_charged.add(tid)
            if controls is not None and controls.fixed_time is not None:
                future = float(np.sum(controls.fixed_time[tid][t+1:]))
                missed = max(st["remaining"] - future, 0.0)
                if missed > 1e-12:
                    dropped_here.append({"task_id": tid, "dropped_mwh": missed})
                st["remaining"] = min(st["remaining"], future)
            if st["remaining"] <= 1e-12:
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
            "curtail_candidate_mwh": candidate_curtail,
            "curtail_feedback_mwh": feedback_curtail,
            "migration_mwh": transfer_mwh,
            "batt_dis": accepted.batt_dis_mw[:, pos0],
            "ice_dis": accepted.ice_dis_mw[:, pos0],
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
            "batch_exec_mwh": batch_exec_now,
            "batch_planned_slot_mwh": batch_planned_now,
            "batch_shed_mwh": batch_shed_now,
            "batch_deficit_mwh": max(batch_planned_now - batch_exec_now, 0.0),
            "batch_plan_da_mwh": float(da_batch_by_slot[t]) if t < len(da_batch_by_slot) else 0.0,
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
                            task_exec, mig_charged, carbon_cap, da_plan, t0,
                            mode_name=mode_name, carbon_meta=carbon_meta,
                            flags=flags)
    for key in ("curtail_candidate_mwh", "curtail_feedback_mwh"):
        values = [rec[key] for rec in slots_records]
        metrics[key] = None if None in values else sum(values)
    if controls is not None:
        metrics["migration_overhead_mwh"] = sum(r["migration_mwh"] for r in slots_records)
    if risk_reserve:
        metrics["risk_aware_meta"] = dict(scenario.metadata.get("risk_aware") or {})
    id_wall = time.time() - t_id
    status_counts = _merge_status_counts(da_meter.status_counts, id_meter.status_counts)
    runtime = {
        "arm": arm_name,
        "mode": mode_name,
        "runtime_s": time.time() - t0,
        "day_ahead_time_s": da_wall,
        "intraday_time_s": id_wall,
        "milp_time_s": da_meter.wall_s + id_meter.wall_s,
        "gurobi_time_s": da_meter.gurobi_s + id_meter.gurobi_s,
        "da_milp_time_s": da_meter.wall_s,
        "id_milp_time_s": id_meter.wall_s,
        "milp_solves": da_meter.calls + id_meter.calls,
        "da_solves": da_meter.calls,
        "id_solves": id_meter.calls,
        "ac_feedback_rounds": int(feedback_rounds),
        "ac_feedback_rounds_max": int(feedback_rounds_max),
        "ac_audit_rounds": int(audit_rounds),
        "ac_feedback_iterations_mean": float(np.mean(
            [s["iterations"] for s in slots_records])) if slots_records else 0.0,
        "fallback_count": int(metrics.get("fallback_count", 0)),
        "failure_fallback_slots": int(metrics.get("failure_fallback_slots", 0)),
        "infeasible_solves": int(status_counts.get("INFEASIBLE", 0)),
        "solver_status_counts": status_counts,
        "carbon_price_cny_per_t": float(carbon_price),
        "carbon_scope": carbon_scope,
        "carbon_cap_t": carbon_cap,
        "risk_aware": bool(risk_reserve),
    }
    return {
        "name": arm_name,
        "mode": mode_name,
        "failed": False,
        "flags": dict(flags),
        "cap": carbon_cap,
        "carbon_meta": dict(carbon_meta or {}),
        "da": da_plan,
        "da_task_energy": da_result.task_energy,
        "da_cef": da_cef_rows,
        "slots": slots_records,
        "task_state_final": task_state,
        "task_exec": task_exec,
        "task_rows": task_rows_for(cfg, scenario, task_exec),
        "task_energy_plan": {task.task_id: float(task.energy_mwh)
                             for task in scenario.tasks},
        "scenario_metadata": dict(scenario.metadata),
        "mig_charged": sorted(mig_charged),
        "assigned_sites": assigned_sites,
        "iterations": iteration_rows,
        "metrics": metrics,
        "runtime": runtime,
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
        # explicit empty drop record: reusing the DA plan must not rely on an
        # attribute that only the MILP result carries
        self.drop_mwh = {}
        self.objective = float(da_result.objective)
        self.status = "DA_PLAN_FALLBACK"


def summarize_arm(cfg, scenario, arm_name, slots, task_state, task_exec,
                  mig_charged, cap, da_plan, t0, mode_name=None,
                  carbon_meta=None, flags=None):
    mode_name = mode_name or arm_name
    carbon_meta = carbon_meta or {}
    flags = dict(flags or {})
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
        if task.migratable and task.task_id in mig_charged:
            mig_cost += task.data_gb * cfg["workload"]["migration_cost_cny_per_gb"]
    dc_energy = sum(float(np.sum(s["site_net"])) for s in slots) * dt
    dc_carbon = sum(s["cef"]["dc_carbon_t_per_h"] for s in slots) * dt
    green_dc = sum(s["cef"]["green_dc_mwh_per_h"] for s in slots) * dt
    green_rate = green_dc / dc_energy if dc_energy else 0.0
    planned_batch = sum(task.energy_mwh for task in scenario.tasks)
    # cap delivered workload at the task plan; migration data-transfer overhead
    # is physically consumed but is not task energy delivered
    executed_batch = 0.0
    migration_overhead = 0.0
    for task in scenario.tasks:
        arr = task_exec.get(task.task_id)
        if arr is None:
            continue
        raw = float(arr.sum())
        executed_batch += min(raw, float(task.energy_mwh))
        migration_overhead += max(raw - float(task.energy_mwh), 0.0)
    dropped = sum(sum(d["dropped_mwh"] for d in s["dropped_here"]) for s in slots)
    incomplete = sum(st["remaining"] for st in task_state.values())
    on_time = sum(1 for task in scenario.tasks
                  if task_exec.get(task.task_id) is not None
                  and task_exec[task.task_id].sum() >= task.energy_mwh - max(1e-12, min(1e-6, task.energy_mwh * 1e-6)))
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
    carbon_tol = float(cfg.get("carbon", {}).get("overrun_tolerance_t", 1e-6))
    carbon_overrun = max(0.0, emis - cap) if cap is not None else 0.0
    ac_feasible = bool(insecure_slots == 0 and after_viol == 0)
    carbon_price = float(carbon_meta.get("carbon_price_cny_per_t", 0.0) or 0.0)
    carbon_mechanism = carbon_meta.get("mechanism") or (
        "price_driven" if carbon_price > 0 else ("exogenous_cap" if cap is not None else "none"))
    carbon_scope = str(carbon_meta.get("scope")
                       or cfg.get("carbon_scope")
                       or cfg.get("carbon", {}).get("scope", "system_plus_dc"))
    carbon_source = carbon_meta.get("cap_source") or ""
    if cap is None:
        carbon_status = "not_applicable"
        if not carbon_source:
            carbon_source = "no system carbon cap in this arm"
    elif carbon_overrun <= carbon_tol:
        carbon_status = "within"
        if not carbon_source:
            carbon_source = "exogenous carbon cap"
    else:
        carbon_status = "over"
        if not carbon_source:
            carbon_source = "exogenous carbon cap; actual executed emissions exceed the cap"
    dc_carbon_cost = carbon_price * dc_carbon
    task_shortfall = max(planned_batch - executed_batch, 0.0)
    penalty = (task_shortfall * float(cfg["workload"]["drop_penalty_cny_per_mwh"])
               + shed_int * float(cfg["workload"]["interactive_miss_penalty_cny_per_mwh"]))
    sla_met = bool(on_time == len(scenario.tasks) and incomplete <= 1e-6
                   and task_shortfall <= 1e-6 and shed_int <= 1e-6)
    metrics = {
        "arm": arm_name,
        "mode": mode_name,
        "package_version": cfg.get("package_version", ""),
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
        "migration_overhead_mwh": migration_overhead,
        "batch_completion_rate": min(executed_batch / planned_batch, 1.0) if planned_batch else 0.0,
        "batch_dropped_mwh": max(planned_batch - executed_batch, 0.0),
        "deadline_dropped_mwh": dropped,
        "model_planned_drop_mwh": model_drop,
        "batch_incomplete_end_mwh": incomplete,
        "tasks_on_time": on_time,
        "tasks_total": len(scenario.tasks),
        "interactive_shed_mwh": shed_int,
        "sla_penalty_cny": penalty,
        "total_cost_incl_sla_cny": (gen_cost + server_cost + storage_cost + mig_cost
                                    + penalty),
        "cost_basis": "generation+server+storage+migration; SLA penalty separate",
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
        "carbon_budget_overrun_t": carbon_overrun,
        "carbon_cap_status": carbon_status,
        "carbon_cap_source": carbon_source,
        "carbon_tolerance_t": carbon_tol,
        "carbon_mechanism": carbon_mechanism,
        "carbon_scope": carbon_scope,
        "carbon_price_cny_per_t": carbon_price,
        "carbon_price_dc_cost_cny": dc_carbon_cost,
        "carbon_price_system_cost_cny": (carbon_price * emis
                                         if carbon_scope == "system_plus_dc" else 0.0),
        "carbon_price_cost_cny": (dc_carbon_cost
                                  + (carbon_price * emis
                                     if carbon_scope == "system_plus_dc" else 0.0)),
        "carbon_signal": bool(flags.get("carbon_signal", True)),
        "line_feedback": bool(flags.get("line_feedback", True)),
        "fixed_tasks": bool(flags.get("fixed_tasks", False)),
        "storage_dispatch": bool(flags.get("storage_dispatch", True)),
        "migration": bool(flags.get("migration", not flags.get("fixed_tasks", False))),
        "risk_aware": bool(flags.get("risk_aware", False)),
        "heat_enabled": bool(cfg.get("heat", {}).get("enabled", True)),
        "ac_feasible": ac_feasible,
        "sla_met": sla_met,
        "sla_status": "met" if sla_met else "unmet",
        "executed_emissions_t": emis,
        "emissions_method": ("sum(emission_factor * final executed AC power-flow generation) * dt; "
                             "external purchase = 0"),
        "external_purchase_mwh": 0.0,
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
# uniform summary / constraint / runtime tables
# --------------------------------------------------------------------------- #
SUMMARY_COLUMNS = [
    "mode", "arm", "carbon_mechanism", "carbon_scope", "carbon_price_cny_per_t",
    "carbon_cap_t",
    "carbon_cap_status", "carbon_budget_overrun_t", "heat_enabled",
    "curtailment_mwh", "curtailment_rate", "renewable_available_mwh",
    "emissions_t", "dc_carbon_responsibility_t", "dc_energy_mwh",
    "dc_green_energy_mwh", "dc_green_matching_rate",
    "generation_cost_cny", "server_cost_cny", "storage_cost_cny",
    "migration_cost_cny", "total_cost_cny", "sla_penalty_cny",
    "total_cost_incl_sla_cny",
    "batch_planned_mwh", "batch_executed_mwh", "batch_completion_rate",
    "batch_dropped_mwh", "batch_incomplete_end_mwh", "tasks_on_time",
    "tasks_total", "interactive_shed_mwh", "sla_status",
    "fallback_count", "fallback_shed_batch_mwh", "fallback_shed_renewable_mwh",
    "strict_renewable_mwh", "strict_site_mwh", "grid_redispatch_slots",
    "failure_fallback_slots", "budget_relaxed_slots",
    "ac_violation_slots_before", "ac_violation_slots_after",
    "ac_final_insecure_slots", "ac_max_loading_after", "ac_min_vm_after",
    "ac_max_vm_after", "ac_feasible", "id_iterations_mean", "runtime_s",
]

CONSTRAINT_COLUMNS = [
    "mode", "arm", "ac_feasible", "ac_final_insecure_slots",
    "ac_max_loading_after", "carbon_mechanism", "carbon_scope",
    "carbon_price_cny_per_t",
    "carbon_cap_t", "executed_emissions_t", "carbon_budget_overrun_t",
    "carbon_cap_status", "batch_completion_rate", "total_cost_cny",
    "total_cost_incl_sla_cny", "sla_status", "fallback_count",
    "external_purchase_mwh",
]


def _summary_row(mode, metrics):
    metrics = dict(metrics or {})
    if metrics.get("batch_executed_mwh") is None and metrics.get("batch_served_mwh") is not None:
        metrics["batch_executed_mwh"] = metrics["batch_served_mwh"]
    row = {key: metrics.get(key) for key in SUMMARY_COLUMNS}
    row["mode"] = mode
    row["arm"] = mode
    return row


def _constraint_row(mode, metrics):
    metrics = dict(metrics or {})
    row = {
        "mode": mode,
        "arm": mode,
        "ac_feasible": metrics.get("ac_feasible"),
        "ac_final_insecure_slots": metrics.get("ac_final_insecure_slots"),
        "ac_max_loading_after": metrics.get("ac_max_loading_after"),
        "carbon_mechanism": metrics.get("carbon_mechanism"),
        "carbon_scope": metrics.get("carbon_scope"),
        "carbon_price_cny_per_t": metrics.get("carbon_price_cny_per_t"),
        "carbon_cap_t": metrics.get("carbon_cap_t"),
        "executed_emissions_t": metrics.get("executed_emissions_t",
                                            metrics.get("emissions_t")),
        "carbon_budget_overrun_t": metrics.get("carbon_budget_overrun_t"),
        "carbon_cap_status": metrics.get("carbon_cap_status"),
        "batch_completion_rate": metrics.get("batch_completion_rate"),
        "total_cost_cny": metrics.get("total_cost_cny"),
        "total_cost_incl_sla_cny": metrics.get("total_cost_incl_sla_cny"),
        "sla_status": metrics.get("sla_status"),
        "fallback_count": metrics.get("fallback_count"),
        "external_purchase_mwh": metrics.get("external_purchase_mwh", 0.0),
    }
    return row


def _runtime_row(mode, runtime):
    runtime = dict(runtime or {})
    return {
        "mode": mode,
        "runtime_s": runtime.get("runtime_s"),
        "day_ahead_time_s": runtime.get("day_ahead_time_s"),
        "intraday_time_s": runtime.get("intraday_time_s"),
        "milp_time_s": runtime.get("milp_time_s"),
        "gurobi_time_s": runtime.get("gurobi_time_s"),
        "da_solves": runtime.get("da_solves"),
        "id_solves": runtime.get("id_solves"),
        "milp_solves": runtime.get("milp_solves"),
        "ac_feedback_rounds": runtime.get("ac_feedback_rounds"),
        "ac_audit_rounds": runtime.get("ac_audit_rounds"),
        "fallback_count": runtime.get("fallback_count"),
        "infeasible_solves": runtime.get("infeasible_solves"),
        "solver_status_counts": json.dumps(runtime.get("solver_status_counts", {}),
                                           ensure_ascii=False),
    }


# --------------------------------------------------------------------------- #
# top-level orchestration
# --------------------------------------------------------------------------- #
def run_study(cfg, output_dir, modes=None, arm_names=None, verbose=False,
              run_benchmark_flag=True, run_id=None):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    log_file = output_dir / "logs" / "run.log"
    setup_logging(log_file)
    # Gurobi's LogFile cannot open absolute Unicode paths on this host; use a
    # working-directory-relative path so the log is still written to the run dir.
    try:
        cfg["_gurobi_log"] = os.path.relpath(str(output_dir / "logs" / "gurobi.log"))
    except ValueError:  # pragma: no cover - different drive on Windows
        cfg["_gurobi_log"] = str(output_dir / "logs" / "gurobi.log")
    start = time.time()
    LOGGER.info("v70 LCC study | package=%s | config=%s | output=%s",
                cfg.get("package_version"), cfg.get("case_name"), output_dir)
    specs = mode_specs(modes or cfg["experiment"]["modes"])
    mode_names = [name for name, _ in specs]
    arm_modes = [(name, spec) for name, spec in specs if spec["kind"] == "arm"]
    mechanism = str(cfg.get("carbon_mechanism")
                    or cfg.get("carbon", {}).get("mechanism", "price_driven"))
    carbon_scope = str(cfg.get("carbon_scope")
                       or cfg.get("carbon", {}).get("scope", "system_plus_dc"))
    LOGGER.info("Modes: %s | carbon mechanism: %s | scope: %s | heat enabled: %s",
                ", ".join(mode_names), mechanism, carbon_scope,
                bool(cfg.get("heat", {}).get("enabled", True)))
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

    # 1. M0 benchmark
    if run_benchmark_flag or "M0_benchmark" in mode_names:
        bench = run_benchmark(cfg, scenario, mode_name="M0_benchmark")
        results["benchmark"] = bench
        write_json(output_dir / "benchmark" / "metrics.json", bench["metrics"])
        write_json(output_dir / "benchmark" / "runtime_metrics.json", bench["runtime"])
        write_csv(output_dir / "benchmark" / "slots.csv", bench["slots"])
        write_csv(output_dir / "benchmark" / "dispatch.csv", bench["dispatch"])
        write_csv(output_dir / "benchmark" / "ac_checks.csv", bench["ac_checks"])
        write_csv(output_dir / "benchmark" / "tasks.csv", bench["tasks"])
        write_csv(output_dir / "benchmark" / "infeasible_slots.csv", bench["infeasible"])
        if not bench["infeasible"]:
            (output_dir / "benchmark" / "infeasible_slots.csv").write_text(
                "slot,status,base_max_loading,final_max_loading,final_min_vm,final_max_vm,"
                "constrained_branches,constrained_buses,actions,solver_status\n",
                encoding="utf-8-sig")
        LOGGER.info("Benchmark: curtail %.1f MWh (%.2f%%), emissions %.1f t, "
                    "total cost %.1f CNY, task completion %.2f%%, AC insecure %d slots",
                    bench["metrics"]["curtailment_mwh"],
                    100 * bench["metrics"]["curtailment_rate"],
                    bench["metrics"]["emissions_t"],
                    bench["metrics"]["total_cost_cny"],
                    100 * bench["metrics"]["batch_completion_rate"],
                    bench["metrics"]["ac_final_insecure_slots"])

    requested = modes or cfg["experiment"]["modes"]
    specs = mode_specs(requested)
    mode_names = [name for name, _ in specs]
    arm_modes = [(name, spec) for name, spec in specs if spec["kind"] == "arm"]

    # ---------------------------------------------------------------- M1–M5
    m0_emissions = (float(results["benchmark"]["metrics"]["emissions_t"])
                    if results["benchmark"] is not None else None)
    arms = {}
    runtime_modes = {}
    if results["benchmark"] is not None:
        runtime_modes["M0_benchmark"] = results["benchmark"].get("runtime")
        write_json(output_dir / "benchmark" / "runtime_metrics.json",
                   results["benchmark"].get("runtime") or {})
    for name, spec in arm_modes:
        carbon_plan = resolve_carbon_plan(cfg, m0_emissions,
                                          use_carbon=spec["carbon_constraint"])
        cap = carbon_plan["cap_t"] if spec["carbon_constraint"] else None
        price = (carbon_plan["carbon_price_cny_per_t"]
                 if spec["carbon_constraint"] else 0.0)
        LOGGER.info("MODE %s | %s | cap=%s | lambda_c=%.2f | scope=%s", name,
                    spec["description"], cap, price, carbon_plan["scope"])
        arm = run_arm(cfg, scenario, name, carbon_cap=cap,
                      line_feedback=spec["line_feedback"],
                      carbon_budget=(cap is not None),
                      verbose=verbose, fixed_tasks=spec["fixed_tasks"],
                      carbon_signal=spec["carbon_signal"],
                      carbon_price_cny_per_t=price,
                      carbon_scope=carbon_plan["scope"],
                      risk_reserve=spec["risk_reserve"],
                      mode_name=name, carbon_meta=carbon_plan, flags=spec)
        arms[name] = arm
        runtime_modes[name] = arm.get("runtime")
        arm_dir = output_dir / name
        arm_dir.mkdir(parents=True, exist_ok=True)
        if arm.get("failed"):
            LOGGER.error("mode %s failed: %s", name, arm.get("reason"))
            write_json(arm_dir / "metrics.json", {
                "arm": name, "mode": name, "failed": True,
                "reason": arm.get("reason", "unknown")})
            if arm.get("runtime"):
                write_json(arm_dir / "runtime_metrics.json", arm["runtime"])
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
        write_json(arm_dir / "metrics.json", m)
        write_json(arm_dir / "runtime_metrics.json", arm.get("runtime") or {})
        write_json(arm_dir / "scenario_metadata.json",
                   arm.get("scenario_metadata") or {})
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
        write_csv(arm_dir / "tasks.csv",
                  arm.get("task_rows") or task_rows_for(cfg, scenario, arm["task_exec"]))
        write_csv(arm_dir / "task_schedule.csv", _task_schedule_rows(arm))
        write_csv(arm_dir / "da_task_schedule.csv", _da_task_schedule_rows(arm))
        write_csv(arm_dir / "nodal_ci.csv", _nodal_rows(arm))
        write_csv(arm_dir / "dispatch.csv", _dispatch_rows(arm))
        write_csv(arm_dir / "ac_checks.csv", _ac_rows(arm))

    # 3. paired ablations
    LOGGER.info("Stage 3/4: paired ablations")
    line_cmp = comparison_table(arms, "M4_linked", "M3_no_ac_fb")
    carbon_cmp = comparison_table(arms, "M4_linked", "M2_no_carbon")
    write_csv(output_dir / "comparison_line_feedback.csv", line_cmp)
    write_csv(output_dir / "comparison_carbon_budget.csv", carbon_cmp)

    # ------------------------------------------------------------------ summary
    summary_rows = []
    if results["benchmark"] is not None:
        summary_rows.append(_summary_row("M0_benchmark",
                                         results["benchmark"]["metrics"]))
    for name, arm in arms.items():
        if arm.get("failed"):
            summary_rows.append({"mode": name, "arm": name, "failed": True})
            continue
        summary_rows.append(_summary_row(name, arm["metrics"]))
    write_csv(output_dir / "summary.csv", summary_rows, SUMMARY_COLUMNS)

    status_rows = []
    if results["benchmark"] is not None:
        status_rows.append(_constraint_row("M0_benchmark",
                                           results["benchmark"]["metrics"]))
    for name, arm in arms.items():
        if arm.get("failed"):
            status_rows.append({"mode": name, "arm": name, "ac_feasible": False,
                                "carbon_cap_status": "arm_failed",
                                "sla_status": "arm_failed"})
            continue
        status_rows.append(_constraint_row(name, arm["metrics"]))
    write_csv(output_dir / "constraint_status.csv", status_rows, CONSTRAINT_COLUMNS)

    # ---------------------------------------------- runtime / convergence stats
    runtime_rows = []
    mode_order = (["M0_benchmark"] if results["benchmark"] is not None else [])
    mode_order += [name for name, _ in arm_modes]
    for name in mode_order:
        runtime_rows.append(_runtime_row(name, runtime_modes.get(name)))
    runtime_payload = {
        "package_version": cfg.get("package_version", ""),
        "run_id": run_id or output_dir.name,
        "case_name": cfg.get("case_name"),
        "carbon_mechanism": mechanism,
        "carbon_scope": carbon_scope,
        "heat_enabled": bool(cfg.get("heat", {}).get("enabled", True)),
        "modes": mode_names,
        "total_runtime_s": time.time() - start,
        "gurobi_version": _gurobi_version(),
        "python": sys.version,
        "arms": {name: runtime_modes[name] for name in mode_order
                 if runtime_modes.get(name)},
        "table": runtime_rows,
        "definitions": {
            "milp_time_s": "sum of MILP model-build + Gurobi solve wall time",
            "gurobi_time_s": "sum of Gurobi-reported solve time",
            "day_ahead_time_s": "wall time of the day-ahead stage",
            "intraday_time_s": "wall time of the receding-horizon intraday stage",
            "ac_feedback_rounds": "number of AC-feedback re-solve rounds (iterations - 1 "
                                  "summed over slots)",
            "ac_audit_rounds": "number of AC audit iterations summed over slots",
            "fallback_count": "slots that needed the execution-period safety fallback",
        },
    }
    write_json(output_dir / "runtime_metrics.json", runtime_payload)

    # 4. report
    LOGGER.info("Stage 4/4: report + manifest")
    from .report import build_report
    report = build_report(cfg, output_dir, results, arms, line_cmp, carbon_cmp)
    (output_dir / "report.md").write_text(report, encoding="utf-8")
    manifest = {
        "package_version": cfg.get("package_version", ""),
        "run_id": run_id or output_dir.name,
        "started": results["meta"]["started"],
        "finished": time.strftime("%Y-%m-%d %H:%M:%S"),
        "runtime_s": time.time() - start,
        "config_path": str(cfg.get("_config_path", "")),
        "modes": mode_names,
        "carbon_mechanism": mechanism,
        "carbon_scope": carbon_scope,
        "heat_enabled": bool(cfg.get("heat", {}).get("enabled", True)),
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
            "runtime": runtime_payload,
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
            "batch_exec_mwh": s.get("batch_exec_mwh", 0.0),
            "batch_planned_slot_mwh": s.get("batch_planned_slot_mwh", 0.0),
            "batch_shed_mwh": s.get("batch_shed_mwh", 0.0),
            "batch_deficit_mwh": s.get("batch_deficit_mwh", 0.0),
            "batch_plan_da_mwh": s.get("batch_plan_da_mwh", 0.0),
            "curtail_mwh": s["curtail_mwh"],
            "curtail_candidate_mwh": s.get("curtail_candidate_mwh"),
            "curtail_feedback_mwh": s.get("curtail_feedback_mwh"),
            "migration_mwh": s.get("migration_mwh", 0.0),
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


def task_rows_for(cfg, scenario, task_exec):
    """Per-task execution rows for the scenario actually solved by an arm.

    For the fixed-task mode the scenario is the pinned one-slot plan, so this
    helper must be called with that (possibly re-built) scenario, otherwise the
    task table and ``metrics.json`` disagree.
    """
    rows = []
    exec_map = task_exec or {}
    for task in scenario.tasks:
        arr = exec_map.get(task.task_id)
        raw = float(arr.sum()) if arr is not None else 0.0
        # Migration data transfer adds IT energy on top of the task plan; only
        # the planned task energy counts as delivered workload, the overhead is
        # reported separately (it is still physically consumed in site_net).
        executed = min(raw, float(task.energy_mwh))
        overhead = max(raw - float(task.energy_mwh), 0.0)
        sites = np.where(arr.sum(axis=1) > 1e-12)[0].tolist() if arr is not None else []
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
            "migration_overhead_mwh": overhead,
            "completion_rate": completion,
            "executed_sites": str(sites),
            "migrated": bool(any(s != task.origin_site for s in sites)),
            "on_time": bool(executed >= task.energy_mwh - max(1e-12, min(1e-6, task.energy_mwh * 1e-6))),
        })
    return rows


def _task_rows(cfg, scenario, arm):
    return task_rows_for(cfg, scenario, arm.get("task_exec"))


def _task_schedule_rows(arm):
    """Actual executed batch energy by task / site / slot (MWh).

    ``executed_mwh`` is capped at the task plan so that summing this table
    reproduces ``metrics.batch_executed_mwh``; migration data-transfer overhead
    is reported in the separate ``migration_overhead_mwh`` column.
    """
    planned = dict(arm.get("task_energy_plan") or {})
    remaining = dict(planned)
    rows = []
    for tid, arr in arm.get("task_exec", {}).items():
        for site in range(arr.shape[0]):
            for slot in range(arr.shape[1]):
                val = float(arr[site, slot])
                if val <= 1e-12:
                    continue
                cap_left = remaining.get(tid, float("inf"))
                exec_val = min(val, cap_left)
                overhead = val - exec_val
                if tid in remaining:
                    remaining[tid] = max(cap_left - exec_val, 0.0)
                rows.append({"task_id": tid, "site": site, "slot": slot,
                             "executed_mwh": exec_val,
                             "migration_overhead_mwh": overhead})
    return rows


def _da_task_schedule_rows(arm):
    """Day-ahead planned batch energy by task / site / slot (MWh)."""
    rows = []
    for tid, arr in (arm.get("da_task_energy") or {}).items():
        for site in range(arr.shape[0]):
            for slot in range(arr.shape[1]):
                val = float(arr[site, slot])
                if val <= 1e-12:
                    continue
                rows.append({"task_id": tid, "site": site, "slot": slot,
                             "planned_mwh": val})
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
                        help="JSON config overriding the defaults (v70_lcc_v4/configs/...json)")
    parser.add_argument("--stress", action="store_true", help="run the congested stress case")
    parser.add_argument("--out", default=None, help="output directory")
    parser.add_argument("--modes", default=None,
                        help="comma separated modes, e.g. M0_benchmark,M4_linked,M5_risk_aware "
                             "(legacy names benchmark/linked/no_line_feedback/no_carbon_budget/"
                             "fixed_task_same_objective are mapped automatically)")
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
                       run_benchmark_flag=not args.no_benchmark, run_id=run_id)
    print(json.dumps({"output_dir": result["output_dir"],
                      "report": result["report"],
                      "summary": result["summary"]},
                     ensure_ascii=False, indent=2, default=_json_default))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())





































