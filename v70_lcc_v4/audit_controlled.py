"""Validate saved records independently. Keep infeasible and missed-service rows visible."""
import argparse
import csv
import json
from pathlib import Path
import traceback
from collections import Counter, defaultdict

import numpy as np

from .controlled import (
    BASIC,
    DIAGNOSTICS,
    OUT,
    ROOT,
    experiment_matrix,
    make_case,
    fingerprint,
    fixed_reference,
)
from .runner import write_json, write_csv
from .run_controlled import checkpoint_valid, protocol_hash


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def require(test, msg):
    if not test:
        raise ValueError(msg)


def equal(x, y, label, tol=1e-5):
    if not np.allclose(x, y, rtol=1e-9, atol=tol):
        raise ValueError(
            "%s mismatch, max absolute difference %.7g"
            % (label, np.max(np.abs(np.asarray(x) - np.asarray(y))))
        )


def job_delivery(task, item, trace, fixed=None):
    """Check delivery relative to the requested work, including sub-Wh jobs."""
    work = float(task.energy_mwh)
    require(np.isfinite(work) and work > 0, "invalid requested energy")
    delivered = float(np.sum(trace))
    require(int(item["arrival"]) == task.arrival and int(item["deadline"]) == task.deadline,
            "different job window")
    equal(float(item["energy_mwh"]), work, "task energy", tol=1e-15)
    equal(delivered, float(item["executed_mwh"]), "per-job delivery", tol=1e-12)
    tol = max(1e-12, min(1e-6, work * 1e-6))
    require(delivered <= work + tol, "over-delivered job")
    if fixed is not None:
        require(np.all(trace <= np.asarray(fixed) + tol),
                "fixed time moved")
    on_time = delivered >= work - tol
    require(item["on_time"] == str(on_time), "inconsistent job completion")
    return on_time


def check_public_input(group, case, inputs, source):
    """Recompute requested MWh from GPU hours and watts independently of the loader."""
    scale = case.scale if group == "scale" else 1.0
    expected = {r["task_id"]: float(r["gpu_h"]) * float(r["gpu_power_w"]) * scale / 1e6
                for r in source}
    saved = {r["task_id"]: float(r["energy_mwh"]) for r in inputs["tasks"]}
    require(len(expected) == len(source) == len(saved) == len(inputs["tasks"]) == 30
            and expected.keys() == saved.keys(), "public job IDs")
    for key, work in expected.items():
        require(work > 0, "nonpositive physical work")
        equal(saved[key], work, "GPU hours to MWh " + key, tol=1e-15)
    return dict(group=group, case=case.name, scale=scale, jobs=len(saved),
                physical_mwh=sum(expected.values()), input_mwh=sum(saved.values()),
                max_abs_error_mwh=max(abs(saved[k] - expected[k]) for k in expected))


def candidate_pairs(rows):
    """Keep all scheduled S0/S4 comparisons, including unavailable controls."""
    grouped = defaultdict(dict)
    for row in rows:
        if row["treatment"] in ("S0", "S4"):
            grouped[row["group"], row["case"]][row["treatment"]] = row
    for (group, case), pair in grouped.items():
        if set(pair) != {"S0", "S4"}:
            continue  # A partial preview is allowed to have pending cells.
        a, b = pair["S0"], pair["S4"]
        require(a["input_hash"] == b["input_hash"], "unmatched S0/S4 inputs")
        if "no_fixed_reference" in (a["status"], b["status"]):
            require(a["status"] == b["status"], "inconsistent baseline status")
            reason = "no_fixed_reference"
        elif "day_ahead_failed" in (a["status"], b["status"]):
            reason = "day_ahead_failed"
        elif a["eligible"] and b["eligible"]:
            reason = "candidate_pair"
        else:
            reason = "candidate_ineligible"
        yield dict(group=group, case=case, s0_status=a["status"], s4_status=b["status"],
                   s0_eligible=a["eligible"], s4_eligible=b["eligible"], condition=reason)


