# -*- coding: utf-8 -*-
"""A/B/C scheduling-group layer for the design document.

The design document ("数据中心电—算—碳协同实验设计") compares three scheduling
groups under identical renewable input, task sample, branch limits, carbon
budget and final strict AC audit:

``A``  fixed-task group
    Batch tasks stay at their origin site and are flattened inside the
    ``[arrival, deadline]`` window; the day-ahead server-count MILP is generated
    from that fixed task plan.
``B``  flexible-task group with the server schedule locked
    Batch tasks may migrate across sites or be deferred inside their deadline;
    the day-ahead server-count plan of group A is reused site-by-site and
    slot-by-slot.  Comparing B with A isolates the value of task flexibility.
``C``  full-linkage group
    Same task rules as B; server schedule and tasks are optimised jointly.
    Comparing C with B isolates the effect of releasing the server schedule.

All groups keep the AC line feedback on, dispatch storage with the same device
parameters and terminal SOC, and share one carbon budget per day
``cap = (1 - budget_reduction) * E_ref`` with ``E_ref`` the executed emissions of
the fixed-task no-budget reference arm of the same day.
"""
from __future__ import annotations

import csv
import json
import math
import time
from pathlib import Path

import numpy as np

from .runner import run_arm

GROUP_LABELS = {
    "A": "A_fixed_task",
    "B": "B_flexible_locked_schedule",
    "C": "C_full_linkage",
}
GROUP_DESCRIPTION = {
    "A": "fixed site/slot batch tasks; day-ahead server-count MILP from that plan",
    "B": "flexible batch tasks (migration/deferral); group-A day-ahead server schedule reused",
    "C": "flexible batch tasks; server schedule and tasks optimised jointly",
}


# --------------------------------------------------------------------------- #
# scenario preparation
# --------------------------------------------------------------------------- #
def prepare_scenario(scenario, cfg=None):
    """Disable the heat-recovery lever and stamp the design-document metadata.

    The design document models four levers only (task flexibility, server
    scheduling, node carbon signal/carbon budget, AC line feedback).  The heat
    extension of the host package is therefore switched off explicitly instead
    of relying on a defaults chain.
    """
    for site in scenario.sites:
        heat = dict(site.get("heat", {}) or {})
        heat["enabled"] = False
        site["heat"] = heat
    scenario.metadata = dict(scenario.metadata)
    scenario.metadata["abc_design"] = "数据中心电—算—碳协同实验设计"
    scenario.metadata["heat_recovery"] = "disabled (not part of this design)"
    scenario.metadata["line_feedback_all_groups"] = True
    return scenario


def carbon_cap_from_reference(cfg, scenario, out_dir=None):
    """Run the fixed-task no-budget reference and return (E_ref, cap, result)."""
    t0 = time.time()
    ref = run_arm(cfg, scenario, "reference_fixed_task_no_budget", carbon_cap=None,
                  line_feedback=True, carbon_budget=False, fixed_tasks=True)
    runtime = time.time() - t0
    if ref.get("failed"):
        return float("nan"), float("nan"), ref, runtime
    eref = float(ref["metrics"]["emissions_t"])
    reduction = float(cfg["carbon"]["budget_reduction"])
    cap = eref * (1.0 - reduction)
    ref["_reference"] = {"E_ref_t": eref, "budget_reduction": reduction, "cap_t": cap}
    if out_dir is not None:
        write_arm_outputs(cfg, scenario, ref, Path(out_dir),
                          group="ref", extra={"_reference": ref["_reference"]})
    return eref, cap, ref, runtime


# --------------------------------------------------------------------------- #
# one arm of one group
# --------------------------------------------------------------------------- #
def run_group_arm(cfg, scenario, group, carbon_cap=None, capacity_override=None,
                  fixed_tasks=None):
    """Run one scheduling-group arm and return the full ``run_arm`` record."""
    if group == "A":
        fixed, override = True, None
    elif group == "B":
        fixed, override = False, capacity_override
        if override is None:
            raise ValueError("group B requires the group-A day-ahead schedule")
    elif group == "C":
        fixed, override = False, None
    elif group == "ref":
        fixed, override = True, None
    else:
        raise ValueError("unknown group %r" % (group,))
    if fixed_tasks is not None:
        fixed = bool(fixed_tasks)
    return run_arm(cfg, scenario, GROUP_LABELS.get(group, group),
                   carbon_cap=carbon_cap, line_feedback=True,
                   carbon_budget=carbon_cap is not None,
                   fixed_tasks=fixed, capacity_override=override)


# --------------------------------------------------------------------------- #
# result serialisation
# --------------------------------------------------------------------------- #
def _f(value, default=float("nan")):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _jsonable(obj):
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    if isinstance(obj, (np.floating, float)):
        value = float(obj)
        return value if math.isfinite(value) else None
    if isinstance(obj, (np.integer, int)):
        return int(obj)
    if isinstance(obj, np.ndarray):
        return _jsonable(obj.tolist())
    return obj


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_jsonable(payload), ensure_ascii=False, indent=2),
                    encoding="utf-8")


