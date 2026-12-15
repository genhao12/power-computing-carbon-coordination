# -*- coding: utf-8 -*-
"""E13-E15: submit-before-AC carbon check and budget sensitivity."""
from __future__ import annotations
import argparse, csv, json
from pathlib import Path
import numpy as np

from . import abc
from .config import default_config
from .data_io.era5 import DATE_LIST, build_era5_scenario
from .runner import run_arm, setup_logging

ROOT = Path("results/v70_lcc_v5")
E3 = ROOT / "E3_50days"
OUT = ROOT / "E13E15"
E10 = ROOT / "E10E12"


def _json(p):
    try: return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception: return None


def _eref(date):
    x = _json(E3 / date / "A_fixed_task" / "metrics.json") or {}
    return x.get("E_ref_t")


def _cap(date, reduction):
    e = _eref(date)
    return None if e is None else (1.0 - reduction) * float(e)


def _cap_a(date):
    rows = list(csv.DictReader(open(E3 / date / "A_fixed_task" / "da_capacity.csv", encoding="utf-8-sig")))
    arr = np.zeros((3, len(rows)))
    for t, r in enumerate(rows):
        for s, n in enumerate(("DC-N", "DC-C", "DC-S")):
            arr[s, t] = float(r[n])
    return arr


def _sc(cfg, date, rating):
    sc = abc.prepare_scenario(build_era5_scenario(cfg, date, energy_scale=1.0))
    sc.net.rate[13] = rating
    return sc


def _write(path, rows):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8-sig"); return
    cols = []
    for r in rows:
        for k in r:
            if k not in cols: cols.append(k)
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore"); w.writeheader(); w.writerows(rows)


def _row(r, date, group, cap, attempt):
    m = r.get("metrics") or {}
    return {"day": date, "group": group, "attempt": attempt, "cap_t": cap,
            "failed": bool(r.get("failed")), "reason": r.get("reason"),
            "curtail": m.get("curtailment_mwh"), "emissions": m.get("emissions_t"),
            "completion": m.get("batch_completion_rate"),
            "ac": m.get("ac_feasible"), "hard_accept": m.get("hard_accept"),
            "fail_reason": m.get("hard_fail_reason"),
            "overrun": m.get("hard_overrun_t"),
            "slots": r.get("slots", [])}


def run_feedback(cfg, date, group, cap, cap_a, out_dir, max_attempts=2):
    rating = 48.0 if "48" in group else 40.0
    fixed = group.startswith("A")
    attempts = []
    cur = cap
    for k in range(max_attempts):
        sc = _sc(cfg, date, rating)
        r = run_arm(cfg, sc, group + "-H", carbon_cap=cur, line_feedback=True,
                    carbon_budget=True, fixed_tasks=fixed, capacity_override=cap_a,
                    hard_carbon=True)
        row = _row(r, date, group, cur, k + 1)
        attempts.append(row)
        m = r.get("metrics") or {}
        if m.get("hard_accept"):
            break
        over = m.get("hard_overrun_t")
        if over is None or over <= 1e-9:
            break
        # post-AC carbon feedback: tighten the budget by the observed AC overrun
        cur = max(0.85 * cur, cur - float(over) - 1e-6)
    best = attempts[-1]
    _write(out_dir / date / (group + "_attempts.csv"), attempts)
    return best, attempts


def run_e13(cfg):
    setup_logging(OUT / "logs" / "e13.log")
    cases = [("2023-12-19", "A48-H"), ("2023-12-19", "B48-H"),
             ("2023-03-27", "A40-H")]
    rows = []
    for date, group in cases:
        cap = _cap(date, 0.03); cap_a = _cap_a(date)
        row, att = run_feedback(cfg, date, group, cap, cap_a, OUT / "E13")
        rows.append({k: v for k, v in row.items() if k != "slots"})
    # boundary: accepted E11 record, set cap to its actual emissions
    e11 = list(csv.DictReader(open(E10 / "E11_summary.csv", encoding="utf-8-sig")))
    acc = [r for r in e11 if str(r["hard_accept"]).lower() == "true"]
    if acc:
        r0 = sorted(acc, key=lambda x: float(x["emissions_t"]))[0]
        cap = float(r0["emissions_t"]); date = r0["day"]; group = r0["group"]
        row, att = run_feedback(cfg, date, group, cap, _cap_a(date), OUT / "E13" / "boundary")
        rows.append({k: v for k, v in row.items() if k != "slots"})
    _write(OUT / "E13_summary.csv", rows)
    print(rows)


def run_many(cfg, reduction, tag, shard=0, shards=1):
    setup_logging(OUT / "logs" / (tag + "_logger_s%d.log" % shard))
    rows = []
    for i, date in enumerate(DATE_LIST):
        if i % shards != shard: continue
        cap = _cap(date, reduction); cap_a = _cap_a(date)
        for g in ("A40-H", "B40-H", "A48-H", "B48-H"):
            d = OUT / tag / date / g
            if (d / "best.json").exists():
                x = _json(d / "best.json") or {}
                if x.get("row"): rows.append(x["row"]); continue
            row, att = run_feedback(cfg, date, g, cap, cap_a, OUT / tag)
            d.mkdir(parents=True, exist_ok=True)
            (d / "best.json").write_text(json.dumps({"row": {k:v for k,v in row.items() if k != "slots"}, "attempts": len(att)}, ensure_ascii=False, indent=2), encoding="utf-8")
            rows.append({k: v for k, v in row.items() if k != "slots"})
        _write(OUT / (tag + "_summary_shard%d.csv" % shard), rows)
    print(json.dumps({"tag": tag, "shard": shard, "rows": len(rows)}))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("group", choices=["e13", "e14", "e15_2", "e15_1"])
    ap.add_argument("--shard", type=int, default=0); ap.add_argument("--shards", type=int, default=1)
    a = ap.parse_args(argv); cfg = default_config()
    if a.group == "e13": run_e13(cfg)
    elif a.group == "e14": run_many(cfg, 0.03, "E14", a.shard, a.shards)
    elif a.group == "e15_2": run_many(cfg, 0.02, "E15_2", a.shard, a.shards)
    elif a.group == "e15_1": run_many(cfg, 0.01, "E15_1", a.shard, a.shards)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
