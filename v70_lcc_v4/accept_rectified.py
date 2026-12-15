"""Independent acceptance for the rectified five-DC experiment, including rejected cells.

Run after verify_generation and the construction of the corrected summary.
The verifier reuses the project's Newton power-flow kernel, but neither its
AC acceptance predicate nor its redispatch, carbon or cost accounting code.
"""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from .controlled import ROOT, OUT, experiment_matrix, make_case, fingerprint
from .run_controlled import protocol_hash


def require(ok, message):
    if not ok:
        raise ValueError(message)


def number(value):
    x = float(value)
    require(np.isfinite(x), f"nonfinite value {value}")
    return x


def flag(value):
    require(str(value) in ("True", "False"), f"invalid flag {value}")
    return str(value) == "True"


def equal(a, b, label, tol=1e-6):
    diff = np.max(np.abs(np.asarray(a, float) - np.asarray(b, float)))
    require(diff <= tol, f"{label} differs by {diff:.12g} (limit {tol:g})")


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def index(rows, *keys):
    by = {tuple(r[k] for k in keys): r for r in rows}
    require(len(by) == len(rows), f"duplicate {keys}")
    return by


def export(path, rows):
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def converted(rows):
    """W times GPU-hours gives Wh. Do not derive this reference from energy_mwh."""
    jobs = {}
    for r in rows:
        tid = r["task_id"]
        amount = number(r["gpu_h"]) * number(r["gpu_power_w"]) / 1_000_000
        require(tid not in jobs and amount > 0, f"invalid GPU work {tid}")
        jobs[tid] = amount
    return jobs


def verify_input(rows, amounts, scale):
    require(
        len(rows) == len(amounts) and {r["task_id"] for r in rows} == set(amounts),
        "public job ID set",
    )
    for r in rows:
        expected = scale * amounts[r["task_id"]]
        equal(r["energy_mwh"], expected, f"GPU MWh {r['task_id']}", max(1e-14, expected * 1e-10))
    return sum(amounts.values()) * scale


def job_tol(demand):
    return min(1e-6, max(1e-12, demand * 1e-6))


def job_check(tasks, events, original, mode, sites, profile=None):
    """Positive useful energy only. A zero-delivery tiny job always fails service."""
    ids = {j.task_id: j for j in original}
    ledger = index(tasks, "task_id")
    require(len(ledger) == len(ids) == len(original), "missing job")
    deliveries = defaultdict(list)
    by_site = np.zeros((sites, 24))
    for e in events:
        tid = e["task_id"]
        j = ids[tid]
        d, t = int(e["site"]), int(e["slot"])
        v = number(e["executed_mwh"])
        require(0 <= d < sites and j.arrival <= t <= j.deadline and v >= 0, f"delivery {tid}")
        require(d == j.origin_site or (j.migratable and mode not in ("S0", "S1")), f"move {tid}")
        if v > 0:
            deliveries[tid].append((d, t, v))
            by_site[d, t] += v
    waits, transferred, done, worst = [], 0.0, 0, 0.0
    move = np.zeros_like(by_site)
    links = defaultdict(float)
    for tid, j in ids.items():
        r = ledger[(tid,)]
        equal(r["energy_mwh"], j.energy_mwh, "requested work", 1e-12)
        require(
            (j.arrival, j.deadline, j.origin_site)
            == tuple(int(r[k]) for k in ("arrival", "deadline", "origin_site")),
            f"job metadata {tid}",
        )
        trace = deliveries[tid]
        value = sum(e[2] for e in trace)
        tol = job_tol(j.energy_mwh)
        equal(value, r["executed_mwh"], f"job ledger {tid}", tol)
        require(value <= j.energy_mwh + tol, f"overdelivery {tid}")
        if profile is not None and mode in ("S0", "S2"):
            trace_by_hour = np.zeros(24)
            for _, t, v in trace:
                trace_by_hour[t] += v
            require(
                np.all(trace_by_hour <= np.asarray(profile[tid]) + tol), f"fixed time moved {tid}"
            )
        gap = abs(j.energy_mwh - value)
        done += int(value > 0 and gap <= tol)
        worst = max(worst, gap)
        if trace:
            when = min(e[1] for e in trace)
            waits.append(when - j.arrival)
            dest = int(r["assigned_site"])
            require({e[0] for e in trace} == {dest}, f"site lock {tid}")
            if dest != j.origin_site:
                transferred += j.data_gb
                move[dest, j.arrival] += j.data_gb
                links[j.origin_site, dest, j.arrival] += j.data_gb
    return (
        dict(
            jobs=len(ids),
            complete_jobs=done,
            max_job_gap_mwh=worst,
            delivered_mwh=float(by_site.sum()),
            transfer_gb=transferred,
            wait95=float(np.percentile(waits, 95)) if waits else None,
        ),
        by_site,
        move,
        links,
    )


