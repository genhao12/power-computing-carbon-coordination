# -*- coding: utf-8 -*-
"""Acceptance checks for a v70_lcc_v4 result directory.

The checker re-derives delivered quantities from the persisted per-slot /
per-task tables and compares them with ``metrics.json`` / ``summary.csv``:

* every arm and the fixed-load benchmark must pass the strict final AC check;
* executed emissions must equal the sum of per-slot executed emissions
  (which use the final AC power-flow generation, external purchase = 0);
* the carbon-budget overrun must equal max(0, executed emissions - cap);
* task completion / SLA status must match the per-task table;
* the output inventory and version fields must be consistent.

Usage:
    python -m v70_lcc_v4.acceptance results/v70_lcc_v4/base_v2 [...]
Exit code 0 only if all checks pass.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import numpy as np

PKG = "v70_lcc_v4"
TOL = 1e-4


def _read_csv(path):
    path = Path(path)
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _f(row, key, default=None):
    value = row.get(key)
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _metric(metrics, key, default=None):
    value = metrics.get(key)
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _check(cond, name, detail, errors, warnings=None):
    if cond:
        return True
    errors.append("%s: %s" % (name, detail))
    return False


def _arm_dir(out, name):
    return out / name


def check_arm(out, name, errors, warnings):
    arm_dir = _arm_dir(out, name)
    metrics_path = arm_dir / "metrics.json"
    slots_path = arm_dir / "slots.csv"
    tasks_path = arm_dir / "tasks.csv"
    ac_path = arm_dir / "ac_checks.csv"
    if not metrics_path.exists():
        errors.append("%s: metrics.json missing" % name)
        return None
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    slots = _read_csv(slots_path)
    tasks = _read_csv(tasks_path)
    acs = _read_csv(ac_path)
    _check(metrics.get("package_version") == PKG, name,
           "package_version=%r (expected %r)" % (metrics.get("package_version"), PKG), errors)
    # ---- per-slot re-aggregation
    curt = sum(_f(r, "curtail_mwh", 0.0) for r in slots)
    emis = sum(_f(r, "emissions_t", 0.0) for r in slots)
    gen = sum(_f(r, "gen_cost_cny", 0.0) for r in slots)
    srv = sum(_f(r, "server_cost_cny", 0.0) for r in slots)
    sto = sum(_f(r, "storage_cost_cny", 0.0) for r in slots)
    _check(abs(curt - _metric(metrics, "curtailment_mwh", 0.0)) <= TOL, name,
           "sum(slots.curtail)=%.6f != metrics.curtailment_mwh=%.6f"
           % (curt, _metric(metrics, "curtailment_mwh", 0.0)), errors)
    _check(abs(emis - _metric(metrics, "emissions_t", 0.0)) <= TOL, name,
           "sum(slots.emissions)=%.6f != metrics.emissions_t=%.6f"
           % (emis, _metric(metrics, "emissions_t", 0.0)), errors)
    total = _metric(metrics, "total_cost_cny", 0.0)
    mig = _metric(metrics, "migration_cost_cny", 0.0)
    _check(abs(gen + srv + sto + mig - total) <= 1e-3, name,
           "sum(slots cost)=%.3f != total_cost_cny=%.3f" % (gen + srv + sto + mig, total), errors)
    sla = _metric(metrics, "sla_penalty_cny", 0.0)
    incl = _metric(metrics, "total_cost_incl_sla_cny", None)
    if incl is not None:
        _check(abs(incl - (total + sla)) <= 1e-3, name,
               "total_cost_incl_sla_cny=%.3f != total_cost_cny+sla=%.3f"
               % (incl, total + sla), errors)
    _check(abs(_metric(metrics, "executed_emissions_t", emis) - emis) <= TOL, name,
           "executed_emissions_t differs from per-slot executed emissions", errors)
    # ---- AC final
    after_bad = 0
    for row in acs:
        loading = _f(row, "after_max_loading")
        vmin = _f(row, "after_min_vm")
        vmax = _f(row, "after_max_vm")
        if loading is None or vmin is None or vmax is None:
            after_bad += 1
            continue
        if loading > 1.0 + 1e-9 or vmin < 0.94 - 1e-9 or vmax > 1.06 + 1e-9:
            after_bad += 1
    _check(after_bad == 0, name,
           "%d slot(s) fail the strict final AC check" % after_bad, errors)
    _check(bool(metrics.get("ac_feasible")) == (after_bad == 0), name,
           "metrics.ac_feasible inconsistent with ac_checks.csv", errors)
    _check(abs(_metric(metrics, "ac_final_insecure_slots", after_bad) - after_bad) <= 0, name,
           "ac_final_insecure_slots=%r != re-derived %d"
           % (metrics.get("ac_final_insecure_slots"), after_bad), errors)
    # ---- carbon budget
    cap = metrics.get("carbon_cap_t")
    if cap is not None:
        cap = float(cap)
        over = max(0.0, emis - cap)
        _check(abs(_metric(metrics, "carbon_budget_overrun_t", 0.0) - over) <= 1e-3, name,
               "overrun mismatch: metrics=%r re-derived=%.3f"
               % (metrics.get("carbon_budget_overrun_t"), over), errors)
        expected_status = "within" if over <= _metric(metrics, "carbon_tolerance_t", 1e-6) else "over"
        _check(metrics.get("carbon_cap_status") == expected_status, name,
               "carbon_cap_status=%r expected %r"
               % (metrics.get("carbon_cap_status"), expected_status), errors)
    else:
        _check(metrics.get("carbon_cap_status") == "not_applicable", name,
               "cap=None but carbon_cap_status=%r" % metrics.get("carbon_cap_status"), errors)
    # ---- task completion / SLA
    planned = sum(_f(r, "energy_mwh", 0.0) for r in tasks)
    # migrated tasks carry data-transfer overhead, so executed energy may
    # exceed planned; count delivered energy capped at the task plan.
    executed = sum(min(_f(r, "executed_mwh", 0.0), _f(r, "energy_mwh", 0.0))
                   for r in tasks)
    completion = min(executed / planned, 1.0) if planned > 1e-9 else 1.0
    _check(abs(completion - _metric(metrics, "batch_completion_rate", 0.0)) <= 1e-3, name,
           "batch_completion_rate mismatch: tasks=%.6f metrics=%.6f"
           % (completion, _metric(metrics, "batch_completion_rate", 0.0)), errors)
    _check(abs((planned - executed) - _metric(metrics, "batch_dropped_mwh", 0.0)) <= 1e-2, name,
           "batch_dropped_mwh mismatch (tasks %.3f vs metrics %.3f)"
           % (planned - executed, _metric(metrics, "batch_dropped_mwh", 0.0)), errors)
    expected_sla = (abs(planned - executed) <= 1e-6
                    and _metric(metrics, "batch_dropped_mwh", 0.0) <= 1e-6
                    and _metric(metrics, "interactive_shed_mwh", 0.0) <= 1e-6)
    _check(bool(metrics.get("sla_met")) == expected_sla, name,
           "sla_met inconsistent with task table", errors)
    schedule_path = arm_dir / "task_schedule.csv"
    if schedule_path.exists():
        sched = _read_csv(schedule_path)
        sched_sum = sum(_f(r, "executed_mwh", 0.0) for r in sched)
        _check(abs(sched_sum - _metric(metrics, "batch_executed_mwh", 0.0)) <= 1e-3, name,
               "sum(task_schedule.executed_mwh)=%.3f != metrics.batch_executed_mwh=%.3f"
               % (sched_sum, _metric(metrics, "batch_executed_mwh", 0.0)), errors)
    # ---- SOC
    for key in ("batt_soc_end_init", "batt_soc_end_final", "ice_soc_end_init", "ice_soc_end_final"):
        if metrics.get(key) is None:
            warnings.append("%s: %s missing" % (name, key))
    return metrics


def check_benchmark(out, errors, warnings):
    metrics_path = out / "benchmark" / "metrics.json"
    slots_path = out / "benchmark" / "slots.csv"
    tasks_path = out / "benchmark" / "tasks.csv"
    ac_path = out / "benchmark" / "ac_checks.csv"
    if not metrics_path.exists():
        errors.append("benchmark: metrics.json missing")
        return None
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    slots = _read_csv(slots_path)
    tasks = _read_csv(tasks_path)
    acs = _read_csv(ac_path)
    _check(metrics.get("package_version") == PKG, "benchmark",
           "package_version=%r (expected %r)" % (metrics.get("package_version"), PKG), errors)
    curt = sum(_f(r, "curtail_mwh", 0.0) for r in slots)
    emis = sum(_f(r, "emissions_t", 0.0) for r in slots)
    cost = sum(_f(r, "total_cost_cny", 0.0) for r in slots)
    _check(abs(curt - _metric(metrics, "curtailment_mwh", 0.0)) <= TOL, "benchmark",
           "sum(slots.curtail)=%.6f != metrics.curtailment_mwh=%.6f"
           % (curt, _metric(metrics, "curtailment_mwh", 0.0)), errors)
    _check(abs(emis - _metric(metrics, "emissions_t", 0.0)) <= TOL, "benchmark",
           "sum(slots.emissions) mismatch", errors)
    _check(abs(cost - _metric(metrics, "total_cost_cny", 0.0)) <= 1e-3, "benchmark",
           "sum(slots.total_cost)=%.3f != metrics.total_cost_cny=%.3f"
           % (cost, _metric(metrics, "total_cost_cny", 0.0)), errors)
    bsla = _metric(metrics, "sla_penalty_cny", 0.0)
    bincl = _metric(metrics, "total_cost_incl_sla_cny", None)
    if bincl is not None:
        _check(abs(bincl - (cost + bsla)) <= 1e-3, "benchmark",
               "total_cost_incl_sla_cny mismatch", errors)
    planned = sum(_f(r, "planned_mwh", 0.0) for r in tasks)
    served = sum(_f(r, "served_mwh", 0.0) for r in tasks)
    _check(abs(min(served / planned, 1.0) - _metric(metrics, "batch_completion_rate", 0.0)) <= 1e-3,
           "benchmark", "batch completion mismatch", errors)
    bad = 0
    for row in acs:
        loading = _f(row, "after_max_loading")
        vmin = _f(row, "after_min_vm")
        vmax = _f(row, "after_max_vm")
        if loading is None or vmin is None or vmax is None:
            bad += 1
        elif loading > 1.0 + 1e-9 or vmin < 0.94 - 1e-9 or vmax > 1.06 + 1e-9:
            bad += 1
    _check(bad == 0, "benchmark", "%d slot(s) fail the strict final AC check" % bad, errors)
    _check(bool(metrics.get("ac_feasible")) == (bad == 0), "benchmark",
           "metrics.ac_feasible inconsistent with ac_checks.csv", errors)
    infeasible = _read_csv(out / "benchmark" / "infeasible_slots.csv")
    _check(len(infeasible) == int(metrics.get("infeasible_slots", 0) or 0), "benchmark",
           "infeasible_slots.csv rows != metrics.infeasible_slots", errors)
    return metrics


def verify(out_dir):
    out = Path(out_dir)
    report = {"output_dir": str(out), "package_version": PKG,
              "checks": {}, "errors": [], "warnings": []}
    errors, warnings = report["errors"], report["warnings"]
    manifest_path = out / "manifest.json"
    if not manifest_path.exists():
        errors.append("manifest.json missing")
    else:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        report["run_id"] = manifest.get("run_id")
        report["seed"] = manifest.get("seed")
        _check(manifest.get("package_version") == PKG, "manifest",
               "package_version=%r (expected %r)"
               % (manifest.get("package_version"), PKG), errors)
        _check(manifest.get("status") == "completed", "manifest",
               "status=%r" % manifest.get("status"), errors)
        cfg_path = Path(manifest.get("config_path", ""))
        _check(bool(manifest.get("config_path")), "manifest", "config_path empty", errors)
        _check(_metric(manifest, "seed", -1) == 20261207, "manifest",
               "seed=%r" % manifest.get("seed"), errors)
        for rel in ("summary.csv", "constraint_status.csv", "report.md",
                    "logs/run.log", "logs/gurobi.log", "config_used.json"):
            _check((out / rel).exists(), "manifest", "missing output %s" % rel, errors)
        cfg_path = out / "config_used.json"
        if cfg_path.exists():
            cfg_used = json.loads(cfg_path.read_text(encoding="utf-8"))
            _check(cfg_used.get("package_version") == PKG, "config_used",
                   "package_version=%r (expected %r)"
                   % (cfg_used.get("package_version"), PKG), errors)
            _check(cfg_used.get("seed") == manifest.get("seed"), "config_used",
                   "seed differs from manifest", errors)
        report["benchmark"] = check_benchmark(out, errors, warnings)
        reports = []
        for arm in ("linked", "no_carbon_budget", "no_line_feedback"):
            reports.append(check_arm(out, arm, errors, warnings))
        report["arms"] = {name: m for name, m in
                          zip(("linked", "no_carbon_budget", "no_line_feedback"), reports)
                          if m is not None}
        status = _read_csv(out / "constraint_status.csv")
        _check(len(status) == 4, "summary",
               "constraint_status.csv has %d rows (expected 4)" % len(status), errors)
        summary = _read_csv(out / "summary.csv")
        _check(len(summary) >= 4, "summary", "summary.csv has too few rows", errors)
    report["passed"] = not errors
    (out / "acceptance_checks.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        args = ["results/v70_lcc_v4/base_v2"]
    all_ok = True
    for path in args:
        report = verify(path)
        print(json.dumps({"output_dir": report["output_dir"],
                          "passed": report["passed"],
                          "errors": report["errors"],
                          "warnings": report["warnings"]},
                         ensure_ascii=False, indent=2))
        all_ok = all_ok and report["passed"]
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

