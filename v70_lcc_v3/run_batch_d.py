# -*- coding: utf-8 -*-
"""Batch D: forecast/deviation cases on 10 frozen validation days.

Cases:
  zero    - no perturbation
  grid    - renewable + load forecast error (actual unchanged)
  compute - task-energy deviation proxy (flagged; model has no separate task forecast)
  both    - grid + compute

The compute case is a documented proxy: v3 uses the same task energy for planning
and execution, so a true task-forecast/realised separation is not yet modelled.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import traceback
from pathlib import Path

import numpy as np

from .config import default_config
from .data_io.era5 import DATE_LIST, build_era5_scenario
from .runner import run_arm

CASES = ["zero", "grid", "compute", "both"]
ARMS = [
    ("fixed_task_same_objective", True, True, True),
    ("no_line_feedback", False, False, True),
    ("linked", False, True, True),
    ("no_carbon_budget", False, True, False),
]


def _ar1(rng, n, sigma, rho=0.6):
    e = rng.normal(size=n)
    out = np.zeros(n)
    out[0] = e[0]
    for i in range(1, n):
        out[i] = rho * out[i - 1] + np.sqrt(1 - rho ** 2) * e[i]
    return out * sigma


def perturb(sc, case, seed):
    sc = copy.deepcopy(sc)
    T = sc.slots
    if case in ("grid", "both"):
        rng = np.random.default_rng(seed)
        for ren in sc.renewables:
            err = _ar1(rng, T, 0.10)
            fc = ren.available_mw * (1.0 + err)
            ren.forecast_mw = np.clip(fc, 0.0, float(ren.capacity_mw))
        sc.base_load_forecast_mw = np.maximum(
            sc.base_load_forecast_mw * (1.0 + _ar1(rng, T, 0.05)[:, None]), 0.0)
    if case in ("compute", "both"):
        rng = np.random.default_rng(seed + 17)
        for i, task in enumerate(sc.tasks):
            task.energy_mwh *= float(1.0 + 0.10 * rng.normal())
    sc.metadata["forecast_case"] = case
    return sc


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/v70_lcc_v3/batch_d")
    args = ap.parse_args(argv)
    cfg = default_config()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for date in DATE_LIST[:10]:
        base = build_era5_scenario(cfg, date, energy_scale=1.0)
        ref = run_arm(cfg, base, "fixed_task_reference_no_budget", carbon_cap=None,
                      line_feedback=True, carbon_budget=False, fixed_tasks=True)
        eref = float(ref["metrics"]["emissions_t"])
        cap = eref * (1.0 - float(cfg["carbon"]["budget_reduction"]))
        for case in CASES:
            sc = perturb(base, case, seed=cfg["seed"] + int(date[5:7]) * 100 + int(date[8:10]))
            for name, fixed, line, budget in ARMS:
                try:
                    r = run_arm(cfg, sc, name, carbon_cap=(cap if budget else None),
                                line_feedback=line, carbon_budget=budget,
                                fixed_tasks=fixed)
                    m = r.get("metrics") or {}
                    failed = bool(r.get("failed"))
                except Exception as exc:
                    m = {}
                    failed = True
                    err = repr(exc)
                else:
                    err = ""
                rows.append({
                    "date": date, "case": case, "arm": name, "failed": failed,
                    "error": err,
                    "curtailment_mwh": m.get("curtailment_mwh"),
                    "emissions_t": m.get("emissions_t"),
                    "total_cost_cny": m.get("total_cost_cny"),
                    "batch_completion_rate": m.get("batch_completion_rate"),
                    "batch_dropped_mwh": m.get("batch_dropped_mwh"),
                    "fallback_count": m.get("fallback_count"),
                    "ac_feasible": m.get("ac_feasible"),
                    "ac_final_insecure_slots": m.get("ac_final_insecure_slots"),
                    "carbon_cap_t": cap,
                    "carbon_cap_status": m.get("carbon_cap_status"),
                })
                arm_dir = out / date / case / name
                arm_dir.mkdir(parents=True, exist_ok=True)
                (arm_dir / "metrics.json").write_text(json.dumps({
                    "date": date, "case": case, "arm": name, "failed": failed,
                    "error": err, "cap_t": cap, "metrics": m,
                }, ensure_ascii=False, indent=2), encoding="utf-8")
                print(date, case, name, "failed" if failed else "ok",
                      round(m.get("curtailment_mwh", 0) or 0, 1))
    with open(out / "summary.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (out / "manifest.json").write_text(json.dumps({
        "batch": "D_forecast_deviation", "runs": len(rows),
        "dates": DATE_LIST[:10], "cases": CASES,
        "arms": [a for a, _, _, _ in ARMS],
        "note": "compute case is a task-energy deviation proxy; ERA5 via Open-Meteo",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", out / "summary.csv", len(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
