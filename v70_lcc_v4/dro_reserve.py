# -*- coding: utf-8 -*-
"""WGAN-guided risk-aware renewable reserve for M5_risk_aware.

The reserve is the one-sided, quantile-based layer used by the paper's
``risk_aware`` mode: for each hour and renewable type it computes a lower
quantile (minus a radius term) of the scenario power distribution and tightens
the available renewable profile.  The existing rolling MILP/AC loop is then
solved on the tightened profile.

Naming rule: this is an **one-sided risk-aware reserve**, not a full two-stage
Wasserstein DRO.  Do not label it "Full Two-Stage Wasserstein DRO" in code,
figures or text.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .config import default_config
from .data_io.era5 import DATE_LIST, build_era5_scenario
from .runner import run_arm
from .scenario_public import pv_power_pu, wind_power_pu

ARMS = [
    ("fixed_task_same_objective", True, True, True),
    ("no_line_feedback", False, False, True),
    ("full_linkage", False, True, True),
    ("no_carbon_budget", False, True, False),
]


def load_profiles(path="data_processed/wgan_scenarios_v4.npz", empirical=True):
    d = np.load(path)
    arr = d["empirical"] if empirical else d["scenarios"]
    return np.asarray(arr, dtype=float)


def factors_from_profiles(profiles, alpha=0.10, epsilon=0.0):
    """Return per-type 24 h tightness factors in [0,1]."""
    if alpha <= 0:
        return {k: np.ones(24) for k in ("wind", "pv_system", "pv_idc")}
    wind = profiles[:, 0, :]
    ghi_sys = profiles[:, 1, :]
    ghi_idc = profiles[:, 2, :]
    temp = profiles[:, 3, :]
    pu_w = wind_power_pu(wind)
    pu_pv_s = pv_power_pu(ghi_sys, temp)
    pu_pv_i = pv_power_pu(ghi_idc, temp)
    out = {}
    for key, arr in (("wind", pu_w), ("pv_system", pu_pv_s), ("pv_idc", pu_pv_i)):
        mean = np.maximum(arr.mean(axis=0), 1e-6)
        q = np.quantile(arr, alpha, axis=0)
        sd = arr.std(axis=0)
        lower = np.clip(q - epsilon * sd, 0.0, None)
        out[key] = np.clip(lower / mean, 0.0, 1.0)
    return out


def apply_factors(sc, factors):
    sc = copy.deepcopy(sc)
    for ren in sc.renewables:
        if ren.kind == "wind":
            fac = factors["wind"]
        elif ren.name == "PV1":
            fac = factors["pv_system"]
        else:
            fac = factors["pv_idc"]
        fac = np.asarray(fac)[:sc.slots]
        ren.available_mw = np.clip(ren.available_mw * fac, 0.0, ren.capacity_mw)
        ren.forecast_mw = np.clip(ren.forecast_mw * fac, 0.0, ren.capacity_mw)
    sc.metadata["robust_reserve"] = {k: np.round(v, 4).tolist() for k, v in factors.items()}
    return sc


def energy_tightness(profiles, alpha=0.10, epsilon=0.0):
    """WGAN-guided reserve factors from the alpha-quantile daily renewable energy.

    For each renewable type the ensemble per-scenario daily mean per-unit output
    is computed; the reserve level is ``Q_alpha(energy) - epsilon * std(energy)``
    relative to the ensemble mean energy.  The resulting scalar factor is applied
    to the scenario's hourly availability, so the diurnal shape is preserved and
    the reserve is a genuine one-sided derating (``Q_alpha / mean``), unlike the
    legacy per-hour ratio that double-counted the diurnal shape.
    """
    profiles = np.asarray(profiles, dtype=float)
    wind = profiles[:, 0, :]
    ghi_sys = profiles[:, 1, :]
    ghi_idc = profiles[:, 2, :]
    temp = profiles[:, 3, :]
    pu_w = wind_power_pu(wind)
    pu_pv_s = pv_power_pu(ghi_sys, temp)
    pu_pv_i = pv_power_pu(ghi_idc, temp)
    out = {}
    for key, arr in (("wind", pu_w), ("pv_system", pu_pv_s), ("pv_idc", pu_pv_i)):
        if alpha <= 0:
            out[key] = 1.0
            continue
        energy = arr.mean(axis=1)
        mean = float(energy.mean())
        if mean <= 1e-9:
            out[key] = 1.0
            continue
        level = float(np.quantile(energy, alpha) - epsilon * energy.std())
        out[key] = float(np.clip(level / mean, 0.0, 1.0))
    return out


def apply_energy_reserve(sc, profiles, alpha=0.10, epsilon=0.0, forecast_only=True):
    """Derate renewable availability by the WGAN alpha-quantile daily-energy factor.

    ``forecast_only=True`` (the M5 protocol) applies the reserve to the
    **day-ahead forecast** only: the day-ahead plan hedges against the
    alpha-quantile renewable day while the intraday rolling stage re-optimises
    against the realised availability.  ``forecast_only=False`` derates both the
    realised and the forecast profile (legacy dro_reserve semantics).
    """
    sc = copy.deepcopy(sc)
    factors = energy_tightness(profiles, alpha=alpha, epsilon=epsilon)
    for ren in sc.renewables:
        if ren.kind == "wind":
            factor = factors["wind"]
        elif ren.name == "PV1":
            factor = factors["pv_system"]
        else:
            factor = factors["pv_idc"]
        ren.forecast_mw = np.clip(ren.forecast_mw * factor, 0.0, ren.capacity_mw)
        if not forecast_only:
            ren.available_mw = np.clip(ren.available_mw * factor, 0.0, ren.capacity_mw)
    sc.metadata["risk_aware_energy_factors"] = dict(factors)
    sc.metadata["risk_aware_apply_to"] = "forecast" if forecast_only else "both"
    return sc


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/v70_lcc_v4/robust")
    ap.add_argument("--dates", type=int, default=10)
    ap.add_argument("--empirical", action="store_true", default=True)
    ap.add_argument("--use-gan", action="store_true")
    args = ap.parse_args(argv)
    cfg = default_config()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    profiles = load_profiles(empirical=not args.use_gan)
    settings = [("deterministic", 0.0, 0.0), ("robust_a10_e00", 0.10, 0.0),
                ("robust_a10_e05", 0.10, 0.05), ("robust_a20_e10", 0.20, 0.10)]
    rows = []
    for date in DATE_LIST[:args.dates]:
        base = build_era5_scenario(cfg, date, energy_scale=1.0)
        for setting, alpha, eps in settings:
            sc = apply_factors(base, factors_from_profiles(profiles, alpha, eps))
            ref = run_arm(cfg, sc, "fixed_ref", carbon_cap=None, line_feedback=True,
                          carbon_budget=False, fixed_tasks=True)
            cap = (float(ref["metrics"]["emissions_t"]) *
                   (1.0 - float(cfg["carbon"]["budget_reduction"])))
            for name, fixed, line, budget in ARMS:
                r = run_arm(cfg, sc, name, carbon_cap=(cap if budget else None),
                            line_feedback=line, carbon_budget=budget, fixed_tasks=fixed)
                m = r.get("metrics") or {}
                rows.append({
                    "date": date, "setting": setting, "alpha": alpha, "epsilon": eps,
                    "arm": name, "failed": bool(r.get("failed")),
                    "curtailment_mwh": m.get("curtailment_mwh"),
                    "emissions_t": m.get("emissions_t"),
                    "total_cost_cny": m.get("total_cost_cny"),
                    "batch_completion_rate": m.get("batch_completion_rate"),
                    "fallback_count": m.get("fallback_count"),
                    "ac_feasible": m.get("ac_feasible"),
                    "carbon_cap_status": m.get("carbon_cap_status"),
                })
                arm_dir = out / date / setting / name
                arm_dir.mkdir(parents=True, exist_ok=True)
                (arm_dir / "metrics.json").write_text(json.dumps({
                    "date": date, "setting": setting, "alpha": alpha, "epsilon": eps,
                    "arm": name, "failed": bool(r.get("failed")), "metrics": m,
                }, ensure_ascii=False, indent=2), encoding="utf-8")
                print(date, setting, name, "failed" if r.get("failed") else "ok",
                      round(m.get("curtailment_mwh", 0) or 0, 1))
    with open(out / "summary.csv", "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    (out / "manifest.json").write_text(json.dumps({
        "batch": "robust_reserve_v4", "runs": len(rows), "dates": DATE_LIST[:args.dates],
        "settings": settings, "note": "one-sided reserve, not full two-stage DRO",
        "profiles": "empirical" if args.empirical else "WGAN",
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote", out / "summary.csv", len(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