def vector(r, pattern, n):
    return np.array([number(r[pattern % i]) for i in range(1, n + 1)])


def attributes(net, pg, ren_bus, ef, flow, demand, site_bus):
    """Two RHS solve of receiving-end proportional sharing in physical units."""
    source = np.zeros((net.nbus, 2))
    np.add.at(source[:, 0], net.gen_idx, pg * ef)
    source[:, 1] = ren_bus
    production = ren_bus.copy()
    np.add.at(production, net.gen_idx, pg)
    left = flow["branch_p_from_mw"]
    right = flow["branch_loss_mw"] - left
    require(np.min(flow["branch_loss_mw"]) >= -1e-6, "negative branch loss")
    sending = np.where(left >= right, net.f, net.t)
    receiving = np.where(left >= right, net.t, net.f)
    imported = -np.minimum(left, right)
    valid = imported > 1e-6
    imports = np.zeros((net.nbus, net.nbus))
    np.add.at(imports, (receiving[valid], sending[valid]), imported[valid])
    incoming = production + imports.sum(axis=1)
    matrix = np.diag(incoming) - imports
    blank = incoming < 1e-9
    matrix[blank] = np.eye(net.nbus)[blank]
    source[blank] = 0.0
    concentration = np.linalg.solve(matrix, source)
    return demand @ concentration[site_bus]


def limits(net, pf, previous):
    pg, qg, vm = pf["pg"], pf["qg"], pf["vm"]
    loading = np.maximum(pf["branch_s_from_mva"], pf["branch_s_to_mva"]) / net.rate
    tests = dict(
        p_excess_mw=np.max(np.maximum(pg - net.pmax, net.pmin - pg)),
        q_excess_mvar=np.max(np.maximum(qg - net.gen[:, 3], net.gen[:, 4] - qg)),
        ramp_excess_mw=0.0 if previous is None else np.max(abs(pg - previous) - net.ramp),
        voltage_excess_pu=np.max(np.maximum(vm - net.vmax, net.vmin - vm)),
        loading_excess=np.max(loading) - 1,
    )
    for k, v in tests.items():
        limit = 1e-9 if k in ("voltage_excess_pu", "loading_excess") else 1e-6
        require(v <= limit, f"{k} = {v:.12g}")
    return {k: max(0.0, float(v)) for k, v in tests.items()}


