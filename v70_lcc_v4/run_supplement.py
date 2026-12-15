# -*- coding: utf-8 -*-
"""Run V3 supplement cells, checkpoint each result and preserve all statuses."""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
import hashlib
import json
import logging
import os
from pathlib import Path
import traceback

import numpy as np

from . import supplement as sup
from .controlled import fingerprint, fixed_reference
from .run_controlled import evidence
from .runner import write_csv, write_json, _gurobi_version
from .audit_controlled import audit_executed, read_csv, read_json
from .verify_generation import verify_day

ROOT = Path(__file__).resolve().parents[1]


def protocol_hash():
    code = Path(__file__).parent
    names = [
        "controlled", "model", "runner", "config", "scenario", "scenario_public",
        "data_io/era5", "data_io/alibaba_full", "ac_feedback", "ac_recovery",
        "carbon", "network14", "dro_reserve", "service_sensitivity",
        "mechanism_checks", "audit_controlled", "verify_generation",
        "run_controlled", "supplement", "run_supplement",
    ]
    sources = [code / (name + ".py") for name in names]
    sources += [sup.CONFIG / x for x in ("base_5dc.json", "stress_5dc.json")]
    sources += [sup.BLOCK_FILE]
    sources += sorted(sup.PUBLIC_DIR.glob("B*_scale_*%s_tasks.csv" % sup.TASK_SUFFIX))
    sources += sorted((ROOT / "data_raw" / "era5").glob("*.json"))
    h = hashlib.sha256()
    for f in sources:
        h.update(str(f.relative_to(ROOT)).encode())
        h.update(f.read_bytes())
    h.update(json.dumps({
        "da_time_limit": sup.DA_TIME_LIMIT, "id_time_limit": sup.ID_TIME_LIMIT,
        "mip_gap": sup.MIP_GAP, "task_suffix": sup.TASK_SUFFIX,
        "pythonhashseed": os.environ.get("PYTHONHASHSEED", ""),
        "grid": "supplement-1.0",
    }, sort_keys=True).encode())
    return h.hexdigest()


