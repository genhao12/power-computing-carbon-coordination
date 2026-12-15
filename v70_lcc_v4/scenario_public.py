# -*- coding: utf-8 -*-
"""Build a Scenario from public-data CSVs (Alibaba v2020 + Liu A2 / ERA5).

This module intentionally keeps the v2 conventional load and site/storage
configuration unchanged, replacing only the two input blocks the design asks
for in the first round:

* renewable availability (A2 or ERA5-derived);
* batch task list (Alibaba v2020-derived, optionally scaled).

The forecast equals the realised value in the zero-error interface test; a
forecast-error batch can add perturbations later.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .scenario import BatchTask, build_scenario

WIND_CUT_IN = 3.0
WIND_RATED = 12.0
WIND_CUT_OUT = 25.0
NOCT_C = 45.0
PV_GAMMA = -0.004


def wind_power_pu(speed_mps):
    v = np.asarray(speed_mps, dtype=float)
    out = np.zeros_like(v)
    ramp = (v >= WIND_CUT_IN) & (v < WIND_RATED)
    out[ramp] = (v[ramp] ** 3 - WIND_CUT_IN ** 3) / (WIND_RATED ** 3 - WIND_CUT_IN ** 3)
    out[(v >= WIND_RATED) & (v < WIND_CUT_OUT)] = 1.0
    return np.clip(out, 0.0, 1.0)


def pv_power_pu(ghi_kw_m2, temp_c=25.0):
    g = np.asarray(ghi_kw_m2, dtype=float)          # kW/m2
    tcell = np.asarray(temp_c, dtype=float) + (NOCT_C - 20.0) * (g * 1000.0) / 800.0
    pu = (g / 1.0) * (1.0 + PV_GAMMA * (tcell - 25.0))
    return np.clip(pu, 0.0, 1.0)


def _read_a2(path):
    df = pd.read_csv(path)
    if len(df) != 24:
        raise ValueError("A2 curve must have 24 hourly rows, got %d" % len(df))
    return df


def build_a2_scenario(cfg, name="a2_interface", seed=None, a2_csv="data_processed/liu_a2_curves.csv",
                      tasks_csv="data_processed/alibaba_v2020_24h.csv",
                      energy_scale=10.0):
    """Replace v2 renewables/tasks with A2 digitized curves + Alibaba tasks."""
    sc = build_scenario(cfg, name=name, seed=seed)
    T = sc.slots
    a2 = _read_a2(a2_csv)
    wind = wind_power_pu(a2["wind_mps"].to_numpy())[:T]
    ghi = a2["ghi_pv_kw_m2"].to_numpy()[:T]
    pv = pv_power_pu(ghi)
    for ren in sc.renewables:
        if ren.kind == "wind":
            pu = wind
        else:
            pu = pv
        actual = np.clip(float(ren.capacity_mw) * pu, 0.0, float(ren.capacity_mw))
        ren.available_mw = actual
        # zero-error interface test: forecast = realised
        ren.forecast_mw = actual.copy()
    tasks = _load_tasks(tasks_csv, energy_scale=energy_scale, slots=T, sites=sc.sites)
    sc.tasks = tasks
    sc.metadata.update({
        "data_source": "Liu Appendix A Fig. A2 (digitized) + Alibaba cluster-trace-gpu-v2020",
        "renewable_source": "Liu A2 digitized; five IDC irradiance curves approximated as shared PV shape",
        "task_source": "Alibaba cluster-trace-gpu-v2020 pai_task_table/job/sensor; 30-job stratified sample",
        "task_energy_scale": float(energy_scale),
        "total_renewable_available_mwh": float(sum(r.available_mw.sum() for r in sc.renewables) * sc.dt),
        "total_batch_mwh": float(sum(t.energy_mwh for t in tasks)),
        "n_tasks": len(tasks),
    })
    return sc


def _load_tasks(path, *, sites, energy_scale=1.0, slots=24):
    # The archived unmarked CSV is still used to reproduce legacy runs.
    checked = Path(path).name == "alibaba_v2020_24h_mwh.csv"
    df = pd.read_csv(path, float_precision="round_trip" if checked else None)
    if checked or "energy_unit" in df:
        from .data_io.alibaba_v2020 import validate_gpu_energy
        validate_gpu_energy(df)
        if not np.isfinite(energy_scale) or energy_scale <= 0:
            raise ValueError("A positive finite energy scale is required")
    site_index = {site["name"]: i for i, site in enumerate(sites)}
    if len(site_index) != len(sites):
        raise ValueError("duplicate site name in scenario")
    if "origin_site" not in df or df["task_id"].duplicated().any():
        raise ValueError("task catalogue requires origin_site and unique task_id")
    tasks = []
    for i, row in df.iterrows():
        site = str(row["origin_site"]).strip()
        if site not in site_index:
            raise ValueError("unknown origin_site %r for %s" % (site, row["task_id"]))
        s = site_index[site]
        arrival = int(np.clip(int(row["arrival_slot"]), 0, slots - 1))
        deadline = int(np.clip(int(row["deadline_slot"]), arrival + 1, slots - 1))
        tasks.append(BatchTask(
            task_id=str(row["task_id"]),
            origin_site=s,
            arrival=arrival,
            deadline=deadline,
            energy_mwh=float(row["energy_mwh"]) * float(energy_scale),
            data_gb=float(row["data_gb"]),
            migratable=bool(row.get("migratable", True)),
            origin_bus=int(sites[s]["bus"]),
        ))
    tasks.sort(key=lambda t: (t.arrival, t.task_id))
    return tasks