def replay_hour(sc, s, d, entry, previous):
    """Regenerate AC injections from the original site and renewable schedules."""
    net = sc.net
    t = int(s["slot"])
    ren = vector(s, "ren_%d_mw", len(sc.renewables))
    demand = vector(d, "site_%d_net_mw", sc.n_sites)
    equal(demand.sum(), s["dc_load_mw"], "site demand")
    available = np.array([r.available_mw[t] for r in sc.renewables])
    require(np.all(ren >= -1e-6) and np.all(ren <= available + 1e-6), "renewable bounds")
    spill = (available - ren).sum()
    equal(spill, s["curtail_mwh"], "renewable balance")
    gen = vector(entry, "new_pg_%d_mw", net.ngen)
    vset = vector(entry, "vset_%d_pu", net.ngen)
    require(
        np.all(vset >= net.vmin[net.gen_idx] - 1e-9)
        and np.all(vset <= net.vmax[net.gen_idx] + 1e-9),
        "generator voltage setpoint",
    )
    require(flag(entry["converged"]), "saved non-converged flow")
    equal(
        vector(entry, "old_pg_%d_mw", net.ngen),
        vector(s, "pg_%d_mw", net.ngen),
        "raw generator anchors",
    )
    equal(ren.sum(), entry["renewable_mw"], "frozen renewable injection")
    equal(demand.sum(), entry["dc_load_mw"], "frozen site demand")
    equal(spill, entry["curtail_mwh"], "frozen spill")
    site_bus = np.array([net.idx[site["bus"]] for site in sc.sites])
    ren_bus = np.zeros(net.nbus)
    np.add.at(ren_bus, [net.idx[r.bus] for r in sc.renewables], ren)
    pd = sc.base_load_mw[t] - ren_bus
    qd = sc.base_q_mvar[t].copy()
    np.add.at(pd, site_bus, demand)
    np.add.at(qd, site_bus, 0.10 * demand.clip(min=0))
    params = sc.cfg["ac_feedback"]
    pf = net.ac_power_flow(
        gen, pd=pd, qd=qd, vset=vset, tol=params["pf_tol"], max_iter=params["pf_max_iter"]
    )
    require(pf["converged"], "AC did not converge")
    pg = pf["pg"]
    equal(pg, gen, "AC generator output")
    equal(pf["vm"], vector(entry, "vm_%d_pu", net.nbus), "AC voltage vector")
    equal(pf["branch_loss_mw"].sum(), entry["loss_mw"], "AC losses")
    for end in ("from", "to"):
        equal(
            np.max(pf[f"branch_s_{end}_mva"] / net.rate),
            entry["loading_" + end],
            "terminal loading",
        )
    equal(pf["qg"], vector(entry, "qg_%d_mvar", net.ngen), "AC reactive output")
    worst = limits(net, pf, previous)
    # Check the complex nodal balance as well as the system's active-power balance.
    injection = -pd - 1j * qd
    np.add.at(injection, net.gen_idx, pg + 1j * pf["qg"])
    mis = injection - (pf["bus_p_inj_mw"] + 1j * pf["bus_q_inj_mvar"])
    worst["max_nodal_error_mva"] = float(abs(mis).max())
    worst["balance_error_mw"] = abs(float(pg.sum() - pd.sum() - pf["branch_loss_mw"].sum()))
    require(max(worst.values()) <= 1e-5, "AC balance")
    ef = np.array(sc.cfg["generation"]["emission_factor_t_per_mwh"])
    carbon, green = attributes(net, pg, ren_bus, ef, pf, demand, site_bus)
    totals = dict(
        generation_cost_cny=(net.c2 * pg**2 + net.c1 * pg + net.c0).sum(),
        emissions_t=ef @ pg,
        dc_carbon_t=carbon,
        green_mwh=green,
    )
    for key, value in dict(
        **totals, min_vm=min(pf["vm"]), max_vm=max(pf["vm"]), max_loading=max(pf["branch_loading"])
    ).items():
        equal(value, entry[key], key)
    totals.update(
        dc_energy_mwh=demand.sum(),
        curtailment_mwh=spill,
        renewable_accepted_mwh=ren.sum(),
        renewable_available_mwh=available.sum(),
    )
    return pg, totals, worst


def sites_check(sc, dispatch, slots, jobs, delivered, move, links, require_delivery):
    cfg = sc.cfg["workload"]
    transfer = move * cfg["migration_energy_mwh_per_gb"]
    for (a, b, _), gb in links.items():
        require(gb <= sc.wan_bandwidth_gb_per_h[a, b] + 1e-6, "migration capacity")
    costs = dict(
        server_cost_cny=0.0,
        storage_cost_cny=0.0,
        migration_cost_cny=jobs["transfer_gb"] * cfg["migration_cost_cny_per_gb"],
    )
    both = 0
    for t, row in enumerate(dispatch):
        equal(transfer[:, t].sum(), slots[t]["migration_mwh"], "migration at arrival", 1e-8)
        for i, site in enumerate(sc.sites):

            def prop(key):
                return number(row[f"site_{i+1}_{key}"])

            on = prop("servers")
            costs["server_cost_cny"] += site["server_cost_cny_per_server_h"] * on
            useful = sc.interactive_mwh[i, t] + delivered[i, t] + transfer[i, t]
            load = (on * site["p_idle_kw_per_server"] / 1000 + useful) * site["pue"]
            for label, kind in [("batt", "battery"), ("ice", "ice")]:
                ch, dis = prop(label + "_ch_mw"), prop(label + "_dis")
                both += int(min(ch, dis) > 1e-6)
                load += ch - dis
                costs["storage_cost_cny"] += (ch + dis) * site[kind]["cost_cny_per_mwh"]
            if require_delivery:
                require(
                    useful <= on * site["p_load_kw_per_server"] / 1000 + 1e-6,
                    "server energy capacity",
                )
                equal(load, prop("net_mw"), "site net power", 1e-5)
    return costs, both


