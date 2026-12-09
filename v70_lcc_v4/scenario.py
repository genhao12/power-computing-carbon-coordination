# -*- coding: utf-8 -*-
"""Scenario construction for the v70 integrated electricity-computing-carbon model.

A scenario is a fully deterministic, seeded set of exogenous inputs:

* IEEE 14-bus system load (base load) for actual and day-ahead forecast values;
* wind / PV available output (actual and day-ahead forecast);
* interactive workload (must be served locally in the arrival slot);
* batch workload tasks (arrival, deadline, IT energy, data volume, migratable);
* data-centre sites (bus, capacity bounds, storage, ice storage).

Day-ahead uses ``forecast_*`` arrays, the intraday receding-horizon loop uses the
realised values.  Both are generated from one seed so paired experiments share
identical inputs.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
import numpy as np

from .network14 import Network

# --------------------------------------------------------------------------- #
# Normalised daily profiles (24 hourly values, [0, 1]); [SUBSTITUTE] inputs.
# --------------------------------------------------------------------------- #
WIND_PROFILES = {
    "wind_a": np.array([0.78, 0.82, 0.85, 0.86, 0.84, 0.78, 0.68, 0.56, 0.45,
                        0.36, 0.30, 0.28, 0.30, 0.34, 0.40, 0.48, 0.58, 0.66,
                        0.72, 0.76, 0.80, 0.82, 0.80, 0.78]),
    "wind_b": np.array([0.55, 0.60, 0.65, 0.70, 0.72, 0.68, 0.60, 0.52, 0.45,
                        0.40, 0.38, 0.40, 0.45, 0.50, 0.58, 0.66, 0.72, 0.76,
                        0.78, 0.74, 0.68, 0.62, 0.58, 0.55]),
}
PV_PROFILES = {
    "pv_a": np.array([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.02, 0.12, 0.30, 0.52,
                      0.72, 0.87, 0.96, 0.99, 0.94, 0.82, 0.62, 0.38, 0.16,
                      0.03, 0.0, 0.0, 0.0, 0.0]),
    "pv_b": np.array([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.01, 0.08, 0.24, 0.45,
                      0.65, 0.80, 0.88, 0.90, 0.84, 0.72, 0.55, 0.33, 0.12,
                      0.02, 0.0, 0.0, 0.0, 0.0]),
}


@dataclass
class Renewable:
    name: str
    bus: int
    kind: str
    capacity_mw: float
    profile: str
    available_mw: np.ndarray = None       # realised (used intraday / ex-post)
    forecast_mw: np.ndarray = None        # day-ahead forecast


@dataclass
class BatchTask:
    task_id: str
    origin_site: int
    arrival: int
    deadline: int
    energy_mwh: float
    data_gb: float
    migratable: bool
    origin_bus: int = 0


@dataclass
class Scenario:
    name: str
    cfg: dict
    net: Network
    slots: int
    dt: float
    base_load_mw: np.ndarray              # (T, nbus) realised system load
    base_load_forecast_mw: np.ndarray     # (T, nbus) day-ahead forecast
    base_q_mvar: np.ndarray               # (T, nbus) reactive load (same shape)
    renewables: list
    sites: list
    interactive_mwh: np.ndarray           # (n_sites, T) local interactive IT energy
    tasks: list
    wan_bandwidth_gb_per_h: dict
    seed: int
    metadata: dict = field(default_factory=dict)

    @property
    def n_sites(self) -> int:
        return len(self.sites)

    def bus_indices(self) -> np.ndarray:
        return np.array([self.net.idx[b] for b in [s["bus"] for s in self.sites]],
                        dtype=int)


def _ar1_noise(rng, n, sigma, rho=0.6):
    """Stationary AR(1) noise with marginal std ``sigma``."""
    if n <= 0:
        return np.zeros(0)
    eps = rng.normal(0.0, 1.0, n)
    out = np.zeros(n)
    out[0] = eps[0]
    for t in range(1, n):
        out[t] = rho * out[t - 1] + np.sqrt(1.0 - rho ** 2) * eps[t]
    return out * sigma


def _norm_profile(values):
    values = np.asarray(values, dtype=float)
    total = values.sum()
    return values / total if total > 0 else values


def build_scenario(cfg: dict, name: str = "base", seed: int = None) -> Scenario:
    """Build one deterministic scenario (paired arms must use the same seed)."""
    rng = np.random.default_rng(int(cfg["seed"] if seed is None else seed))
    T = int(cfg["time"]["slots"])
    dt = float(cfg["time"]["dt_hours"])
    net_cfg = cfg.get("network", {}) or {}
    case_id = str(net_cfg.get("case_id", "ieee14")).strip().lower()
    if case_id in ("ieee39", "case39", "39"):
        from .network39 import Network39
        net = Network39(branch_rating_mva=net_cfg.get("branch_rating_mva"),
                        vg_cap=net_cfg.get("vg_cap"))
    else:
        net = Network(branch_rating_mva=cfg["network"]["branch_rating_mva"],
                      vg_cap=cfg["network"].get("vg_cap"))

    # ------------------------------------------------------------ system load
    shape = np.asarray(cfg["load"]["daily_shape"], dtype=float)[:T]
    scale = float(cfg["load"]["scale"])
    bus_noise = 1.0 + rng.normal(0.0, 0.01, size=(net.nbus,))
    base = np.zeros((T, net.nbus))
    for t in range(T):
        base[t] = net.pd * shape[t] * scale * bus_noise
    noise = _ar1_noise(rng, T, float(cfg["load"]["forecast_noise_sigma"]))
    forecast = base * (1.0 + cfg["load"]["forecast_bias"] + noise[:, None])
    forecast = np.maximum(forecast, 0.0)
    base_q = np.zeros_like(base)
    for t in range(T):
        ratio = net.qd / np.maximum(net.pd, 1e-9)
        base_q[t] = base[t] * ratio

    # ------------------------------------------------------------ renewables
    renewables = []
    for spec in cfg["renewables"]:
        if spec["kind"] == "wind":
            profile = WIND_PROFILES[spec["profile"]]
            sigma = float(cfg["renewable_forecast_error"]["wind_sigma"])
        else:
            profile = PV_PROFILES[spec["profile"]]
            sigma = float(cfg["renewable_forecast_error"]["pv_sigma"])
        shape_r = profile[:T]
        day_noise = 0.92 + 0.16 * rng.random()          # daily capacity factor draw
        actual = spec["capacity_mw"] * shape_r * day_noise
        actual = np.clip(actual, 0.0, spec["capacity_mw"])
        err = _ar1_noise(rng, T, sigma)
        fc = np.clip(actual * (1.0 + cfg["renewable_forecast_error"]["bias"] + err),
                     0.0, spec["capacity_mw"])
        renewables.append(Renewable(name=spec["name"], bus=int(spec["bus"]),
                                    kind=spec["kind"],
                                    capacity_mw=float(spec["capacity_mw"]),
                                    profile=spec["profile"],
                                    available_mw=actual, forecast_mw=fc))

    # --------------------------------------------------------- interactive load
    # Global heat switch: main experiments set ``heat.enabled = false`` so that the
    # electricity-computing-carbon protocol is single-energy-carrier.  A per-site
    # ``heat.enabled`` value written by the appendix scripts always wins, so the
    # heat-recovery code in ``model.py`` stays reachable without being deleted.
    global_heat = cfg.get("heat", {}).get("enabled")
    sites_cfg = copy.deepcopy(cfg["sites"])
    for site in sites_cfg:
        heat = dict(site.get("heat") or {})
        if "enabled" not in heat:
            heat["enabled"] = bool(global_heat) if global_heat is not None else True
        site["heat"] = heat
    int_shape = _norm_profile(np.asarray(cfg["workload"]["interactive_shape"])[:T])
    interactive = np.zeros((len(sites_cfg), T))
    for s, site in enumerate(sites_cfg):
        daily = float(cfg["workload"]["interactive_daily_mwh"][site["name"]])
        interactive[s] = daily * int_shape
        # small per-site noise, renormalised to keep the daily total
        jitter = 1.0 + rng.normal(0.0, 0.03, T)
        interactive[s] *= jitter
        interactive[s] *= daily / interactive[s].sum()

    # ------------------------------------------------------------------ tasks
    tasks = []
    site_buses = [int(s["bus"]) for s in sites_cfg]
    for s, site in enumerate(sites_cfg):
        count = int(cfg["workload"].get("task_count_override", site["task_count"]))
        for k in range(count):
            arrival = int(rng.integers(int(cfg["workload"]["batch_arrival_range"][0]),
                                       int(cfg["workload"]["batch_arrival_range"][1]) + 1))
            delay_lo, delay_hi = cfg["workload"]["batch_delay_range"]
            delay = int(rng.integers(int(delay_lo), int(delay_hi) + 1))
            deadline = int(min(T - 1, arrival + delay))
            energy = float(rng.uniform(*cfg["workload"]["batch_energy_mwh_range"]))
            data_gb = float(rng.uniform(*cfg["workload"]["batch_data_gb_range"]))
            migratable = bool(rng.random() < cfg["workload"]["batch_migratable_share"])
            tasks.append(BatchTask(task_id="%s-B%02d" % (site["name"], k),
                                   origin_site=s, arrival=arrival,
                                   deadline=deadline, energy_mwh=round(energy, 4),
                                   data_gb=round(data_gb, 3), migratable=migratable,
                                   origin_bus=site_buses[s]))
    tasks.sort(key=lambda task: (task.arrival, task.task_id))

    # ------------------------------------------------------------ WAN matrix
    band = {}
    for left in range(len(sites_cfg)):
        for right in range(len(sites_cfg)):
            if left == right:
                continue
            keys = ["%s|%s" % (sites_cfg[left]["name"], sites_cfg[right]["name"]),
                    "%s|%s" % (sites_cfg[right]["name"], sites_cfg[left]["name"])]
            value = 0.0
            for key in keys:
                if key in cfg["workload"]["wan_bandwidth_gb_per_h"]:
                    value = float(cfg["workload"]["wan_bandwidth_gb_per_h"][key])
                    break
            band[(left, right)] = value

    metadata = {
        "name": name,
        "seed": int(cfg["seed"] if seed is None else seed),
        "slots": T,
        "dt_hours": dt,
        "total_system_load_mwh": float(base.sum() * dt),
        "total_renewable_available_mwh": float(sum(r.available_mw.sum() * dt for r in renewables)),
        "total_interactive_mwh": float(interactive.sum() * dt),
        "total_batch_mwh": float(sum(task.energy_mwh for task in tasks)),
        "n_tasks": len(tasks),
        "n_sites": len(sites_cfg),
        "heat_enabled": [bool(site["heat"].get("enabled", True)) for site in sites_cfg],
        "heat_global_switch": None if global_heat is None else bool(global_heat),
    }
    return Scenario(name=name, cfg=cfg, net=net, slots=T, dt=dt,
                    base_load_mw=base, base_load_forecast_mw=forecast,
                    base_q_mvar=base_q, renewables=renewables,
                    sites=sites_cfg, interactive_mwh=interactive, tasks=tasks,
                    wan_bandwidth_gb_per_h=band,
                    seed=int(cfg["seed"] if seed is None else seed),
                    metadata=metadata)


def renewable_bus_vectors(scenario: Scenario, use_forecast: bool = False):
    """Return (nbus, T) available renewable power per bus and the renewable list."""
    T = scenario.slots
    vec = np.zeros((scenario.net.nbus, T))
    for ren in scenario.renewables:
        bus = scenario.net.idx[ren.bus]
        values = ren.forecast_mw if use_forecast else ren.available_mw
        vec[bus] += values[:T]
    return vec


def site_bus_vectors(scenario: Scenario):
    return scenario.bus_indices()

