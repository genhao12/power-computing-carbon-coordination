# -*- coding: utf-8 -*-
"""E7-E9: W2 corridor rating vs task flexibility.

E7: two diagnostic days, four arms A40/B40/A48/B48.
E8: 50-day paired validation; A40/B40 reused from E3, A48/B48 newly solved.
E9: hourly W2 export / task-adjustment coincidence checks.

This script intentionally uses the existing v5 A/B group logic: A = fixed tasks,
B = flexible tasks with the A day-ahead server schedule reused.  The only new
control is the rating of branch 7-8 (W2's radial outlet): 40 MVA vs 48 MVA.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import time
from pathlib import Path

import numpy as np

from . import abc
from .config import RESULTS_ROOT, default_config
from .data_io.era5 import DATE_LIST, build_era5_scenario
from .runner import LOGGER, run_arm, setup_logging

ROOT = Path("results/v70_lcc_v5")
OUT = ROOT / "E7E9"
E7_DAYS = ["2023-03-27", "2023-12-19"]
BRANCH_W2 = 13  # zero-based; MATPOWER branch 14 = bus 7-8


def _cfg():
    cfg = default_config()
    cfg["solver"]["threads"] = int(cfg["solver"].get("threads", 4))
    return cfg


def _scenario(cfg, date, rating):
    sc = abc.prepare_scenario(build_era5_scenario(cfg, date, energy_scale=1.0))
    sc.net.rate[BRANCH_W2] = float(rating)
    sc.metadata["w2_branch_rating_mva"] = float(rating)
    return sc


def _write_csv(path, rows):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8-sig"); return
    cols = []
    for r in rows:
        for k in r:
            if k not in cols: cols.append(k)
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader(); w.writerows(rows)


def _w2_rows(sc, arm, group):
    idx = next(i for i, r in enumerate(sc.renewables) if r.name == "W2")
    rows = []
    for rec in arm.get("slots", []):
        t = int(rec["slot"])
        rows.append({"group": group, "slot": t,
                     "w2_available_mwh": float(sc.renewables[idx].available_mw[t]),
                     "w2_accepted_mwh": float(rec["ren"][idx]),
                     "batch_exec_mwh": float(rec.get("batch_exec_mwh", 0.0)),
                     "curtail_mwh": float(rec.get("curtail_exec_mwh", 0.0)),
                     "site_load_mw": float(np.sum(rec["site_net"]))})
    return rows


def _save(sc, arm, out_dir, group, extra):
    abc.write_arm_outputs(default_config(), sc, arm, out_dir, group=group, extra=extra)
    _write_csv(out_dir / "w2_slots.csv", _w2_rows(sc, arm, group))


def run_one_day(cfg, date, out_root=OUT / "E7"):
    base40 = _scenario(cfg, date, 40.0)
    _, cap, ref, _ = abc.carbon_cap_from_reference(
        cfg, base40, out_dir=out_root / date / "reference")
    # A40
    a40 = abc.run_group_arm(cfg, base40, "A", carbon_cap=cap)
    _save(base40, a40, out_root / date / "A40_fixed", "A", {"cap_t": cap, "w2_rating": 40})
    cap_a = np.asarray(a40["da"]["capacity"], dtype=float)
    # B40
    b40 = abc.run_group_arm(cfg, base40, "B", carbon_cap=cap, capacity_override=cap_a)
    _save(base40, b40, out_root / date / "B40_flexible", "B", {"cap_t": cap, "w2_rating": 40})
    # A48 / B48 use the same A40 schedule and cap, but rating 48
    base48 = _scenario(cfg, date, 48.0)
    a48 = run_arm(cfg, base48, "A48_fixed_task", carbon_cap=cap,
                  line_feedback=True, carbon_budget=True, fixed_tasks=True,
                  capacity_override=cap_a)
    _save(base48, a48, out_root / date / "A48_fixed", "A48", {"cap_t": cap, "w2_rating": 48})
    b48 = run_arm(cfg, base48, "B48_flexible_locked", carbon_cap=cap,
                  line_feedback=True, carbon_budget=True, fixed_tasks=False,
                  capacity_override=cap_a)
    _save(base48, b48, out_root / date / "B48_flexible", "B48", {"cap_t": cap, "w2_rating": 48})
    rows = []
    for label, arm in (("A40", a40), ("B40", b40), ("A48", a48), ("B48", b48)):
        m = arm.get("metrics") or {}
        rows.append({"day": date, "arm": label, "failed": bool(arm.get("failed")),
                     "curtailment_mwh": m.get("curtailment_mwh"),
                     "emissions_t": m.get("emissions_t"),
                     "batch_completion_rate": m.get("batch_completion_rate"),
                     "total_cost_cny": m.get("total_cost_cny"),
                     "ac_feasible": m.get("ac_feasible"),
                     "cap_t": cap})
    _write_csv(out_root / date / "summary.csv", rows)
    print(date, rows)


def run_e7(cfg):
    setup_logging(OUT / "logs" / "e7_logger.log")
    for d in E7_DAYS:
        run_one_day(cfg, d)


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return None


def _cap_from_e3(date):
    p = ROOT / "E3_50days" / date / "A_fixed_task" / "metrics.json"
    x = _read_json(p)
    return None if not x else x.get("cap_t")


def _cap_a_from_e3(date):
    p = ROOT / "E3_50days" / date / "A_fixed_task" / "da_capacity.csv"
    rows = list(csv.DictReader(open(p, encoding="utf-8-sig")))
    sites = ["DC-N", "DC-C", "DC-S"]
    arr = np.zeros((len(sites), len(rows)))
    for t, r in enumerate(rows):
        for s, name in enumerate(sites):
            arr[s, t] = float(r[name])
    return arr


def run_e8(cfg, shard=0, shards=1):
    setup_logging(OUT / "logs" / "e8_logger.log")
    dates = list(DATE_LIST)
    rows = []
    for i, date in enumerate(dates, 1):
        if (i - 1) % shards != shard:
            continue
        a40p = ROOT / "E3_50days" / date / "A_fixed_task" / "metrics.json"
        b40p = ROOT / "E3_50days" / date / "B_flexible_locked_schedule" / "metrics.json"
        if not (a40p.exists() and b40p.exists()):
            continue
        a40m = (_read_json(a40p) or {}).get("metrics") or {}
        b40m = (_read_json(b40p) or {}).get("metrics") or {}
        cap = _cap_from_e3(date)
        cap_a = _cap_a_from_e3(date)
        out = OUT / "E8" / date
        if (out / "B48_flexible" / "metrics.json").exists():
            pass
        else:
            base48 = _scenario(cfg, date, 48.0)
            a48 = run_arm(cfg, base48, "A48_fixed_task", carbon_cap=cap,
                          line_feedback=True, carbon_budget=True, fixed_tasks=True,
                          capacity_override=cap_a)
            _save(base48, a48, out / "A48_fixed", "A48", {"cap_t": cap, "w2_rating": 48})
            b48 = run_arm(cfg, base48, "B48_flexible_locked", carbon_cap=cap,
                          line_feedback=True, carbon_budget=True, fixed_tasks=False,
                          capacity_override=cap_a)
            _save(base48, b48, out / "B48_flexible", "B48", {"cap_t": cap, "w2_rating": 48})
        a48m = (_read_json(out / "A48_fixed" / "metrics.json") or {}).get("metrics") or {}
        b48m = (_read_json(out / "B48_flexible" / "metrics.json") or {}).get("metrics") or {}
        rows.append({"day": date, "A40_curt": a40m.get("curtailment_mwh"),
                     "B40_curt": b40m.get("curtailment_mwh"),
                     "A48_curt": a48m.get("curtailment_mwh"),
                     "B48_curt": b48m.get("curtailment_mwh"),
                     "B40_minus_A40": (b40m.get("curtailment_mwh") or 0) - (a40m.get("curtailment_mwh") or 0),
                     "B48_minus_A48": (b48m.get("curtailment_mwh") or 0) - (a48m.get("curtailment_mwh") or 0),
                     "A48_minus_A40": (a48m.get("curtailment_mwh") or 0) - (a40m.get("curtailment_mwh") or 0),
                     "B48_minus_B40": (b48m.get("curtailment_mwh") or 0) - (b40m.get("curtailment_mwh") or 0)})
        print(i, date, rows[-1])
    _write_csv(OUT / ("E8_summary_shard%d.csv" % shard), rows)


def _read_w2(date_dir):
    p = Path(date_dir) / "w2_slots.csv"
    if not p.exists():
        return None
    return list(csv.DictReader(open(p, encoding="utf-8-sig")))


def run_e9():
    rows = []
    for date in E7_DAYS:
        for arm in ("A40_fixed", "B40_flexible", "A48_fixed", "B48_flexible"):
            d = OUT / "E7" / date / arm
            w = _read_w2(d)
            if not w:
                continue
            acc = sum(float(x["w2_accepted_mwh"]) for x in w)
            avail = sum(float(x["w2_available_mwh"]) for x in w)
            rows.append({"day": date, "arm": arm, "w2_accepted_mwh": acc,
                         "w2_available_mwh": avail,
                         "w2_curt_mwh": avail - acc,
                         "hours": len(w)})
    _write_csv(OUT / "E9_summary.csv", rows)
    pair_rows = []
    pairs = [("A40_fixed", "B40_flexible", "B40-A40 task flexibility at 40"),
             ("A48_fixed", "B48_flexible", "B48-A48 task flexibility at 48"),
             ("A40_fixed", "A48_fixed", "A48-A40 rating 40->48"),
             ("B40_flexible", "B48_flexible", "B48-B40 rating 40->48")]
    for date in E7_DAYS:
        for left, right, desc in pairs:
            a = {int(x["slot"]): x for x in (_read_w2(OUT / "E7" / date / left) or [])}
            b = {int(x["slot"]): x for x in (_read_w2(OUT / "E7" / date / right) or [])}
            if not a or not b:
                continue
            hours = sorted(set(a) & set(b))
            inc = [t for t in hours if float(b[t]["w2_accepted_mwh"]) > float(a[t]["w2_accepted_mwh"]) + 0.01]
            chg = [t for t in hours if abs(float(b[t]["batch_exec_mwh"]) - float(a[t]["batch_exec_mwh"])) > 0.01]
            both = sorted(set(inc) & set(chg))
            pair_rows.append({"day": date, "pair": desc,
                              "left": left, "right": right,
                              "w2_increment_mwh": sum(float(b[t]["w2_accepted_mwh"]) - float(a[t]["w2_accepted_mwh"]) for t in hours),
                              "w2_inc_hours": len(inc),
                              "task_change_hours": len(chg),
                              "same_hours": len(both),
                              "same_ratio_of_inc": round(len(both) / max(len(inc), 1), 4)})
    _write_csv(OUT / "E9_pair_summary.csv", pair_rows)
    for r in pair_rows:
        print(r)

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("group", choices=["e7", "e8", "e9", "all"])
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--shards", type=int, default=1)
    args = ap.parse_args(argv)
    cfg = _cfg()
    if args.group in ("e7", "all"):
        run_e7(cfg)
    if args.group in ("e8", "all"):
        run_e8(cfg, args.shard, args.shards)
    if args.group in ("e9", "all"):
        run_e9()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
