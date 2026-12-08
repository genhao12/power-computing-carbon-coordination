# -*- coding: utf-8 -*-
"""WGAN-GP stress scenarios for the B-route risk paper.

This uses GAN profiles as stress renewable inputs; it is NOT a DRO optimizer.
"""
from __future__ import annotations
import argparse, copy, csv, json
from pathlib import Path
import numpy as np
from .config import default_config
from .data_io.era5 import build_era5_scenario
from .runner import run_arm
from .scenario_public import pv_power_pu, wind_power_pu

ARMS = [("fixed_task_same_objective", True, True, True),
        ("no_line_feedback", False, False, True),
        ("linked", False, True, True),
        ("no_carbon_budget", False, True, False)]


def _stress(base, scen, idx):
    sc = copy.deepcopy(base)
    wind = scen[0]; ghi = scen[1]; ghi_idc = scen[2]; temp = scen[3]
    pu_w = wind_power_pu(np.asarray(wind)[None, :])[0]
    pu_pv = pv_power_pu(np.asarray(ghi)[None, :], np.asarray(temp)[None, :])[0]
    pu_idc = pv_power_pu(np.asarray(ghi_idc)[None, :], np.asarray(temp)[None, :])[0]
    for ren in sc.renewables:
        if ren.kind == "wind":
            pu = pu_w
        elif ren.name == "PV1":
            pu = pu_pv
        else:
            pu = pu_idc
        arr = np.clip(ren.capacity_mw * pu, 0, ren.capacity_mw)
        ren.available_mw = arr
        ren.forecast_mw = arr
    sc.name = "wgan_stress_%02d" % idx
    sc.metadata["stress_source"] = "WGAN-GP scenario %d" % idx
    return sc


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/v70_lcc_v4/wgan_stress")
    ap.add_argument("--n", type=int, default=3)
    args = ap.parse_args(argv)
    cfg = default_config(); out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    d = np.load("data_processed/wgan_scenarios_v4.npz")
    gen = d["scenarios"]
    base = build_era5_scenario(cfg, "2023-01-04", energy_scale=1.0)
    # select low-wind / high-PV extremes plus a median-like scenario
    wind_mean = gen[:, 0, :].mean(axis=1)
    order = np.argsort(wind_mean)
    picks = [int(order[0]), int(order[len(order)//2]), int(order[-1])][:args.n]
    rows = []
    for k, idx in enumerate(picks):
        sc = _stress(base, gen[idx], k)
        ref = run_arm(cfg, sc, "fixed_ref", carbon_cap=None, line_feedback=True,
                      carbon_budget=False, fixed_tasks=True)
        cap = float(ref["metrics"]["emissions_t"]) * (1 - float(cfg["carbon"]["budget_reduction"]))
        for arm, fixed, line, budget in ARMS:
            r = run_arm(cfg, sc, arm, carbon_cap=(cap if budget else None),
                        line_feedback=line, carbon_budget=budget, fixed_tasks=fixed)
            m = r.get("metrics") or {}
            rows.append({"stress": k, "gan_index": idx, "arm": arm,
                         "failed": bool(r.get("failed")),
                         "curtailment_mwh": m.get("curtailment_mwh"),
                         "emissions_t": m.get("emissions_t"),
                         "total_cost_cny": m.get("total_cost_cny"),
                         "batch_completion_rate": m.get("batch_completion_rate"),
                         "ac_feasible": m.get("ac_feasible"),
                         "carbon_cap_status": m.get("carbon_cap_status")})
            print(k, arm, "failed" if r.get("failed") else "ok")
    with open(out / "summary.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    (out / "manifest.json").write_text(json.dumps({"batch": "wgan_stress", "runs": len(rows),
        "note": "WGAN stress test, not DRO", "picks": picks}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    print("wrote", out / "summary.csv")

if __name__ == "__main__":
    raise SystemExit(main())