def check_arm(sc, folder, row, raw, checks, records, profile=None):
    mode = row["treatment"]
    require(sc.slots == 24 and sc.dt == 1, "expected 24 hourly slots")
    for key in ("input_hash", "non_grid_hash", "status", "protocol", "requested_mwh"):
        require(row[key] == raw[key], f"changed metadata {key}")
    result = load(folder / "result.json")
    require(
        result["status"] == row["status"]
        and result["input_hash"] == row["input_hash"]
        and result["protocol"] == row["protocol"],
        "wrong cell origin",
    )
    eligible = flag(row["eligible"])
    if row["status"] != "executed":
        require(
            not eligible
            and not records
            and checks is None
            and row["status"] in ("no_fixed_reference", "day_ahead_failed"),
            "invalid unexecuted record",
        )
        return dict(eligible=False, hours=0, certified_hours=0, jobs=0, complete_jobs=0)
    require(checks is not None, "missing power check")
    slots = read(folder / "slots.csv")
    dispatch = read(folder / "dispatch.csv")
    for items in (slots, dispatch, records):
        require([int(r["slot"]) for r in items] == list(range(24)), "missing/duplicate hour")
    jobs, delivered, move, links = job_check(
        read(folder / "tasks.csv"),
        read(folder / "execution.csv"),
        sc.tasks,
        mode,
        sc.n_sites,
        profile=profile,
    )
    equal(jobs["complete_jobs"], row["tasks_on_time"], "on-time count", 0)
    equal(jobs["delivered_mwh"], row["batch_executed_mwh"], "executed useful work", 1e-8)
    if jobs["wait95"] is not None:
        equal(jobs["wait95"], row["p95_start_wait_h"], "wait P95")
    costs, both = sites_check(
        sc, dispatch, slots, jobs, delivered, move, links, flag(raw["eligible"])
    )
    for k, v in costs.items():
        equal(v, row[k], k)
    if flag(raw["eligible"]):
        require(
            jobs["complete_jobs"] == jobs["jobs"]
            and number(row["interactive_shed_mwh"]) <= 1e-6
            and number(row["strict_site_mwh"]) < 1e-6
            and number(row["failure_fallback_slots"]) == 0,
            "incomplete service",
        )
    summed, maxima = Counter(), defaultdict(float)
    previous = None
    unverified = 0
    for s, d, record in zip(slots, dispatch, records):
        if not flag(record["recovered"]):
            require(not eligible and record["reason"].strip(), "unexplained rejected hour")
            unverified += 1
            previous = vector(record, "new_pg_%d_mw", sc.net.ngen)
            continue
        try:
            previous, totals, worst = replay_hour(sc, s, d, record, previous)
        except Exception as e:
            raise ValueError(f"slot {s['slot']}: {e}") from e
        summed.update(totals)
        for k, v in worst.items():
            maxima[k] = max(maxima[k], v)
    require(unverified == int(checks["unresolved_slots"]), "invalid rejection count")
    require(
        unverified == int(row["unresolved_slots"])
        and flag(row["final_ac_verified"]) == (unverified == 0),
        "final AC status",
    )
    require(
        eligible == flag(checks["eligible"]) == (flag(raw["eligible"]) and unverified == 0),
        "incorrect eligibility",
    )
    if not unverified:
        summed["dc_green_energy_mwh"] = summed.pop("green_mwh")
        summed["dc_carbon_responsibility_t"] = summed.pop("dc_carbon_t")
        summed["dc_green_matching_rate"] = summed["dc_green_energy_mwh"] / summed["dc_energy_mwh"]
        summed["total_cost_cny"] = summed["generation_cost_cny"] + sum(costs.values())
        summed["total_cost_incl_sla_cny"] = summed["total_cost_cny"] + number(
            row["sla_penalty_cny"]
        )
        summed["executed_emissions_t"] = summed["emissions_t"]
        summed["ac_min_vm_after"] = min(number(v["min_vm"]) for v in records)
        summed["ac_max_vm_after"] = max(number(v["max_vm"]) for v in records)
        summed["ac_max_loading_after"] = max(number(v["max_loading"]) for v in records)
        for k, v in summed.items():
            equal(v, row[k], f"final {k}", 1e-5)
    return dict(
        eligible=eligible,
        jobs_verified=jobs["complete_jobs"] == jobs["jobs"],
        hours=24,
        certified_hours=24 - unverified,
        storage_bidirectional=both,
        **jobs,
        **maxima,
    )