def audit_executed(sc, ref, mode, path, m, site_tol=1e-12):
    """Recompute physical quantities from schedules and original IDs."""
    profile, cap = ref
    jobs = {t.task_id: t for t in sc.tasks}
    T = sc.slots
    ef = np.array(sc.cfg["generation"]["emission_factor_t_per_mwh"])
    slots = read_csv(path / "slots.csv")
    dispatch = read_csv(path / "dispatch.csv")
    tasks = read_csv(path / "tasks.csv")
    assignments = read_csv(path / "execution.csv")
    plan = read_json(path / "day_ahead.json")
    runtime = read_json(path / "runtime.json")
    require(runtime["arm"] == mode, "runtime from another mode")
    require([int(r["slot"]) for r in slots] == list(range(T)), "incomplete slots")
    require([int(r["slot"]) for r in dispatch] == list(range(T)), "incomplete dispatch")
    require(len(tasks) == len(jobs) and {r["task_id"] for r in tasks} == set(jobs), "task IDs")
    equal(m["tasks_total"], len(jobs), "job count")
    equal(m["batch_planned_mwh"], sum(t.energy_mwh for t in jobs.values()), "requested work", tol=1e-12)
    server = np.array(
        [[float(r["site_%d_servers" % (s + 1)]) for r in dispatch] for s in range(sc.n_sites)]
    )
    equal(server, plan["server_count"], "DA to ID capacity")
    equal(server.sum() * sc.dt, m["da_capacity_total_server_h"], "server-hours")
    if mode in BASIC[:4]:
        equal(server, cap, "locked schedule")
    if mode not in DIAGNOSTICS:
        require(server.sum() <= cap.sum() + 1e-4, "server-hour cap")
    executed = {k: np.zeros(T) for k in jobs}
    destinations = defaultdict(set)
    for item in assignments:
        k = item["task_id"]
        t = int(item["slot"])
        site = int(item["site"])
        amount = float(item["executed_mwh"])
        require(0 <= site < sc.n_sites and np.isfinite(amount) and amount >= 0,
                "invalid job execution")
        require(jobs[k].arrival <= t <= jobs[k].deadline, "job outside window")
        if mode in ("S0", "S1") or not jobs[k].migratable:
            require(site == jobs[k].origin_site, "illegal move")
        executed[k][t] += amount
        if amount > site_tol:
            destinations[k].add(site)
    complete = 0
    for item in tasks:
        k = item["task_id"]
        require(len(destinations[k]) <= 1, "job split across sites")
        require(int(item["origin_site"]) == jobs[k].origin_site, "wrong origin")
        if destinations[k] and not m["failure_fallback_slots"]:
            require(int(item["assigned_site"]) in destinations[k], "wrong assigned site")
        fixed = profile[k] if mode in ("S0", "S2") else None
        complete += int(job_delivery(jobs[k], item, executed[k], fixed))
    equal(complete, m["tasks_on_time"], "on-time jobs")
    require(all(np.isfinite(v) for v in m.values() if isinstance(v, float)), "non-finite scalar")
    require(
        (m["sla_status"] == "met")
        == (
            complete == len(jobs)
            and m["batch_dropped_mwh"] <= 1e-6
            and m["interactive_shed_mwh"] <= 1e-6
            and m["batch_incomplete_end_mwh"] <= 1e-6
        ),
        "SLA mismatch",
    )
    equal(sum(v.sum() for v in executed.values()), m["batch_executed_mwh"], "useful compute",
          tol=1e-10)

    def col(key):
        return np.array([float(r[key]) for r in slots])

    avail = np.sum([r.available_mw for r in sc.renewables], axis=0)
    generation = np.array([col("pg_%d_mw" % (i + 1)) for i in range(len(ef))])
    ren = sum(col("ren_%d_mw" % (i + 1)) for i in range(len(sc.renewables)))
    equal(avail - ren, col("curtail_mwh"), "hourly wind and PV")
    equal(ef @ generation * sc.dt, col("emissions_t"), "executed emissions")
    equal(ren.sum() * sc.dt, m["renewable_accepted_mwh"], "renewable uptake")
    equal(col("dc_load_mw").sum() * sc.dt, m["dc_energy_mwh"], "DC electricity")
    equal(col("dc_carbon_t").sum(), m["dc_carbon_responsibility_t"], "DC carbon")
    equal(col("migration_mwh").sum(), m["migration_overhead_mwh"], "transfer energy")
    equal(
        sum(float(t["migration_overhead_mwh"]) for t in tasks),
        m["migration_overhead_mwh"],
        "job transfer cost basis",
    )
    equal(col("curtail_mwh").sum(), m["curtailment_mwh"], "final spill")
    equal(
        col("batch_planned_slot_mwh") - col("batch_exec_mwh"),
        col("shed_batch_mwh"),
        "deduct each batch cut exactly once",
    )
    rates = sc.cfg["workload"]
    penalty = (
        m["batch_dropped_mwh"] * rates["drop_penalty_cny_per_mwh"]
        + m["interactive_shed_mwh"] * rates["interactive_miss_penalty_cny_per_mwh"]
    )
    equal(penalty, m["sla_penalty_cny"], "two service penalty rates")
    equal(m["total_cost_cny"] + penalty, m["total_cost_incl_sla_cny"], "cost including SLA")
    equal(
        m["dc_green_energy_mwh"],
        m["dc_energy_mwh"] * m["dc_green_matching_rate"],
        "green electricity denominator",
    )
    equal(col("available_mwh"), avail, "weather availability")
    equal(col("emissions_t").sum(), m["emissions_t"], "system carbon")
    equal(
        sum(col(k + "_cost_cny").sum() for k in ("gen", "server", "storage"))
        + m["migration_cost_cny"],
        m["total_cost_cny"],
        "operating costs",
    )
    equal(sum(r["secure"] == "False" for r in slots), m["ac_final_insecure_slots"], "AC")
    if m["ac_feasible"]:
        require(
            m["ac_final_insecure_slots"] == 0 and col("ac_violations_after").sum() == 0,
            "AC violations",
        )
        require(
            col("ac_max_loading_after").max() <= 1.0 + 1e-9
            and col("ac_min_vm_after").min() >= sc.net.vmin.min() - 1e-9
            and col("ac_max_vm_after").max() <= sc.net.vmax.max() + 1e-9,
            "AC final limits",
        )
    for key in ("curtail_candidate_mwh", "curtail_feedback_mwh"):
        if m[key] is None:
            require(
                m["failure_fallback_slots"] > 0 and any(not r[key] for r in slots),
                "missing first or accepted dispatch without failure",
            )
        else:
            equal(col(key).sum(), m[key], key)
    if m["sla_status"] == "met":
        equal(m["batch_executed_mwh"], m["batch_planned_mwh"], "work at equal service")
        equal(m["interactive_shed_mwh"], 0, "interactive SLA")
        equal(complete, len(jobs), "met SLA")
    return (
        m["sla_status"] == "met"
        and m["ac_feasible"]
        and not m["failure_fallback_slots"]
        and m["strict_site_mwh"] < 1e-6
        and m["curtail_feedback_mwh"] is not None
        and m["curtail_candidate_mwh"] is not None
    )


