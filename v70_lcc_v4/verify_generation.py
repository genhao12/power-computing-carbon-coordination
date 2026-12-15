"""Full AC execution gate for frozen renewable, site-load and service traces."""
import argparse
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from .ac_feedback import ac_audit, _prepare_loads
from .ac_recovery import FixedInjectionAC
from .audit_controlled import equal, read_csv, read_json, require
from .controlled import OUT, experiment_matrix, make_case
from .runner import write_csv, cef_for_slot

DATA = OUT / "analysis"
TOL = 1e-6
GRID_TOL = 1e-9
BALANCE_TOL = 1e-5


def within(pg, net):
    return bool(np.all(pg >= net.pmin - TOL) and np.all(pg <= net.pmax + TOL))


def rebalance(cfg, sc, t, pg, ren, sites):
    """Propose a MW transfer only. The full AC execution gate is separate."""
    net = sc.net
    assert net.gen_bus[0] == 1
    fixed = np.clip(pg, net.pmin, net.pmax)
    for cap in (None, 1.02, 1.01, 1.00, 0.99, 0.98, 1.04, 1.05):
        voltage = (
            None
            if cap is None
            else (np.minimum(net.vset, cap) if cap <= 1.03 else np.maximum(net.vset, cap))
        )
        for first in (None, *np.argsort(-pg[1:]) + 1):
            guess = fixed.copy()
            slack = pg[0] if cap is None else None
            for _ in range(6):
                if slack is not None:
                    delta = slack - np.clip(slack, net.pmin[0] + 1e-4, net.pmax[0] - 1e-4)
                    if abs(delta) > 0:
                        room = np.maximum(0, net.pmax - guess if delta > 0 else guess - net.pmin)
                        room[0] = 0
                        if first is not None:
                            room[:first] = 0
                            room[first + 1 :] = 0
                        if room.sum() + TOL < abs(delta) or room.sum() < 1e-9:
                            break
                        guess += delta * room / room.sum()
                report = ac_audit(cfg, sc, t, guess, ren, sites, vset=voltage, violation_tol=1e-9)
                if not report["converged"]:
                    break
                if within(report["pg"], net):
                    if not report["has_violation"]:
                        return report, cap
                    break
                slack = report["pg"][0]
            if slack is None:
                break
    return None, None


def _vector(row, prefix, n, suffix="_mw"):
    return np.array([float(row[f"{prefix}{i+1}{suffix}"]) for i in range(n)])


def _voltage(net, cap):
    if cap is None:
        return net.vset.copy()
    return np.minimum(net.vset, cap) if cap <= 1.03 else np.maximum(net.vset, cap)


def _replay(cfg, sc, t, pg, ren, sites, slot):
    """Recover the original voltage policy by matching all archived AC metrics."""
    names = ("min_vm", "max_vm", "max_loading")
    best = None
    for cap in (None, 1.02, 1.01, 1., .99, .98, 1.04, 1.05):
        voltage = _voltage(sc.net, cap)
        report = ac_audit(cfg, sc, t, pg, ren, sites, vset=voltage, violation_tol=GRID_TOL)
        error = max(abs(report["pg"] - pg).max(),
                    *(abs(report[k] - float(slot["ac_" + k + "_after"])) for k in names))
        if best is None or error < best[0]:
            best = (error, report, voltage)
        if report["converged"] and error <= TOL:
            return error, report, voltage
    return best


def _excess(v, low, high):
    return float(np.maximum(0., np.maximum(low - v, v - high)).max())


def limits(net, report, vset, pd, qd, prev):
    """Check actual injections (including the slack), voltages and both line ends."""
    pg, qg, vm = report["pg"], report["qg"], report["vm"]
    p = _excess(pg, net.pmin, net.pmax)
    q = _excess(qg, net.gen[:, 4], net.gen[:, 3])
    v = _excess(vm, net.vmin, net.vmax)
    vs = _excess(vset, net.vmin[net.gen_idx], net.vmax[net.gen_idx])
    ramp = 0. if prev is None else float(np.maximum(abs(pg - prev) - net.ramp, 0).max())
    fr = float(np.max(report["branch_s_from_mva"] / net.rate))
    to = float(np.max(report["branch_s_to_mva"] / net.rate))
    loss = report["total_loss_mw"]
    balance = abs(pg.sum() - pd.sum() - loss)
    # Check residuals even when the PF reports convergence on a prior PV/PQ pass.
    res = report["ac_result"]
    pbus, qbus = -pd.copy(), -qd.copy()
    np.add.at(pbus, net.gen_idx, pg)
    np.add.at(qbus, net.gen_idx, qg)
    pres = abs(res["bus_p_inj_mw"] - pbus).max()
    qres = abs(res["bus_q_inj_mvar"] - qbus).max()
    values = dict(p_excess_mw=p, q_excess_mvar=q, ramp_excess_mw=ramp,
                  vm_excess_pu=v, vset_excess_pu=vs, loading_from=fr, loading_to=to,
                  balance_error_mw=balance, bus_p_error_mw=pres, bus_q_error_mvar=qres)
    faults = [name for name, bad in (
        ("non_finite", not np.isfinite(list(values.values())).all()),
        ("pf_not_converged", not report["converged"]),
        ("active_bounds", p > TOL),
        ("reactive_bounds", q > TOL),
        ("adjacent_ramp", ramp > TOL),
        ("bus_voltage", v > GRID_TOL),
        ("generator_setpoint", vs > GRID_TOL),
        ("thermal", max(fr, to) > 1. + GRID_TOL),
        ("power_balance", max(balance, pres, qres) > BALANCE_TOL),
    ) if bad]
    return values, faults


