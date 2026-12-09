# -*- coding: utf-8 -*-
"""AC power-flow audit and line-feedback generation for the v70 LCC model.

Workflow
--------
1. ``ac_audit`` solves the full non-linear AC power flow for one slot with the
   dispatch and data-centre load of that slot, then reports voltage-limit and
   branch-loading violations.
2. ``ac_sensitivities`` perturbs each data-centre load and each renewable plant
   to obtain numerical sensitivities of branch loadings and bus voltages.
3. ``required_reductions`` solves a small linear program that finds the minimum
   aggregated load reduction (and, if needed, renewable curtailment) that clears
   the violations.  The resulting upper bounds are fed back into the joint MILP
   (``SolveInputs.site_load_upper`` / ``ren_upper``), and violated branches are
   additionally derated in the DC constraints.
4. ``security_fallback`` is the common last-resort rule used by every arm: if a
   schedule still violates AC limits after the feedback iterations, it reduces
   site load (battery charging first, then ice charging, then batch execution,
   then interactive load) until the AC solution is secure.  The same rule is
   applied to the no-feedback arm, so the comparison isolates the value of
   *proactive* re-scheduling rather than different feasibility rules.
"""
from __future__ import annotations

import numpy as np

from .network14 import Network
from .scenario import Scenario


def _prepare_loads(scenario: Scenario, slot: int, site_net_mw, ren_mw):
    net = scenario.net
    pd = scenario.base_load_mw[slot].copy()
    qd = scenario.base_q_mvar[slot].copy()
    q_factor = 0.10
    for s, bus in enumerate([int(x["bus"]) for x in scenario.sites]):
        pd[net.idx[bus]] += float(site_net_mw[s])
        qd[net.idx[bus]] += q_factor * max(float(site_net_mw[s]), 0.0)
    for r, ren in enumerate(scenario.renewables):
        pd[net.idx[int(ren.bus)]] -= float(ren_mw[r])
    return pd, qd


def ac_audit(cfg: dict, scenario: Scenario, slot: int, pg, ren_mw, site_net_mw,
             vset=None, violation_tol=None):
    """Solve one AC power flow and return security metrics.

    ``vset`` optionally overrides the generator voltage set-points (used as a
    grid-side emergency lever when a voltage violation is not caused by load).
    ``violation_tol`` optionally overrides the feedback tolerance; the execution
    fallback passes 0.0 so that it targets the strict final acceptance criterion.
    """
    net = scenario.net
    pd, qd = _prepare_loads(scenario, slot, site_net_mw, ren_mw)
    res = net.ac_power_flow(np.asarray(pg, float), pd=pd, qd=qd, vset=vset,
                            tol=float(cfg["ac_feedback"]["pf_tol"]),
                            max_iter=int(cfg["ac_feedback"]["pf_max_iter"]))
    tol = (float(cfg["ac_feedback"]["violation_tolerance"]) if violation_tol is None
           else float(violation_tol))
    loading = res["branch_loading"]
    branch_over = loading - 1.0
    v_lo = net.vmin - res["vm"]
    v_hi = res["vm"] - net.vmax
    buses_bad = np.where((v_lo > tol) | (v_hi > tol))[0]
    branches_bad = np.where(branch_over > tol)[0]
    return {
        "converged": bool(res["converged"]),
        "iterations": int(res["iterations"]),
        "slot": int(slot),
        "vm": res["vm"],
        "va_deg": res["va_deg"],
        "loading": loading,
        "branch_over": branch_over,
        "v_lo": v_lo,
        "v_hi": v_hi,
        "buses_bad": buses_bad,
        "branches_bad": branches_bad,
        "max_loading": float(loading.max()),
        "max_loading_branch": int(np.argmax(loading)) + 1,
        "min_vm": float(res["vm"].min()),
        "min_vm_bus": int(np.argmin(res["vm"])) + 1,
        "max_vm": float(res["vm"].max()),
        "max_vm_bus": int(np.argmax(res["vm"])) + 1,
        "total_loss_mw": float(res["total_loss_mw"]),
        "pg": res["pg"],
        "qg": res["qg"],
        "branch_p_from_mw": res["branch_p_from_mw"],
        "branch_loss_mw": res["branch_loss_mw"],
        "branch_s_from_mva": res["branch_s_from_mva"],
        "branch_s_to_mva": res["branch_s_to_mva"],
        "has_violation": bool((not res["converged"]) or len(buses_bad) or len(branches_bad)),
        "violation_count": int(len(buses_bad) + len(branches_bad)),
        "ac_result": res,
    }


