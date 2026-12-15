# -*- coding: utf-8 -*-
"""V3 supplement cases and shared treatment helpers.

The supplement is deliberately isolated from ``results/controlled_5dc_v2`` and
``results/controlled_5dc_v3`` (the earlier public-data package).  Results are
written to ``results/controlled_5dc_v3_supplement``.
"""
from __future__ import annotations

import copy
import json
import os
from contextlib import nullcontext
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
import pandas as pd

from .config import load_config
from .controlled import DispatchControls, fixed_reference, treatment, fingerprint
from .data_io.era5 import COORDS, _hourly, fetch_point
from .model import solve_horizon
from .scenario import BatchTask, build_scenario
from .scenario_public import pv_power_pu, wind_power_pu
from .runner import resolve_carbon_plan, run_arm
from .service_sensitivity import model_hook, delay_remote_start
from .audit_controlled import require
import gurobipy as gp


def force_caps(m, fields):
    if fields["inp"].mode == "da":
        cap = m.getConstrByName("daily_server_hours")
        require(cap is not None, "missing reference hours")
        cap.Sense = gp.GRB.EQUAL

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path(__file__).parent / "configs"
PUBLIC_DIR = ROOT / "data_processed" / "public_v3"
BLOCK_FILE = PUBLIC_DIR / "blocks_v3.json"
OUT = Path(os.environ.get(
    "SUPPLEMENT_OUT", ROOT / "results" / "controlled_5dc_v3_supplement"))

DA_TIME_LIMIT = float(os.environ.get("SUPPLEMENT_DA_TIME_LIMIT", "30"))
ID_TIME_LIMIT = float(os.environ.get("SUPPLEMENT_ID_TIME_LIMIT", "8"))
MIP_GAP = float(os.environ.get("SUPPLEMENT_MIP_GAP", "1e-3"))
TASK_SUFFIX = os.environ.get("SUPPLEMENT_TASK_SUFFIX", "_w4")

SYNTHETIC_BLOCK_SEEDS = {1: 20261207, 2: 20261208}
CORRIDORS = (1.0, 0.8)
SCALES = (1, 4, 8, 16)
E2_LEVELS = (18.0, 21.0, 24.0, 27.0, 30.0, 33.0, 36.0)
E2_LINE14 = (32.0, 48.0)
E3_CONDITIONS = (("scale8", 8, 1.0), ("scale8", 8, 0.8), ("scale16", 16, 0.8))
SCREEN_BLOCKS = (1, 2, 3)
MECH_BLOCKS = (1, 2)


@dataclass(frozen=True)
class Case:
    name: str
    block: int = 1
    kind: str = "public"       # public | synthetic
    scale: int = 1
    corridor: float = 1.0
    penetration: int = 80
    line19: float = None
    line14: float = None
    delay: int = 0
    weather_date: str = ""
    seed: int = 0


def load_blocks():
    return json.loads(BLOCK_FILE.read_text(encoding="utf-8"))


def block_record(block):
    for row in load_blocks()["blocks"]:
        if int(row["block"][1:]) == int(block):
            return row
    raise KeyError("unknown public block %s" % block)


def apply_corridor(cfg, corridor):
    if abs(float(corridor) - 1.0) < 1e-12:
        return
    base = cfg["network"]["branch_rating_mva"]
    stress = load_config(str(CONFIG / "stress_5dc.json"))["network"]["branch_rating_mva"]
    cfg["network"]["branch_rating_mva"] = [
        (a * float(corridor)) if a != b else a
        for a, b in zip(base, stress)]


def apply_branch_overrides(cfg, case):
    ratings = cfg["network"]["branch_rating_mva"]
    if case.line19 is not None:
        ratings[18] = float(case.line19)
    if case.line14 is not None:
        ratings[13] = float(case.line14)


def build_synthetic_scenario(cfg, case):
    return build_scenario(cfg, case.name, seed=cfg["seed"])


