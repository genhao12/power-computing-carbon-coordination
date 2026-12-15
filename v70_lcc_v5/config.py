# -*- coding: utf-8 -*-
"""Configuration for the v70 integrated electricity-computing-carbon (LCC) model.

All numeric values are centralised here.  Each value carries a provenance tag
through :func:`parameter_registry`:

``[IEEE14]``     taken verbatim from MATPOWER ``case14`` (public benchmark);
``[LIU-ABS]``    mechanism stated in the public abstract of Liu et al. (2026),
                 no numeric value public;
``[SONG]``       structural form taken from Song et al. (2026) Eq.(6)-(22),
                 no numeric value public;
``[SUBSTITUTE]`` self-set replacement input, required because the source paper is
                 closed access (Liu) or reports no parameter table (Song);
``[ASSUMPTION]`` modelling choice of this reproduction (objective weights,
                 forecast-error process, carbon-budget rule, ...).

The ``substitute`` label is deliberate: the produced numbers are a *mechanism
reconstruction*, not a numerical reproduction of Liu et al. (2026).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

PACKAGE_VERSION = "v70_lcc_v5"
ROOT = Path(__file__).resolve().parents[1]
RESULTS_ROOT = ROOT / "results" / PACKAGE_VERSION


# --------------------------------------------------------------------------- #
# IEEE 14-bus branch thermal ratings (substitute; case14 has rateA = 0)
# --------------------------------------------------------------------------- #
# 20 branches in MATPOWER case14 order.  Values are chosen so that the
# conventional base-load AC solution is within limits while local renewable
# injections and clustered data-centre loads can create congestion (see
# ``calibration_note`` in ``parameter_registry``).
BRANCH_RATINGS_MVA = [200.0, 120.0, 110.0, 95.0, 85.0, 65.0, 85.0,
                      55.0, 45.0, 75.0, 45.0, 45.0, 55.0, 40.0, 40.0,
                      45.0, 45.0, 25.0, 30.0, 30.0]

# Stress case: tighten the corridors that carry north wind / south PV and the
# data-centre corridors, so that load migration can overload them.
BRANCH_RATINGS_STRESS_MVA = [200.0, 120.0, 110.0, 95.0, 85.0, 45.0, 85.0,
                             55.0, 30.0, 75.0, 45.0, 45.0, 40.0, 40.0, 40.0,
                             45.0, 45.0, 25.0, 24.0, 26.0]


def default_config() -> dict:
    """Return an isolated, mutable default configuration."""
    return copy.deepcopy({
        "schema_version": "v70_lcc_v5_config_1.0.0",
        "package_version": PACKAGE_VERSION,
        "case_name": "liu_ieee14_lcc_reconstruction",
        "output_dir": str(RESULTS_ROOT / "default"),
        "seed": 20261207,
        "description": (
            "IEEE 14-bus benchmark of Liu et al. (2026) mechanism reconstruction: "
            "OPF + carbon emission flow + day-ahead/intraday data-centre scheduling + "
            "nodal carbon signal + green consumption objective + system carbon budget + "
            "AC power-flow feedback."
        ),

        # ---------------------------------------------------------------- time
        "time": {
            "slots": 24,                 # [ASSUMPTION] 24 hours
            "dt_hours": 1.0,             # [ASSUMPTION] Song Eq.(8) implies hours
            "slow_period_slots": 6,      # [SUBSTITUTE] 4 day-ahead capacity blocks
            "intraday_lookahead": 24,    # [ASSUMPTION] receding horizon = remaining day
            "ac_audit_slots": 3,         # [ASSUMPTION] audit current + next 2 slots
        },

        # ------------------------------------------------------------- network
        "network": {
            "case": "MATPOWER case14 (IEEE 14-bus), 100 MVA",
            "base_mva": 100.0,
            "branch_rating_mva": list(BRANCH_RATINGS_MVA),
            "branch_rating_source": "SUBSTITUTE",
            "vg_cap": 1.03,              # [SUBSTITUTE] cap Vg (case14 bus8 Vg=1.09 > Vmax 1.06)
            "v_min": 0.94,               # [IEEE14]
            "v_max": 1.06,               # [IEEE14]
            "flow_limit_factor": 1.0,    # DC branch limit = factor * rating
            "q_load_factor": 0.10,       # [SUBSTITUTE] data-centre Q = 0.1 * P (pf ~ 0.995)
        },

        # ---------------------------------------------------- generator / carbon
        "generation": {
            # MATPOWER gencost quadratic coefficients [IEEE14]; convex piecewise
            # linearisation of the same curves is used in the LP.
            "cost_segments": 3,
            "emission_factor_t_per_mwh": [0.95, 0.55, 0.45, 0.20, 0.05],
            "fuel": ["coal", "gas", "gas", "hydro", "low-carbon"],
            "emission_factor_source": "SUBSTITUTE",
            "ramp_mw_per_h": [120.0, 80.0, 60.0, 60.0, 60.0],
            "reserve_fraction": 0.0,     # [ASSUMPTION] no spinning reserve modelled
            "initial_pg_mw": [120.0, 40.0, 0.0, 0.0, 0.0],  # [ASSUMPTION]
        },

        # --------------------------------------------------------- system load
        "load": {
            "daily_shape": [0.82, 0.78, 0.75, 0.74, 0.76, 0.82, 0.90, 0.97,
                            1.02, 1.05, 1.06, 1.04, 1.00, 0.98, 0.99, 1.03,
                            1.08, 1.12, 1.10, 1.05, 0.98, 0.92, 0.88, 0.85],
            "scale": 1.0,
            "forecast_noise_sigma": 0.02,   # [ASSUMPTION] day-ahead load forecast error
            "forecast_bias": 0.0,
        },

        # ----------------------------------------------------------- renewables
        "renewables": [
            {"name": "W1", "bus": 3, "kind": "wind", "capacity_mw": 120.0,
             "profile": "wind_a", "source": "SUBSTITUTE"},
            {"name": "W2", "bus": 8, "kind": "wind", "capacity_mw": 50.0,
             "profile": "wind_b", "source": "SUBSTITUTE"},
            {"name": "PV1", "bus": 12, "kind": "pv", "capacity_mw": 40.0,
             "profile": "pv_a", "source": "SUBSTITUTE"},
            {"name": "PV2", "bus": 6, "kind": "pv", "capacity_mw": 30.0,
             "profile": "pv_b", "source": "SUBSTITUTE"},
        ],
        "renewable_forecast_error": {
            "wind_sigma": 0.10,     # [ASSUMPTION]
            "pv_sigma": 0.06,       # [ASSUMPTION]
            "bias": 0.0,
        },

        # ---------------------------------------------------------- data centres
        "sites": [
            {"name": "DC-N", "bus": 4, "pue": 1.35,
             "p_idle_kw_per_server": 2.5,     # [SUBSTITUTE] idle server power
             "p_load_kw_per_server": 7.5,     # [SUBSTITUTE] max load per server
             "s_min": 400, "s_max": 2400,     # [SUBSTITUTE] server-count bounds
             "server_cost_cny_per_server_h": 0.55,
             "battery": {"power_mw": 8.0, "energy_mwh": 32.0, "eta_ch": 0.95,
                          "eta_dis": 0.95, "soc_min": 0.10, "soc_max": 0.90,
                          "soc_init": 0.50, "cost_cny_per_mwh": 6.0},
             "ice": {"power_mw": 4.0, "energy_mwh": 24.0, "eta_ch": 0.90,
                     "eta_dis": 0.90, "soc_min": 0.05, "soc_max": 0.95,
                     "soc_init": 0.50, "cost_cny_per_mwh": 4.0,
                     "cooling_ratio": 0.35, "enabled": True},
             "interactive_share": 0.55,       # [SUBSTITUTE] share of daily IT energy
             "task_count": 10,                # [SUBSTITUTE]
             "region": "north"},
            {"name": "DC-C", "bus": 9, "pue": 1.30,
             "p_idle_kw_per_server": 2.5, "p_load_kw_per_server": 7.5,
             "s_min": 400, "s_max": 2200, "server_cost_cny_per_server_h": 0.55,
             "battery": {"power_mw": 6.0, "energy_mwh": 24.0, "eta_ch": 0.95,
                          "eta_dis": 0.95, "soc_min": 0.10, "soc_max": 0.90,
                          "soc_init": 0.50, "cost_cny_per_mwh": 6.0},
             "ice": {"power_mw": 3.0, "energy_mwh": 18.0, "eta_ch": 0.90,
                     "eta_dis": 0.90, "soc_min": 0.05, "soc_max": 0.95,
                     "soc_init": 0.50, "cost_cny_per_mwh": 4.0,
                     "cooling_ratio": 0.35, "enabled": True},
             "interactive_share": 0.50, "task_count": 10, "region": "central"},
            {"name": "DC-S", "bus": 13, "pue": 1.40,
             "p_idle_kw_per_server": 2.5, "p_load_kw_per_server": 7.5,
             "s_min": 400, "s_max": 1800, "server_cost_cny_per_server_h": 0.55,
             "battery": {"power_mw": 5.0, "energy_mwh": 20.0, "eta_ch": 0.95,
                          "eta_dis": 0.95, "soc_min": 0.10, "soc_max": 0.90,
                          "soc_init": 0.50, "cost_cny_per_mwh": 6.0},
             "ice": {"power_mw": 2.5, "energy_mwh": 15.0, "eta_ch": 0.90,
                     "eta_dis": 0.90, "soc_min": 0.05, "soc_max": 0.95,
                     "soc_init": 0.50, "cost_cny_per_mwh": 4.0,
                     "cooling_ratio": 0.35, "enabled": True},
             "interactive_share": 0.45, "task_count": 10, "region": "south"},
        ],
        "workload": {
            "interactive_daily_mwh": {"DC-N": 60.0, "DC-C": 50.0, "DC-S": 40.0},
            "interactive_shape": [0.70, 0.62, 0.55, 0.50, 0.50, 0.55, 0.65, 0.78,
                                  0.90, 1.00, 1.08, 1.12, 1.10, 1.05, 1.02, 1.00,
                                  1.02, 1.08, 1.12, 1.08, 0.98, 0.88, 0.80, 0.74],
            "batch_energy_mwh_range": [6.0, 18.0],
            "batch_arrival_range": [0, 19],
            "batch_delay_range": [2, 8],
            "batch_data_gb_range": [5.0, 30.0],
            "batch_migratable_share": 0.80,
            "migration_cost_cny_per_gb": 0.5,
            "migration_energy_mwh_per_gb": 0.002,
            "wan_bandwidth_gb_per_h": {
                "DC-N|DC-C": 200.0, "DC-N|DC-S": 160.0, "DC-C|DC-S": 180.0,
            },
            "drop_penalty_cny_per_mwh": 5000.0,   # [ASSUMPTION] batch backlog penalty
            "interactive_miss_penalty_cny_per_mwh": 500000.0,
        },

        # --------------------------------------------------------------- storage
        "storage": {
            "battery_enabled": True,
            "ice_enabled": True,
            "cycle_cost_multiplier": 1.0,
        },

        # --------------------------------------------------------------- carbon
        "carbon": {
            "budget_enabled": True,
            "budget_reduction": 0.03,       # [ASSUMPTION] 3% below no-budget emissions
            "budget_slack_penalty_cny_per_t": 500000.0,
            "carbon_price_cny_per_t": 50.0,  # [SUBSTITUTE] secondary objective price
            "nodal_signal_weight_t_per_mwh": 0.0002,  # [ASSUMPTION]
        },

        # ------------------------------------------------------------- objective
        "objective": {
            # J = w_curtail*(MWh) + w_cost*(CNY) + w_emis*(tCO2)
            #     + w_nodal*(tCO2 consumption-side) + penalties   [ASSUMPTION]
            "w_curtail": 1.0,
            "w_cost": 1.0e-6,               # 1e6 CNY == 1 curtailment-MWh equivalent
            "w_emissions": 5.0e-5,          # 50 CNY/tCO2 == 0.05 curtailment-MWh/t
            "w_migration": 1.0e-6,
            "w_nodal": 2.0e-4,              # nodal carbon signal tie-breaker (tCO2)
            "w_drop": 5.0e-3,               # batch backlog: 1 MWh == 5e-3 objective units
            "w_interactive_miss": 0.5,      # interactive miss must be prohibitive
            "w_slack": 1.0e6,
        },

        # ---------------------------------------------------------- AC feedback
        "ac_feedback": {
            "enabled": True,
            "max_iterations": 4,
            "violation_tolerance": 0.005,   # [ASSUMPTION] 0.5% loading / 0.005 pu
            "loading_margin": 0.01,         # aim at 99% of rating after feedback
            "voltage_margin": 0.003,        # aim 3 mV inside the limit
            "derate_factor": 0.02,          # extra DC derating on violated branches
            "fallback_enabled": True,
            "pf_tol": 1e-8,
            "pf_max_iter": 40,
            "sensitivity_perturbation": 0.10,
            "common_audit_for_all_arms": True,
        },

        # --------------------------------------------------------- experiments
        "experiment": {
            "modes": ["benchmark", "linked", "no_line_feedback", "no_carbon_budget"],
            "benchmark_mode": "conventional",
            "run_stress_case": True,
            "stress_config": "v70_lcc/configs/stress.json",
            "write_excel": False,
            "log_level": "INFO",
        },

        # ------------------------------------------------- ABC experiment design
        # Implements the design document "数据中心电—算—碳协同实验设计":
        #   A fixed-task group, B flexible-task group (reuses A's day-ahead server
        #   schedule), C full-linkage group, plus experiments E1-E6.
        "abc_experiment": {
            "groups": ["A_fixed_task", "B_flexible_locked_schedule", "C_full_linkage"],
            "diagnostic_days": ["2023-03-27", "2023-12-19"],
            "line_feedback_all_groups": True,
            "storage_common": True,
            "e4_line_scales": [1.10, 1.00, 0.95, 0.90, 0.85],
            "e4_bases": ["a2_interface", "era5_2023-01-04"],
            "e5_base": "a2_interface",
            "e6_base": "a2_interface",
            "e6_waits_h": [0, 1, 2, 4],
            "e6_budget_reduction": 0.03,
            "energy_scale": 1.0,
        },

        # --------------------------------------------------------------- solver
        "solver": {
            "threads": 0,           # 0 = Gurobi automatic; >0 restricts for parallel workers
            "da_time_limit": 180.0,
            "id_time_limit": 180.0,
            "mip_gap": 1e-4,
        },
    })


def stress_overrides() -> dict:
    """Override set that makes the network congested (line-feedback stress case)."""
    return {
        "output_dir": str(RESULTS_ROOT / "stress"),
        "description": "Stress case: tight branch ratings, clustered batch arrivals, "
                       "renewable-rich hours; used to exercise AC line feedback.",
        "network": {
            "branch_rating_mva": list(BRANCH_RATINGS_STRESS_MVA),
            "flow_limit_factor": 1.0,
        },
        "workload": {
            "batch_energy_mwh_range": [6.0, 16.0],
            "batch_arrival_range": [8, 14],
            "batch_delay_range": [2, 6],
        },
        "load": {"scale": 1.0},
    }


def merge_config(base: dict, override: dict) -> dict:
    """Recursively merge ``override`` into ``base`` and return a deep copy."""
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merge_config(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def load_config(path=None, stress: bool = False) -> dict:
    cfg = default_config()
    if stress:
        cfg = merge_config(cfg, stress_overrides())
    if path:
        with open(path, "r", encoding="utf-8-sig") as handle:
            cfg = merge_config(cfg, json.load(handle))
    return cfg


def parameter_registry(cfg: dict = None) -> list:
    """Return a list of parameter-provenance rows for the deliverable tables."""
    cfg = default_config() if cfg is None else cfg
    rows = []

    def add(group, name, value, unit, source, note):
        rows.append({"group": group, "parameter": name, "value": value,
                     "unit": unit, "source": source, "note": note})

    add("network", "case", "MATPOWER case14 / IEEE 14-bus", "-", "[IEEE14]",
        "MATPOWER data/case14.m, cdf2matp rev.2393, 100 MVA")
    add("network", "base_mva", 100.0, "MVA", "[IEEE14]", "MATPOWER mpc.baseMVA")
    add("network", "branch_rating_mva", cfg["network"]["branch_rating_mva"], "MVA",
        "[SUBSTITUTE]", "case14 rateA=0 (not provided); ratings self-set so that "
        "base load is secure and renewable/DC congestion is possible")
    add("network", "vg_cap", 1.03, "pu", "[SUBSTITUTE]",
        "case14 Vg bus8 = 1.09 > Vmax 1.06; generator set-points capped at 1.03 "
        "so that full renewable injection keeps AC voltages within [0.94,1.06]")
    add("network", "v_min/v_max", [0.94, 1.06], "pu", "[IEEE14]",
        "MATPOWER case14 Vmin/Vmax columns")
    add("generation", "quadratic cost coefficients (c2,c1,c0)",
        [[0.0430292599, 20.0, 0.0], [0.25, 20.0, 0.0], [0.01, 40.0, 0.0],
         [0.01, 40.0, 0.0], [0.01, 40.0, 0.0]], "CNY/h per MW / CNY/h", "[IEEE14]",
        "MATPOWER case14 gencost (converted to convex piecewise linear)")
    add("generation", "emission_factor_t_per_mwh",
        cfg["generation"]["emission_factor_t_per_mwh"], "tCO2/MWh", "[SUBSTITUTE]",
        "coal/gas/gas/hydro/low-carbon proxy factors; Liu values not public")
    add("time", "slots, dt_hours", [24, 1.0], "slots, h", "[SUBSTITUTE]",
        "Liu time horizon not public; adopted 24h/1h (Song Eq.(8) implies hours)")
    add("load", "daily_shape", cfg["load"]["daily_shape"], "per-unit", "[SUBSTITUTE]",
        "synthetic system load shape, peak 1.12 / valley 0.74")
    add("renewables", "capacity_mw",
        [[r["name"], r["bus"], r["kind"], r["capacity_mw"]] for r in cfg["renewables"]],
        "MW", "[SUBSTITUTE]", "Liu renewable sites/capacity not public")
    add("workload", "interactive_daily_mwh",
        cfg["workload"]["interactive_daily_mwh"], "MWh(IT)/day", "[SUBSTITUTE]",
        "Liu workload data not public")
    add("workload", "batch_energy_mwh_range", cfg["workload"]["batch_energy_mwh_range"],
        "MWh(IT)/task", "[SUBSTITUTE]", "batch tasks generated with fixed seed")
    add("workload", "batch_delay_range", cfg["workload"]["batch_delay_range"], "h",
        "[SUBSTITUTE]", "deferral window (Song Eq.(6) effective delay window)")
    add("workload", "wan_bandwidth_gb_per_h", cfg["workload"]["wan_bandwidth_gb_per_h"],
        "GB/h", "[SUBSTITUTE]", "Song Eq.(9) WAN bandwidth constraint analogue")
    add("sites", "bus assignment",
        [[s["name"], s["bus"], s["pue"]] for s in cfg["sites"]], "- / pu",
        "[SUBSTITUTE]", "Liu IDC bus assignment/PUE not public")
    add("sites", "server_count_bounds",
        [[s["name"], s["s_min"], s["s_max"]] for s in cfg["sites"]], "servers",
        "[SUBSTITUTE]", "Song slow-timescale integer server count analogue")
    add("sites", "p_idle_kw_per_server / p_load_kw_per_server",
        [[s["p_idle_kw_per_server"], s["p_load_kw_per_server"]] for s in cfg["sites"]],
        "kW/server", "[SUBSTITUTE]", "Song Eq.(10) idle-plus-load power model")
    add("sites", "battery", [s["battery"] for s in cfg["sites"]], "-", "[LIU-ABS]/[SUBSTITUTE]",
        "Liu abstract confirms electrical energy storage; parameters self-set")
    add("sites", "ice storage", [s["ice"] for s in cfg["sites"]], "-", "[LIU-ABS]/[SUBSTITUTE]",
        "Liu abstract confirms ice-storage air-conditioner; parameters self-set")
    add("carbon", "budget_reduction", cfg["carbon"]["budget_reduction"], "-",
        "[ASSUMPTION]", "system carbon cap = (1-reduction) x no-budget emissions")
    add("carbon", "carbon_price_cny_per_t", cfg["carbon"]["carbon_price_cny_per_t"],
        "CNY/tCO2", "[SUBSTITUTE]", "secondary objective / carbon signal price")
    add("carbon", "cef_method", "carbon emission flow (proportional sharing, "
        "receiving-end measured flows)", "-", "[LIU-ABS]/[C-OPF]",
        "Liu abstract implies dynamic carbon intensity; CEF equations follow "
        "Chen et al. C-OPF (arXiv:2308.03240)")
    add("ac_feedback", "max_iterations", cfg["ac_feedback"]["max_iterations"], "-",
        "[ASSUMPTION]", "AC violation -> sensitivity-based load bounds -> re-solve")
    add("ac_feedback", "violation_tolerance", cfg["ac_feedback"]["violation_tolerance"],
        "-", "[ASSUMPTION]", "loading 0.5% / voltage 0.005 pu")
    add("objective", "weights",
        [cfg["objective"]["w_curtail"], cfg["objective"]["w_cost"],
         cfg["objective"]["w_emissions"], cfg["objective"]["w_nodal"]], "-", "[ASSUMPTION]",
        "curtailment primary; cost and emissions as MWh-equivalent secondary terms; "
        "w_nodal is the dynamic nodal carbon signal tie-breaker")
    add("objective", "loss_allowance", "3% of hourly load at slack bus", "MW", "[SUBSTITUTE]",
        "DC OPF approximates AC losses at the slack bus; updated from AC audits each iteration")
    add("ac_feedback", "feedback weights", "load cap : renewable curtailment = 1 : 50", "-",
        "[ASSUMPTION]", "feedback prefers moving batch load over curtailing renewables; the "
        "emergency fallback reverses the weights (10 : 1) to protect SLA")
    add("ac_feedback", "final strict check", "loading <= 1.00, V in [0.94,1.06] (zero tolerance)",
        "-", "[ASSUMPTION]", "delivered AC checks are strict; tiny residual overload is cleared "
        "by an additional renewable curtailment step recorded as strict_renewable_mwh")
    add("storage", "terminal SOC", "end-of-day SOC >= initial SOC (0.50)", "-", "[ASSUMPTION]",
        "enforced in day-ahead and in every rolling window via soc_terminal")
    add("carbon", "budget calibration", "cap = (1 - 3%) x no-budget executed emissions", "tCO2",
        "[ASSUMPTION]", "task book allows the same-scenario feasible baseline as the initial budget")
    add("model", "emergency task-gap penalty", 50.0, "MWh-equiv/MWh", "[ASSUMPTION]",
        "only activated when a rolling window is otherwise infeasible; normal windows enforce "
        "hard task completion")
    add("experiment", "modes", cfg["experiment"]["modes"], "-", "[ASSUMPTION]",
        "benchmark + full linkage + line-feedback ablation + carbon-budget ablation")
    add("experiment", "package_version", PACKAGE_VERSION, "-", "[ASSUMPTION]",
        "independent versioned package; results under results/v70_lcc_v4")
    add("benchmark", "fixed-load policy",
        "origin site, flattened over [arrival, deadline], no migration, no storage dispatch",
        "-", "[SUBSTITUTE]", "fixed compute-load benchmark required by the acceptance task")
    add("benchmark", "AC security",
        "same renewable input, grid limits, final AC audit and fallback as linked arms; "
        "grid-side actions only (vset, branch-derated redispatch, renewable curtailment); "
        "compute load is never shed", "-", "[ASSUMPTION]",
        "infeasible slots are recorded with constrained branches/buses and solver status")
    add("benchmark", "task completion", "served batch energy / planned batch energy", "MWh",
        "[ASSUMPTION]", "fixed policy may spill energy; served energy is tracked, not hard-coded")
    add("benchmark", "storage initial/final SOC", [0.5, 0.5], "fraction", "[ASSUMPTION]",
        "benchmark does not dispatch storage; SOC kept at the same initial value as the arms")
    add("emissions", "method",
        "sum(emission_factor * final executed AC generation) * dt; external purchase = 0",
        "tCO2", "[ASSUMPTION]", "recomputed from the final AC power-flow generation after fallback")
    add("green", "matching rate",
        "green attributable data-centre energy / data-centre energy; proportional green "
        "attribute flow from renewable injections to loads", "fraction", "[ASSUMPTION]",
        "per-slot values in slots.csv green_matching; source: scenario renewables + CEF")
    add("analysis", "load rebound",
        "positive executed-vs-plan batch deviation after a cumulative compute deficit, capped "
        "by that deficit", "MWh", "[ASSUMPTION]", "hourly analysis in tradeoff_analysis.md")
    # ---------------------------------------------------- ABC experiment design
    add("abc", "group A (fixed task)",
        "batch tasks fixed to origin site and to the [arrival, deadline] flattened slot; "
        "day-ahead server-count MILP generated from that fixed task plan", "-",
        "[ASSUMPTION]", "design-document table 1, baseline group")
    add("abc", "group B (flexible task, locked schedule)",
        "batch tasks may migrate across sites or be deferred inside the deadline; the "
        "day-ahead server-count plan of group A is reused site-by-site and slot-by-slot", "-",
        "[ASSUMPTION]", "isolates the task-flexibility effect with server scheduling held fixed")
    add("abc", "group C (full linkage)",
        "same task rules as group B; server schedule and tasks optimised jointly", "-",
        "[ASSUMPTION]", "isolates the effect of releasing the server schedule")
    add("abc", "common control conditions",
        "identical renewable forecast/actual, task sample, branch limits, carbon budget and "
        "final strict AC audit for A, B and C; line feedback on in all three; storage dispatched "
        "in all three with identical parameters and terminal SOC", "-", "[ASSUMPTION]",
        "design-document section 1")
    add("abc", "staged curtailment",
        "stage 1 first intraday candidate MILP, stage 2 dispatch solution accepted after line "
        "feedback, stage 3 final executed (after strict AC adjustment)", "MWh", "[ASSUMPTION]",
        "design-document section 2; per-slot columns curtail_candidate / curtail_feedback / curtail_exec")
    add("abc", "main metric",
        "E3: daily final curtailment(B) - final curtailment(A); negative = higher green "
        "consumption", "MWh", "[ASSUMPTION]", "paired over the frozen 50 ERA5 days")
    add("abc", "carbon budget per day",
        "cap = (1 - carbon.budget_reduction) x executed emissions of the fixed-task no-budget "
        "reference of the same day; identical cap for A, B and C", "tCO2", "[ASSUMPTION]",
        "common control condition of section 1")
    return rows







