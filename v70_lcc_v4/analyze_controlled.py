"""Within-input contrasts, exact decomposition, weather uncertainty and risk."""
import argparse
from collections import defaultdict

import numpy as np

from .audit_controlled import read_json, read_csv, require, equal
from .controlled import BASIC, OUT, experiment_matrix
from .runner import write_csv, write_json

DATA = OUT / "analysis"
EFFECTS = dict(
    spill="curtailment_mwh",
    carbon="emissions_t",
    dc_carbon="dc_carbon_responsibility_t",
    energy="dc_energy_mwh",
    green="dc_green_energy_mwh",
    match="dc_green_matching_rate",
    cost="total_cost_cny",
    server_h="da_capacity_total_server_h",
    wait="mean_start_wait_h",
    candidate="curtail_candidate_mwh",
    feedback="curtail_feedback_mwh",
)
TOL = 1e-6


def decompose(q):
    """Positive numbers = avoided MWh. Identity holds separately on every day."""
    fixed, temporal, spatial, both, joint = q
    parts = dict(
        time=fixed - temporal,
        space=fixed - spatial,
        interaction=temporal + spatial - fixed - both,
        servers=both - joint,
    )
    equal(sum(parts.values()), fixed - joint, "non-additive decomposition")
    return dict(**parts, total=fixed - joint)


def describe(values):
    """Pair first, then bootstrap whole days with replacement."""
    x = np.asarray(values, float)
    if len(x) == 0:
        raise ValueError("no valid pairs")
    rng = np.random.default_rng(2026)
    means = x[rng.integers(0, len(x), size=(50000, len(x)))].mean(axis=1)
    low, high = np.quantile(means, [0.025, 0.975])
    # Empirical expected shortfall: use exactly 5% mass, including a fractional day.
    order = np.sort(x)[::-1]
    weight = np.clip(0.05 * len(x) - np.arange(len(x)), 0, 1)
    return dict(
        n=len(x),
        mean=x.mean(),
        median=np.median(x),
        p95=np.quantile(x, 0.95),
        cvar95=order @ weight / weight.sum(),
        low95=low,
        high95=high,
        decrease=int(sum(x < -TOL)),
        increase=int(sum(x > TOL)),
        tied=int(sum(abs(x) <= TOL)),
        positive_sum=x[x > 0].sum(),
        negative_sum=x[x < 0].sum(),
        minimum=x.min(),
        maximum=x.max(),
    )


def compare(index, before, after):
    a, b = index.get(before), index.get(after)
    if not a or not b or a["eligible"] != "True" or b["eligible"] != "True":
        return None
    require(a["input_hash"] == b["input_hash"], "mismatched inputs")
    delta = {name: float(b[col]) - float(a[col]) for name, col in EFFECTS.items()}
    delta["ac_change"] = delta["feedback"] - delta["candidate"]
    delta["execution_change"] = delta["spill"] - delta["feedback"]
    return delta


def service_screen(shortlist, fixed):
    """Count feasible policies within a day. The paper counts days with a positive count."""
    improved = [
        r for r in shortlist if float(r["curtailment_mwh"]) < float(fixed["curtailment_mwh"]) - TOL
    ]
    return dict(
        improved=len(improved),
        **{
            f"improved_wait_{hours}h": sum(
                float(r["p95_start_wait_h"]) <= hours + TOL for r in improved
            )
            for hours in (0, 1, 2, 3)
        },
    )


def capacity_witness(inputs):
    """Find an interval whose compulsory origin-site work exceeds full capacity."""
    best = None
    for s, site in enumerate(inputs["sites"]):
        room = site["s_max"] * site["p_load_kw_per_server"] / 1000 - np.array(
            inputs["interactive"][s]
        )
        tasks = [j for j in inputs["tasks"] if j["origin_site"] == s]
        for start in range(inputs["slots"]):
            for end in range(start, inputs["slots"]):
                jobs = [j for j in tasks if j["arrival"] >= start and j["deadline"] <= end]
                required = sum(j["energy_mwh"] for j in jobs)
                available = float(room[start : end + 1].sum())
                deficit = required - available
                if deficit <= 1e-6 or (best is not None and deficit <= best["deficit_mwh"]):
                    continue
                best = dict(
                    site=site["name"],
                    bus=site["bus"],
                    first_slot=start,
                    last_slot=end,
                    compulsory_mwh=required,
                    max_batch_mwh=available,
                    deficit_mwh=deficit,
                    task_ids=" ".join(str(j["task_id"]) for j in jobs),
                )
    return best


