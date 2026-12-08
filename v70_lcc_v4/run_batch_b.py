# -*- coding: utf-8 -*-
"""Batch B: 50 ERA5 days x 4 strategies (+ fixed-task Eref reference).

ERA5 source: Open-Meteo archive (ERA5/ERA5-Land reanalysis), not raw CDS.
Resumable: existing <date>/<arm>/metrics.json is skipped.
"""
from __future__ import annotations

import argparse
import csv
import json
import traceback
from pathlib import Path

from .config import default_config
from .data_io.era5 import DATE_LIST, build_era5_scenario
from .runner import run_arm

ARMS = [
    ("fixed_task_same_objective", True, True, True),
    ("no_line_feedback", False, True, True),
    ("linked", False, True, True),
    ("no_carbon_budget", False, False, False),
]


def _season(date):
    m = int(date[5:7])
    return ("winter" if m in (12, 1, 2) else "spring" if m in (3, 4, 5)
            else "summer" if m in (6, 7, 8) else "autumn")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/v70_lcc_v4/batch_b")
    ap.add_argument("--energy-scale", type=float, default=1.0)
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args(argv)
    cfg = default_config()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    dates = DATE_LIST if args.limit is None else DATE_LIST[:args.limit]
    rows = []
    for date in dates:
        day_dir = out / date
        day_dir.mkdir(parents=True, exist_ok=True)
        ref_path = day_dir / "fixed_task_reference_no_budget" / "metrics.json"
        cap = None
        ref_em = None
        if ref_path.exists():
            ref = json.loads(ref_path.read_text(encoding="utf-8"))
        else:
            try:
                sc = build_era5_scenario(cfg, date, energy_scale=args.energy_scale)
                r = run_arm(cfg, sc, "fixed_task_reference_no_budget",
                            carbon_cap=None, line_feedback=True,
                            carbon_budget=False, fixed_tasks=True)
                ref = {"scenario": date, "arm": "fixed_task_reference_no_budget",
                       "failed": bool(r.get("failed")), "metrics": r.get("metrics")}
            except Exception as exc:
                ref = {"scenario": date, "arm": "fixed_task_reference_no_budget",
                       "failed": True, "error": repr(exc), "traceback": traceback.format_exc()}
            ref_path.parent.mkdir(parents=True, exist_ok=True)
            ref_path.write_text(json.dumps(ref, ensure_ascii=False, indent=2), encoding="utf-8")
        if not ref.get("failed") and ref.get("metrics"):
            ref_em = float(ref["metrics"]["emissions_t"])
            cap = ref_em * (1.0 - float(cfg["carbon"]["budget_reduction"]))
        print(date, "Eref", ref_em, "cap", cap)
        for name, fixed, line, budget in ARMS:
            arm_dir = day_dir / name
            arm_dir.mkdir(parents=True, exist_ok=True)
            mpath = arm_dir / "metrics.json"
            if mpath.exists():
                payload = json.loads(mpath.read_text(encoding="utf-8"))
            else:
                try:
                    sc = build_era5_scenario(cfg, date, energy_scale=args.energy_scale)
                    r = run_arm(cfg, sc, name, carbon_cap=(cap if budget else None),
                                line_feedback=line, carbon_budget=budget,
                                fixed_tasks=fixed)
                    payload = {"scenario": date, "arm": name,
                               "failed": bool(r.get("failed")), "metrics": r.get("metrics")}
                except Exception as exc:
                    payload = {"scenario": date, "arm": name, "failed": True,
                               "error": repr(exc), "traceback": traceback.format_exc()}
                mpath.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
            m = payload.get("metrics") or {}
            rows.append({
                "date": date, "season": _season(date), "arm": name,
                "failed": payload.get("failed", True),
                "curtailment_mwh": m.get("curtailment_mwh"),
                "curtailment_rate": m.get("curtailment_rate"),
                "emissions_t": m.get("emissions_t"),
                "total_cost_cny": m.get("total_cost_cny"),
                "dc_carbon_responsibility_t": m.get("dc_carbon_responsibility_t"),
                "dc_green_matching_rate": m.get("dc_green_matching_rate"),
                "batch_completion_rate": m.get("batch_completion_rate"),
                "batch_dropped_mwh": m.get("batch_dropped_mwh"),
                "fallback_count": m.get("fallback_count"),
                "ac_feasible": m.get("ac_feasible"),
                "ac_final_insecure_slots": m.get("ac_final_insecure_slots"),
                "carbon_cap_t": cap if budget else "",
                "carbon_cap_status": m.get("carbon_cap_status"),
                "energy_scale": args.energy_scale,
                "renewable_source": "ERA5 via Open-Meteo archive",
            })
    fields = list(rows[0].keys()) if rows else ["date"]
    with open(out / "summary.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    failed = sum(1 for r in rows if r["failed"])
    manifest = {
        "batch": "B_main_50_days", "runs": len(rows), "dates": len(dates),
        "failed_rows": failed,
        "data_source": "ERA5 via Open-Meteo archive (ERA5/ERA5-Land reanalysis)",
        "note": ("not raw CDS NetCDF; A2/ERA5 interface still approximate; "
                 "fixed-task no-budget Eref and cap=0.97*Eref"),
        "energy_scale": args.energy_scale,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
