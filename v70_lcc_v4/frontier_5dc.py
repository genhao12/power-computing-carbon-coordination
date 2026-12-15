"""Day-ahead epsilon constraints, separate from the realized AC accounting."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import copy
from dataclasses import replace
from functools import partial

import numpy as np

from .controlled import Case, OUT, fixed_reference, make_case, fingerprint
from .model import DispatchControls, SolveInputs, solve_horizon, _gen_cost_pieces
from .runner import write_csv, write_json

SCENARIOS = [
    ("main", Case("regular")),
    ("main", Case("congested", stress=True)),
    ("line", Case("p80_l100", penetration=80)),
    ("weather", Case("2023-04-10", date="2023-04-10")),
]
DEST = OUT / "frontier"
REFERENCE_LIMIT = 60.0
POINT_LIMIT = 15.0


def positive_seconds(value):
    seconds = float(value)
    if not np.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError("expected a positive, finite number of seconds")
    return seconds


def outcome(status, feasible):
    """Preserve the solver status alongside a conservative interpretation."""
    if feasible:
        return "optimal" if status == "OPTIMAL" else "incumbent"
    if status == "INFEASIBLE":
        return "proven_infeasible"
    # In particular Gurobi status 4 is INF_OR_UNBD and 9 is TIME_LIMIT.
    return "no_incumbent_unknown"


def operating_cost(cfg, sc, res):
    # Reprice at physical output; arbitrary segment variables can be non-minimal
    # if the objective only values curtailment.
    total = sum(res.terms[k] for k in ("storage_cost_cny", "migration_cost_cny", "server_cost_cny"))
    for g, pieces in enumerate(_gen_cost_pieces(sc.net, cfg)):
        rest = np.maximum(res.pg[g] - sc.net.pmin[g], 0)
        total += len(rest) * pieces["offset"]
        for width, slope in zip(pieces["width"], pieces["slope"]):
            take = np.minimum(rest, width)
            total += float(take.sum()) * slope
            rest -= take
    return float(total)


def optimize(cfg, sc, reference, label, objective, cap_c=None, cap_e=None, fixed=False,
             reference_limit=REFERENCE_LIMIT):
    profile, servers = reference
    cfg = copy.deepcopy(cfg)
    if fixed:
        sc = copy.copy(sc)
        sc.tasks = [replace(job, migratable=False) for job in sc.tasks]
    cfg["objective"].update(
        w_cost=float(objective == "cost"),
        w_curtail=float(objective == "curt"),
        w_emissions=float(objective == "emissions"),
        w_nodal=0.0,
    )
    ctrl = DispatchControls(
        capacity=servers if fixed else None,
        server_hours=servers.sum() * sc.dt,
        fixed_time=profile if fixed else None,
        da_cost_limit=cap_c,
        da_emission_limit=cap_e,
        minimize_curtailment=objective == "curt",
    )
    inp = SolveInputs(
        mode="da",
        horizon=list(range(sc.slots)),
        controls=ctrl,
        use_forecast=True,
        task_remaining={t.task_id: t.energy_mwh for t in sc.tasks},
        loss_allowance_mw=0.03 * sc.base_load_forecast_mw.sum(axis=1),
        threads=1,
        time_limit=(positive_seconds(reference_limit)
                    if label in ("least_cost", "least_carbon") else POINT_LIMIT),
        mip_gap=1e-4,
    )
    res = solve_horizon(cfg, sc, inp)
    row = dict(
        case=sc.name,
        input_hash=fingerprint(sc),
        label=label,
        objective=objective,
        status=res.status,
        outcome=outcome(res.status, res.feasible),
        time_limit_s=inp.time_limit,
        runtime_s=res.runtime,
        solver_runtime_s=res.gurobi_runtime,
        requested_gap=inp.mip_gap,
        requested_mwh=sum(t.energy_mwh for t in sc.tasks),
        cost_limit=cap_c,
        emission_limit=cap_e,
        cost=None,
        emissions=None,
        curtailment=None,
        bound=None,
        upper_bound=None,
        mipgap=None,
        server_hours=None,
        nondominated=False,
    )
    if res.feasible:
        row.update(
            cost=operating_cost(cfg, sc, res),
            emissions=res.emissions_t.sum(),
            curtailment=max(0.0, float(res.curtail_mwh.sum())),
            bound=res.terms["lower_bound"],
            upper_bound=res.objective,
            mipgap=res.terms["mip_gap"],
            server_hours=res.server_count.sum() * sc.dt,
        )
        if not np.isfinite([row["bound"], row["upper_bound"]]).all():
            raise ValueError("non-finite DA objective bounds")
        if row["bound"] > row["upper_bound"] + 1e-6:
            raise ValueError("DA lower bound exceeds incumbent")
        if (
            (cap_c is not None and row["cost"] > cap_c + 1e-3)
            or (cap_e is not None and row["emissions"] > cap_e + 1e-4)
            or row["server_hours"] > ctrl.server_hours + 1e-3
        ):
            raise ValueError("violated DA limit: %r" % row)
    return row


def mark_frontier(rows):
    # Do not mix the fixed baseline or failed probes into the flexible frontier.
    ok = [r for r in rows if r["cost"] is not None and r["label"] != "fixed"]

    def vector(r):
        return np.round([r["curtailment"], r["emissions"], r["cost"]], 5)

    for a in ok:
        a["nondominated"] = not any(
            np.all(vector(b) <= vector(a)) and np.any(vector(b) < vector(a)) for b in ok
        )


def potential_bounds(base, best):
    # A dual bound may exceed its own incumbent by a few floating-point ulps.
    # Use zero for differences below solver precision. Larger mismatches fail.
    for row in (base, best):
        if row["bound"] > row["curtailment"] + 1e-6:
            raise ValueError("DA dual bound exceeds its incumbent")
    low = max(0.0, base["bound"] - best["curtailment"])
    high = max(0.0, base["curtailment"] - best["bound"])
    return {k: (0.0 if v < 1e-9 else v) for k, v in (("lower_mwh", low), ("upper_mwh", high))}


def counts(rows):
    return dict(
        total=len(rows),
        by_status=dict(Counter(r["status"] for r in rows)),
        by_outcome=dict(Counter(r["outcome"] for r in rows)),
        limited_with_incumbent=sum(r["status"] == "TIME_LIMIT" for r in rows),
        limited_without_incumbent=sum(r["status"] == "NO_SOLUTION_9" for r in rows),
        solver_runtime_s=sum(r["solver_runtime_s"] for r in rows),
    )


def scan(item, reference_limit=REFERENCE_LIMIT):
    group, case = item
    cfg, sc = make_case(group, case)
    ref = fixed_reference(sc)
    # The baseline and the flexible solution both minimize spill. The full
    # baseline trace is admissible for the flexible model at the same limits.
    base = optimize(cfg, sc, ref, "fixed", "curt", fixed=True)
    cheap = optimize(cfg, sc, ref, "least_cost", "cost", reference_limit=reference_limit)
    clean = optimize(cfg, sc, ref, "least_carbon", "emissions", reference_limit=reference_limit)
    best = optimize(cfg, sc, ref, "min_spill", "curt")
    rows = [base, cheap, clean, best]
    if any(r["cost"] is None for r in rows):
        write_csv(DEST / (case.name + ".csv"), rows)
        raise RuntimeError("missing DA reference in %s" % case.name)
    for c in (1.0, 1.05, 1.2, 1.5):
        for alpha in (0.0, 0.25, 0.5, 0.75, 1.0):
            limit = clean["emissions"] + alpha * (cheap["emissions"] - clean["emissions"])
            rows.append(
                optimize(
                    cfg,
                    sc,
                    ref,
                    "c%g_a%g" % (c, alpha),
                    "curt",
                    cap_c=c * cheap["cost"] + 1e-4,
                    cap_e=limit + 1e-5,
                )
            )
    mark_frontier(rows)
    write_csv(DEST / (case.name + ".csv"), rows)
    return dict(
        case=case.name,
        fixed_mwh=base["curtailment"],
        flex_mwh=best["curtailment"],
        estimated_potential_mwh=base["curtailment"] - best["curtailment"],
        **potential_bounds(base, best),
        probes=len(rows) - 4,
        feasible=sum(r["cost"] is not None for r in rows[4:]),
        limited=sum(r["status"] == "TIME_LIMIT" for r in rows),
        reference_counts=counts(rows[:4]),
        probe_counts=counts(rows[4:]),
        references={r["label"]: {
            "objective": r["objective"], "status": r["status"], "lower_bound": r["bound"],
            "upper_bound": r["upper_bound"], "mipgap": r["mipgap"],
            "time_limit_s": r["time_limit_s"], "solver_runtime_s": r["solver_runtime_s"],
        } for r in rows[:4]},
    )


def acceptance(results):
    """Audit coverage and distinguish missing incumbents from infeasibility."""
    if Counter(r["case"] for r in results) != Counter(c.name for _, c in SCENARIOS):
        raise ValueError("frontier scenario coverage")
    summary = {"cases": len(results), "total": 0}
    for key, expected in (("reference_counts", 4), ("probe_counts", 20)):
        status, outcomes = Counter(), Counter()
        for r in results:
            c = r[key]
            if not (c["total"] == sum(c["by_status"].values())
                    == sum(c["by_outcome"].values()) == expected):
                raise ValueError("frontier coverage in " + r["case"])
            n = c["by_outcome"].get("optimal", 0) + c["by_outcome"].get("incumbent", 0)
            if n != (4 if key == "reference_counts" else r["feasible"]):
                raise ValueError("frontier incumbent count in " + r["case"])
            status.update(c["by_status"])
            outcomes.update(c["by_outcome"])
        summary[key] = dict(total=sum(status.values()), by_status=dict(status),
                            by_outcome=dict(outcomes))
        summary["total"] += sum(status.values())
    summary["coverage_complete"] = True
    summary["all_references_optimal"] = (
        summary["reference_counts"]["by_outcome"].get("optimal", 0) == 4 * len(results)
    )
    return summary


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--reference-limit", type=positive_seconds, default=REFERENCE_LIMIT,
                   help="Seconds for least-cost and least-carbon references (default 60)")
    args = p.parse_args()
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        results = list(executor.map(partial(scan, reference_limit=args.reference_limit), SCENARIOS))
    summary = acceptance(results)
    write_json(DEST / "potential.json", results)
    write_json(DEST / "acceptance.json", summary)
    print(summary)


if __name__ == "__main__":
    main()
