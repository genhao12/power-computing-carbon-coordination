"""Replay the published correction ledger and reconcile the resulting daily values."""
from collections import defaultdict
import hashlib

import numpy as np

from .audit_controlled import read_csv, read_json, equal, require
from .controlled import OUT, CONFIG
from .network14 import Network
from .runner import write_json

DATA = OUT / "analysis"


def key(row):
    return (row["group"], row["case"], row["treatment"])


def validate(data=DATA):
    initial = read_csv(data / "summary.csv")
    updated = read_csv(data / "verified_summary.csv")
    require([key(r) for r in initial] == [key(r) for r in updated], "incomplete verified set")
    ledger = defaultdict(dict)
    for x in read_csv(data / "power_corrections.csv"):
        t = int(x["slot"])
        require(
            t not in ledger[key(x)] and 0 <= t < 24, "bad correction"
        )
        ledger[key(x)][t] = x
    grid = Network()
    hourly = defaultdict(dict)
    for h in read_csv(data / "power_hourly.csv"):
        t = int(h["slot"])
        require(t not in hourly[key(h)] and 0 <= t < 24, "bad hourly key")
        hourly[key(h)][t] = h
        if h["recovered"] == "True":
            q = np.array([float(h[f"qg_{i+1}_mvar"]) for i in range(grid.ngen)])
            require(np.all(q >= grid.gen[:,4] - 1e-6) and np.all(q <= grid.gen[:,3] + 1e-6),
                    "generator Mvar bounds")
        else:
            require(h["reason"] and h["recovered"] == "False", "missing AC failure reason")
        if h["changed"] == "True" or h["recovered"] == "False":
            require(ledger.get(key(h), {}).get(t) == h, "correction differs from hourly trace")
    cfg = read_json(CONFIG / "base_5dc.json")
    factors = np.array(cfg["generation"]["emission_factor_t_per_mwh"])
    counts = dict(
        verified_days=0,
        verified_hours=0,
        original_bound_violations=0,
        corrected_hours=0,
        original_cases_affected=0,
        original_q_violations=0,
        excluded_ac_days=0,
        unresolved_slots=0,
    )
    for r in updated:
        if r["status"] != "executed":
            continue
        changes = ledger.pop(key(r), {})
        day = hourly.pop(key(r), {})
        require(len(day) == 24, "incomplete hourly evidence")
        count_bad = sum(x["recovered"] != "True" for x in day.values())
        require(count_bad == int(r["unresolved_slots"]), "hourly verdict mismatch")
        counts["original_q_violations"] += sum(float(h["raw_q_excess_mvar"]) > 1e-6 for h in day.values())
        if count_bad:
            require(r["eligible"] == "False", "unverified day included")
            counts["unresolved_slots"] += count_bad
            counts["excluded_ac_days"] += 1
            continue
        pg, dc, green = [], [], []
        rows = read_csv(OUT.joinpath(*key(r)) / "slots.csv")
        require(len(rows) == 24, "short day")
        violations = 0
        for s in rows:
            t = int(s["slot"])
            power = np.array([float(s[f"pg_{i+1}_mw"]) for i in range(grid.ngen)])
            if min(power - grid.pmin) < -1e-6 or max(power - grid.pmax) > 1e-6:
                violations += 1
            patch = changes.get(t)
            if patch:
                equal(
                    power,
                    [float(patch[f"old_pg_{i+1}_mw"]) for i in range(grid.ngen)],
                    "wrong source trace",
                )
                power = np.array([float(patch[f"new_pg_{i+1}_mw"]) for i in range(grid.ngen)])
                dc.append(float(patch["dc_carbon_t"]))
                green.append(float(patch["green_mwh"]))
                require(
                    float(patch["max_loading"]) <= 1 + 1e-9
                    and float(patch["min_vm"]) >= grid.vmin.min() - 1e-9
                    and float(patch["max_vm"]) <= grid.vmax.max() + 1e-9,
                    "corrected grid limits",
                )
            else:
                dc.append(float(s["dc_carbon_t"]))
                green.append(float(s["green_matching"]) * float(s["dc_load_mw"]))
            pg.append(power)
        a = np.array(pg)
        require(
            np.all(a >= grid.pmin - 1e-6) and np.all(a <= grid.pmax + 1e-6), "generator MW bounds"
        )
        require(np.all(np.abs(np.diff(a, axis=0)) <= grid.ramp + 1e-6), "generator ramp")
        equal(violations, int(r["bounds_violated_slots"]), "flagged count")
        equal((a @ factors).sum(), float(r["emissions_t"]), "final emissions")
        cost = (grid.c2 * a**2 + grid.c1 * a + grid.c0).sum()
        equal(cost, float(r["generation_cost_cny"]), "generation cost")
        equal(
            cost + sum(float(r[k + "_cost_cny"]) for k in ("migration", "server", "storage")),
            float(r["total_cost_cny"]),
            "operating cost",
        )
        equal(sum(dc), float(r["dc_carbon_responsibility_t"]), "site carbon")
        equal(sum(green), float(r["dc_green_energy_mwh"]), "site renewables")
        counts["verified_days"] += 1
        counts["verified_hours"] += len(rows)
        counts["original_bound_violations"] += violations
        counts["original_cases_affected"] += int(violations > 0)
        counts["corrected_hours"] += len(changes)
    require(not ledger and not hourly, "unmatched correction or hourly trace")
    counts["sha256"] = {
        name: hashlib.sha256((data / name).read_bytes()).hexdigest()
        for name in (
            "summary.csv",
            "verified_summary.csv",
            "power_corrections.csv",
            "power_check.csv",
            "power_hourly.csv",
        )
    }
    write_json(data / "power_audit.json", counts)
    print({k: v for k, v in counts.items() if k != "sha256"})
    return counts


if __name__ == "__main__":
    validate()
