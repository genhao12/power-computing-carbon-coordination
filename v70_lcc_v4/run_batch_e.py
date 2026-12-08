# -*- coding: utf-8 -*-
"""Batch E: flexibility wait x carbon-budget reduction boundary scan."""
from __future__ import annotations

import argparse
import copy
import csv
import json
from pathlib import Path

from .config import default_config
from .scenario_public import build_a2_scenario
from .runner import run_arm

WAITS = [0, 1, 2, 4]
REDUCTIONS = [0.0, 0.03, 0.06]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/v70_lcc_v4/batch_e")
    args = ap.parse_args(argv)
    cfg = default_config()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    base = build_a2_scenario(cfg, name="a2_interface", energy_scale=1.0)
    rows = []
    for wait in WAITS:
        sc = copy.deepcopy(base)
        for task in sc.tasks:
            task.deadline = min(sc.slots - 1, task.arrival + wait)
        ref = run_arm(cfg, sc, "fixed_task_reference_no_budget",
                      carbon_cap=None, line_feedback=True,
                      carbon_budget=False, fixed_tasks=True)
        eref = float(ref["metrics"]["emissions_t"])
        for red in REDUCTIONS:
            cap = eref * (1.0 - red)
            r = run_arm(cfg, sc, "linked_wait%d_budget%d" % (wait, int(red * 100)),
                        carbon_cap=cap, line_feedback=True, carbon_budget=True)
            m = r.get("metrics") or {}
            rows.append({
                "wait_h": wait, "budget_reduction": red, "cap_t": cap,
                "Eref_t": eref, "failed": bool(r.get("failed")),
                "curtailment_mwh": m.get("curtailment_mwh"),
                "emissions_t": m.get("emissions_t"),
                "total_cost_cny": m.get("total_cost_cny"),
                "batch_completion_rate": m.get("batch_completion_rate"),
                "batch_dropped_mwh": m.get("batch_dropped_mwh"),
                "fallback_count": m.get("fallback_count"),
                "ac_feasible": m.get("ac_feasible"),
                "carbon_cap_status": m.get("carbon_cap_status"),
            })
            arm_dir = out / ("wait%d_budget%d" % (wait, int(red * 100)))
            arm_dir.mkdir(parents=True, exist_ok=True)
            (arm_dir / "metrics.json").write_text(json.dumps({
                "wait_h": wait, "budget_reduction": red, "cap_t": cap,
                "Eref_t": eref, "metrics": m, "failed": bool(r.get("failed")),
            }, ensure_ascii=False, indent=2), encoding="utf-8")
            print("wait", wait, "budget", red, "curt",
                  round(m.get("curtailment_mwh", 0) or 0, 1),
                  "emis", round(m.get("emissions_t", 0) or 0, 1),
                  "status", m.get("carbon_cap_status"))
    with open(out / "summary.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (out / "manifest.json").write_text(json.dumps({
        "batch": "E_flexibility_carbon_boundary", "runs": len(rows),
        "waits_h": WAITS, "budget_reductions": REDUCTIONS,
        "note": "A2 + Alibaba; linked strategy; Eref=fixed-task no-budget",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", out / "summary.csv", len(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
