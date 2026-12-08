# -*- coding: utf-8 -*-
"""Batch A: 2 renewable input sets x 4 strategies, same Alibaba tasks.

This is the interface-validation batch from the design document.  The two
renewable sets are (i) the existing v2 synthetic curves and (ii) the Liu A2
digitised curves.  It is explicitly *not* the ERA5 main experiment.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from .config import default_config
from .scenario import build_scenario
from .scenario_public import build_a2_scenario
from .runner import run_arm

ARMS = [
    ("fixed_task_same_objective", dict(fixed_tasks=True, line_feedback=True, carbon_budget=True)),
    ("no_line_feedback", dict(fixed_tasks=False, line_feedback=False, carbon_budget=True)),
    ("linked", dict(fixed_tasks=False, line_feedback=True, carbon_budget=True)),
    ("no_carbon_budget", dict(fixed_tasks=False, line_feedback=True, carbon_budget=False)),
]


def _summary_row(arm, metrics, cap):
    return {
        "scenario": arm.get("_scenario"),
        "arm": arm.get("arm"),
        "curtailment_mwh": metrics.get("curtailment_mwh"),
        "curtailment_rate": metrics.get("curtailment_rate"),
        "emissions_t": metrics.get("emissions_t"),
        "total_cost_cny": metrics.get("total_cost_cny"),
        "dc_carbon_responsibility_t": metrics.get("dc_carbon_responsibility_t"),
        "dc_green_matching_rate": metrics.get("dc_green_matching_rate"),
        "batch_completion_rate": metrics.get("batch_completion_rate"),
        "batch_dropped_mwh": metrics.get("batch_dropped_mwh"),
        "sla_penalty_cny": metrics.get("sla_penalty_cny"),
        "fallback_count": metrics.get("fallback_count"),
        "ac_feasible": metrics.get("ac_feasible"),
        "ac_final_insecure_slots": metrics.get("ac_final_insecure_slots"),
        "carbon_cap_t": cap,
        "carbon_cap_status": metrics.get("carbon_cap_status"),
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/v70_lcc_v4/batch_a")
    ap.add_argument("--energy-scale", type=float, default=1.0)
    args = ap.parse_args(argv)
    cfg = default_config()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    scenarios = {}
    a2 = build_a2_scenario(cfg, name="a2_interface", energy_scale=args.energy_scale)
    scenarios["a2_interface"] = a2
    v2 = build_scenario(cfg, name="v2_curve_interface", seed=cfg["seed"])
    v2.tasks = a2.tasks
    v2.metadata["task_source"] = a2.metadata.get("task_source")
    v2.metadata["data_source"] = "v2 synthetic renewable curves + Alibaba v2020 tasks"
    scenarios["v2_curve_interface"] = v2

    summary = []
    for sc_name, sc in scenarios.items():
        # Eref = fixed-task, no-budget, line-feedback-on reference
        ref = run_arm(cfg, sc, "fixed_task_reference_no_budget", carbon_cap=None,
                      line_feedback=True, carbon_budget=False, fixed_tasks=True)
        if ref.get("failed"):
            raise RuntimeError("reference arm failed for %s" % sc_name)
        cap = float(ref["metrics"]["emissions_t"]) * (1.0 - float(cfg["carbon"]["budget_reduction"]))
        print("scenario", sc_name, "Eref", round(ref["metrics"]["emissions_t"], 2), "cap", round(cap, 2))
        for arm_name, spec in ARMS:
            cap_arg = None if not spec["carbon_budget"] else cap
            r = run_arm(cfg, sc, arm_name, carbon_cap=cap_arg,
                        line_feedback=spec["line_feedback"],
                        carbon_budget=spec["carbon_budget"],
                        fixed_tasks=spec["fixed_tasks"])
            if r.get("failed"):
                raise RuntimeError("arm failed: %s %s" % (sc_name, arm_name))
            m = r["metrics"]
            row = _summary_row({"arm": arm_name, "_scenario": sc_name}, m, cap_arg)
            row["energy_scale"] = args.energy_scale
            row["renewable_source"] = ("Liu A2 digitized approx" if sc_name.startswith("a2")
                                       else "v2 synthetic curves")
            summary.append(row)
            arm_dir = out / sc_name / arm_name
            arm_dir.mkdir(parents=True, exist_ok=True)
            (arm_dir / "metrics.json").write_text(
                json.dumps({"scenario": sc_name, "arm": arm_name,
                            "energy_scale": args.energy_scale, "metrics": m},
                           ensure_ascii=False, indent=2), encoding="utf-8")
            print("  ", arm_name, "curt", round(m["curtailment_mwh"], 2),
                  "emis", round(m["emissions_t"], 2), "comp", round(m["batch_completion_rate"], 4),
                  "ac", m["ac_feasible"])
    fields = list(summary[0].keys())
    with open(out / "summary.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(summary)
    (out / "manifest.json").write_text(json.dumps({
        "package_version": cfg.get("package_version"),
        "batch": "A_interface_validation",
        "runs": len(summary),
        "scenarios": list(scenarios),
        "arms": [a for a, _ in ARMS],
        "energy_scale": args.energy_scale,
        "note": ("A2 digitized curves are an approximation; ERA5 is not used in this batch. "
                 "Eref is fixed-task no-budget emissions; cap=0.97*Eref."),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", out / "summary.csv", "runs", len(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
