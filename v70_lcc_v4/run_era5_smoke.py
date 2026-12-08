# -*- coding: utf-8 -*-
"""One-date ERA5 interface smoke (four strategies + fixed reference)."""
import argparse
import csv
import json
from pathlib import Path

from .config import default_config
from .data_io.era5 import build_era5_scenario
from .runner import run_arm

ARMS = [
    ("fixed_task_same_objective", True, True, True),
    ("no_line_feedback", False, True, False),
    ("linked", False, True, False),
    ("no_carbon_budget", False, False, False),
]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="2023-01-04")
    ap.add_argument("--out", default="results/v70_lcc_v4/era5_smoke")
    ap.add_argument("--energy-scale", type=float, default=1.0)
    args = ap.parse_args(argv)
    cfg = default_config()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    sc = build_era5_scenario(cfg, args.date, energy_scale=args.energy_scale)
    ref = run_arm(cfg, sc, "fixed_task_reference_no_budget", carbon_cap=None,
                  line_feedback=True, carbon_budget=False, fixed_tasks=True)
    if ref.get("failed"):
        raise RuntimeError("reference failed")
    cap = float(ref["metrics"]["emissions_t"]) * (1 - float(cfg["carbon"]["budget_reduction"]))
    rows = []
    for name, fixed, line, budget in ARMS:
        r = run_arm(cfg, sc, name, carbon_cap=(cap if budget else None),
                    line_feedback=line, carbon_budget=budget, fixed_tasks=fixed)
        if r.get("failed"):
            raise RuntimeError("arm failed: " + name)
        m = r["metrics"]
        rows.append({k: m.get(k) for k in (
            "curtailment_mwh", "emissions_t", "total_cost_cny",
            "batch_completion_rate", "batch_dropped_mwh", "fallback_count",
            "ac_feasible", "ac_final_insecure_slots", "dc_green_matching_rate")})
        rows[-1].update({"date": args.date, "arm": name, "cap_t": cap if budget else ""})
    with open(out / "summary.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (out / "manifest.json").write_text(json.dumps({
        "batch": "era5_interface_smoke", "date": args.date,
        "energy_scale": args.energy_scale, "runs": len(rows),
        "data_source": "ERA5 via Open-Meteo archive (ERA5/ERA5-Land reanalysis)",
        "note": "one-date interface smoke; not the 50-day main experiment",
        "Eref_t": ref["metrics"]["emissions_t"], "cap_t": cap,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"out": str(out), "date": args.date, "runs": len(rows),
                      "Eref_t": ref["metrics"]["emissions_t"], "cap_t": cap},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