def _recover(cfg, sc, t, raw, ren, sites, pd, qd, prev):
    net = sc.net
    low, high = net.pmin.copy(), net.pmax.copy()
    if prev is not None:
        low = np.maximum(low, prev - net.ramp)
        high = np.minimum(high, prev + net.ramp)
    proposal = FixedInjectionAC(net, pd, qd, raw, low, high).solve()
    if proposal is not None:
        p, voltage = proposal
        ac = ac_audit(cfg, sc, t, p, ren, sites, vset=voltage, violation_tol=GRID_TOL)
        if not limits(net, ac, voltage, pd, qd, prev)[1]:
            return ac, voltage, "ac_projection"
    # The legacy P-transfer search is a backup proposal only. Its own checks
    # are insufficient for acceptance. Always apply the same full AC gate.
    if not within(raw["pg"], net):
        ac, cap = rebalance(cfg, sc, t, raw["pg"], ren, sites)
        voltage = _voltage(net, cap)
        if ac is not None and not limits(net, ac, voltage, pd, qd, prev)[1]:
            return ac, voltage, "active_transfer"
    return None


def verify_day(cfg, sc, source, slots, dispatch):
    """Use only the previously executed P as a ramp anchor, with no day-wrap."""
    net = sc.net
    require(sc.dt == 1, "expected hourly fixed dispatch")
    require(len(slots) == len(dispatch) == sc.slots, "partial day")
    key = {k: source[k] for k in ("group", "case", "treatment")}
    ef = np.array(cfg["generation"]["emission_factor_t_per_mwh"])
    rows = []
    prev = oldprev = None
    for t, (s, d) in enumerate(zip(slots, dispatch)):
        require(int(s["slot"]) == int(d["slot"]) == t, "noncontiguous hours")
        pg = _vector(s, "pg_", net.ngen)
        ren = _vector(s, "ren_", len(sc.renewables))
        sites = _vector(d, "site_", sc.n_sites, "_net_mw")
        equal(sites.sum(), float(s["dc_load_mw"]), "fixed load")
        pd, qd = _prepare_loads(sc, t, sites, ren)
        replay_err, raw, original_v = _replay(cfg, sc, t, pg, ren, sites, s)
        original, _ = limits(net, raw, original_v, pd, qd, oldprev)
        original["p_excess_mw"] = _excess(pg, net.pmin, net.pmax)
        ac, voltage, method = raw, original_v, "unchanged"
        metrics, faults = limits(net, ac, voltage, pd, qd, prev)
        if not raw["converged"] or not np.isfinite(replay_err) or replay_err > TOL:
            faults.append("unmatched_original_pf")
        elif faults:
            try:
                corrected = _recover(cfg, sc, t, raw, ren, sites, pd, qd, prev)
            except (np.linalg.LinAlgError, FloatingPointError) as exc:
                # Preserve the failed hour and distinguish numerical failure
                # from a mathematical certificate of infeasibility.
                faults.append("numerical_" + type(exc).__name__)
                corrected = None
            if corrected is not None:
                ac, voltage, method = corrected
                metrics, faults = limits(net, ac, voltage, pd, qd, prev)
            else:
                faults.append("no_verified_local_recovery")
        power = ac["pg"]
        row = dict(
            **key, slot=t, recovered=not faults, reason="|".join(faults),
            method=method if not faults else "failed",
            changed=method != "unchanged", voltage_cap=None,
            original_replay_error=replay_err,
            raw_p_excess_mw=original["p_excess_mw"],
            raw_q_excess_mvar=original["q_excess_mvar"],
            raw_ramp_excess_mw=original["ramp_excess_mw"],
            converged=ac["converged"], **metrics,
            min_vm=ac["min_vm"], max_vm=ac["max_vm"], max_loading=ac["max_loading"],
            max_loading_branch=ac["max_loading_branch"], loss_mw=ac["total_loss_mw"],
            dc_load_mw=sites.sum(), renewable_mw=ren.sum(), curtail_mwh=float(s["curtail_mwh"]),
            **{f"old_pg_{i+1}_mw": v for i,v in enumerate(pg)},
            **{f"old_qg_{i+1}_mvar": v for i,v in enumerate(raw["qg"])},
            **{f"old_vset_{i+1}_pu": v for i,v in enumerate(original_v)},
            **{f"new_pg_{i+1}_mw": v for i,v in enumerate(power)},
            **{f"qg_{i+1}_mvar": v for i,v in enumerate(ac["qg"])},
            **{f"vset_{i+1}_pu": v for i,v in enumerate(voltage)},
            **{f"vm_{i+1}_pu": v for i,v in enumerate(ac["vm"])},
        )
        if not faults:
            cef = cef_for_slot(cfg, sc, t, power, ren, sites, ac)
            row.update(
                emissions_t=float(power @ ef),
                generation_cost_cny=float((net.c2 * power**2 + net.c1 * power + net.c0).sum()),
                dc_carbon_t=cef["dc_carbon_t_per_h"],
                green_mwh=cef["green_dc_mwh_per_h"],
            )
        # A failed hour stays visible and excludes its whole day from pairing.
        # Its candidate is the diagnostic anchor for the next adjacent ramp.
        prev, oldprev = power, pg
        rows.append(row)

    unresolved = [s for s in rows if not s["recovered"]]
    status = dict(
        **key, bounds_violated_slots=sum(s["raw_p_excess_mw"] > TOL for s in rows),
        q_bounds_violated_slots=sum(s["raw_q_excess_mvar"] > TOL for s in rows),
        ramp_violated_slots=sum(s["raw_ramp_excess_mw"] > TOL for s in rows),
        corrected_slots=sum(s["changed"] for s in rows),
        unresolved_slots=len(unresolved), eligible=(str(source["eligible"]) == "True" and not unresolved),
        reason=";".join(f'{s["slot"]}:{s["reason"]}' for s in unresolved),
        p_excess_mw=max(s["p_excess_mw"] for s in rows),
        q_excess_mvar=max(s["q_excess_mvar"] for s in rows),
        ramp_excess_mw=max(s["ramp_excess_mw"] for s in rows),
        curtailment_mwh=sum(s["curtail_mwh"] for s in rows),
    )
    equal(status["curtailment_mwh"], float(source["curtailment_mwh"]), "fixed wind and solar")
    if not unresolved:
        green = sum(s["green_mwh"] for s in rows)
        cost = sum(s["generation_cost_cny"] for s in rows)
        dc_energy = sum(s["dc_load_mw"] for s in rows)
        equal(dc_energy, float(source["dc_energy_mwh"]), "fixed site energy")
        status.update(
            emissions_t=sum(s["emissions_t"] for s in rows), generation_cost_cny=cost,
            dc_carbon_responsibility_t=sum(s["dc_carbon_t"] for s in rows),
            dc_green_energy_mwh=green, dc_green_matching_rate=green/dc_energy,
            ac_min_vm_after=min(s["min_vm"] for s in rows),
            ac_max_vm_after=max(s["max_vm"] for s in rows),
            ac_max_loading_after=max(s["max_loading"] for s in rows),
            total_cost_cny=float(source["total_cost_cny"]) - float(source["generation_cost_cny"]) + cost,
            **{f"pg_{i+1}_mwh": sum(s[f"new_pg_{i+1}_mw"] for s in rows) for i in range(net.ngen)},
        )
    return status, rows


