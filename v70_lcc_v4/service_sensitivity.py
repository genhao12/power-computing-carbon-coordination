"""One-slot cross-site transfer sensitivity. Run in its own worker process.

All core workflow sources remain frozen. An opt-in, process-local Gurobi
subclass adds constraints immediately before each solve_horizon optimization.
The same controls, feedback, transfer power, WAN limits and AC audit apply.
"""
import argparse
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager, nullcontext
import hashlib
import logging
from pathlib import Path
import sys
from types import MappingProxyType, SimpleNamespace
from unittest.mock import patch

import gurobipy as gp
import numpy as np

from . import model
from .audit_controlled import audit_executed, equal, read_csv, read_json, require
from .controlled import OUT, experiment_matrix, fingerprint, fixed_reference, make_case, treatment
from .run_controlled import evidence, protocol_hash
from .runner import write_csv, write_json

DEST = OUT / "sensitivity"
CASES = ("regular", "congested", "p80_l100", "p80_l80", "2023-04-10")
ARMS = ("S2", "S4")


@contextmanager
def model_hook(hook):
    """Install a hook for solve_horizon only, in one single-threaded worker.

    The core does not expose all variable handles (storage has anonymous
    columns). Obtain a read-only view of the active builder's locals rather
    than infer them by column order. Do not retain this view after the call.
    """
    if model.gp is not gp:
        raise RuntimeError("Do not nest model hooks")

    class ConstrainedModel(gp.Model):
        def optimize(self, *args, **kwargs):
            frame = sys._getframe(1)
            try:
                if frame.f_code is model.solve_horizon.__code__:
                    fields = MappingProxyType(frame.f_locals)
                    require(fields["m"] is self, "Unexpected optimization model")
                    hook(self, fields)
                    self.update()
                elif self.ModelName.startswith("v70_lcc_"):
                    raise RuntimeError("Unknown v70 optimization path")
            finally:
                del frame
            return super().optimize(*args, **kwargs)

    proxy = SimpleNamespace(Model=ConstrainedModel, LinExpr=gp.LinExpr, quicksum=gp.quicksum)
    with patch.object(model, "gp", proxy):
        yield


def delay_remote_start(m, fields):
    """A job moved at hour a must not compute at its destination until a+1."""
    jobs = {j.task_id: j for j in fields["scenario"].tasks}
    count = 0
    for (tid, site, t), var in fields["task_energy_vars"].items():
        job = jobs[tid]
        if site != job.origin_site and t == job.arrival:
            var.UB = 0.0
            count += 1
    return count


def experiments():
    """Two independent original S2 runs supplement the S0/S4 corridor matrix."""
    for group, case, modes in experiment_matrix():
        if case.name not in CASES:
            continue
        for mode in ARMS:
            for delay in (0, 1):
                primary = not delay and mode in modes
                base = OUT if primary else DEST / "service_runs" / f"delay_{delay}"
                yield group, case, mode, delay, primary, base / group / case.name / mode


def solve(args):
    job, stamp, source_hash = args
    group, case, mode, delay, primary, path = job
    require(not primary, "Do not replace main study records")
    logging.disable(logging.WARNING)
    target = path / "result.json"
    if target.exists():
        old = read_json(target)
        require(old["protocol"] == stamp and old["sensitivity_hash"] == source_hash
                and old["delay_slots"] == delay, f"Stale sensitivity record {target}")
        return str(target), "reused"
    path.mkdir(exist_ok=True, parents=True)
    cfg, sc = make_case(group, case)
    ref = fixed_reference(sc)
    require(ref is not None and sc.dt == 1, "Expected hourly case with feasible reference")
    stats = dict(da_calls=0, id_calls=0, restricted_variables=0)

    def restrict(m, fields):
        stats[fields["inp"].mode + "_calls"] += 1
        stats["restricted_variables"] += delay_remote_start(m, fields)

    with model_hook(restrict) if delay else nullcontext():
        arm = treatment(cfg, sc, ref, mode)
    if delay:
        require(stats["da_calls"] and stats["restricted_variables"], "Transfer rule inactive")
        require(arm.get("failed") or stats["id_calls"], "Intraday hook inactive")
    record = dict(group=group, case=case.name, treatment=mode, delay_slots=delay,
                  protocol=stamp, sensitivity_hash=source_hash, input_hash=fingerprint(sc),
                  requested_mwh=sum(t.energy_mwh for t in sc.tasks), **stats)
    if arm.get("failed"):
        record.update(status="day_ahead_failed", reason=arm["reason"])
        write_json(path / "runtime.json", arm["runtime"])
    else:
        record.update(evidence(path, sc, arm, ref[0]))
        record["status"] = "executed"
    temporary = path / "result.tmp"
    write_json(temporary, record)
    temporary.replace(target)
    return str(target), record["status"]