def build_public_scenario(cfg, case, block):
    """ERA5 renewables for the frozen block date + aggregated public tasks."""
    sc = build_scenario(cfg, case.name, seed=cfg["seed"])
    date = block["weather_date"]
    raw = {k: fetch_point(lat, lon, "2023-01-01", "2023-12-31",
                          cache_dir=str(ROOT / "data_raw" / "era5"))
           for k, (lat, lon) in COORDS.items()}
    wind_pu = wind_power_pu(_hourly(raw["wind_system"], "wind_speed_100m", date))
    ghi = _hourly(raw["pv_system"], "shortwave_radiation", date)
    temp = _hourly(raw["pv_system"], "temperature_2m", date)
    pv_pu = pv_power_pu(ghi / 1000.0, temp)
    idc_ghi = np.mean(np.vstack([
        _hourly(raw[k], "shortwave_radiation", date)
        for k in ("pv_idc1", "pv_idc2", "pv_idc3")]), axis=0)
    idc_temp = np.mean(np.vstack([
        _hourly(raw[k], "temperature_2m", date)
        for k in ("pv_idc1", "pv_idc2", "pv_idc3")]), axis=0)
    idc_pu = pv_power_pu(idc_ghi / 1000.0, idc_temp)
    rng = np.random.default_rng(int(date.replace("-", "")) + int(cfg["seed"]))
    err_cfg = cfg.get("renewable_forecast_error", {})
    from .scenario import _ar1_noise
    for ren in sc.renewables:
        pu = wind_pu if ren.kind == "wind" else (pv_pu if ren.name == "PV1" else idc_pu)
        actual = np.clip(float(ren.capacity_mw) * pu[:sc.slots], 0.0,
                         float(ren.capacity_mw))
        ren.available_mw = actual
        sigma = float(err_cfg.get("wind_sigma" if ren.kind == "wind" else "pv_sigma", 0.0))
        noise = _ar1_noise(rng, sc.slots, sigma)
        ren.forecast_mw = np.clip(
            actual * (1.0 + float(err_cfg.get("bias", 0.0)) + noise),
            0.0, float(ren.capacity_mw))
    return sc


def load_public_tasks(block, scale, sc):
    task_csv = PUBLIC_DIR / ("B%d_scale_%d%s_tasks.csv" % (
        int(block["block"][1:]), int(scale), TASK_SUFFIX))
    df = pd.read_csv(task_csv, float_precision="round_trip")
    site_index = {site["name"]: i for i, site in enumerate(sc.sites)}
    bus_index = [int(site["bus"]) for site in sc.sites]
    tasks = []
    for row in df.itertuples(index=False):
        s = int(row.origin_site)
        tasks.append(BatchTask(
            task_id=str(row.task_id), origin_site=s,
            arrival=int(row.arrival), deadline=int(row.deadline),
            energy_mwh=float(row.energy_mwh), data_gb=float(row.data_gb),
            migratable=bool(row.migratable), origin_bus=bus_index[s]))
    tasks.sort(key=lambda t: (t.arrival, t.task_id))
    return tasks


