"""Jointly admissible useful-work shifts, with the grid held at S0's spill profile."""
import gurobipy as gp
from gurobipy import GRB
import numpy as np

from .audit_controlled import read_csv, read_json, require, equal
from .controlled import OUT
from .runner import write_csv


def maximize_overlap(inputs, spill):
    """Return the maximal overlap and optimal hourly batch trace, never a grid prediction."""
    T = inputs["slots"]
    jobs = inputs["tasks"]
    dt = 1.0  # hourly controlled cases only
    base = np.sum(list(inputs["profile"].values()), axis=0)
    # Keep sub-Wh jobs well clear of the absolute solver tolerance.
    unit = 1e6 if base.sum() < 1 else 1.0
    base = base * unit
    spill = np.maximum(spill, 0) * unit
    with gp.Model("time_match") as m:
        m.Params.OutputFlag = 0
        m.Params.Threads = 1
        m.Params.MIPGap = 1e-7
        m.Params.IntFeasTol = 1e-9
        m.Params.FeasibilityTol = 1e-9
        m.Params.IntegralityFocus = 1
        x = {}
        for task in jobs:
            key = task["task_id"]
            window = range(task["arrival"], task["deadline"] + 1)
            for t in window:
                x[key, t] = m.addVar(ub=task["energy_mwh"] * unit)
            m.addConstr(gp.quicksum(x[key, t] for t in window) == task["energy_mwh"] * unit)
        overlap = m.addVars(T, lb=0)
        for t in range(T):
            for site, spec in enumerate(inputs["sites"]):
                usable = (
                    inputs["capacity"][site][t] * spec["p_load_kw_per_server"] * dt / 1000
                    - inputs["interactive"][site][t]
                )
                m.addConstr(
                    gp.quicksum(
                        x[j["task_id"], t]
                        for j in jobs
                        if j["origin_site"] == site and (j["task_id"], t) in x
                    )
                    <= max(usable, 0.0) * unit
                )
            work = gp.quicksum(v for (_, k), v in x.items() if k == t)
            # With active=0 the bound reduces to overlap <= work and <=0.
            # With active=1 the hour has a nonnegative net increase.
            active = m.addVar(vtype=GRB.BINARY)
            max_increment = (
                sum(job["energy_mwh"] for job in jobs if (job["task_id"], t) in x) * unit - base[t]
            )
            m.addConstr(overlap[t] <= min(spill[t], max(0.0, max_increment)) * active)
            m.addConstr(overlap[t] <= work - base[t] * active)
        m.setObjective(overlap.sum(), GRB.MAXIMIZE)
        m.optimize()
        require(m.Status == GRB.OPTIMAL, "time-match MILP did not converge")
        trace = np.array([sum(v.X for (k, u), v in x.items() if u == t) for t in range(T)])
        for job in jobs:
            served = sum(v.X for (k, _), v in x.items() if k == job["task_id"])
            equal(served, job["energy_mwh"] * unit, "overlap job conservation", tol=1e-8)
        equal(trace.sum(), base.sum(), "overlap workload conservation", tol=1e-7)
        actual = np.minimum(np.maximum(trace - base, 0), spill).sum()
        equal(actual, m.ObjVal, "overlap objective")
        return float(actual / unit), trace / unit


def match_table(data):
    by_case = {}
    source = data / "verified_summary.csv"
    if not source.exists():
        require(data != OUT / "analysis", "verify generator limits before time matching")
        source = data / "summary.csv"
    for row in read_csv(source):
        if row["group"] not in ("main", "weather") or row["eligible"] != "True":
            continue
        by_case.setdefault((row["group"], row["case"]), {})[row["treatment"]] = row
    output = []
    for (group, case), modes in by_case.items():
        if not {"S0", "S1"}.issubset(modes):
            continue
        folder = OUT / group / case
        a, b = [read_csv(folder / k / "slots.csv") for k in ("S0", "S1")]
        inputs = read_json(folder / "S0/input.json")
        q = np.array([float(r["curtail_mwh"]) for r in a])
        load = np.array([float(r["batch_exec_mwh"]) for r in a])
        observed = np.array([float(r["batch_exec_mwh"]) for r in b])
        tol = 1e-10 if load.sum() < 1 else 1e-5
        equal(load, np.sum(list(inputs["profile"].values()), axis=0), "reference fixed hours", tol=tol)
        opt, trace = maximize_overlap(inputs, q)
        realized = np.minimum(np.maximum(q, 0), np.maximum(observed - load, 0)).sum()
        require(realized <= opt + tol, "observed shift exceeds joint optimum")
        output.append(
            dict(
                group=group,
                case=case,
                reference_spill=q.sum(),
                overlap_mwh=opt,
                eta_time=opt / q.sum() if q.sum() > 1e-6 else None,
                observed_overlap_mwh=realized,
                realized_avoided_mwh=q.sum() - float(modes["S1"]["curtailment_mwh"]),
            )
        )
        write_csv(
            data / "overlap" / (case + ".csv"),
            [
                dict(
                    slot=t,
                    spill_mwh=q[t],
                    fixed_mwh=load[t],
                    observed_mwh=observed[t],
                    max_overlap_plan_mwh=trace[t],
                )
                for t in range(len(q))
            ],
        )
    write_csv(data / "temporal_match.csv", output)
    return output


if __name__ == "__main__":
    print(len(match_table(OUT / "analysis")), "time-matching scenarios")