def milestones(sc, path, delay, row, slots):
    """Check useful work separately from transfer power, payment and WAN use."""
    by_job = defaultdict(list)
    task_rows = {t["task_id"]: t for t in read_csv(path / "tasks.csv")}
    for item in read_csv(path / "execution.csv"):
        if float(item["executed_mwh"]) > 1e-12:
            by_job[item["task_id"]].append((int(item["slot"]), int(item["site"]),
                                             float(item["executed_mwh"])))
    wan = defaultdict(float)
    rates = sc.cfg["workload"]
    energy = np.zeros(sc.slots)
    details = []
    for job in sc.tasks:
        rec = task_rows[job.task_id]
        events = sorted(by_job[job.task_id])
        first = events[0][0] if events else None
        assigned = int(rec["assigned_site"]) if rec["assigned_site"] else None
        migrated = assigned is not None and assigned != job.origin_site
        if migrated:
            require(first is None or first >= job.arrival + delay, "Execution during transfer")
            wan[job.origin_site, assigned, job.arrival] += job.data_gb
            energy[job.arrival] += rates["migration_energy_mwh_per_gb"] * job.data_gb
        delivered = 0.
        ten = None
        for t, site, value in events:
            require(not delay or site == job.origin_site or t > job.arrival,
                    "Remote computation at release")
            delivered += value
            if ten is None and delivered >= job.energy_mwh * (0.1 - 1e-8):
                ten = t - job.arrival
        details.append(dict(task_id=job.task_id, arrival=job.arrival, deadline=job.deadline,
                            origin=job.origin_site, destination=assigned, migrated=migrated,
                            work_mwh=job.energy_mwh, delivered_mwh=delivered,
                            first_wait_h=first-job.arrival if events else None, ten_wait_h=ten,
                            turnaround_h=events[-1][0]+1-job.arrival if rec["on_time"]=="True" and events else None,
                            peak_mw=max((v for _, _, v in events), default=0.)))
    for (a, b, t), gb in wan.items():
        require(gb <= sc.wan_bandwidth_gb_per_h[a, b] * sc.dt + 1e-6, "WAN capacity exceeded")
    equal(energy, [float(r["migration_mwh"]) for r in slots], "transfer by release hour", tol=1e-10)
    equal(sum(wan.values()) * rates["migration_cost_cny_per_gb"], row["migration_cost_cny"],
          "transfer by destination", tol=1e-7)
    result = dict(migrations=sum(r["migrated"] for r in details),
                  same_slot=sum(r["migrated"] and r["first_wait_h"] == 0 for r in details),
                  transfer_mwh=energy.sum(), transfer_cost_cny=row["migration_cost_cny"])
    for k in ("first_wait_h", "ten_wait_h", "turnaround_h"):
        observed = [r[k] for r in details if r[k] is not None]
        result["count_" + k] = len(observed)
        result["p95_" + k] = float(np.percentile(observed, 95)) if observed else None
    if row["eligible"]:
        require(result["count_ten_wait_h"] == result["count_turnaround_h"] == len(sc.tasks),
                "Missing delivery milestone")
        equal(result["p95_first_wait_h"], row["p95_start_wait_h"], "first wait")
    return result, details


