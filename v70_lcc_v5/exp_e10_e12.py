# -*- coding: utf-8 -*-
"""E10-E12: hard carbon budget experiments.

Re-runs the four E8 groups with carbon_slack fixed to zero, no budget
relaxation, and full-day acceptance: AC secure, tasks on time, and actual
emissions <= cap.  E12 pairs the hard results with E8 soft results.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import time
from pathlib import Path

import numpy as np

from . import abc
from .config import default_config
from .data_io.era5 import DATE_LIST, build_era5_scenario
from .runner import run_arm, setup_logging

ROOT = Path("results/v70_lcc_v5")
E3 = ROOT / "E3_50days"
E8 = ROOT / "E7E9" / "E8"
OUT = ROOT / "E10E12"
E10_DAYS = ["2023-03-27", "2023-12-19"]
BRANCH = 13


def _read_json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return None


def _cap(date):
    x = _read_json(E3 / date / "A_fixed_task" / "metrics.json")
    return None if not x else x.get("cap_t")


def _cap_a(date):
    p = E3 / date / "A_fixed_task" / "da_capacity.csv"
    rows = list(csv.DictReader(open(p, encoding="utf-8-sig")))
    names = ["DC-N", "DC-C", "DC-S"]
    arr = np.zeros((len(names), len(rows)))
    for t, r in enumerate(rows):
        for s, name in enumerate(names):
            arr[s, t] = float(r[name])
    return arr


def _scenario(cfg, date, rating):
    sc = abc.prepare_scenario(build_era5_scenario(cfg, date, energy_scale=1.0))
    sc.net.rate[BRANCH] = float(rating)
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


def _run_group(cfg, date, label, bad_name, rating, cap, cap_a, out_root):
    sc = _scenario(cfg, date, rating)
    fixed = label.startswith("A")
    r = run_arm(cfg, sc, bad_name, carbon_cap=cap, line_feedback=True,
                carbon_budget=True, fixed_tasks=fixed, capacity_override=cap_a,
                hard_carbon=True)
    m = r.get("metrics") or {}
    row = {"day": date, "group": label, "failed": bool(r.get("failed")),
           "reason": r.get("reason"), "cap_t": cap, "rating": rating,
           "curtailment_mwh": m.get("curtailment_mwh"),
           "emissions_t": m.get("emissions_t"),
           "batch_completion_rate": m.get("batch_completion_rate"),
           "ac_feasible": m.get("ac_feasible"),
           "hard_accept": m.get("hard_accept"),
           "hard_fail_reason": m.get("hard_fail_reason"),
           "hard_overrun_t": m.get("hard_overrun_t"),
           "budget_relaxed_slots": m.get("budget_relaxed_slots"),
           "ac_final_insecure_slots": m.get("ac_final_insecure_slots")}
    d = out_root / date / label
    d.mkdir(parents=True, exist_ok=True)
    (d / "metrics.json").write_text(json.dumps({"row": row, "metrics": m,
                                                "failed": bool(r.get("failed"))},
                                               ensure_ascii=False, indent=2), encoding="utf-8")
    return row


def run_e10(cfg):
    setup_logging(OUT / "logs" / "e10_logger.log")
    rows = []
    for date in E10_DAYS:
        cap = _cap(date); cap_a = _cap_a(date)
        for label, name, rating in (("A40-H", "A40_hard", 40.0),
                                    ("B40-H", "B40_hard", 40.0),
                                    ("A48-H", "A48_hard", 48.0),
                                    ("B48-H", "B48_hard", 48.0)):
            rows.append(_run_group(cfg, date, label, name, rating, cap, cap_a, OUT / "E10"))
    _write_csv(OUT / "E10_summary.csv", rows)
    cases = {}
    for r in rows:
        if r["failed"]:
            key = "infeasible"
        elif r.get("hard_accept"):
            key = "accepted"
        elif "carbon_overrun" in (r.get("hard_fail_reason") or ""):
            key = "ac_overrun"
        else:
            key = "other_reject"
        cases.setdefault(key, []).append(r)
    (OUT / "E10_cases.json").write_text(json.dumps(cases, ensure_ascii=False,
                                                    indent=2), encoding="utf-8")
    print(json.dumps({"e10_rows": len(rows),
                      "accepted": len(cases.get("accepted", [])),
                      "infeasible": len(cases.get("infeasible", [])),
                      "overrun": len(cases.get("ac_overrun", []))},
                     ensure_ascii=False))
    return rows


def run_e11(cfg, shard=0, shards=1, reuse_e10=True):
    setup_logging(OUT / "logs" / ("e11_shard%d.log" % shard))
    rows = []
    for i, date in enumerate(DATE_LIST, 1):
        if (i - 1) % shards != shard:
            continue
        cap = _cap(date); cap_a = _cap_a(date)
        for label, name, rating in (("A40-H", "A40_hard", 40.0),
                                    ("B40-H", "B40_hard", 40.0),
                                    ("A48-H", "A48_hard", 48.0),
                                    ("B48-H", "B48_hard", 48.0)):
            d = OUT / "E11" / date / label
            if (d / "metrics.json").exists():
                x = _read_json(d / "metrics.json") or {}
                row = x.get("row")
                if row:
                    rows.append(row); continue
            rows.append(_run_group(cfg, date, label, name, rating, cap, cap_a, OUT / "E11"))
        _write_csv(OUT / ("E11_summary_shard%d.csv" % shard), rows)
    _write_csv(OUT / ("E11_summary_shard%d.csv" % shard), rows)
    print(json.dumps({"shard": shard, "rows": len(rows)}, ensure_ascii=False))


def run_e12():
    soft = list(csv.DictReader(open(E8 / "E8_summary.csv", encoding="utf-8-sig")))
    soft_by = {r["day"]: r for r in soft}
    hard = []
    for shard in sorted(OUT.glob("E11_summary_shard*.csv")):
        hard.extend(list(csv.DictReader(open(shard, encoding="utf-8-sig"))))
    hard_by = {(r["day"], r["group"]): r for r in hard}
    rows = []
    for day, s in soft_by.items():
        for g, soft_key in (("A40-H", "A40_curt"), ("B40-H", "B40_curt"),
                            ("A48-H", "A48_curt"), ("B48-H", "B48_curt")):
            h = hard_by.get((day, g))
            if not h:
                continue
            rows.append({"day": day, "group": g,
                         "soft_curt": s.get(soft_key),
                         "hard_curt": h.get("curtailment_mwh"),
                         "soft_emis": s.get(soft_key.replace("_curt", "_emis")),
                         "hard_emis": h.get("emissions_t"),
                         "hard_accept": h.get("hard_accept"),
                         "hard_fail_reason": h.get("hard_fail_reason")})
    _write_csv(OUT / "E12_summary.csv", rows)
    accepted = [r for r in rows if r["hard_accept"]]
    print(json.dumps({"pairs": len(rows), "hard_accepted": len(accepted)}, ensure_ascii=False))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("group", choices=["e10", "e11", "e12", "all"])
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--shards", type=int, default=1)
    args = ap.parse_args(argv)
    cfg = default_config()
    if args.group in ("e10", "all"):
        run_e10(cfg)
    if args.group in ("e11", "all"):
        run_e11(cfg, args.shard, args.shards)
    if args.group in ("e12", "all"):
        run_e12()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