def audit(group_filter=None, partial=False):
    stamp = protocol_hash()
    missing, errors, records = [], [], []
    expected = 0
    hashes = {}
    unit_checks = []
    public_source = None
    for group, case, modes in experiment_matrix():
        if group_filter and group not in group_filter:
            continue
        folder = OUT / group / case.name
        cfg, sc = make_case(group, case)
        physical = fingerprint(sc)
        hashes[(group, case.name)] = fingerprint(sc, False)
        ref = fixed_reference(sc)
        for mode in modes:
            expected += 1
            path = folder / mode
            ident = str(path.relative_to(OUT))
            if not (path / "result.json").exists():
                missing.append(ident)
                continue
            try:
                m = read_json(path / "result.json")
                require(
                    (m["group"], m["case"], m["treatment"]) == (group, case.name, mode), "misfiled"
                )
                require(checkpoint_valid(m, stamp), "protocol changed")
                requested = sum(t.energy_mwh for t in sc.tasks)
                equal(m["requested_mwh"], requested, "input work", tol=1e-12)
                if mode == "S0" and group in ("weather", "scale"):
                    if public_source is None:
                        public_source = read_csv(ROOT / "data_processed/alibaba_v2020_24h_mwh.csv")
                    checks = check_public_input(group, case, read_json(path / "input.json"), public_source)
                    equal(checks["input_mwh"], requested, "saved and reconstructed work", tol=1e-12)
                    unit_checks.append(checks)
                require(
                    m["input_hash"] == physical
                    and m["non_grid_hash"] == hashes[(group, case.name)],
                    "input hash changed",
                )
                eligible = False
                if ref is None:
                    require(m["status"] == "no_fixed_reference", "bad infeasibility record")
                elif m["status"] == "executed":
                    eligible = audit_executed(sc, ref, mode, path, m)
                else:
                    require(m["status"] == "day_ahead_failed", "unknown status")
                    require(read_json(path / "runtime.json")["failed"], "unverified DA failure")
                row = {k: v for k, v in m.items() if not isinstance(v, (list, dict))}
                row.update(
                    eligible=bool(eligible),
                    candidate_eligible=bool(eligible),
                    penetration=case.penetration,
                    delay=case.delay,
                    share=case.share,
                    scale=case.scale,
                    corridor=case.corridor,
                    price=case.price,
                    reference_hours=(float(ref[1].sum()) if ref else None),
                )
                records.append(row)
            except Exception as exc:
                errors.append(dict(cell=ident, error=str(exc), trace=traceback.format_exc()))
    if ("main", "regular") in hashes:
        require(
            hashes["main", "regular"] == hashes["main", "congested"], "confounded grid comparison"
        )
    pairs = list(candidate_pairs(records))
    counts = Counter(r["group"] for r in records)
    complete = not (missing or errors or group_filter or partial)
    if complete:
        require(counts == dict(main=16, weather=352, scale=70, line=50, window=60, price=14)
                and expected == 562, "unexpected controlled matrix")
        require(len(pairs) == 149 and len(unit_checks) == 85, "incomplete pair or unit census")
    summary = dict(
        complete=complete,
        expected=expected,
        checked=len(records),
        protocol=stamp,
        statuses=dict(Counter(row["status"] for row in records)),
        group_counts=dict(counts),
        candidate_pair_counts=dict(Counter(r["condition"] for r in pairs)),
        eligibility_stage="before_generator_PQ_and_ramp_verification",
        public_inputs_checked=len(unit_checks),
        missing=missing,
        errors=errors,
        eligible=sum(row["eligible"] for row in records),
    )
    dest = OUT / ("preview" if partial or group_filter else "analysis")
    write_json(dest / "audit.json", summary)
    write_csv(dest / "candidate_pairs.csv", pairs)
    write_csv(dest / "public_input_audit.csv", unit_checks)
    fields = list(dict.fromkeys(k for r in records for k in r))
    write_csv(dest / "summary.csv", records, fields)
    print({k: (len(v) if isinstance(v, list) else v) for k, v in summary.items()})
    if errors:
        print(errors[:2])
    if errors or (missing and not partial):
        raise SystemExit(1)
    return records


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--partial", action="store_true")
    p.add_argument("--groups", nargs="+")
    a = p.parse_args()
    audit(a.groups, a.partial)