def adjusted_rows(rows, root):
    """Use the AC-checked generator traces for every five-site paper metric."""
    checks = read_csv(root / "power_check.csv")

    def key(r):
        return (r["group"], r["case"], r["treatment"])

    lookup = {key(r): r for r in checks}
    require(
        len(checks) == len(lookup) == sum(r["status"] == "executed" for r in rows),
        "missing or duplicate generator records",
    )
    for r in rows:
        if r["status"] != "executed":
            continue
        q = lookup[key(r)]
        for k in ("unresolved_slots","bounds_violated_slots","q_bounds_violated_slots",
                  "ramp_violated_slots","corrected_slots","q_excess_mvar","p_excess_mw","ramp_excess_mw"):
            r[k] = q[k]
        r["ac_recovery_reason"] = q["reason"]
        r["final_ac_verified"] = str(int(q["unresolved_slots"]) == 0)
        if int(q["unresolved_slots"]):
            require(q["eligible"] == "False" and q["reason"], "unexplained AC failure")
            r.update(eligible="False", ac_feasible="False", cost_basis="candidate_only_unverified")
            continue
        equal(float(q["curtailment_mwh"]), float(r["curtailment_mwh"]), "fixed original renewables")
        require(max(float(q[f]) for f in ("p_excess_mw", "q_excess_mvar", "ramp_excess_mw")) <= 1e-6,
                "verified day exceeds generator bounds")
        r["eligible"] = str(q["eligible"] == "True" and r["eligible"] == "True")
        for field in (
            "emissions_t",
            "generation_cost_cny",
            "total_cost_cny",
            "dc_carbon_responsibility_t",
            "dc_green_energy_mwh",
            "dc_green_matching_rate",
            "ac_min_vm_after",
            "ac_max_vm_after",
            "ac_max_loading_after",
            "bounds_violated_slots",
            "ramp_excess_mw",
        ):
            r[field] = q[field]
        emissions = float(q["emissions_t"])
        dc = float(q["dc_carbon_responsibility_t"])
        price = float(r["carbon_price_cny_per_t"])
        r.update(
            executed_emissions_t=emissions,
            carbon_budget_used_t=emissions,
            emissions_per_batch_mwh=emissions / float(r["batch_executed_mwh"]),
            dc_share_of_emissions=dc / emissions,
            total_cost_incl_sla_cny=float(q["total_cost_cny"]) + float(r["sla_penalty_cny"]),
            carbon_price_dc_cost_cny=price * dc,
            carbon_price_system_cost_cny=price * emissions,
            carbon_price_cost_cny=price * (dc + emissions),
        )
    write_csv(root / "verified_summary.csv", rows, list(dict.fromkeys(k for r in rows for k in r)))
    return rows