def ac_sensitivities(cfg: dict, scenario: Scenario, slot: int, pg, ren_mw,
                     site_net_mw, violation_tol=None):
    """Numerical sensitivities of branch loading / bus voltage to site load."""
    base = ac_audit(cfg, scenario, slot, pg, ren_mw, site_net_mw,
                    violation_tol=violation_tol)
    net = scenario.net
    nsites = scenario.n_sites
    delta_p = float(cfg["ac_feedback"]["sensitivity_perturbation"])
    dload = np.zeros((net.nbranch, nsites))
    dvm = np.zeros((net.nbus, nsites))
    pert_base = np.asarray(site_net_mw, float)
    for s in range(nsites):
        step = max(delta_p * pert_base[s], 1.0)
        pert = pert_base.copy()
        pert[s] += step
        res = ac_audit(cfg, scenario, slot, pg, ren_mw, pert)
        dload[:, s] = (res["loading"] - base["loading"]) / step
        dvm[:, s] = (res["vm"] - base["vm"]) / step
    # renewable sensitivities (used for over-voltage / congestion relief)
    dvm_ren = np.zeros((net.nbus, len(scenario.renewables)))
    dload_ren = np.zeros((net.nbranch, len(scenario.renewables)))
    for r, ren in enumerate(scenario.renewables):
        step = max(delta_p * float(ren_mw[r]), 1.0)
        pert = np.asarray(ren_mw, float).copy()
        pert[r] = max(pert[r] - step, 0.0)
        res = ac_audit(cfg, scenario, slot, pg, pert, pert_base)
        dvm_ren[:, r] = (res["vm"] - base["vm"]) / (-step)
        dload_ren[:, r] = (res["loading"] - base["loading"]) / (-step)
    return {"base": base, "dload": dload, "dvm": dvm,
            "dvm_ren": dvm_ren, "dload_ren": dload_ren}


def required_reductions(cfg: dict, scenario: Scenario, slot: int, pg, ren_mw,
                        site_net_mw, load_weight: float = 1.0,
                        ren_weight: float = 20.0, violation_tol=None):
    """Find minimum site-load reductions (and renewable curtailment) to clear AC violations.

    Returns dict with ``load_reduction`` (n_sites,), ``new_upper``
    {(site, slot): MW}, ``ren_upper`` {(ren_index, slot): MW},
    ``residual_violation`` and the sensitivity audit.
    """
    from scipy.optimize import linprog

    net = scenario.net
    nsites = scenario.n_sites
    nren = len(scenario.renewables)
    margin_l = float(cfg["ac_feedback"]["loading_margin"])
    margin_v = float(cfg["ac_feedback"]["voltage_margin"])
    site_net_mw = np.asarray(site_net_mw, float)
    ren_mw = np.asarray(ren_mw, float)
    sens = ac_sensitivities(cfg, scenario, slot, pg, ren_mw, site_net_mw,
                            violation_tol=violation_tol)
    audit = sens["base"]
    dload = sens["dload"]
    dload_ren = sens["dload_ren"]
    dvm = sens["dvm"]
    dvm_ren = sens["dvm_ren"]

    # constraint rows: coefficients on [load reduction dL_s >= 0,
    # renewable curtailment dRen_r >= 0]
    n_load = nsites
    n_ren = nren
    n_var = n_load + n_ren
    rows = []
    rhs = []
    for l in audit["branches_bad"]:
        # target loading = 1.0 - margin_l, so the required reduction is
        # loading - (1.0 - margin_l); the margin sign matters: a marginal
        # overload of 0.2% still needs a small positive reduction.
        over = float(audit["loading"][l]) - 1.0 + margin_l
        if over <= 0:
            continue
        coeff = np.zeros(n_var)
        coeff[:n_load] = np.maximum(dload[l], 0.0)
        coeff[n_load:] = np.maximum(dload_ren[l], 0.0)
        if coeff.sum() <= 1e-9:
            continue
        rows.append(-coeff)
        rhs.append(-over)
    for b in audit["buses_bad"]:
        if audit["v_lo"][b] > 0:
            need = float(audit["v_lo"][b]) + margin_v
            coeff = np.zeros(n_var)
            coeff[:n_load] = np.maximum(-dvm[b], 0.0)
            coeff[n_load:] = np.maximum(-dvm_ren[b], 0.0)
        else:
            need = float(audit["v_hi"][b]) + margin_v
            coeff = np.zeros(n_var)
            coeff[:n_load] = np.maximum(dvm[b], 0.0)
            coeff[n_load:] = np.maximum(dvm_ren[b], 0.0)
        if coeff.sum() > 1e-9:
            rows.append(-coeff)
            rhs.append(-need)

    load_reduction = np.zeros(nsites)
    ren_reduction = np.zeros(nren)
    residual = float(audit["violation_count"])
    if rows:
        n_slack = len(rows)
        # feedback prefers capping data-centre load (= task shifting) over
        # curtailing renewables; the emergency fallback passes the reversed
        # weights so that clean-energy curtailment is preferred over load loss.
        c = np.concatenate([np.full(n_load, float(load_weight)),
                            np.full(n_ren, float(ren_weight)),
                            np.full(n_slack, 1e6)])
        a_ub = np.zeros((len(rows), n_var + n_slack))
        for i, row in enumerate(rows):
            a_ub[i, :n_var] = row
            a_ub[i, n_var + i] = -1.0
        b_ub = np.array(rhs, dtype=float)
        bounds = [(0.0, float(max(site_net_mw[s], 0.0))) for s in range(nsites)]
        bounds += [(0.0, float(max(ren_mw[r], 0.0))) for r in range(n_ren)]
        bounds += [(0.0, None)] * n_slack
        sol = linprog(c, A_ub=a_ub, b_ub=b_ub, bounds=bounds, method="highs")
        if sol.success:
            load_reduction = np.maximum(sol.x[:n_load], 0.0)
            ren_reduction = np.maximum(sol.x[n_load:n_var], 0.0)
            residual = float(sol.x[n_var:].sum())
    new_upper = {}
    for s in range(nsites):
        if load_reduction[s] > 1e-6:
            new_upper[(s, int(slot))] = float(max(site_net_mw[s] - load_reduction[s], 0.0))
    ren_upper = {}
    for r in range(n_ren):
        if ren_reduction[r] > 1e-6:
            ren_upper[(r, int(slot))] = float(max(ren_mw[r] - ren_reduction[r], 0.0))
    return {
        "audit": audit,
        "dload": dload,
        "dvm": dvm,
        "dvm_ren": dvm_ren,
        "load_reduction": load_reduction,
        "ren_reduction": ren_reduction,
        "new_upper": new_upper,
        "ren_upper": ren_upper,
        "residual_violation": residual,
    }