def evaluate(job, stamp, source_hash):
    from .verify_generation import verify_day
    group, case, mode, delay, primary, path = job
    cfg, sc = make_case(group, case)
    row = read_json(path / "result.json")
    require(row["protocol"] == stamp and row["input_hash"] == fingerprint(sc),
            f"Incompatible solver version or inputs at {path}")
    if not primary:
        require(row["sensitivity_hash"] == source_hash and row["delay_slots"] == delay,
                "Wrong transfer scenario")
    key = dict(group=group, case=case.name, treatment=mode, delay_slots=delay)
    require(all(row[k] == key[k] for k in ("group", "case", "treatment")), "Wrong case")
    out = dict(**key, input_hash=row["input_hash"], source=str(path.relative_to(OUT)),
               status=row["status"], eligible=False, reason=row.get("reason", ""))
    if row["status"] != "executed":
        return out, [], []
    row["eligible"] = audit_executed(sc, fixed_reference(sc), mode, path, row)
    slots = read_csv(path / "slots.csv")
    met, tasks = milestones(sc, path, delay, row, slots)
    status, hourly = verify_day(cfg, sc, row, slots, read_csv(path / "dispatch.csv"))
    for r in tasks + hourly:
        r.update(key)
    out.update(met)
    out.update(status)
    if not row["eligible"]:
        out["reason"] = ("initial_service_or_network_failure " + out["reason"]).strip()
    out["eligible"] = bool(status["eligible"] and status["ramp_excess_mw"] <= 1e-6)
    for k in ("tasks_on_time", "tasks_total", "batch_executed_mwh", "batch_completion_rate",
              "interactive_shed_mwh", "time_limit_solves", "da_capacity_total_server_h", "dc_energy_mwh"):
        out[k] = row[k]
    return out, tasks, hourly


def pairs(values):
    index = {(r["group"], r["case"], r["treatment"], r["delay_slots"]): r for r in values}
    require(len(index) == len(values), "duplicate service runs")
    rows = []
    for g, c, mode, delay in index:
        if delay != 0:
            continue
        a, b = [index[g, c, mode, k] for k in (0, 1)]
        require(a["input_hash"] == b["input_hash"], "unmatched service inputs")
        ok = a["eligible"] and b["eligible"]
        item = dict(group=g, case=c, treatment=mode, paired=ok,
                    reason_base=a["reason"], reason_delayed=b["reason"])
        for k in ("migrations", "same_slot", "transfer_mwh", "transfer_cost_cny",
                  "p95_first_wait_h", "p95_ten_wait_h", "p95_turnaround_h",
                  "curtailment_mwh", "emissions_t", "total_cost_cny", "dc_energy_mwh"):
            item["base_" + k] = a.get(k)
            item["delayed_" + k] = b.get(k)
            item["delta_" + k] = b[k] - a[k] if ok else None
        rows.append(item)
    require(len(rows) == 2 * len(CASES) and 2 * len(rows) == len(values), "missing pair")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=2)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--solve-only", action="store_true")
    actions.add_argument("--summarize-only", action="store_true")
    args = parser.parse_args()
    stamp = protocol_hash()
    digest = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    jobs = list(experiments())
    if not args.summarize_only:
        todo = [(j, stamp, digest) for j in jobs if not j[4]]
        require(len(todo) == 12, "Expected 10 delayed arms plus two corridor S2 controls")
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            for i, result in enumerate(pool.map(solve, todo), 1):
                print(i, *result, flush=True)
    if args.solve_only:
        return
    values, tasks, hourly = [], [], []
    for job in jobs:
        out, detail, ac = evaluate(job, stamp, digest)
        values.append(out)
        tasks.extend(detail)
        hourly.extend(ac)
    paired = pairs(values)
    for name, rows in [("service_arms", values), ("service_jobs", tasks),
                       ("service_power_hourly", hourly), ("service", paired)]:
        write_csv(DEST / (name + ".csv"), rows, list(dict.fromkeys(k for r in rows for k in r)))
    print("Transfer rule verified:", sum(r["paired"] for r in paired), "of", len(paired), "pairs")


if __name__ == "__main__":
    main()
