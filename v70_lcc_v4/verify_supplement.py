# -*- coding: utf-8 -*-
"""Independent replay of the saved V3 supplement cells (no re-solving)."""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import supplement as sup
from .audit_controlled import audit_executed, read_csv, read_json
from .run_supplement import protocol_hash
from .verify_generation import verify_day
from .runner import write_csv, write_json

ROOT = Path(__file__).resolve().parents[1]
OUT = sup.OUT


def case_from_record(r):
    return sup.Case(
        name=r["case"], block=int(r["block"]), kind=r["kind"],
        scale=int(r["scale"]), corridor=float(r["corridor"]),
        penetration=int(r["penetration"]),
        line19=(None if r.get("line19") in (None, "") else float(r["line19"])),
        line14=(None if r.get("line14") in (None, "") else float(r["line14"])),
        delay=int(r.get("delay_slots") or 0),
    )


def check_one(item):
    p, stamp = item
    r = read_json(p)
    out = dict(path=str(Path(p).relative_to(OUT)), experiment=r.get("experiment"),
               case=r.get("case"), treatment=r.get("treatment"),
               status=r.get("status"), eligible=r.get("eligible"),
               protocol_ok=r.get("protocol") == stamp)
    if not out["protocol_ok"]:
        out["error"] = "protocol mismatch"
        return out
    if r.get("status") != "executed":
        out["ok"] = False
        out["error"] = "not executed"
        return out
    folder = Path(p).parent
    try:
        case = case_from_record(r)
        cfg, sc = sup.make_case(case)
        out["input_hash_ok"] = (r.get("input_hash") == sup.fingerprint(sc))
        ref = sup.fixed_reference(sc)
        label = r["treatment"]
        audit_mode = label
        if label.startswith("S4_delay"):
            audit_mode = "S4"
        if label == "EqualHours":
            audit_mode = "S4"
        slots = read_csv(folder / "slots.csv")
        dispatch = read_csv(folder / "dispatch.csv")
        info = dict(r)
        info["eligible"] = True
        info["status"] = "executed"
        status, hours = verify_day(cfg, sc, info, slots, dispatch)
        # The saved result stores verify_day metrics, while slots.csv retains
        # the pre-replay trace. Build a slot-consistent record only for the
        # structural audit; saved-vs-replay is compared below.
        au = dict(r)
        au["emissions_t"] = sum(float(x["emissions_t"]) for x in slots)
        au["dc_carbon_responsibility_t"] = sum(float(x["dc_carbon_t"]) for x in slots)
        au["dc_energy_mwh"] = sum(float(x["dc_load_mw"]) for x in slots)
        au["curtailment_mwh"] = sum(float(x["curtail_mwh"]) for x in slots)
        au["migration_overhead_mwh"] = sum(float(x["migration_mwh"]) for x in slots)
        au["total_cost_cny"] = (
            sum(float(x["gen_cost_cny"]) + float(x["server_cost_cny"])
                + float(x["storage_cost_cny"]) for x in slots)
            + float(r.get("migration_cost_cny") or 0.0))
        au["total_cost_incl_sla_cny"] = (
            float(au["total_cost_cny"]) + float(au.get("sla_penalty_cny") or 0.0))
        accepted = audit_executed(sc, ref, audit_mode, folder, au, site_tol=1e-6)
        def close(a, b, tol=1e-8):
            if a is None or b is None:
                return a is None and b is None
            return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(b)))
        out.update(
            audit_accepted=bool(accepted),
            replay_eligible=bool(status.get("eligible")),
            replay_unresolved=int(status.get("unresolved_slots", 0)),
            replay_curtailment_mwh=status.get("curtailment_mwh"),
            saved_curtailment_mwh=r.get("curtailment_mwh"),
            curtail_match=close(status.get("curtailment_mwh"), r.get("curtailment_mwh"), 1e-9),
            replay_emissions_t=status.get("emissions_t"),
            saved_emissions_t=r.get("emissions_t"),
            emissions_match=close(status.get("emissions_t"), r.get("emissions_t"), 1e-6),
            dc_carbon_match=close(status.get("dc_carbon_responsibility_t"),
                                  r.get("dc_carbon_responsibility_t"), 1e-6),
            total_cost_match=close(status.get("total_cost_cny"), r.get("total_cost_cny"), 1e-8),
            generation_cost_match=close(status.get("generation_cost_cny"),
                                        r.get("generation_cost_cny"), 1e-8),
            dc_green_energy_match=close(status.get("dc_green_energy_mwh"),
                                        r.get("dc_green_energy_mwh"), 1e-6),
            replay_reason=status.get("reason"),
            saved_reason=r.get("reason"),
            delay_rule_limited=r.get("delay_rule_limited"),
        )
        base_ok = (out["input_hash_ok"] and out["audit_accepted"]
                   and out["replay_eligible"] == out["eligible"]
                   and out["curtail_match"])
        if out["replay_eligible"]:
            out["ok"] = bool(base_ok and out["emissions_match"]
                             and out["dc_carbon_match"] and out["total_cost_match"]
                             and out["generation_cost_match"]
                             and out["dc_green_energy_match"])
        else:
            # An ineligible execution has no verified emission/cost values by
            # design; require the replay to reproduce the failure reason.
            out["ok"] = bool(base_ok and out["replay_reason"] == out["saved_reason"])
    except Exception as exc:
        out["ok"] = False
        out["error"] = "%s: %s" % (type(exc).__name__, exc)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    stamp = protocol_hash()
    paths = sorted(OUT.glob("*/*/*/result.json"))
    if args.limit:
        paths = paths[:args.limit]
    items = [(str(p), stamp) for p in paths]
    rows = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for row in pool.map(check_one, items):
            rows.append(row)
            print(row.get("experiment"), row.get("case"), row.get("treatment"),
                  row.get("ok"), row.get("error", ""), flush=True)
    write_csv(OUT / "verification.csv", rows,
              list(dict.fromkeys(k for r in rows for k in r)))
    good = sum(bool(r.get("ok")) for r in rows)
    print("verified", good, "of", len(rows), "protocol", stamp)


if __name__ == "__main__":
    main()
