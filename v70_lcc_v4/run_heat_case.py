# -*- coding: utf-8 -*-
"""Heat-recovery case: one A2 day and one ERA5 day, heat on/off, four arms."""
import argparse, copy, csv, json
from pathlib import Path
from .config import default_config
from .scenario_public import build_a2_scenario
from .data_io.era5 import build_era5_scenario
from .runner import run_arm

HEAT = {"eta_heat": 0.9, "cop_abs": 0.7, "energy_mwh": 12.0, "power_mw": 3.0,
        "eta_ch": 0.9, "eta_dis": 0.9, "soc_init": 0.5, "soc_min": 0.05,
        "soc_max": 0.95, "enabled": True}
ARMS = [("fixed_task_same_objective", True, True, True),
        ("no_line_feedback", False, False, True),
        ("full_linkage", False, True, True),
        ("no_carbon_budget", False, True, False)]

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/v70_lcc_v4/heat_case")
    args = ap.parse_args(argv)
    cfg = default_config(); out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    rows = []
    bases = [("a2", build_a2_scenario(cfg, name="a2_heat", energy_scale=1.0)),
             ("era5_2023-01-04", build_era5_scenario(cfg, "2023-01-04", energy_scale=1.0))]
    for name, base in bases:
        for enabled in (False, True):
            sc = copy.deepcopy(base)
            for site in sc.sites:
                site["heat"] = dict(HEAT, enabled=enabled)
            ref = run_arm(cfg, sc, "fixed_ref", carbon_cap=None, line_feedback=True,
                          carbon_budget=False, fixed_tasks=True)
            cap = float(ref["metrics"]["emissions_t"]) * (1 - float(cfg["carbon"]["budget_reduction"]))
            for arm, fixed, line, budget in ARMS:
                r = run_arm(cfg, sc, arm, carbon_cap=(cap if budget else None),
                            line_feedback=line, carbon_budget=budget, fixed_tasks=fixed)
                m = r.get("metrics") or {}
                rows.append({"base": name, "heat": enabled, "arm": arm,
                             "failed": bool(r.get("failed")),
                             "curtailment_mwh": m.get("curtailment_mwh"),
                             "emissions_t": m.get("emissions_t"),
                             "total_cost_cny": m.get("total_cost_cny"),
                             "batch_completion_rate": m.get("batch_completion_rate"),
                             "fallback_count": m.get("fallback_count"),
                             "ac_feasible": m.get("ac_feasible"),
                             "carbon_cap_status": m.get("carbon_cap_status")})
                d = out / name / ("heat_on" if enabled else "heat_off") / arm
                d.mkdir(parents=True, exist_ok=True)
                (d / "metrics.json").write_text(json.dumps({"metrics": m, "failed": r.get("failed")},
                                                           ensure_ascii=False, indent=2), encoding="utf-8")
                print(name, enabled, arm, "failed" if r.get("failed") else "ok",
                      round(m.get("curtailment_mwh", 0) or 0, 1),
                      round(m.get("emissions_t", 0) or 0, 1))
    with open(out / "summary.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    (out / "manifest.json").write_text(json.dumps({"batch": "heat_case", "runs": len(rows),
        "heat_params": HEAT, "note": "heat recovery + absorption chiller + thermal storage prototype"},
        ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", out / "summary.csv", len(rows))

if __name__ == "__main__":
    raise SystemExit(main())
