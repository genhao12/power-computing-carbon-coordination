# -*- coding: utf-8 -*-
"""Batch C: line-rating congestion scan (A2 + one ERA5 day, 5 ratings, 3 strategies)."""
from __future__ import annotations

import argparse
import copy
import csv
import json
from pathlib import Path

import numpy as np

from .config import default_config
from .data_io.era5 import build_era5_scenario
from .scenario_public import build_a2_scenario
from .runner import run_arm

SCALES = [1.10, 1.00, 0.95, 0.90, 0.85]
ARMS = [
    ("fixed_task_same_objective", True, True),
    ("no_line_feedback", False, False),
    ("linked", False, True),
]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/v70_lcc_v3/batch_c")
    args = ap.parse_args(argv)
    cfg = default_config()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    bases = {
        "a2_interface": build_a2_scenario(cfg, name="a2_interface", energy_scale=1.0),
        "era5_2023-01-04": build_era5_scenario(cfg, "2023-01-04", energy_scale=1.0),
    }
    rows = []
    for base_name, base in bases.items():
        for scale in SCALES:
            sc = copy.deepcopy(base)
            sc.net.rate = np.asarray(sc.net.rate, dtype=float) * scale
            sc.metadata["line_rating_scale"] = scale
            tag = "%s_L%03d" % (base_name, int(round(scale * 100)))
            ref = run_arm(cfg, sc, "fixed_task_reference_no_budget",
                          carbon_cap=None, line_feedback=True,
                          carbon_budget=False, fixed_tasks=True)
            cap = (float(ref["metrics"]["emissions_t"]) *
                   (1.0 - float(cfg["carbon"]["budget_reduction"])))
            for name, fixed, line in ARMS:
                r = run_arm(cfg, sc, name, carbon_cap=cap,
                            line_feedback=line, carbon_budget=True,
                            fixed_tasks=fixed)
                m = r.get("metrics") or {}
                rows.append({
                    "case": tag, "base": base_name, "line_scale": scale,
                    "arm": name, "failed": bool(r.get("failed")),
                    "curtailment_mwh": m.get("curtailment_mwh"),
                    "emissions_t": m.get("emissions_t"),
                    "total_cost_cny": m.get("total_cost_cny"),
                    "batch_completion_rate": m.get("batch_completion_rate"),
                    "fallback_count": m.get("fallback_count"),
                    "ac_feasible": m.get("ac_feasible"),
                    "ac_final_insecure_slots": m.get("ac_final_insecure_slots"),
                    "carbon_cap_t": cap,
                    "carbon_cap_status": m.get("carbon_cap_status"),
                })
                arm_dir = out / tag / name
                arm_dir.mkdir(parents=True, exist_ok=True)
                (arm_dir / "metrics.json").write_text(
                    json.dumps({"case": tag, "arm": name, "metrics": m,
                                "cap_t": cap, "failed": bool(r.get("failed"))},
                               ensure_ascii=False, indent=2), encoding="utf-8")
                print(tag, name, "curt", round(m.get("curtailment_mwh", 0) or 0, 1),
                      "emis", round(m.get("emissions_t", 0) or 0, 1))
    with open(out / "summary.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (out / "manifest.json").write_text(json.dumps({
        "batch": "C_congestion", "runs": len(rows),
        "line_scales": SCALES, "strategies": [a for a, _, _ in ARMS],
        "note": "AC/line rating scan; A2 + one ERA5 day; cap=0.97*fixed-task Eref",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", out / "summary.csv", len(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