def build(root=DATA, preview=False):
    audit = read_json(root / "audit.json")
    require(not audit["errors"] and (preview or audit["complete"]), "incomplete or invalid audit")
    rows = read_csv(root / "summary.csv")
    if not preview:
        rows = adjusted_rows(rows, root)
    index = defaultdict(dict)
    for r in rows:
        index[(r["group"], r["case"])][r["treatment"]] = r
    pairs, parts, risk, gate = [], [], [], []
    witnesses = []
    stats = {}
    for (group, case), cells in sorted(index.items()):
        key = dict(group=group, case=case)
        reference = next(iter(cells.values()))
        if reference["status"] == "no_fixed_reference":
            witness = capacity_witness(read_json(OUT / group / case / "S0" / "input.json"))
            require(witness is not None, f"no origin-capacity witness for {case}")
            witnesses.append(dict(**key, **witness))
        axes = {
            k: reference[k] for k in ("penetration", "scale", "delay", "share", "price", "corridor")
        }
        for before, after in (
            ("S0", "S4"),
            ("S0", "S3"),
            ("S4", "Risk"),
            ("NoPrice", "S4"),
            ("NoAC", "S4"),
        ):
            if before not in cells or after not in cells:
                continue
            delta = compare(cells, before, after)
            condition = (
                "paired"
                if delta
                else (
                    "no_fixed_reference"
                    if cells[before]["status"] == "no_fixed_reference"
                    else "unpaired"
                )
            )
            pairs.append(
                dict(**key, **axes, before=before, after=after, condition=condition, **(delta or {}))
            )
        if all(k in cells and cells[k]["eligible"] == "True" for k in BASIC):
            q = [float(cells[k]["curtailment_mwh"]) for k in BASIC]
            parts.append(dict(**key, **decompose(q)))
        if group not in ("main", "weather") or not cells.get("S0", {}).get("eligible") == "True":
            continue
        # These are ex-post screens of executed policies, not an optimization with perfect forecasts.
        for reduction in (0, 0.01, 0.02, 0.03):
            for premium in (0, 0.05, 0.10):
                shortlist = [
                    r
                    for k, r in cells.items()
                    if k in BASIC
                    and r["eligible"] == "True"
                    and float(r["emissions_t"])
                    <= float(cells["S0"]["emissions_t"]) * (1 - reduction) + TOL
                    and float(r["total_cost_cny"])
                    <= float(cells["S0"]["total_cost_cny"]) * (1 + premium) + TOL
                ]
                best = (
                    min(shortlist, key=lambda r: float(r["curtailment_mwh"])) if shortlist else None
                )
                gate.append(
                    dict(
                        **key,
                        reduction=reduction,
                        premium=premium,
                        available=len(shortlist),
                        best=best["treatment"] if best else "",
                        spill=float(best["curtailment_mwh"]) if best else None,
                        **service_screen(shortlist, cells["S0"]),
                    )
                )
    for before, after in (("S0", "S4"), ("S0", "S3"), ("S4", "Risk"), ("NoPrice", "S4")):
        matches = [
            r
            for r in pairs
            if r["group"] == "weather"
            and r["condition"] == "paired"
            and (r["before"], r["after"]) == (before, after)
        ]
        if matches:
            stats[after + "-" + before] = {
                key: describe([r[key] for r in matches])
                for key in (*EFFECTS, "ac_change", "execution_change")
            }
    for mode in (*BASIC, "Risk", "NoPrice"):
        values = [
            r
            for r in rows
            if r["group"] == "weather" and r["treatment"] == mode and r["status"] == "executed"
            and r["eligible"] == "True"
        ]
        if not values:
            continue
        for name in ("spill", "cost", "carbon", "dc_carbon"):
            s = describe([float(r[EFFECTS[name]]) for r in values])
            risk.append(
                dict(
                    mode=mode,
                    metric=name,
                    n=s["n"],
                    eligible=sum(r["eligible"] == "True" for r in values),
                    **{k: s[k] for k in ("mean", "median", "p95", "cvar95")},
                )
            )
    weather = [r for r in parts if r["group"] == "weather"]
    if weather:
        stats["avoided_mwh"] = {
            name: describe([r[name] for r in weather])
            for name in ("time", "space", "interaction", "servers", "total")
        }
    if not preview:
        require(len(rows) == sum(len(modes) for g, c, modes in experiment_matrix()), "missing cells")
        require("S4-S0" in stats and weather, "missing weather contrasts")
    write_csv(root / "paired.csv", pairs, list(dict.fromkeys(k for row in pairs for k in row)))
    write_csv(root / "contributions.csv", parts)
    write_csv(root / "risk.csv", risk)
    write_csv(root / "execution_limits.csv", gate)
    if witnesses:
        write_csv(root / "reference_deficits.csv", witnesses)
    write_json(root / "statistics.json", stats)
    print(len(rows), "records", len(weather), "five-way days")
    return pairs, parts, stats


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--preview", action="store_true")
    preview = p.parse_args().preview
    build(OUT / "preview" if preview else DATA, preview)