def inspect_case(args):
    g, case, arms, amounts = args
    _, sc = make_case(g, case)
    expected = fingerprint(sc)
    folder = OUT / g / case.name
    saved = load(folder / "S0/input.json")
    total = sum(j.energy_mwh for j in sc.tasks)
    if amounts:
        total = verify_input(saved["tasks"], amounts, case.scale)
    result = []
    for row, raw, checks, records in arms:
        mode = row["treatment"]
        try:
            require(row["input_hash"] == expected, "input hash")
            equal(row["requested_mwh"], total, "requested MWh", 1e-10)
            require(
                (saved["profile"] is None) == (row["status"] == "no_fixed_reference"),
                "missing baseline declaration",
            )
            values = check_arm(sc, folder / mode, row, raw, checks, records, saved["profile"])
            result.append(
                dict(
                    group=g,
                    case=case.name,
                    treatment=mode,
                    status=row["status"],
                    requested_mwh=total,
                    **values,
                )
            )
        except Exception as e:
            raise ValueError(f"{g}/{case.name}/{mode}: {e}") from e
    return result


def census(raw, final, checks, hourly, matrix, protocol):
    keys = ("group", "case", "treatment")
    expected = {(g, c.name, m) for g, c, modes in matrix for m in modes}
    r, f, c = [index(tab, *keys) for tab in (raw, final, checks)]
    require(len(expected) == 562 and expected == r.keys() == f.keys(), "matrix coverage")
    require({v["protocol"] for v in r.values()} == {protocol}, "incompatible protocol")
    executed = {k for k in expected if r[k]["status"] == "executed"}
    slots = defaultdict(list)
    for row in hourly:
        slots[tuple(row[key] for key in keys)].append(row)
    require(executed == c.keys() == slots.keys(), "mismatched AC scope")
    batch = {}
    for k in expected:
        rec = sorted(slots.get(k, []), key=lambda v: int(v["slot"]))
        batch[k] = f[k], r[k], c.get(k), rec
    return batch


def check_probe(row):
    status = row["status"]
    no_incumbent = (
        status == "INFEASIBLE" or status == "NO_SOLUTION" or status.startswith("NO_SOLUTION_")
    )
    if not row["cost"]:
        require(
            no_incumbent and not row["emissions"] and not row["curtailment"],
            "unclassified frontier point",
        )
        return
    require(not no_incumbent and status, "infeasible point reported as feasible")
    cost = number(row["cost"])
    emissions = number(row["emissions"])
    require(number(row["curtailment"]) >= -1e-6, "negative spill")
    if row["cost_limit"]:
        require(
            cost <= number(row["cost_limit"]) + 0.001
            and emissions <= number(row["emission_limit"]) + 0.0001,
            "frontier cap",
        )