def make_case(case):
    cfg = load_config(str(CONFIG / "base_5dc.json"))
    cfg["solver"].update(threads=1, mip_gap=MIP_GAP,
                         da_time_limit=DA_TIME_LIMIT,
                         id_time_limit=ID_TIME_LIMIT)
    apply_corridor(cfg, case.corridor)
    apply_branch_overrides(cfg, case)
    if case.kind == "public":
        block = block_record(case.block)
        cfg["seed"] = int(block["seed"])
        sc = build_public_scenario(cfg, case, block)
        sc.tasks = load_public_tasks(block, case.scale, sc)
        sc.metadata.update({
            "data_source": "Alibaba GPU v2020 task-level reconstruction (V3 plan)",
            "block": block["block"],
            "scale": int(case.scale),
            "weather_date": block["weather_date"],
            "task_source": "aggregated public job-day slices",
            "n_tasks": len(sc.tasks),
            "total_batch_mwh": float(sum(t.energy_mwh for t in sc.tasks)),
        })
    else:
        cfg["seed"] = int(SYNTHETIC_BLOCK_SEEDS[int(case.block)]) if case.seed == 0 else int(case.seed)
        sc = build_synthetic_scenario(cfg, case)
        sc.metadata.update({
            "block": "B%d" % int(case.block),
            "synthetic_seed": int(cfg["seed"]),
            "task_source": "build_scenario synthetic tasks",
        })
    if case.penetration:
        ratio = (case.penetration / 100.0 * sc.base_load_mw.sum()
                 / sum(r.available_mw.sum() for r in sc.renewables))
        for r in sc.renewables:
            r.capacity_mw *= ratio
            r.available_mw = r.available_mw * ratio
            r.forecast_mw = r.forecast_mw * ratio
    sc.metadata.update(
        n_tasks=len(sc.tasks),
        total_batch_mwh=float(sum(t.energy_mwh for t in sc.tasks)),
        total_renewable_available_mwh=float(
            sum(r.available_mw.sum() * sc.dt for r in sc.renewables)),
        penetration=int(case.penetration),
        corridor=float(case.corridor),
        line19=case.line19,
        line14=case.line14,
    )
    return cfg, sc


def run_Liu(cfg, sc, ref):
    cfg = copy.deepcopy(cfg)
    # Liu-style adaptation: two-stage spatiotemporal + storage coordination with
    # dynamic nodal carbon intensity, fixed server schedule, DC-side carbon
    # pricing only.  The common execution/AC feedback layer is kept so every
    # compared arm meets the same delivery standard.
    cfg["carbon"]["scope"] = "dc_only"
    cfg["carbon_scope"] = "dc_only"
    plan = resolve_carbon_plan(cfg, use_carbon=True)
    controls = DispatchControls(fixed_time=None, capacity=ref[1],
                                server_hours=float(ref[1].sum() * sc.dt))
    return run_arm(
        cfg, sc, "Liu", controls=controls, carbon_budget=False, carbon_meta=plan,
        carbon_scope=plan["scope"], carbon_signal=True,
        carbon_price_cny_per_t=plan["carbon_price_cny_per_t"],
        line_feedback=True, risk_reserve=False,
        flags={"fixed_tasks": False, "carbon_signal": True,
               "line_feedback": True, "risk_aware": False, "migration": True})


def run_FixedJobs(cfg, sc, ref):
    cfg = copy.deepcopy(cfg)
    sim = copy.copy(sc)
    sim.tasks = [replace(t, migratable=False) for t in sc.tasks]
    plan = resolve_carbon_plan(cfg, use_carbon=True)
    ctrl = DispatchControls(fixed_time=ref[0], server_hours=float(ref[1].sum() * sc.dt))
    return run_arm(
        cfg, sim, "FixedJobs", controls=ctrl, carbon_budget=False, carbon_meta=plan,
        carbon_scope=plan["scope"], carbon_signal=True,
        carbon_price_cny_per_t=plan["carbon_price_cny_per_t"],
        line_feedback=True, risk_reserve=False,
        flags={"fixed_tasks": True, "carbon_signal": True, "line_feedback": True,
               "risk_aware": False, "migration": False})


def run_EqualHours(cfg, sc, ref):
    with model_hook(force_caps):
        return treatment(cfg, sc, ref, "S4")


