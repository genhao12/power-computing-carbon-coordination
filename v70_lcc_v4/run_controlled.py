"""Run independent cells in results/controlled_5dc_v2 and checkpoint their evidence."""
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

from .controlled import (CONFIG, OUT, ROOT, experiment_matrix, make_case, fingerprint,
                         fixed_reference, treatment)
from .runner import (_dispatch_rows, _nodal_rows, _slot_rows, _task_schedule_rows,
                     _gurobi_version, write_csv, write_json)


def protocol_hash():
    code = Path(__file__).parent
    sources = [code / (name + ".py") for name in (
        "controlled", "model", "runner", "config", "scenario", "scenario_public",
        "data_io/era5", "data_io/alibaba_v2020", "ac_feedback", "carbon", "network14", "dro_reserve", "run_controlled")]
    sources += [CONFIG / x for x in ("base_5dc.json", "stress_5dc.json")]
    sources += [ROOT / "data_processed" / x for x in ("alibaba_v2020_24h_mwh.csv", "wgan_scenarios_v4.npz")]
    sources += sorted((ROOT / "data_raw/era5").glob("*.json"))
    h = hashlib.sha256()
    for f in sources:
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()


def checkpoint_valid(m, stamp):
    if m["protocol"] == stamp:
        return True
    # The first batch was started before the correction of post-fallback
    # bookkeeping. Reuse requires an explicitly recorded pair of revisions.
    receipt = OUT / "provenance" / "fallback_revision.json"
    if not receipt.exists():
        return False
    rev = json.loads(receipt.read_text(encoding="utf-8"))
    if (m["protocol"], stamp) != (rev["before"], rev["after"]):
        return False
    if m["status"] != "executed":
        return m["status"] in ("no_fixed_reference", "day_ahead_failed")
    return (m["fallback_shed_batch_mwh"] == 0 and m["interactive_shed_mwh"] == 0
            and abs(m["total_cost_incl_sla_cny"] - m["total_cost_cny"] - m["sla_penalty_cny"]) < 1e-6)


def evidence(path, sc, arm, profile):
    slots = _slot_rows(arm)
    dispatch = _dispatch_rows(arm)
    for row, detail, s in zip(slots, dispatch, arm["slots"]):
        row["available_mwh"] = s["avail_mwh"]
        row["secure"] = s["final_secure"]
        row["strict_site_mwh"] = s["strict_site_mwh"]
        row["ac_branch"] = s["ac_after"]["max_loading_branch"]
        for i in range(sc.n_sites):
            for key in ("batt_dis", "ice_dis", "batt_soc_end", "ice_soc_end"):
                detail["site_%s_%s" % (i+1, key)] = s[key][i]
            detail["site_%s_batch_mwh" % (i+1)] = sum(a[i,s["slot"]] for a in arm["task_exec"].values())
    tasks = arm["task_rows"]
    for row in tasks:
        tid = row["task_id"]
        row["assigned_site"] = arm["assigned_sites"].get(tid)
        occupied = np.where(arm["task_exec"][tid].sum(axis=0) > 1e-12)[0]
        row["turnaround_h"] = (int(occupied[-1])+1-row["arrival"]) * sc.dt if len(occupied) and row["on_time"] else None
        row["start_wait_h"] = (int(occupied[0])-row["arrival"])*sc.dt if len(occupied) else None
        row["migration_overhead_mwh"] = (row["data_gb"] * sc.cfg["workload"]["migration_energy_mwh_per_gb"]
                                          if tid in arm["mig_charged"] else 0.0)
    write_csv(path/"tasks.csv", tasks)
    write_csv(path/"execution.csv", _task_schedule_rows(arm))
    write_csv(path/"slots.csv", slots)
    write_csv(path/"dispatch.csv", dispatch)
    write_csv(path/"nodal.csv", _nodal_rows(arm))
    write_json(path/"runtime.json", arm["runtime"])
    write_json(path/"day_ahead.json", arm["da"])
    waits = [t["start_wait_h"] for t in tasks if t["start_wait_h"] is not None]
    m = arm["metrics"]
    m["p95_start_wait_h"] = np.percentile(waits, 95) if waits else None
    m["mean_start_wait_h"] = np.mean(waits) if waits else None
    m["on_time_ratio"] = m["tasks_on_time"]/len(tasks)
    m["migration_jobs"] = len(arm["mig_charged"])
    m["time_limit_solves"] = arm["runtime"]["solver_status_counts"].get("TIME_LIMIT", 0)
    m["unserved_mwh"] = m["batch_dropped_mwh"] + m["interactive_shed_mwh"]
    m["emissions_per_batch_mwh"] = (m["emissions_t"]/m["batch_executed_mwh"]
                                     if m["batch_executed_mwh"] else None)
    m["dc_share_of_emissions"] = m["dc_carbon_responsibility_t"]/m["emissions_t"] if m["emissions_t"] else None
    m["max_time_deviation"] = max(np.max(np.abs(arm["task_exec"][k].sum(axis=0) - v))
                                  for k, v in profile.items())
    return m