def point(job):
    group, case, records = job
    cfg, sc = make_case(group, case)
    summaries, details = [], []
    for row in records:
        root = OUT / group / case.name / row["treatment"]
        status, hourly = verify_day(cfg, sc, row, read_csv(root/"slots.csv"), read_csv(root/"dispatch.csv"))
        summaries.append(status)
        details.extend(hourly)
    return summaries, details


def verify(workers):
    audit = read_json(DATA / "audit.json")
    require(audit["complete"], "audit the primary run first")
    rows = read_csv(DATA / "summary.csv")
    jobs = []
    for group, case, modes in experiment_matrix():
        records = [
            r
            for r in rows
            if r["group"] == group and r["case"] == case.name and r["status"] == "executed"
        ]
        if records:
            jobs.append((group, case, records))
    out, detail = [], []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for i, (s, d) in enumerate(pool.map(point, jobs), 1):
            out.extend(s)
            detail.extend(d)
            if i % 20 == 0 or i == 2:
                print(i, len(out), len(detail), sum(r["unresolved_slots"] for r in out), flush=True)
    require(len(out) == audit["statuses"]["executed"], "incomplete generator check")
    require(len(detail) == len(out) * 24, "missing AC hours")
    corrections = [r for r in detail if r["changed"] or not r["recovered"]]
    for name, items in (("power_check", out), ("power_hourly", detail),
                        ("power_corrections", corrections)):
        fields = list(dict.fromkeys(k for r in (out if name == "power_check" else detail) for k in r))
        write_csv(DATA / (name + ".csv"), items, fields)
    print(
        "Checked",
        len(out),
        "cases,",
        len(detail),
        "hours,", len(corrections), "changed or flagged,",
        sum(r["unresolved_slots"] for r in out),
        "unresolved",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workers", type=int, default=4)
    verify(p.parse_args().workers)