def run_arm_supp(cfg, sc, ref, arm, delay=0):
    if arm in ("S0", "S1", "S2", "S3", "S4", "NoAC", "NoPrice", "Risk"):
        if delay:
            stats = {"limited": 0}
            def restrict(m, fields):
                stats["limited"] += delay_remote_start(m, fields)
            with model_hook(restrict):
                result = treatment(cfg, sc, ref, arm)
            result.setdefault("runtime", {})["delay_rule_limited"] = stats["limited"]
            return result
        return treatment(cfg, sc, ref, arm)
    if arm == "Liu":
        return run_Liu(cfg, sc, ref)
    if arm == "FixedJobs":
        return run_FixedJobs(cfg, sc, ref)
    if arm == "EqualHours":
        return run_EqualHours(cfg, sc, ref)
    raise ValueError("unknown arm %r" % arm)


# ---------------------------------------------------------------- experiment grid

def grid():
    """Yield (experiment, case, arm, delay) for the frozen supplement matrix."""
    # E1a public scale x corridor, S0/S4
    for b in SCREEN_BLOCKS:
        for scale in SCALES:
            for c in CORRIDORS:
                cname = "B%d_s%d_c%s" % (b, scale, ("100" if c == 1.0 else "80"))
                case = Case(name=cname, block=b, kind="public", scale=scale,
                            corridor=c, penetration=80)
                for arm in ("S0", "S4"):
                    yield "E1a", case, arm, 0
    # E1b public scheduling contribution at the two large scales
    for b in SCREEN_BLOCKS:
        for scale in (8, 16):
            for c in CORRIDORS:
                cname = "B%d_s%d_c%s" % (b, scale, ("100" if c == 1.0 else "80"))
                case = Case(name=cname, block=b, kind="public", scale=scale,
                            corridor=c, penetration=80)
                yield "E1b", case, "S3", 0
    # E2a line-19 capacity sweep (other four corridor lines remain at 80 %)
    for b in MECH_BLOCKS:
        for level in E2_LEVELS:
            cname = "B%d_l19_%g" % (b, level)
            case = Case(name=cname, block=b, kind="synthetic", scale=1,
                        corridor=0.8, penetration=80, line19=level)
            for arm in ("S0", "S4"):
                yield "E2a", case, arm, 0
    # E2b line-19 x line-14 interaction
    for b in MECH_BLOCKS:
        for l19 in (24.0, 30.0):
            for l14 in E2_LINE14:
                cname = "B%d_l19_%g_l14_%g" % (b, l19, l14)
                case = Case(name=cname, block=b, kind="synthetic", scale=1,
                            corridor=0.8, penetration=80, line19=l19, line14=l14)
                for arm in ("S0", "S4"):
                    yield "E2b", case, arm, 0
    # E2c feedback / scheduling / task-placement ablations at the two critical capacities
    for b in MECH_BLOCKS:
        for l19 in (24.0, 30.0):
            cname = "B%d_l19_%g" % (b, l19)
            case = Case(name=cname, block=b, kind="synthetic", scale=1,
                        corridor=0.8, penetration=80, line19=l19)
            for arm in ("NoAC", "S3", "EqualHours", "FixedJobs"):
                yield "E2c", case, arm, 0
    # E3 same-condition benchmark: only the new Liu-style arm; S0/S3/S4 are in E1a/E1b
    for b in SCREEN_BLOCKS:
        for label, scale, corridor in E3_CONDITIONS:
            cname = "B%d_s%d_c%s" % (b, scale, ("100" if corridor == 1.0 else "80"))
            case = Case(name=cname, block=b, kind="public", scale=scale,
                        corridor=corridor, penetration=80)
            yield "E3", case, "Liu", 0
    # E4 service delay on public reconstructed load
    for b in SCREEN_BLOCKS:
        for scale in (8, 16):
            for c in CORRIDORS:
                cname = "B%d_s%d_c%s_d1" % (b, scale, ("100" if c == 1.0 else "80"))
                case = Case(name=cname, block=b, kind="public", scale=scale,
                            corridor=c, penetration=80, delay=1)
                yield "E4", case, "S4", 1


def output_path(experiment, case, arm, delay=0):
    tag = arm if not delay else "%s_delay%d" % (arm, delay)
    return OUT / experiment / case.name / tag