def write_csv(path, rows, columns=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8-sig")
        return
    if columns is None:
        columns = list(rows[0].keys())
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def slot_rows(cfg, scenario, arm):
    """Per-slot records: data-centre load, batch execution and staged curtailment."""
    rows = []
    site_names = [s["name"] for s in scenario.sites]
    for rec in arm["slots"]:
        batch_site = rec.get("batch_exec_by_site")
        row = {
            "slot": rec["slot"],
            "dc_load_mw": float(np.sum(rec["site_net"])),
            "interactive_mwh": float(np.sum(rec["interactive_mwh"])),
            "batch_exec_mwh": rec.get("batch_exec_mwh", 0.0),
            "batch_planned_slot_mwh": rec.get("batch_planned_slot_mwh", 0.0),
            "batch_deficit_mwh": rec.get("batch_deficit_mwh", 0.0),
            "batch_shed_mwh": rec.get("batch_shed_mwh", 0.0),
            "batch_plan_da_mwh": rec.get("batch_plan_da_mwh", 0.0),
            # staged curtailment: candidate -> after line feedback -> executed
            "curtail_candidate_mwh": rec.get("curtail_candidate_mwh", float("nan")),
            "curtail_feedback_mwh": rec.get("curtail_feedback_mwh", float("nan")),
            "curtail_exec_mwh": rec.get("curtail_exec_mwh", rec["curtail_mwh"]),
            "avail_mwh": rec.get("avail_mwh", 0.0),
            "emissions_t": rec["emissions_t"],
            "dc_carbon_t": rec["cef"]["dc_carbon_t_per_h"],
            "green_matching": rec["cef"]["green_matching"],
            "ac_max_loading_before": rec["ac_before"]["max_loading"],
            "ac_max_loading_after": rec["ac_after"]["max_loading"],
            "ac_violations_before": rec["ac_before"]["violation_count"],
            "ac_violations_after": rec["ac_after"]["violation_count"],
            "fallback": rec["fallback"] is not None,
            "grid_redispatch": bool(rec.get("grid_redispatch")),
            "strict_ac_steps": rec.get("strict_ac_steps", 0),
            "iterations": rec.get("iterations", 0),
        }
        for idx, name in enumerate(site_names):
            row["load_%s_mw" % name] = float(rec["site_net"][idx])
            row["batch_%s_mwh" % name] = (float(batch_site[idx])
                                          if batch_site is not None else float("nan"))
            row["servers_%s" % name] = float(rec["server_count"][idx])
        rows.append(row)
    return rows


def task_rows(scenario, arm):
    """Per-task execution records (planned vs executed, on-time flag)."""
    rows = []
    task_exec = arm["task_exec"]
    for task in scenario.tasks:
        arr = task_exec.get(task.task_id)
        executed = float(arr.sum()) if arr is not None else 0.0
        rows.append({
            "task_id": task.task_id,
            "origin_site": scenario.sites[task.origin_site]["name"],
            "arrival": int(task.arrival),
            "deadline": int(task.deadline),
            "energy_mwh": float(task.energy_mwh),
            "data_gb": float(task.data_gb),
            "migratable": bool(task.migratable),
            "executed_mwh": executed,
            "completion": executed / task.energy_mwh if task.energy_mwh else 0.0,
            "on_time": bool(executed >= task.energy_mwh - 1e-6),
            "sites_used": ";".join(str(i) for i in np.where(arr.sum(axis=1) > 1e-9)[0])
                          if arr is not None else "",
            "first_slot": int(np.argmax(arr.sum(axis=0) > 1e-9))
                          if arr is not None and arr.sum() > 1e-9 else -1,
            "migrated": bool(arr is not None and arr.sum() > 1e-9
                             and arr[task.origin_site].sum() < executed - 1e-6),
        })
    return rows


def write_arm_outputs(cfg, scenario, arm, out_dir, group="", extra=None):
    """Persist one arm (metrics, hourly records, tasks, day-ahead plan)."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "group": group,
        "group_label": GROUP_LABELS.get(group, group),
        "arm": arm.get("name"),
        "failed": bool(arm.get("failed")),
        "scenario": scenario.metadata.get("date_utc8", scenario.name),
        "data_source": scenario.metadata.get("data_source"),
        "metrics": arm.get("metrics") or {},
        "runtime_s": arm.get("runtime_s"),
        "flags": arm.get("flags") or {},
        "cap_t": arm.get("cap"),
    }
    if extra:
        payload.update(extra)
    write_json(out_dir / "metrics.json", payload)
    if arm.get("failed"):
        return payload
    write_csv(out_dir / "slots.csv", slot_rows(cfg, scenario, arm))
    write_csv(out_dir / "tasks.csv", task_rows(scenario, arm))
    da = arm.get("da") or {}
    if da:
        capacity = np.asarray(da.get("capacity"), dtype=float)
        write_csv(out_dir / "da_capacity.csv", [
            {"slot": t, **{scenario.sites[s]["name"]: float(capacity[s, t])
                           for s in range(capacity.shape[0])}}
            for t in range(capacity.shape[1])
        ])
        write_json(out_dir / "da_plan.json", {
            "status": da.get("status"),
            "objective": da.get("objective"),
            "batch_by_slot": da.get("batch_by_slot"),
            "curtailment_mwh": float(np.sum(da.get("curtail", []))),
            "emissions_t": float(np.sum(da.get("emissions", []))),
            "server_count_total": float(np.sum(capacity)),
        })
    return payload


# --------------------------------------------------------------------------- #
# one day, all groups
# --------------------------------------------------------------------------- #
def run_day(cfg, scenario, out_dir, groups=("A", "B", "C"), energy_scale=1.0,
            tag=None):
    """Run the reference plus the requested groups for one day and persist them.

    Returns a dict with the reference metrics, the per-group metrics and the
    group-A day-ahead server schedule (n_sites x slots) that group B reuses.
    """
    out_dir = Path(out_dir)
    day = tag or scenario.metadata.get("date_utc8", scenario.name)
    record = {"day": day, "groups": {}, "failed": {}}
    eref, cap, ref, ref_runtime = carbon_cap_from_reference(
        cfg, scenario, out_dir=out_dir / "reference")
    record["reference"] = {
        "E_ref_t": eref, "cap_t": cap,
        "emissions_t": (ref.get("metrics") or {}).get("emissions_t"),
        "curtailment_mwh": (ref.get("metrics") or {}).get("curtailment_mwh"),
        "failed": bool(ref.get("failed")),
        "runtime_s": ref_runtime,
    }
    if ref.get("failed"):
        record["failed"]["reference"] = ref.get("reason", "reference infeasible")
        write_json(out_dir / "day_summary.json", record)
        return record
    cap_arg = cap
    capacity_a = None
    for group in groups:
        t0 = time.time()
        try:
            if group == "B" and capacity_a is None:
                raise RuntimeError("group A did not produce a day-ahead schedule")
            arm = run_group_arm(cfg, scenario, group, carbon_cap=cap_arg,
                                capacity_override=capacity_a)
        except Exception as exc:          # keep the batch running
            record["failed"][group] = repr(exc)
            record["groups"][group] = {"failed": True, "error": repr(exc)}
            write_json(out_dir / GROUP_LABELS[group] / "metrics.json",
                       {"group": group, "failed": True, "error": repr(exc)})
            continue
        runtime = time.time() - t0
        if arm.get("failed"):
            record["failed"][group] = arm.get("reason", "arm infeasible")
            record["groups"][group] = {"failed": True, "error": arm.get("reason")}
            write_json(out_dir / GROUP_LABELS[group] / "metrics.json",
                       {"group": group, "failed": True,
                        "error": arm.get("reason")})
            continue
        metrics = arm.get("metrics") or {}
        write_arm_outputs(cfg, scenario, arm, out_dir / GROUP_LABELS[group],
                          group=group, extra={
                              "cap_t": cap_arg, "E_ref_t": eref,
                              "energy_scale": energy_scale,
                              "group_description": GROUP_DESCRIPTION[group],
                          })
        record["groups"][group] = {
            "failed": False,
            "runtime_s": runtime,
            "label": GROUP_LABELS[group],
            "curtailment_mwh": metrics.get("curtailment_mwh"),
            "curtailment_candidate_mwh": metrics.get("curtailment_candidate_mwh"),
            "curtailment_feedback_mwh": metrics.get("curtailment_feedback_mwh"),
            "emissions_t": metrics.get("emissions_t"),
            "batch_completion_rate": metrics.get("batch_completion_rate"),
            "tasks_on_time_rate": metrics.get("tasks_on_time_rate"),
            "ac_feasible": metrics.get("ac_feasible"),
            "ac_final_insecure_slots": metrics.get("ac_final_insecure_slots"),
            "fallback_count": metrics.get("fallback_count"),
            "carbon_cap_status": metrics.get("carbon_cap_status"),
            "carbon_budget_overrun_t": metrics.get("carbon_budget_overrun_t"),
            "total_cost_cny": metrics.get("total_cost_cny"),
            "servers_total": float(np.sum(np.asarray(arm["da"]["capacity"]))),
        }
        if group == "A":
            capacity_a = np.asarray(arm["da"]["capacity"], dtype=float)
            record["capacity_a"] = capacity_a.tolist()
    write_json(out_dir / "day_summary.json", record)
    return record
