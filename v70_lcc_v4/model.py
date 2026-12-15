# -*- coding: utf-8 -*-
"""Joint electricity-computing-carbon optimisation model (Gurobi MILP).

The model combines, in one optimisation problem:

* a lossless DC optimal power flow of the IEEE 14-bus system with convex
  piecewise-linear generation costs and a hard system carbon budget;
* the Song et al. (2026) deterministic data-centre model (Eq.(6)-(13)):
  interactive workload fixed locally, batch workload spatial migration +
  temporal deferral within effective delay windows, server-count capacity,
  idle-plus-load IT power and PUE cooling;
* battery energy storage and ice-storage cooling at every data centre;
* a nodal carbon-intensity signal (from a previous carbon-emission-flow pass)
  that prices data-centre load at its node/time;
* AC-security feedback upper bounds on site net load (and renewable output),
  added by the outer AC audit loop.

Both the day-ahead capacity problem (integer server counts, full-day horizon)
and the intraday receding-horizon problem (fixed capacity, remaining tasks and
remaining carbon budget) are built by :func:`solve_horizon`.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import time
import numpy as np
import gurobipy as gp
from gurobipy import GRB

from .network14 import Network
from .scenario import Scenario

# strong penalties used to keep the decompositions feasible without changing
# the primary lexicographic intention (all in objective units = MWh equivalent)
PENALTY_DROP_PER_MWH = 50.0
PENALTY_CARBON_PER_T = 10.0
PENALTY_AC_PER_MW = 10.0
PENALTY_REN_PER_MW = 10.0


@dataclass
class DispatchControls:
    """Optional paired-study restrictions. All profiles use absolute slot indices."""
    capacity: np.ndarray = None
    server_hours: float = None
    fixed_time: dict = None
    da_cost_limit: float = None
    da_emission_limit: float = None
    minimize_curtailment: bool = False


@dataclass
class SolveInputs:
    mode: str                                  # "da" | "id"
    horizon: list                              # absolute slot indices
    capacity: np.ndarray = None                # (n_sites, T) fixed server counts (ID)
    task_remaining: dict = None                # task_id -> remaining MWh (ID)
    task_earliest: dict = None                 # task_id -> earliest slot (ID)
    soc_init: dict = None                      # (site, "battery"/"ice") -> SOC fraction
    soc_terminal: dict = None                  # (site, "battery"/"ice") -> end-of-horizon SOC
    carbon_budget_remaining: float = None      # tCO2, None = no budget
    carbon_signal: np.ndarray = None           # (n_sites, T) tCO2/MWh signal
    carbon_price_cny_per_t: float = 0.0        # lambda_c, ex-ante price on the signal
    carbon_scope: str = "dc_only"              # system_plus_dc | dc_only
    site_load_upper: dict = None               # (site, slot) -> MW
    ren_upper: dict = None                     # (ren_index, slot) -> MW
    branch_limit_factor: np.ndarray = None     # (nbranch, T) multiplier, default 1
    loss_allowance_mw: np.ndarray = None       # (T,) approximate network losses at slack bus
    prev_pg: np.ndarray = None                 # (ngen,) generation of slot before horizon
    use_forecast: bool = False
    allow_task_drop: bool = False   # emergency relaxation for intraday infeasibility
    log_file: str = None
    time_limit: float = 120.0
    mip_gap: float = 1e-4
    threads: int = 0                            # Gurobi threads; 0 = automatic
    output_flag: int = 0
    controls: DispatchControls = None
    assigned_sites: dict = None  # irrevocable destination from the release slot


@dataclass
class SolveResult:
    status: str
    objective: float = 0.0
    runtime: float = 0.0
    gurobi_runtime: float = 0.0
    feasible: bool = False
    pg: np.ndarray = None
    ren: np.ndarray = None
    theta: np.ndarray = None
    branch_flow_mw: np.ndarray = None
    curtail_mwh: np.ndarray = None             # (nren, T)
    emissions_t: np.ndarray = None             # (T,)
    gen_cost_cny: np.ndarray = None            # (T,)
    server_count: np.ndarray = None            # (n_sites, T)
    it_load_mw: np.ndarray = None
    cooling_mw: np.ndarray = None
    site_net_mw: np.ndarray = None
    batt_ch_mw: np.ndarray = None
    batt_dis_mw: np.ndarray = None
    batt_soc: np.ndarray = None                # (n_sites, T+1)
    ice_ch_mw: np.ndarray = None
    ice_dis_mw: np.ndarray = None
    ice_soc: np.ndarray = None                 # (n_sites, T+1)
    drop_mwh: dict = field(default_factory=dict)
    task_energy: dict = field(default_factory=dict)   # task_id -> (n_sites, T)
    task_site: dict = field(default_factory=dict)
    terms: dict = field(default_factory=dict)
    carbon_slack_t: float = 0.0
    ac_slack_mw: float = 0.0
    note: str = ""
    log_excerpt: str = ""


def _ren_avail(scenario: Scenario, use_forecast: bool):
    arr = np.zeros((len(scenario.renewables), scenario.slots))
    for i, ren in enumerate(scenario.renewables):
        values = ren.forecast_mw if use_forecast else ren.available_mw
        arr[i] = values[:scenario.slots]
    return np.maximum(arr, 0.0)


def _gen_cost_pieces(net: Network, cfg: dict):
    """Convex piecewise-linear approximation of MATPOWER quadratic gen costs."""
    pieces = []
    k = int(cfg["generation"]["cost_segments"])
    for g in range(net.ngen):
        pmin, pmax = float(net.pmin[g]), float(net.pmax[g])
        c2, c1, c0 = float(net.c2[g]), float(net.c1[g]), float(net.c0[g])
        if pmax <= pmin + 1e-9:
            pieces.append({"width": [], "slope": [],
                           "offset": c0 + c1 * pmin + c2 * pmin ** 2})
            continue
        width = (pmax - pmin) / k
        slopes = []
        for i in range(k):
            mid = pmin + (i + 0.5) * width
            slopes.append(2.0 * c2 * mid + c1)
        pieces.append({"width": [width] * k, "slope": slopes,
                       "offset": c0 + c1 * pmin + c2 * pmin ** 2})
    return pieces


def solve_horizon(cfg: dict, scenario: Scenario, inp: SolveInputs, verbose: bool = False):
    t_start = time.time()
    net = scenario.net
    slots = np.asarray(inp.horizon, dtype=int)
    T = len(slots)
    dt = scenario.dt
    nsites = scenario.n_sites
    nren = len(scenario.renewables)
    nbus, ngen, nbranch = net.nbus, net.ngen, net.nbranch
    site_bus_idx = np.asarray([net.idx[int(s["bus"])] for s in scenario.sites], dtype=int)
    gen_bus_idx = np.asarray(net.gen_idx, dtype=int)
    ren_bus_idx = np.asarray([net.idx[r.bus] for r in scenario.renewables], dtype=int)
    ef = np.asarray(cfg["generation"]["emission_factor_t_per_mwh"], dtype=float)
    objw = cfg["objective"]
    ctrl = inp.controls

    base_load = (scenario.base_load_forecast_mw if inp.use_forecast
                 else scenario.base_load_mw)[slots]
    avail = _ren_avail(scenario, inp.use_forecast)[:, slots]
    if inp.carbon_signal is None:
        carbon_signal = np.zeros((nsites, T))
    else:
        carbon_signal = np.asarray(inp.carbon_signal, dtype=float)
        if carbon_signal.shape[1] != T:
            carbon_signal = carbon_signal[:, slots]

    m = gp.Model("v70_lcc_" + inp.mode)
    m.Params.OutputFlag = 0 if (not verbose and int(inp.output_flag) == 0) else 1
    if inp.log_file:
        m.Params.LogFile = inp.log_file
        m.Params.LogToConsole = 0
    # Internally use Wh for small controlled jobs. Keep network, service,
    # transfer and objective terms in their original MW/MWh units.
    units = (1e6 if ctrl is not None and any(
        0 < task.energy_mwh < 1e-4 for task in scenario.tasks) else 1.0)
    if units > 1:
        m.Params.FeasibilityTol = 1e-9
        m.Params.IntFeasTol = 1e-9
    m.Params.MIPGap = float(inp.mip_gap)
    m.Params.TimeLimit = float(inp.time_limit)
    m.Params.Threads = int(inp.threads or 0)

    # --------------------------------------------------------------- grid vars
    pg = m.addVars(ngen, T, lb=0.0, name="pg")
    ren = m.addVars(nren, T, lb=0.0, name="ren")
    theta = m.addVars(nbus, T, lb=-GRB.INFINITY, ub=GRB.INFINITY, name="theta")
    flow = m.addVars(nbranch, T, lb=-GRB.INFINITY, ub=GRB.INFINITY, name="flow")
    for t in range(T):
        m.addConstr(theta[0, t] == 0.0, name="slack_%d" % t)

    pieces = _gen_cost_pieces(net, cfg)
    gen_cost_expr = 0.0
    for g in range(ngen):
        for t in range(T):
            m.addConstr(pg[g, t] >= float(net.pmin[g]))
            m.addConstr(pg[g, t] <= float(net.pmax[g]))
            total = gp.LinExpr()
            for k, width in enumerate(pieces[g]["width"]):
                if width <= 0:
                    continue
                v = m.addVar(lb=0.0, ub=width, name="seg_%d_%d_%d" % (g, t, k))
                total += v
                gen_cost_expr += float(pieces[g]["slope"][k]) * v
            if pieces[g]["width"]:
                m.addConstr(pg[g, t] == float(net.pmin[g]) + total)
            gen_cost_expr += float(pieces[g]["offset"])
    prev = (np.asarray(inp.prev_pg, dtype=float) if inp.prev_pg is not None
            else np.asarray(cfg["generation"].get("initial_pg_mw",
                                                  [120.0, 40.0, 0.0, 0.0, 0.0]), dtype=float))
    for g in range(ngen):
        ramp = float(net.ramp[g]) * dt
        m.addConstr(pg[g, 0] <= prev[g] + ramp, name="ramp_up0_%d" % g)
        m.addConstr(pg[g, 0] >= prev[g] - ramp, name="ramp_dn0_%d" % g)
        for t in range(1, T):
            m.addConstr(pg[g, t] <= pg[g, t - 1] + ramp, name="ramp_up_%d_%d" % (g, t))
            m.addConstr(pg[g, t] >= pg[g, t - 1] - ramp, name="ramp_dn_%d_%d" % (g, t))

    for r in range(nren):
        for t in range(T):
            ub = float(avail[r, t])
            if inp.ren_upper:
                ub = min(ub, float(inp.ren_upper.get((r, int(slots[t])), 1e9)))
            m.addConstr(ren[r, t] <= ub, name="ren_ub_%d_%d" % (r, t))

    # --------------------------------------------------------------- DC block
    p_idle = np.array([s["p_idle_kw_per_server"] / 1000.0 for s in scenario.sites])
    p_load = np.array([s["p_load_kw_per_server"] / 1000.0 for s in scenario.sites])
    pue = np.array([s["pue"] for s in scenario.sites])
    server_cost = np.array([s["server_cost_cny_per_server_h"] for s in scenario.sites])
    slow = int(cfg["time"]["slow_period_slots"])
    S_var = {}
    if inp.mode == "da":
        n_slow = int(np.ceil(scenario.slots / slow))
        for s in range(nsites):
            for p in range(n_slow):
                S_var[(s, p)] = m.addVar(lb=float(scenario.sites[s]["s_min"]),
                                         ub=float(scenario.sites[s]["s_max"]),
                                         vtype=GRB.INTEGER, name="S_%d_%d" % (s, p))

        def s_count(s, t):
            return S_var[(s, int(slots[t]) // slow)]
        if ctrl is not None:
            if ctrl.capacity is not None:
                plan = np.asarray(ctrl.capacity, dtype=float)
                if (plan.shape != (nsites, scenario.slots) or not np.isfinite(plan).all()
                        or not np.allclose(plan, np.rint(plan), atol=1e-6, rtol=0)):
                    raise ValueError("expected an integer server plan for every site and slot")
                for (s, p), var in S_var.items():
                    block = np.rint(plan[s, p*slow:(p+1)*slow])
                    if np.ptp(block):
                        raise ValueError("server plan changes inside a slow period")
                    m.addConstr(var == float(block[0]))
            if ctrl.server_hours is not None:
                m.addConstr(dt * gp.quicksum(s_count(s, t) for s in range(nsites)
                                             for t in range(T)) <= ctrl.server_hours,
                            name="daily_server_hours")
    else:
        if inp.capacity is None:
            raise ValueError("intraday mode requires a fixed capacity plan")
        cap = np.asarray(inp.capacity, dtype=float)
        if cap.shape != (nsites, T):
            raise ValueError("capacity must be (n_sites, T) aligned with the horizon")

        def s_count(s, t):
            return float(cap[s, t])

    batt_ch, batt_dis, batt_soc = {}, {}, {}
    ice_ch, ice_dis, ice_soc = {}, {}, {}
    for s, site in enumerate(scenario.sites):
        batt = site["battery"]
        if cfg["storage"]["battery_enabled"]:
            e_b = float(batt["energy_mwh"])
            soc0 = float((inp.soc_init or {}).get((s, "battery"), batt["soc_init"]))
            for t in range(T):
                batt_ch[s, t] = m.addVar(lb=0.0, ub=float(batt["power_mw"]))
                batt_dis[s, t] = m.addVar(lb=0.0, ub=float(batt["power_mw"]))
            for t in range(T + 1):
                batt_soc[s, t] = m.addVar(lb=float(batt["soc_min"]),
                                          ub=float(batt["soc_max"]))
            m.addConstr(batt_soc[s, 0] == soc0)
            for t in range(T):
                m.addConstr(batt_soc[s, t + 1] == batt_soc[s, t]
                            + dt * (float(batt["eta_ch"]) * batt_ch[s, t]
                                    - batt_dis[s, t] / float(batt["eta_dis"])) / e_b)
            batt_target = float((inp.soc_terminal or {}).get((s, "battery"), soc0))
            m.addConstr(batt_soc[s, T] >= batt_target - 1e-6)
        else:
            for t in range(T + 1):
                batt_soc[s, t] = 0.0
        ice = site["ice"]
        if cfg["storage"]["ice_enabled"] and ice.get("enabled", True):
            e_i = float(ice["energy_mwh"])
            soc0 = float((inp.soc_init or {}).get((s, "ice"), ice["soc_init"]))
            for t in range(T):
                ice_ch[s, t] = m.addVar(lb=0.0, ub=float(ice["power_mw"]))
                ice_dis[s, t] = m.addVar(lb=0.0, ub=float(ice["power_mw"]))
            for t in range(T + 1):
                ice_soc[s, t] = m.addVar(lb=float(ice["soc_min"]),
                                         ub=float(ice["soc_max"]))
            m.addConstr(ice_soc[s, 0] == soc0)
            for t in range(T):
                m.addConstr(ice_soc[s, t + 1] == ice_soc[s, t]
                            + dt * (float(ice["eta_ch"]) * ice_ch[s, t]
                                    - ice_dis[s, t] / float(ice["eta_dis"])) / e_i)
            ice_target = float((inp.soc_terminal or {}).get((s, "ice"), soc0))
            m.addConstr(ice_soc[s, T] >= ice_target - 1e-6)
        else:
            for t in range(T + 1):
                ice_soc[s, t] = 0.0

    interactive = scenario.interactive_mwh[:, slots]
    x_batch_vars = {}
    it_load, cooling, site_net = {}, {}, {}
    heat_rec, abs_cool, heat_use = {}, {}, {}
    heat_ch, heat_dis, heat_soc = {}, {}, {}
    for s in range(nsites):
        heat_cfg = scenario.sites[s].get("heat", {})
        eta_heat = float(heat_cfg.get("eta_heat", 0.9))
        cop_abs = float(heat_cfg.get("cop_abs", 0.7))
        heat_on = bool(heat_cfg.get("enabled", True))
        h_e = float(heat_cfg.get("energy_mwh", 12.0))
        h_p = float(heat_cfg.get("power_mw", 3.0))
        h_eta_ch = float(heat_cfg.get("eta_ch", 0.9))
        h_eta_dis = float(heat_cfg.get("eta_dis", 0.9))
        h_soc0 = float(heat_cfg.get("soc_init", 0.5))
        h_soc_min = float(heat_cfg.get("soc_min", 0.05))
        h_soc_max = float(heat_cfg.get("soc_max", 0.95))
        if heat_on and h_e > 1e-6:
            for t in range(T):
                heat_ch[s, t] = m.addVar(lb=0.0, ub=h_p)
                heat_dis[s, t] = m.addVar(lb=0.0, ub=h_p)
            for t in range(T + 1):
                heat_soc[s, t] = m.addVar(lb=h_soc_min, ub=h_soc_max)
            m.addConstr(heat_soc[s, 0] == h_soc0)
            for t in range(T):
                m.addConstr(heat_soc[s, t + 1] == heat_soc[s, t]
                            + dt * (h_eta_ch * heat_ch[s, t]
                                    - heat_dis[s, t] / h_eta_dis) / h_e)
            m.addConstr(heat_soc[s, T] >= h_soc0)
        for t in range(T):
            x_batch_vars[s, t] = m.addVar(lb=0.0, name="xbat_%d_%d" % (s, t))
            it_load[s, t] = m.addVar(lb=0.0, name="it_%d_%d" % (s, t))
            cooling[s, t] = m.addVar(lb=0.0, name="cool_%d_%d" % (s, t))
            site_net[s, t] = m.addVar(lb=0.0, name="site_%d_%d" % (s, t))
            heat_rec[s, t] = m.addVar(lb=0.0, name="heat_%d_%d" % (s, t))
            abs_cool[s, t] = m.addVar(lb=0.0, name="abs_%d_%d" % (s, t))
            heat_use[s, t] = m.addVar(lb=0.0, name="heatuse_%d_%d" % (s, t))
            m.addConstr(it_load[s, t] == p_idle[s] * s_count(s, t)
                        + (float(interactive[s, t]) + x_batch_vars[s, t]) / dt)
            if heat_on:
                m.addConstr(heat_rec[s, t] <= eta_heat * it_load[s, t])
                m.addConstr(heat_rec[s, t] + heat_dis.get((s, t), 0.0)
                            == heat_ch.get((s, t), 0.0) + heat_use[s, t])
                m.addConstr(abs_cool[s, t] <= cop_abs * heat_use[s, t])
                m.addConstr(abs_cool[s, t] <= (pue[s] - 1.0) * it_load[s, t]
                            + ice_ch.get((s, t), 0.0) - ice_dis.get((s, t), 0.0))
            else:
                m.addConstr(heat_rec[s, t] == 0.0)
                m.addConstr(heat_use[s, t] == 0.0)
                m.addConstr(abs_cool[s, t] == 0.0)
            m.addConstr(cooling[s, t] == (pue[s] - 1.0) * it_load[s, t]
                        + ice_ch.get((s, t), 0.0) - ice_dis.get((s, t), 0.0)
                        - abs_cool[s, t])
            m.addConstr(site_net[s, t] == it_load[s, t] + cooling[s, t]
                        + batt_ch.get((s, t), 0.0) - batt_dis.get((s, t), 0.0))

    ac_slack = []
    if inp.site_load_upper:
        for (s, slot), ub in inp.site_load_upper.items():
            if s < nsites and int(slot) in slots:
                pos = int(np.where(slots == int(slot))[0][0])
                sl = m.addVar(lb=0.0, name="acslack_%d_%d" % (s, int(slot)))
                m.addConstr(site_net[s, pos] <= float(ub) + sl)
                ac_slack.append(sl)

    # --------------------------------------------------------------- task vars
    task_remaining = dict(inp.task_remaining or {})
    task_earliest = dict(inp.task_earliest or {})
    task_energy_vars = {}
    task_site_vars = {}
    transfer_load = {}
    assigned = inp.assigned_sites or {}
    wan_usage = {}
    mig_cost_expr = gp.LinExpr()
    mig_coef_e = float(cfg["workload"]["migration_energy_mwh_per_gb"])
    mig_coef_c = float(cfg["workload"]["migration_cost_cny_per_gb"])
    task_drop_vars = {}
    for task in scenario.tasks:
        tid = task.task_id
        if tid not in task_remaining:
            continue
        remaining = float(task_remaining[tid]) * units
        if remaining <= 1e-12 * units:
            continue
        earliest = max(int(task_earliest.get(tid, task.arrival)), int(slots[0]))
        latest = int(task.deadline)
        window = [t for t in range(T) if earliest <= int(slots[t]) <= latest]
        if not window:
            continue
        # Controlled studies account for the transfer at release. Its energy
        # never counts as delivered compute and is not charged again in ID.
        mig_energy = float(task.data_gb) * mig_coef_e if ctrl is None else 0.0
        allowed = list(range(nsites)) if task.migratable else [task.origin_site]
        if tid in assigned:
            allowed = [assigned[tid]]
        effective = remaining + mig_energy
        drop = None
        if inp.allow_task_drop:
            drop = m.addVar(lb=0.0, ub=remaining, name="drop_%s" % tid)
            task_drop_vars[tid] = drop
        if task.migratable and len(allowed) > 1:
            y = m.addVars(allowed, vtype=GRB.BINARY, name="y_%s" % tid)
            m.addConstr(gp.quicksum(y[s] for s in allowed) == 1, name="ysum_%s" % tid)
            task_site_vars[tid] = y
            energy_rhs = effective - mig_energy * y[task.origin_site]
            for s in allowed:
                for t in window:
                    xv = m.addVar(lb=0.0, ub=effective,
                                  name="x_%s_%d_%d" % (tid, s, int(slots[t])))
                    task_energy_vars[(tid, s, int(slots[t]))] = xv
                m.addConstr(gp.quicksum(task_energy_vars[(tid, s, int(slots[t]))]
                                        for t in window) <= effective * y[s])
            total = gp.quicksum(task_energy_vars[(tid, s, int(slots[t]))]
                                for s in allowed for t in window)
            if drop is not None:
                m.addConstr(total + drop == energy_rhs)
            else:
                m.addConstr(total == energy_rhs)
            for s in allowed:
                if s == task.origin_site:
                    continue
                mig_cost_expr += mig_coef_c * float(task.data_gb) * y[s]
                key = (task.origin_site, s, max(int(task.arrival), int(slots[0])))
                wan_usage[key] = wan_usage.get(key, 0.0) + float(task.data_gb) * y[s]
                if ctrl is not None:
                    dest = (s, key[2])
                    transfer_load[dest] = (transfer_load.get(dest, 0.0)
                                           + float(task.data_gb) * mig_coef_e * y[s])
        else:
            s = allowed[0]
            for t in window:
                xv = m.addVar(lb=0.0, ub=remaining,
                              name="x_%s_%d_%d" % (tid, s, int(slots[t])))
                task_energy_vars[(tid, s, int(slots[t]))] = xv
            task_site_vars[tid] = None
            total = gp.quicksum(task_energy_vars[(tid, s, int(slots[t]))]
                                for t in window)
            if drop is not None:
                m.addConstr(total + drop == remaining)
            else:
                m.addConstr(total == remaining)
        if ctrl is not None and ctrl.fixed_time is not None:
            # One site per job, even for S2 (space-only). Relaxing a slot
            # may lose service but cannot move work to a different hour.
            for t in window:
                u = int(slots[t])
                amount = float(ctrl.fixed_time[tid][u]) * units
                delivered = gp.quicksum(task_energy_vars[tid, s, u] for s in allowed)
                m.addConstr(delivered <= amount if drop is not None else delivered == amount)
        # aggregation into per-site / per-slot batch energy
        for s in range(nsites):
            for t in range(T):
                xv = task_energy_vars.get((tid, s, int(slots[t])))
                if xv is not None:
                    m.addConstr(x_batch_vars[s, t] >= xv / units)
    # x_batch equals the sum of task energy at that site/slot
    for s in range(nsites):
        for t in range(T):
            exprs = [task_energy_vars[(tid, s, int(slots[t]))]
                     for (tid, ss, slot) in task_energy_vars
                     if ss == s and slot == int(slots[t])]
            m.addConstr(x_batch_vars[s, t] == gp.quicksum(exprs) / units
                        + transfer_load.get((s, int(slots[t])), 0.0))
    for s in range(nsites):
        for t in range(T):
            m.addConstr((float(interactive[s, t]) + x_batch_vars[s, t]) / dt
                        <= p_load[s] * s_count(s, t))
    for (o, d, transfer_slot), expr in wan_usage.items():
        bw = scenario.wan_bandwidth_gb_per_h.get((o, d), 0.0)
        m.addConstr(expr <= max(bw, 0.0) * dt)

    # ---------------------------------------------------------------- grid def
    for t in range(T):
        for l in range(nbranch):
            f, tt = int(net.f[l]), int(net.t[l])
            m.addConstr(flow[l, t] == (theta[f, t] - theta[tt, t])
                        / float(net.x[l]) * net.base_mva)
            factor = 1.0
            if inp.branch_limit_factor is not None:
                factor = float(inp.branch_limit_factor[l, t])
            lim = float(net.rate[l]) * factor
            m.addConstr(flow[l, t] <= lim)
            m.addConstr(flow[l, t] >= -lim)
        inj_expr = [gp.LinExpr() for _ in range(nbus)]
        for n in range(nbus):
            pass
        inj = [0.0] * nbus
        for g in range(ngen):
            inj_expr[gen_bus_idx[g]] += pg[g, t]
        for r in range(nren):
            inj_expr[ren_bus_idx[r]] += ren[r, t]
        for n in range(nbus):
            inj_expr[n] += -float(base_load[t, n])
        for s in range(nsites):
            inj_expr[site_bus_idx[s]] += -site_net[s, t]
        if inp.loss_allowance_mw is not None:
            loss = inp.loss_allowance_mw
            inj_expr[0] += -float(loss[t] if np.ndim(loss) == 1 and len(loss) == T
                                  else loss[int(slots[t])])
        for n in range(1, nbus):
            expr = net.base_mva * gp.quicksum(float(net.bdc[n, k]) * theta[k, t] for k in range(nbus))
            m.addConstr(expr == inj_expr[n], name="bal_%d_%d" % (n, t))
        # slack-bus equation: total injection must be zero (lossless DC grid),
        # which ties the slack generator to the system balance.
        m.addConstr(gp.quicksum(inj_expr[n] for n in range(nbus)) == 0.0,
                    name="bal_total_%d" % t)

    # ---------------------------------------------------------------- carbon
    emissions_expr = gp.quicksum(float(ef[g]) * pg[g, t] * dt
                                 for g in range(ngen) for t in range(T))
    carbon_slack = m.addVar(lb=0.0, name="carbon_slack")
    if inp.carbon_budget_remaining is not None:
        m.addConstr(emissions_expr <= float(inp.carbon_budget_remaining) + carbon_slack)

    # -------------------------------------------------------------- objective
    curtail_expr = gp.quicksum(float(avail[r, t]) - ren[r, t]
                               for r in range(nren) for t in range(T))
    server_cost_expr = gp.LinExpr()
    if inp.mode == "da":
        n_slow = int(np.ceil(scenario.slots / slow))
        for s in range(nsites):
            for p in range(n_slow):
                n_slots_p = len([t for t in range(scenario.slots) if t // slow == p])
                server_cost_expr += float(server_cost[s]) * n_slots_p * dt * S_var[(s, p)]
    else:
        for s in range(nsites):
            for t in range(T):
                server_cost_expr += float(server_cost[s]) * dt * s_count(s, t)
    storage_cost_expr = gp.LinExpr()
    for s, site in enumerate(scenario.sites):
        c_b = float(site["battery"].get("cost_cny_per_mwh", 0.0))
        c_i = float(site["ice"].get("cost_cny_per_mwh", 0.0))
        for t in range(T):
            if (s, t) in batt_ch:
                storage_cost_expr += c_b * dt * (batt_ch[s, t] + batt_dis[s, t])
            if (s, t) in ice_ch:
                storage_cost_expr += c_i * dt * (ice_ch[s, t] + ice_dis[s, t])
    nodal_expr = gp.quicksum(float(carbon_signal[s, t]) * site_net[s, t] * dt
                             for s in range(nsites) for t in range(T))
    # Ex-ante carbon price (price_driven mechanism).  The scope decides whether
    # lambda_c prices the whole-system generation emissions, the data-centre
    # consumption-side nodal carbon, or both:
    #   system_plus_dc : lambda_c * (system emissions + DC nodal carbon); the
    #                    system term closes the "intra-network carbon leakage"
    #                    of migration, the DC term keeps the CEF nodal guidance;
    #   dc_only        : legacy lambda_c * DC nodal carbon only.
    carbon_price = float(inp.carbon_price_cny_per_t or 0.0)
    carbon_scope = str(inp.carbon_scope or "dc_only").strip().lower()
    if carbon_scope == "system_plus_dc":
        carbon_system_cost_cny = carbon_price * emissions_expr
        carbon_dc_cost_cny = carbon_price * nodal_expr
        carbon_price_cny_expr = carbon_system_cost_cny + carbon_dc_cost_cny
    elif carbon_scope == "dc_only":
        carbon_system_cost_cny = gp.LinExpr()
        carbon_dc_cost_cny = carbon_price * nodal_expr
        carbon_price_cny_expr = carbon_dc_cost_cny
    else:
        raise ValueError("unknown carbon scope %r (expected system_plus_dc|dc_only)"
                         % (inp.carbon_scope,))
    ac_slack_expr = gp.quicksum(ac_slack) if ac_slack else gp.LinExpr()
    drop_mwh_expr = gp.quicksum(task_drop_vars.values()) / units if task_drop_vars else gp.LinExpr()
    objective = (float(objw["w_curtail"]) * curtail_expr
                 + float(objw["w_cost"]) * (gen_cost_expr + server_cost_expr
                                            + storage_cost_expr + mig_cost_expr
                                            + carbon_price_cny_expr)
                 + float(objw["w_emissions"]) * emissions_expr
                 + float(objw["w_nodal"]) * nodal_expr
                 + PENALTY_CARBON_PER_T * carbon_slack
                 + PENALTY_AC_PER_MW * ac_slack_expr
                 + PENALTY_DROP_PER_MWH * drop_mwh_expr)
    if ctrl is not None and inp.mode == "da":
        if ctrl.da_cost_limit is not None:
            m.addConstr(gen_cost_expr + server_cost_expr + storage_cost_expr
                        + mig_cost_expr <= ctrl.da_cost_limit, name="epsilon_cost")
        if ctrl.da_emission_limit is not None:
            m.addConstr(emissions_expr <= ctrl.da_emission_limit, name="epsilon_carbon")
        if ctrl.minimize_curtailment:
            objective = curtail_expr
    m.setObjective(objective, GRB.MINIMIZE)
    m.update()
    m.optimize()

    res = SolveResult(status="", runtime=time.time() - t_start,
                      gurobi_runtime=float(m.Runtime))
    if m.SolCount == 0:
        res.status = ("INFEASIBLE" if m.Status == GRB.INFEASIBLE
                      else "NO_SOLUTION_%d" % m.Status)
        res.note = "no feasible solution"
        if int(inp.output_flag) >= 2:
            try:
                m.computeIIS()
                m.write("infeasible_v70.ilp")
                res.note += "; IIS written to infeasible_v70.ilp"
            except Exception as exc:  # pragma: no cover - diagnostic only
                res.note += "; IIS failed: %s" % exc
        return res
    res.status = "OPTIMAL" if m.Status == GRB.OPTIMAL else "FEASIBLE"
    if m.Status == GRB.TIME_LIMIT:
        res.status = "TIME_LIMIT"
    res.feasible = True
    res.objective = float(m.ObjVal)
    res.pg = np.array([[pg[g, t].X for t in range(T)] for g in range(ngen)])
    res.ren = np.array([[ren[r, t].X for t in range(T)] for r in range(nren)])
    res.theta = np.array([[theta[n, t].X for t in range(T)] for n in range(nbus)])
    res.branch_flow_mw = np.array([[flow[l, t].X for t in range(T)] for l in range(nbranch)])
    res.curtail_mwh = avail - res.ren
    res.emissions_t = np.array([sum(float(ef[g]) * res.pg[g, t] * dt
                                    for g in range(ngen)) for t in range(T)])
    res.gen_cost_cny = np.array([
        sum(float(net.c2[g]) * res.pg[g, t] ** 2
            + float(net.c1[g]) * res.pg[g, t] + float(net.c0[g])
            for g in range(ngen)) for t in range(T)])
    res.server_count = np.array([[float(s_count(s, t).X) if hasattr(s_count(s, t), "X")
                                  else float(s_count(s, t)) for t in range(T)]
                                 for s in range(nsites)])
    res.it_load_mw = np.array([[it_load[s, t].X for t in range(T)] for s in range(nsites)])
    res.cooling_mw = np.array([[cooling[s, t].X for t in range(T)] for s in range(nsites)])
    res.site_net_mw = np.array([[site_net[s, t].X for t in range(T)] for s in range(nsites)])
    res.batt_ch_mw = np.array([[batt_ch[(s, t)].X if (s, t) in batt_ch else 0.0
                                for t in range(T)] for s in range(nsites)])
    res.batt_dis_mw = np.array([[batt_dis[(s, t)].X if (s, t) in batt_dis else 0.0
                                 for t in range(T)] for s in range(nsites)])
    res.batt_soc = np.array([[batt_soc[s, t].X if hasattr(batt_soc[s, t], "X")
                              else float(batt_soc[s, t]) for t in range(T + 1)]
                             for s in range(nsites)])
    res.ice_ch_mw = np.array([[ice_ch[(s, t)].X if (s, t) in ice_ch else 0.0
                               for t in range(T)] for s in range(nsites)])
    res.ice_dis_mw = np.array([[ice_dis[(s, t)].X if (s, t) in ice_dis else 0.0
                                for t in range(T)] for s in range(nsites)])
    res.ice_soc = np.array([[ice_soc[s, t].X if hasattr(ice_soc[s, t], "X")
                             else float(ice_soc[s, t]) for t in range(T + 1)]
                            for s in range(nsites)])
    res.drop_mwh = {tid: float(var.X) / units for tid, var in task_drop_vars.items()}
    res.task_energy = {tid: np.zeros((nsites, T)) for tid in
                       {k[0] for k in task_energy_vars}}
    for (tid, s, slot), var in task_energy_vars.items():
        pos = int(np.where(slots == slot)[0][0])
        res.task_energy[tid][s, pos] = var.X / units
    res.task_site = {}
    for tid, yvars in task_site_vars.items():
        if yvars is None:
            task = next(tt for tt in scenario.tasks if tt.task_id == tid)
            res.task_site[tid] = assigned.get(tid, task.origin_site)
        else:
            chosen = [s for s in yvars if yvars[s].X > 0.5]
            res.task_site[tid] = int(chosen[0]) if chosen else -1
    res.carbon_slack_t = float(carbon_slack.X)
    res.ac_slack_mw = float(gp.quicksum(ac_slack).getValue()) if ac_slack else 0.0
    res.terms = {
        "curtailment_mwh": float(curtail_expr.getValue()),
        "generation_cost_cny": float(gen_cost_expr.getValue()),
        "server_cost_cny": float(server_cost_expr.getValue()),
        "storage_cost_cny": float(storage_cost_expr.getValue()),
        "migration_cost_cny": float(mig_cost_expr.getValue()),
        "drop_mwh": float(drop_mwh_expr.getValue()),
        "emissions_t": float(emissions_expr.getValue()),
        "nodal_signal_t": float(nodal_expr.getValue()),
        "carbon_price_cny_per_t": carbon_price,
        "carbon_scope": carbon_scope,
        "carbon_price_cost_cny": float(carbon_price_cny_expr.getValue()),
        "carbon_price_system_cost_cny": float(carbon_system_cost_cny.getValue()),
        "carbon_price_dc_cost_cny": float(carbon_dc_cost_cny.getValue()),
        "carbon_slack_t": float(carbon_slack.X),
        "ac_slack_mw": res.ac_slack_mw,
        "objective": float(m.ObjVal),
        "mip_gap": float(m.MIPGap) if m.IsMIP else 0.0,
        "lower_bound": float(m.ObjBound),
    }
    res.log_excerpt = "status=%s obj=%.3f runtime=%.2fs" % (res.status, res.objective, res.runtime)
    return res


def solve_conventional_dispatch(cfg: dict, scenario: Scenario, slot: int,
                                site_net_mw: np.ndarray, use_forecast: bool = False,
                                time_limit: float = 60.0, debug: bool = False,
                                log_file: str = None, branch_ratings=None,
                                ren_upper=None):
    """Cost-minimising DC OPF with fixed data-centre load (Liu conventional baseline)."""
    net = scenario.net
    ngen = net.ngen
    nbus = net.nbus
    base_load = (scenario.base_load_forecast_mw if use_forecast
                 else scenario.base_load_mw)[slot]
    avail = _ren_avail(scenario, use_forecast)[:, slot]
    ren_bus = np.asarray([net.idx[r.bus] for r in scenario.renewables], dtype=int)
    site_buses = [net.idx[int(s["bus"])] for s in scenario.sites]
    m = gp.Model("conventional_%d" % slot)
    m.Params.OutputFlag = 0
    if log_file:
        m.Params.LogFile = log_file
        m.Params.LogToConsole = 0
    m.Params.TimeLimit = float(time_limit)
    pg = m.addVars(ngen, lb=0.0)
    ren = m.addVars(len(scenario.renewables), lb=0.0)
    theta = m.addVars(nbus, lb=-GRB.INFINITY, ub=GRB.INFINITY)
    flow = m.addVars(net.nbranch, lb=-GRB.INFINITY, ub=GRB.INFINITY)
    m.addConstr(theta[0] == 0.0)
    pieces = _gen_cost_pieces(net, cfg)
    cost = gp.LinExpr()
    for g in range(ngen):
        m.addConstr(pg[g] >= float(net.pmin[g]))
        m.addConstr(pg[g] <= float(net.pmax[g]))
        total = gp.LinExpr()
        for k, width in enumerate(pieces[g]["width"]):
            if width <= 0:
                continue
            v = m.addVar(lb=0.0, ub=width)
            total += v
            cost += float(pieces[g]["slope"][k]) * v
        if pieces[g]["width"]:
            m.addConstr(pg[g] == float(net.pmin[g]) + total)
        cost += float(pieces[g]["offset"])
    for r in range(len(scenario.renewables)):
        ub = float(avail[r])
        if ren_upper is not None:
            ub = min(ub, float(ren_upper[r]))
        m.addConstr(ren[r] <= ub)
    for l in range(net.nbranch):
        f, t = net.f[l], net.t[l]
        lim = float(net.rate[l]) * (1.0 if branch_ratings is None else float(branch_ratings[l]))
        m.addConstr(flow[l] == (theta[f] - theta[t]) / float(net.x[l]) * net.base_mva)
        m.addConstr(flow[l] <= lim)
        m.addConstr(flow[l] >= -lim)
    inj_expr = [gp.LinExpr() for _ in range(nbus)]
    for g in range(ngen):
        inj_expr[net.gen_idx[g]] += pg[g]
    for r in range(len(scenario.renewables)):
        inj_expr[ren_bus[r]] += ren[r]
    for n in range(nbus):
        inj_expr[n] += -float(base_load[n])
    for s, b in enumerate(site_buses):
        inj_expr[b] += -float(site_net_mw[s])
    for n in range(1, nbus):
        m.addConstr(net.base_mva * gp.quicksum(float(net.bdc[n, k]) * theta[k]
                                for k in range(nbus)) == inj_expr[n])
    m.addConstr(gp.quicksum(inj_expr[n] for n in range(nbus)) == 0.0)
    m.setObjective(cost, GRB.MINIMIZE)
    m.optimize()
    if m.SolCount == 0:
        if debug:
            m.computeIIS()
            m.write("infeasible_conventional_%d.ilp" % slot)
            print("IIS written for slot", slot)
        return None
    return {
        "pg": np.array([pg[g].X for g in range(ngen)]),
        "ren": np.array([ren[r].X for r in range(len(scenario.renewables))]),
        "theta": np.array([theta[n].X for n in range(nbus)]),
        "flow": np.array([flow[l].X for l in range(net.nbranch)]),
        "curtailment_mwh": float(sum(avail[r] - ren[r].X
                                     for r in range(len(scenario.renewables)))),
        "cost_cny": float(m.ObjVal),
        "emissions_t": float(sum(cfg["generation"]["emission_factor_t_per_mwh"][g]
                                 * pg[g].X for g in range(ngen))),
        "status": "OPTIMAL" if m.Status == GRB.OPTIMAL else "FEASIBLE",
        "gurobi_status": int(m.Status),
        "runtime_s": float(m.Runtime),
    }









