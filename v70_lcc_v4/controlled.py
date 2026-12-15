"""Matched IEEE14/5-DC studies. No edits to the original paper results."""
import copy
from dataclasses import asdict, dataclass, replace
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.optimize import linprog

from .config import load_config
from .data_io.era5 import DATE_LIST, build_era5_scenario
from .model import DispatchControls
from .runner import resolve_carbon_plan, run_arm
from .scenario import build_scenario

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path(__file__).parent / "configs"
OUT = ROOT / "results" / "controlled_5dc_v2"
PUBLIC_TASKS = ROOT / "data_processed" / "alibaba_v2020_24h_mwh.csv"
BASIC = ("S0", "S1", "S2", "S3", "S4")
# NoAC leaves the final security check and fallback in place.
EXTRA = ("NoAC", "NoPrice", "Risk")
DIAGNOSTICS = ("Uncapped", "Cost100")


@dataclass(frozen=True)
class Case:
    name: str
    date: str = ""
    stress: bool = False
    corridor: float = 1.0
    penetration: int = 0
    scale: float = 1.0
    delay: int = 0
    share: int = -1
    price: float = 150.0


def experiment_matrix():
    yield "main", Case("regular"), BASIC + EXTRA
    yield "main", Case("congested", stress=True), BASIC + EXTRA
    for day in DATE_LIST:
        arms = BASIC + ("Risk", "NoPrice")
        if day == "2023-04-10":
            arms += DIAGNOSTICS
        yield "weather", Case(day, date=day), arms
    for p in (20, 40, 60, 80, 100):
        for scale in (0.5, 1, 2, 4, 6, 8, 10):
            # Alibaba 1x = 0.0354 MWh. Use a single fixed wind/solar profile.
            yield "scale", Case("p%d_k%g" % (p, scale), penetration=p, scale=scale), ("S0", "S4")
        for rate in (60, 80, 100, 110, 120):
            yield "line", Case("p%d_l%d" % (p, rate), penetration=p, corridor=rate/100), ("S0", "S4")
    for delay in (1, 2, 4, 6, 8, 12):
        for share in (0, 20, 50, 80, 100):
            yield "window", Case("d%d_s%d" % (delay, share), delay=delay, share=share), ("S0", "S4")
    for price in (0, 50, 100, 150, 200, 300, 500):
        yield "price", Case("c%d" % price, price=price), ("S0", "S4")


def make_case(group, case):
    cfg = load_config(str(CONFIG / "base_5dc.json"))
    cfg["solver"].update(threads=1, mip_gap=1e-3, da_time_limit=30, id_time_limit=8)
    cfg["carbon"]["carbon_price_cny_per_t"] = case.price
    if case.stress or case.corridor != 1:
        normal = cfg["network"]["branch_rating_mva"]
        stress = load_config(str(CONFIG / "stress_5dc.json"))["network"]["branch_rating_mva"]
        cfg["network"]["branch_rating_mva"] = [
            (b if case.stress else a * case.corridor) if a != b else a
            for a, b in zip(normal, stress)]
    if case.date:
        sc = build_era5_scenario(cfg, case.date, tasks_csv=PUBLIC_TASKS, forecast_error=True)
    else:
        sc = build_scenario(cfg, case.name, seed=cfg["seed"])
    if group == "scale":
        from .scenario_public import _load_tasks
        sc.tasks = _load_tasks(PUBLIC_TASKS,
                               sites=sc.sites, slots=sc.slots, energy_scale=case.scale)
    if case.delay:
        # Freeze every random draw. A deterministic ranking gives nested sets.
        order = sorted(t.task_id for t in sc.tasks)
        np.random.default_rng(cfg["seed"]).shuffle(order)
        eligible = set(order[:round(len(order) * case.share / 100)])
        sc.tasks = [replace(t, deadline=min(t.arrival + case.delay, sc.slots - 1),
                            migratable=t.task_id in eligible) for t in sc.tasks]
    if case.penetration:
        ratio = (case.penetration / 100 * sc.base_load_mw.sum()
                 / sum(r.available_mw.sum() for r in sc.renewables))
        for r in sc.renewables:
            r.capacity_mw *= ratio
            r.available_mw = r.available_mw * ratio
            r.forecast_mw = r.forecast_mw * ratio
    sc.metadata.update(n_tasks=len(sc.tasks), total_batch_mwh=sum(t.energy_mwh for t in sc.tasks),
                       total_renewable_available_mwh=sum(r.available_mw.sum() * sc.dt for r in sc.renewables))
    return cfg, sc


