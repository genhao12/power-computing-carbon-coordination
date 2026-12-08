# -*- coding: utf-8 -*-
"""Thermal-storage capacity sensitivity on one A2 day."""
import argparse, copy, csv, json
from pathlib import Path
from .config import default_config
from .scenario_public import build_a2_scenario
from .runner import run_arm

HEAT = {"eta_heat": 0.9, "cop_abs": 0.7, "eta_ch": 0.9, "eta_dis": 0.9,
        "soc_init": 0.5, "soc_min": 0.05, "soc_max": 0.95, "enabled": True}
ARMS = [("full_linkage", False, True, True),
        ("no_carbon_budget", False, True, False),
        ("fixed_task_same_objective", True, True, True)]

def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="results/v70_lcc_v4/heat_sensitivity")
    args = ap.parse_args(argv)
    cfg = default_config(); out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    rows = []
    for cap in (0.0, 12.0, 24.0):
        sc = build_a2_scenario(cfg, name="a2_hs", energy_scale=1.0)
        for site in sc.sites:
            site["heat"] = dict(HEAT, energy_mwh=cap, power_mw=max(1.0, cap / 4.0))
        ref = run_arm(cfg, sc, "fixed_ref", carbon_cap=None, line_feedback=True,
                      carbon_budget=False, fixed_tasks=True)
        capc = float(ref["metrics"]["emissions_t"]) * (1 - float(cfg["carbon"]["budget_reduction"]))
        for arm, fixed, line, budget in ARMS:
            r = run_arm(cfg, sc, arm, carbon_cap=(capc if budget else None),
                        line_feedback=line, carbon_budget=budget, fixed_tasks=fixed)
            m = r.get("metrics") or {}
            rows.append({"heat_storage_mwh": cap, "arm": arm, "failed": bool(r.get("failed")),
                         "curtailment_mwh": m.get("curtailment_mwh"),
                         "emissions_t": m.get("emissions_t"),
                         "total_cost_cny": m.get("total_cost_cny"),
                         "batch_completion_rate": m.get("batch_completion_rate"),
                         "ac_feasible": m.get("ac_feasible")})
            print(cap, arm, "failed" if r.get("failed") else "ok")
    with open(out / "summary.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    (out / "manifest.json").write_text(json.dumps({"batch": "heat_sensitivity", "runs": len(rows),
        "caps": [0, 12, 24], "note": "A2 one-day; substitute heat parameters"},
        ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", out / "summary.csv")

if __name__ == "__main__":
    raise SystemExit(main())