def point(job, stamp):
    experiment, case, arm, delay = job
    logging.disable(logging.WARNING)
    path = sup.output_path(experiment, case, arm, delay)
    path.mkdir(parents=True, exist_ok=True)
    target = path / "result.json"
    if target.exists():
        old = read_json(target)
        if old.get("protocol") == stamp:
            return old["status"]
        raise RuntimeError("incompatible checkpoint: %s" % target)
    cfg, sc = sup.make_case(case)
    ref = fixed_reference(sc)
    label = arm if not delay else "%s_delay%d" % (arm, delay)
    record = dict(
        experiment=experiment, group=experiment, case=case.name, treatment=label,
        protocol=stamp, input_hash=fingerprint(sc), non_grid_hash=fingerprint(sc, False),
        requested_mwh=float(sum(t.energy_mwh for t in sc.tasks)),
        n_tasks=len(sc.tasks), gurobi=_gurobi_version(),
        block=case.block, kind=case.kind, scale=case.scale,
        corridor=case.corridor, penetration=case.penetration,
        line19=case.line19, line14=case.line14, delay_slots=delay,
        weather_date=(sup.block_record(case.block)["weather_date"]
                      if case.kind == "public" else ""),
    )
    if ref is None:
        record["status"] = "no_fixed_reference"
    else:
        result = sup.run_arm_supp(cfg, sc, ref, arm, delay=delay)
        if result.get("failed"):
            record.update(status="day_ahead_failed", reason=result.get("reason", "failed"))
            write_json(path / "runtime.json", result["runtime"])
        else:
            metrics = evidence(path, sc, result, ref[0])
            record["solver_status_counts"] = result["runtime"].get("solver_status_counts", {})
            record["delay_rule_limited"] = result["runtime"].get("delay_rule_limited")
            record["time_limit_no_solution"] = sum(
                v for k, v in record["solver_status_counts"].items()
                if k == "TIME_LIMIT" or k.startswith("NO_SOLUTION_9"))
            # audit mode must equal runtime['arm'] inside audit_executed
            audit_mode = arm if arm not in ("EqualHours",) else "S4"
            accepted = audit_executed(sc, ref, audit_mode, path, metrics, site_tol=1e-6)
            record.update({k: metrics[k] for k in (
                "requested_mwh", "curtailment_mwh", "curtailment_rate",
                "renewable_available_mwh", "renewable_accepted_mwh", "emissions_t",
                "dc_carbon_responsibility_t", "dc_energy_mwh", "dc_green_energy_mwh",
                "dc_green_matching_rate", "generation_cost_cny", "server_cost_cny",
                "storage_cost_cny", "migration_cost_cny", "total_cost_cny",
                "batch_planned_mwh", "batch_executed_mwh", "migration_overhead_mwh",
                "batch_completion_rate", "batch_dropped_mwh", "deadline_dropped_mwh",
                "model_planned_drop_mwh", "batch_incomplete_end_mwh", "tasks_on_time",
                "tasks_total", "interactive_shed_mwh", "sla_penalty_cny",
                "total_cost_incl_sla_cny", "fallback_count", "fallback_shed_batch_mwh",
                "fallback_shed_renewable_mwh", "ac_candidate_violation_slots",
                "ac_resolved_by_feedback_slots", "ac_violation_slots_before",
                "ac_violation_slots_after", "ac_final_insecure_slots",
                "strict_renewable_mwh", "strict_site_mwh", "grid_redispatch_slots",
                "budget_relaxed_slots", "failure_fallback_slots", "ac_max_loading_after",
                "ac_min_vm_after", "ac_max_vm_after", "id_iterations_mean",
                "carbon_cap_status", "carbon_mechanism", "carbon_scope",
                "carbon_price_cny_per_t", "carbon_signal", "line_feedback",
                "fixed_tasks", "storage_dispatch", "migration", "risk_aware",
                "ac_feasible", "sla_met", "sla_status", "executed_emissions_t",
                "runtime_s", "da_objective", "da_status", "da_curtailment_mwh",
                "da_emissions_t", "da_capacity_total_server_h",
                "curtail_candidate_mwh", "curtail_feedback_mwh",
                "p95_start_wait_h", "mean_start_wait_h", "on_time_ratio",
                "migration_jobs", "time_limit_solves", "unserved_mwh",
                "max_time_deviation") if k in metrics})
            if arm == "EqualHours":
                record["equal_hours_ok"] = bool(abs(
                    metrics["da_capacity_total_server_h"] - float(ref[1].sum() * sc.dt)) < 1e-4)
            info = dict(record)
            info["eligible"] = bool(accepted)
            info["status"] = "executed"
            status, hours = verify_day(cfg, sc, info, read_csv(path / "slots.csv"),
                                       read_csv(path / "dispatch.csv"))
            info.update(status)
            # Preserve the group/case/treatment keys from the outer record.
            info["experiment"] = experiment
            info["group"] = experiment
            info["case"] = case.name
            info["treatment"] = label
            info["status"] = "executed"
            info["candidate_eligible"] = bool(accepted)
            record = info
            write_csv(path / "power_hourly.csv", hours,
                      list(dict.fromkeys(k for h in hours for k in h)))
    write_json(path / "result.tmp", record)
    os.replace(path / "result.tmp", target)
    return record["status"]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--experiments", nargs="+")
    ap.add_argument("--cases", nargs="+")
    ap.add_argument("--arms", nargs="+")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--max-cells", type=int, default=0)
    args = ap.parse_args()
    if os.environ.get("PYTHONHASHSEED") != "0":
        raise SystemExit("Set PYTHONHASHSEED=0 before launching formal supplement cells")
    stamp = protocol_hash()
    sup.OUT.mkdir(parents=True, exist_ok=True)
    protocol_file = sup.OUT / "protocol.json"
    protocol_payload = {
        "protocol": stamp,
        "created": "2026-12-14",
        "task_suffix": sup.TASK_SUFFIX,
        "da_time_limit": sup.DA_TIME_LIMIT,
        "id_time_limit": sup.ID_TIME_LIMIT,
        "mip_gap": sup.MIP_GAP,
        "pythonhashseed": os.environ.get("PYTHONHASHSEED", ""),
        "grid": "E1a/E1b/E2a/E2b/E2c/E3/E4 = 141 cells",
        "source": "Alibaba task-level reconstruction with conservative 4h deadline aggregation",
        "note": "aggregation group deadline is the minimum member deadline; exact-window validation is kept separately",
    }
    if protocol_file.exists():
        old_protocol = read_json(protocol_file)
        if old_protocol.get("protocol") != stamp:
            raise RuntimeError("OUT contains a different frozen protocol: %s" % protocol_file)
    else:
        write_json(protocol_file, protocol_payload)
    pending = []
    for job in sup.grid():
        experiment, case, arm, delay = job
        if args.experiments and experiment not in args.experiments:
            continue
        if args.cases and case.name not in args.cases:
            continue
        if args.arms and arm not in args.arms:
            continue
        p = sup.output_path(experiment, case, arm, delay) / "result.json"
        if p.exists():
            old = read_json(p)
            if old.get("protocol") == stamp:
                continue
            raise RuntimeError("incompatible checkpoint: %s" % p)
        pending.append(job)
    if args.max_cells:
        pending = pending[:args.max_cells]
    print("Pending cells:", len(pending), "protocol:", stamp, flush=True)
    errors = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(point, job, stamp): job for job in pending}
        for i, f in enumerate(as_completed(futures), 1):
            job = futures[f]
            try:
                status = f.result()
            except Exception:
                errors.append((job, traceback.format_exc()))
                print(errors[-1], flush=True)
                if len(errors) >= 3:
                    for other in futures:
                        other.cancel()
                    break
            else:
                print(i, job[0], job[1].name, job[2], status, flush=True)
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