def feedback_from_audits(cfg: dict, scenario: Scenario, audits, dispatch_by_slot):
    """Build feedback constraints (load / renewable upper bounds and derating)."""
    site_upper = {}
    ren_upper = {}
    derated = []
    rows = []
    for audit in audits:
        if not audit["has_violation"]:
            continue
        slot = audit["slot"]
        pg = dispatch_by_slot[slot]["pg"]
        ren = dispatch_by_slot[slot]["ren"]
        site_net = dispatch_by_slot[slot]["site_net"]
        red = required_reductions(cfg, scenario, slot, pg, ren, site_net,
                                   load_weight=1.0, ren_weight=50.0)
        site_upper.update(red["new_upper"])
        ren_upper.update(red["ren_upper"])
        for l in audit["branches_bad"]:
            derated.append((int(l), int(slot)))
        rows.append({"slot": slot, "before_max_loading": audit["max_loading"],
                     "before_min_vm": audit["min_vm"], "before_max_vm": audit["max_vm"],
                     "violations": audit["violation_count"],
                     "load_reduction": red["load_reduction"],
                     "residual": red["residual_violation"]})
    return {"site_upper": site_upper, "ren_upper": ren_upper,
            "derated": derated, "rows": rows}


def strict_secure(cfg: dict, scenario: Scenario, audit) -> bool:
    """Zero-tolerance AC acceptance (the final per-slot delivered criterion)."""
    net = scenario.net
    return bool(audit["converged"]
                and float(audit["max_loading"]) <= 1.0 + 1e-9
                and float(audit["min_vm"]) >= float(net.vmin.min()) - 1e-9
                and float(audit["max_vm"]) <= float(net.vmax.max()) + 1e-9)