def run_point(group, case, mode, stamp):
    logging.disable(logging.WARNING)
    path = OUT/group/case.name/mode
    path.mkdir(parents=True, exist_ok=True)
    cfg, sc = make_case(group, case)
    ref = fixed_reference(sc)
    record = dict(group=group, case=case.name, treatment=mode, protocol=stamp,
                  input_hash=fingerprint(sc), non_grid_hash=fingerprint(sc, False),
                  requested_mwh=sc.metadata["total_batch_mwh"], gurobi=_gurobi_version())
    if mode == "S0":
        write_json(path/"input.json", dict(
            case=asdict(case), slots=sc.slots, sites=sc.sites, tasks=[asdict(t) for t in sc.tasks],
            rate=sc.net.rate, available=[r.available_mw for r in sc.renewables],
            forecast=[r.forecast_mw for r in sc.renewables], interactive=sc.interactive_mwh,
            profile=ref[0] if ref else None, capacity=ref[1] if ref else None,
            solver=cfg["solver"], objective=cfg["objective"]))
    if ref is None:
        record["status"] = "no_fixed_reference"
    else:
        arm = treatment(cfg, sc, ref, mode)
        if arm.get("failed"):
            record.update(status="day_ahead_failed", reason=arm["reason"])
            write_json(path/"runtime.json", arm["runtime"])
        else:
            record.update(evidence(path, sc, arm, ref[0]))
            record["status"] = "executed"
    # Publish the checkpoint last. A worker interrupted earlier can be retried.
    write_json(path/"result.tmp", record)
    os.replace(path/"result.tmp", path/"result.json")
    return record["status"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--groups", nargs="+", choices=["main","weather","scale","line","window","price"])
    p.add_argument("--cases", nargs="+")
    p.add_argument("--workers", type=int, default=10)
    args = p.parse_args()
    stamp = protocol_hash()
    pending = []
    for group, case, modes in experiment_matrix():
        if (args.groups and group not in args.groups) or (args.cases and case.name not in args.cases):
            continue
        for mode in modes:
            path = OUT/group/case.name/mode/"result.json"
            if path.exists():
                old = json.loads(path.read_text(encoding="utf-8"))
                if checkpoint_valid(old, stamp):
                    continue
                raise RuntimeError("incompatible checkpoint: %s" % path)
            pending.append((group,case,mode,stamp))
    # Get the diagnostic and both paired controls first, then distribute long cases.
    pending.sort(key=lambda j: (j[1].name!="2023-04-10", j[0]!="main", j[0]!="weather"))
    print("Pending cells:",len(pending),"protocol:",stamp,flush=True)
    errors = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(run_point,*job):job for job in pending}
        for i, f in enumerate(as_completed(futures),1):
            group, case, mode, _ = futures[f]
            try:
                status = f.result()
            except Exception:
                errors.append((group,case.name,mode,traceback.format_exc()))
                print(errors[-1],flush=True)
                if len(errors) >= 4:
                    for other in futures:
                        other.cancel()
                    break
            else:
                if i%10==0 or i<10 or i==len(futures):
                    print(i,group,case.name,mode,status,flush=True)
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