def fingerprint(sc, network=True):
    """Hash physical inputs, never the treatment or the case label."""
    payload = [sc.sites, [asdict(t) for t in sc.tasks], sc.interactive_mwh.tolist(),
               sc.base_load_mw.tolist(), sc.base_load_forecast_mw.tolist(),
               sc.base_q_mvar.tolist(), sorted(sc.wan_bandwidth_gb_per_h.items()),
               [(r.name, r.bus, r.available_mw.tolist(), r.forecast_mw.tolist()) for r in sc.renewables]]
    if network:
        payload.append(sc.net.rate.tolist())
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=float).encode()).hexdigest()


def fixed_reference(sc):
    """Site-local, grid-blind trace closest in L1 to flat service per original job.

    Never shrink, roll past the deadline or aggregate jobs. Return None when
    even a capacity-feasible origin-only schedule does not exist.
    """
    T = sc.slots
    profiles = {t.task_id: np.zeros(T) for t in sc.tasks}
    capacity = np.zeros((sc.n_sites, T))
    slow = int(sc.cfg["time"]["slow_period_slots"])
    for s, site in enumerate(sc.sites):
        tasks = [t for t in sc.tasks if t.origin_site == s]
        per_server = site["p_load_kw_per_server"] * sc.dt / 1000
        room = per_server * site["s_max"] - sc.interactive_mwh[s]
        if room.min() < -1e-8:
            return None
        indices = [(j, k) for j, job in enumerate(tasks)
                   for k in range(job.arrival, job.deadline + 1)]
        n = len(indices)
        amounts = np.array([tasks[j].energy_mwh / (tasks[j].deadline - tasks[j].arrival + 1)
                            for j, k in indices])
        demand = np.zeros((T, n))
        jobs = np.zeros((len(tasks), n))
        for i, (j, k) in enumerate(indices):
            demand[k, i] = jobs[j, i] = 1
        if np.any(demand @ amounts > room + 1e-8):
            # x = executed, z >= max(x-flat, 0); conservation implies L1 = 2 sum(z)
            sol = linprog(np.r_[np.zeros(n), np.ones(n)],
                          A_ub=np.block([[demand, np.zeros_like(demand)], [np.eye(n), -np.eye(n)]]),
                          b_ub=np.r_[room, amounts], A_eq=np.c_[jobs, np.zeros_like(jobs)],
                          b_eq=[job.energy_mwh for job in tasks], method="highs")
            if sol.status == 2:
                return None
            if not sol.success:
                raise RuntimeError(sol.message)
            amounts = sol.x[:n]
        for value, (j, k) in zip(amounts, indices):
            profiles[tasks[j].task_id][k] = value
        need = (sc.interactive_mwh[s] + demand @ amounts) / per_server
        for k in range(0, T, slow):
            capacity[s, k:k+slow] = max(site["s_min"], np.ceil(need[k:k+slow].max() - 1e-8))
    return profiles, capacity


def treatment(cfg, sc, reference, arm):
    if arm not in BASIC + EXTRA + DIAGNOSTICS:
        raise ValueError(arm)
    cfg = copy.deepcopy(cfg)
    plan = resolve_carbon_plan(cfg, use_carbon=arm != "NoPrice")
    if arm == "Cost100":
        cfg["objective"]["w_cost"] *= 100
    if arm in ("S0", "S1"):
        sc = copy.copy(sc)
        sc.tasks = [replace(t, migratable=False) for t in sc.tasks]
    profile, capacity = reference
    controls = DispatchControls(
        fixed_time=profile if arm in ("S0", "S2") else None,
        capacity=capacity if arm in BASIC[:4] else None,
        server_hours=None if arm in DIAGNOSTICS else float(capacity.sum()*sc.dt))
    return run_arm(cfg, sc, arm, controls=controls, carbon_budget=False, carbon_meta=plan,
                   carbon_scope=plan["scope"], carbon_signal=arm != "NoPrice",
                   carbon_price_cny_per_t=plan["carbon_price_cny_per_t"],
                   line_feedback=arm != "NoAC", risk_reserve=arm == "Risk",
                   flags={"fixed_tasks": arm == "S0", "carbon_signal": arm != "NoPrice",
                          "line_feedback": arm != "NoAC", "risk_aware": arm == "Risk",
                          "migration": arm not in ("S0", "S1")})