def security_fallback(cfg: dict, scenario: Scenario, slot: int, pg, ren_mw,
                      site_net_mw, batt_ch=None, ice_ch=None,
                      batch_energy_by_task=None, interactive_mw=None,
                      max_steps: int = 12):
    """Common emergency rule: shed flexible load / curtail renewables until secure.

    Levers are applied in a fixed order: battery charging, ice charging, batch
    execution (backlog), interactive load, and finally renewable curtailment
    (only when load-side levers cannot clear the violation).  The same rule is
    used by every arm so that the ablation isolates proactive re-scheduling.

    Returns adjusted arrays, including the executed renewable output, and a
    record of shed energy.
    """
    net = scenario.net
    site_net = np.asarray(site_net_mw, float).copy()
    ren = np.asarray(ren_mw, float).copy()
    batt_ch = np.zeros(scenario.n_sites) if batt_ch is None else np.asarray(batt_ch, float).copy()
    ice_ch = np.zeros(scenario.n_sites) if ice_ch is None else np.asarray(ice_ch, float).copy()
    batch = {} if batch_energy_by_task is None else dict(batch_energy_by_task)
    shed_batt = np.zeros(scenario.n_sites)
    shed_ice = np.zeros(scenario.n_sites)
    shed_batch = {}
    shed_interactive = np.zeros(scenario.n_sites)
    shed_ren = np.zeros(len(ren))
    steps = 0
    vset_cap = None
    audit = ac_audit(cfg, scenario, slot, pg, ren, site_net, violation_tol=0.0)
    # grid-side emergency first: adjust generator voltage set-points (this also
    # relieves reactive-power-driven branch loading) before shedding any load
    if not strict_secure(cfg, scenario, audit):
        for cap in (1.02, 1.01, 1.00, 0.99, 0.98, 1.04, 1.05):
            vset_try = (np.minimum(net.vset, cap) if cap <= 1.03
                        else np.maximum(net.vset, cap))
            audit_try = ac_audit(cfg, scenario, slot, pg, ren, site_net,
                                 vset=vset_try, violation_tol=0.0)
            if strict_secure(cfg, scenario, audit_try):
                audit = audit_try
                vset_cap = cap
                break
    while (not strict_secure(cfg, scenario, audit)) and steps < max_steps:
        if vset_cap is not None:
            break
        steps += 1
        red = required_reductions(cfg, scenario, slot, audit["pg"], ren, site_net,
                                   load_weight=1.0, ren_weight=10.0,
                                   violation_tol=0.0)
        ren_cut = np.asarray(red.get("ren_reduction", np.zeros(len(ren))), float)
        if ren_cut.sum() > 1e-9:
            ren_cut = np.minimum(ren_cut, ren)
            ren -= ren_cut
            shed_ren += ren_cut
        need = red["load_reduction"].copy()
        if need.sum() <= 1e-9 and ren_cut.sum() <= 1e-9:
            # no sensitivity-based lever: curtail renewables in 10% steps, then stop
            if ren.sum() > 1e-6:
                cut = np.maximum(ren * 0.10, 0.0)
                ren -= cut
                shed_ren += cut
                audit = ac_audit(cfg, scenario, slot, audit["pg"], ren, site_net,
                                 violation_tol=0.0)
                continue
            break
        for s in range(scenario.n_sites):
            if need[s] <= 1e-9:
                continue
            cut = min(batt_ch[s], need[s])
            batt_ch[s] -= cut
            site_net[s] -= cut
            shed_batt[s] += cut
            need[s] -= cut
            if need[s] <= 1e-9:
                continue
            cut = min(ice_ch[s], need[s])
            ice_ch[s] -= cut
            site_net[s] -= cut
            shed_ice[s] += cut
            need[s] -= cut
            if need[s] <= 1e-9:
                continue
            # batch energy executed at this site/slot (MWh -> MW)
            site_tasks = [(tid, e) for tid, (site_id, e) in batch.items() if site_id == s]
            total_e = sum(e for _, e in site_tasks)
            if total_e > 1e-9:
                cut_mw = min(total_e / scenario.dt, need[s])
                frac = cut_mw * scenario.dt / total_e
                for tid, e in site_tasks:
                    shed = e * frac
                    batch[tid] = (s, e - shed)
                    shed_batch[tid] = shed_batch.get(tid, 0.0) + shed
                site_net[s] -= cut_mw
                need[s] -= cut_mw
            if need[s] <= 1e-9:
                continue
            if interactive_mw is not None:
                cut = min(float(interactive_mw[s]), need[s])
                site_net[s] -= cut
                shed_interactive[s] += cut
                need[s] -= cut
        site_net = np.maximum(site_net, 0.0)
        audit = ac_audit(cfg, scenario, slot, audit["pg"], ren, site_net,
                         violation_tol=0.0)
    record = {
        "slot": int(slot),
        "steps": int(steps),
        "shed_battery_mwh": float(shed_batt.sum() * scenario.dt),
        "shed_ice_mwh": float(shed_ice.sum() * scenario.dt),
        "shed_batch_mwh": float(sum(shed_batch.values())),
        "shed_interactive_mwh": float(shed_interactive.sum() * scenario.dt),
        "shed_renewable_mwh": float(shed_ren.sum() * scenario.dt),
        "shed_batch_by_task": shed_batch,
        "final_audit": audit,
        "vset_cap": vset_cap,
        "site_net": site_net,
        "ren": ren,
        "batt_ch": batt_ch,
        "ice_ch": ice_ch,
        "batch_energy_by_task": batch,
        "interactive_mw": (None if interactive_mw is None
                           else np.maximum(np.asarray(interactive_mw, float) - shed_interactive, 0.0)),
    }
    return record





