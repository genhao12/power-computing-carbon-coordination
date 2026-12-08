# -*- coding: utf-8 -*-
"""Sensitivity of one ERA5 day to the Alibaba task energy scale."""
import argparse, csv, json
from pathlib import Path
from .config import default_config
from .data_io.era5 import build_era5_scenario
from .runner import run_arm

SCALES = [0.5, 1.0, 2.0, 5.0]
ARMS = [("linked", False, True, True), ("no_line_feedback", False, False, True),
        ("fixed_task_same_objective", True, True, True),
        ("no_carbon_budget", False, True, False)]

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/v70_lcc_v4/sensitivity_scale")
    args = ap.parse_args(argv)
    cfg = default_config(); out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    rows = []
    for scale in SCALES:
        try:
            sc = build_era5_scenario(cfg, "2023-01-04", energy_scale=scale)
            ref = run_arm(cfg, sc, "fixed_ref", carbon_cap=None, line_feedback=True,
                          carbon_budget=False, fixed_tasks=True)
            cap = float(ref["metrics"]["emissions_t"]) * (1 - float(cfg["carbon"]["budget_reduction"]))
            for name, fixed, line, budget in ARMS:
                r = run_arm(cfg, sc, name, carbon_cap=(cap if budget else None),
                            line_feedback=line, carbon_budget=budget, fixed_tasks=fixed)
                m = r.get("metrics") or {}
                rows.append({"energy_scale": scale, "arm": name, "failed": bool(r.get("failed")),
                             "curtailment_mwh": m.get("curtailment_mwh"),
                             "emissions_t": m.get("emissions_t"),
                             "batch_completion_rate": m.get("batch_completion_rate"),
                             "fallback_count": m.get("fallback_count"),
                             "carbon_cap_status": m.get("carbon_cap_status")})
                print(scale, name, "failed" if r.get("failed") else "ok",
                      m.get("curtailment_mwh"), m.get("emissions_t"))
        except Exception as exc:
            rows.append({"energy_scale": scale, "arm": "ALL", "failed": True,
                         "error": repr(exc)})
            print(scale, "ERROR", repr(exc))
    with open(out / "summary.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    (out / "manifest.json").write_text(json.dumps({"scales": SCALES,
        "date": "2023-01-04", "note": "single-date scale sensitivity"}, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
