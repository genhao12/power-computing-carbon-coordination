# -*- coding: utf-8 -*-
"""Persist one public-data interface smoke run (Alibaba tasks + Liu A2 curves)."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from .config import default_config
from .scenario_public import build_a2_scenario
from .runner import run_arm


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/v70_lcc_v4/public_smoke")
    ap.add_argument("--arm", default="linked")
    ap.add_argument("--energy-scale", type=float, default=1.0)
    ap.add_argument("--seed", type=int, default=20261207)
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    cfg = default_config()
    sc = build_a2_scenario(cfg, energy_scale=args.energy_scale)
    result = run_arm(cfg, sc, args.arm, carbon_cap=None,
                     line_feedback=True, carbon_budget=False)
    payload = {
        "package_version": cfg.get("package_version"),
        "run_id": out.name,
        "scenario": sc.metadata,
        "arm": args.arm,
        "energy_scale": args.energy_scale,
        "failed": result.get("failed", False),
        "runtime_s": result.get("runtime_s"),
        "metrics": result.get("metrics"),
    }
    (out / "metrics.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
    rows = []
    for t in sc.tasks:
        rows.append({"task_id": t.task_id, "origin_site": t.origin_site,
                     "arrival": t.arrival, "deadline": t.deadline,
                     "energy_mwh": t.energy_mwh, "data_gb": t.data_gb,
                     "migratable": t.migratable})
    with open(out / "tasks.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (out / "README.md").write_text(
        "# Public-data interface smoke\n\n"
        "This is a smoke test, not the full 50-day public-data experiment.\n\n"
        "- renewable input: Liu Appendix A Fig. A2 digitized first pass "
        "(`data_processed/liu_a2_curves.csv`), wind + PV-station curves; five IDC "
        "irradiance curves currently approximated as a shared PV shape;\n"
        "- compute input: 30-job stratified sample from the official Alibaba "
        "cluster-trace-gpu-v2020 `pai_task_table` + `pai_job_table` + `pai_sensor_table` "
        "(`data_processed/alibaba_v2020_24h.csv`);\n"
        "- energy scale: %.3f (raw sample 35.4 MWh; scaling is a documented "
        "simulation parameter, not part of the trace);\n"
        "- ERA5 not used in this smoke (CDS API credentials absent);\n"
        "- forecast = realised (zero-error interface test).\n" % args.energy_scale,
        encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