def other_experiments():
    """The 39-bus extension retains its own denominator. No Q certificate for it."""
    probes = []
    for case in ("regular", "congested", "p80_l100", "2023-04-10"):
        rows = read(OUT / "frontier" / (case + ".csv"))
        labels = {"fixed", "least_cost", "least_carbon", "min_spill"}
        labels.update(
            f"c{c:g}_a{a:g}" for c in (1.0, 1.05, 1.2, 1.5) for a in (0.0, 0.25, 0.5, 0.75, 1.0)
        )
        require(len(rows) == 24 and {r["label"] for r in rows} == labels, "frontier coverage")
        for r in rows:
            check_probe(r)
        probes.extend(rows)
    from .extension39 import inputs

    ext = OUT / "extension39"
    rows = index(read(ext / "summary.csv"), "case", "treatment")
    require(len(rows) == 12, "39-bus extension coverage")
    diagnostics = []
    for case in ("base", "stress"):
        _, sc, _ = inputs(case)
        n = sc.net
        for mode in ("S0", "S1", "S2", "S3", "S4", "NoAC"):
            r = rows[case, mode]
            d = dict(
                case=case,
                treatment=mode,
                status=r["status"],
                original_eligible=flag(r["eligible"]),
            )
            if r["status"] == "executed":
                folder = ext / case / mode
                pg = np.array(
                    [vector(row, "pg_%d_mw", n.ngen) for row in read(folder / "slots.csv")]
                )
                require(len(pg) == 24, "39-bus hours")
                p = np.maximum(n.pmin - pg, pg - n.pmax)
                ramp = abs(np.diff(pg, axis=0)) - n.ramp
                tasks, *_ = job_check(
                    read(folder / "tasks.csv"),
                    read(folder / "execution.csv"),
                    sc.tasks,
                    mode,
                    sc.n_sites,
                )
                d.update(
                    p_excess_hours=int((p.max(axis=1) > 1e-6).sum()),
                    ramp_excess_steps=int((ramp.max(axis=1) > 1e-6).sum()),
                    same_service=(
                        tasks["complete_jobs"] == tasks["jobs"]
                        and number(r["interactive_shed_mwh"]) <= 1e-6
                    ),
                    **tasks,
                )
            diagnostics.append(d)
    return Counter(r["status"] for r in probes), diagnostics


def run(workers, main_only=False):
    src, dest = OUT / "analysis", OUT / "acceptance"
    if main_only:
        dest = OUT / "acceptance_main"
    dest.mkdir(exist_ok=True)
    paths = [
        src / f"{k}.csv" for k in ("summary", "verified_summary", "power_check", "power_hourly")
    ]
    matrix = list(experiment_matrix())
    stamp = protocol_hash()
    batch = census(*(read(p) for p in paths), matrix, stamp)
    base = ROOT / "data_processed"
    amounts = converted(read(base / "alibaba_v2020_24h.csv"))
    require(len(amounts) == 30, "public source coverage")
    amount = verify_input(read(base / "alibaba_v2020_24h_mwh.csv"), amounts, 1.0)
    jobs = [
        (g, c, [batch[g, c.name, m] for m in modes], amounts if g in ("weather", "scale") else {})
        for g, c, modes in matrix
    ]
    require(sum(bool(job[3]) for job in jobs) == 85, "public coverage")
    front, ext = (None, []) if main_only else other_experiments()
    inspected = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, rows in enumerate(pool.map(inspect_case, jobs), 1):
            inspected.extend(rows)
            if not i % 20:
                print(f"Independent replay {i}/{len(jobs)} cases", flush=True)
    export(dest / "cells.csv", inspected)
    if not main_only:
        export(dest / "extension39_diagnostics.csv", ext)
    totals = {
        key: sum(r[key] for r in inspected)
        for key in ("eligible", "jobs", "complete_jobs", "hours", "certified_hours")
    }
    peak = {
        key: max(r.get(key, 0) for r in inspected)
        for key in (
            "p_excess_mw",
            "q_excess_mvar",
            "ramp_excess_mw",
            "voltage_excess_pu",
            "loading_excess",
            "max_nodal_error_mva",
            "balance_error_mw",
            "max_job_gap_mwh",
        )
    }
    require(totals["eligible"] > 0, "no eligible runs")
    return dict(
        evidence_valid=True,
        scope="five_site" if main_only else "full",
        protocol=stamp,
        public_cases=85,
        public_jobs=len(amounts),
        public_mwh=amount,
        rows=len(inspected),
        counts=Counter(x["status"] for x in inspected),
        **totals,
        unresolved_hours=totals["hours"] - totals["certified_hours"],
        max_observed=peak,
        frontier_counts=front,
        separate_extension_rows=len(ext),
        sha256={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--main-only", action="store_true")
    args = parser.parse_args()
    dest = OUT / ("acceptance_main" if args.main_only else "acceptance")
    dest.mkdir(parents=True, exist_ok=True)
    status = dest / "acceptance.json"
    status.write_text('{"evidence_valid": false, "status": "running"}', encoding="utf-8")
    try:
        report = run(args.workers, args.main_only)
    except Exception as e:
        status.write_text(
            json.dumps(dict(evidence_valid=False, error=str(e)), indent=2), encoding="utf-8"
        )
        raise
    status.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(status.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
