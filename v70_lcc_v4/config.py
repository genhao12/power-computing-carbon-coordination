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

PACKAGE_VERSION = "v70_lcc_v4"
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


# --------------------------------------------------------------------------- #
# Public M0–M5 comparison modes (paper ablation interface)
# --------------------------------------------------------------------------- #
# The six modes are the fixed scientific protocol of the paper.  ``MODE_SPECS``
# is the single source of truth: the runner never hard-codes mode behaviour.
MODE_SEQUENCE = ("M0_benchmark", "M1_fixed_task", "M2_no_carbon",
                 "M3_no_ac_fb", "M4_linked", "M5_risk_aware")

# Legacy arm names kept so that earlier scripts / result directories still load.
MODE_ALIASES = {
    "benchmark": "M0_benchmark",
    "m0": "M0_benchmark",
    "m0_benchmark": "M0_benchmark",
    "fixed_task_same_objective": "M1_fixed_task",
    "fixed_task": "M1_fixed_task",
    "m1": "M1_fixed_task",
    "m1_fixed_task": "M1_fixed_task",
    "no_carbon_budget": "M2_no_carbon",
    "no_carbon": "M2_no_carbon",
    "m2": "M2_no_carbon",
    "m2_no_carbon": "M2_no_carbon",
    "no_line_feedback": "M3_no_ac_fb",
    "no_ac_fb": "M3_no_ac_fb",
    "m3": "M3_no_ac_fb",
    "m3_no_ac_fb": "M3_no_ac_fb",
    "linked": "M4_linked",
    "full_linkage": "M4_linked",
    "m4": "M4_linked",
    "m4_linked": "M4_linked",
    "risk_aware": "M5_risk_aware",
    "m5": "M5_risk_aware",
    "m5_risk_aware": "M5_risk_aware",
}

# Each spec answers one question: "which mechanism is switched on in this mode?"
#   kind              benchmark (M0) or joint MILP arm
#   fixed_tasks       task site/slot plan is pinned (no migration, no deferral)
#   storage_dispatch  battery / ice storage may be dispatched
#   carbon_signal     dynamic nodal carbon intensity enters the objective
#   carbon_constraint the configured carbon mechanism is active (price or cap)
#   line_feedback     AC sensitivities are fed back into the intraday MILP
#   risk_reserve      WGAN-guided risk-aware reserve tightens the renewable input
MODE_SPECS = {
    "M0_benchmark": {
        "kind": "benchmark",
        "label": "M0_benchmark",
        "description": (
            "pure cost-minimising fixed-load benchmark: fixed tasks, no storage "
            "dispatch, no migration, no carbon mechanism, strict final AC check"
        ),
        "fixed_load": True, "fixed_tasks": True, "storage_dispatch": False,
        "migration": False, "carbon_signal": False, "carbon_constraint": False,
        "line_feedback": False, "risk_reserve": False,
    },
    "M1_fixed_task": {
        "kind": "arm",
        "label": "M1_fixed_task",
        "description": (
            "same objective function and storage dispatch as the linked model, "
            "fixed site/slot task plan, AC feedback on"
        ),
        "fixed_load": True, "fixed_tasks": True, "storage_dispatch": True,
        "migration": False, "carbon_signal": True, "carbon_constraint": True,
        "line_feedback": True, "risk_reserve": False,
    },
    "M2_no_carbon": {
        "kind": "arm",
        "label": "M2_no_carbon",
        "description": (
            "compute spatio-temporal migration on; dynamic nodal carbon signal and "
            "carbon constraint off; AC feedback on"
        ),
        "fixed_load": False, "fixed_tasks": False, "storage_dispatch": True,
        "migration": True, "carbon_signal": False, "carbon_constraint": False,
        "line_feedback": True, "risk_reserve": False,
    },
    "M3_no_ac_fb": {
        "kind": "arm",
        "label": "M3_no_ac_fb",
        "description": (
            "migration and dynamic nodal carbon signal on; AC sensitivity feedback "
            "off, only the execution-period safety fallback is kept"
        ),
        "fixed_load": False, "fixed_tasks": False, "storage_dispatch": True,
        "migration": True, "carbon_signal": True, "carbon_constraint": True,
        "line_feedback": False, "risk_reserve": False,
    },
    "M4_linked": {
        "kind": "arm",
        "label": "M4_linked",
        "description": (
            "full deterministic linkage: compute migration + dynamic nodal carbon "
            "signal + AC sensitivity feedback"
        ),
        "fixed_load": False, "fixed_tasks": False, "storage_dispatch": True,
        "migration": True, "carbon_signal": True, "carbon_constraint": True,
        "line_feedback": True, "risk_reserve": False,
    },
    "M5_risk_aware": {
        "kind": "arm",
        "label": "M5_risk_aware",
        "description": (
            "M4 plus the WGAN-guided risk-aware reserve layer (dro_reserve.py); it is "
            "an one-sided reserve, NOT a full two-stage Wasserstein DRO"
        ),
        "fixed_load": False, "fixed_tasks": False, "storage_dispatch": True,
        "migration": True, "carbon_signal": True, "carbon_constraint": True,
        "line_feedback": True, "risk_reserve": True,
    },
}


def normalize_mode(name) -> str:
    """Map a legacy or canonical arm name to its canonical ``M0``–``M5`` id."""
    key = str(name).strip()
    if key in MODE_SPECS:
        return key
    low = key.lower()
    if low in MODE_ALIASES:
        return MODE_ALIASES[low]
    raise ValueError("unknown experiment mode %r; known modes: %s"
                     % (name, ", ".join(MODE_SEQUENCE)))


def mode_specs(modes=None) -> list:
    """Return ordered ``(mode_name, spec)`` pairs, de-duplicated."""
    names = list(MODE_SEQUENCE) if modes is None else [normalize_mode(m) for m in modes]
    ordered = []
    for name in names:
        if name not in ordered:
            ordered.append(name)
    return [(name, dict(MODE_SPECS[name])) for name in ordered]


def default_config() -> dict:
    """Return an isolated, mutable default configuration."""
    return copy.deepcopy({
        "schema_version": "v70_lcc_v4_config_1.0.0",
        "package_version": PACKAGE_VERSION,
        "case_name": "liu_ieee14_lcc_reconstruction",
        # Paper-level carbon mechanism switch (literal field name from the task
        # book).  ``carbon.mechanism`` mirrors it; the top-level field wins when
        # both are present.
        "carbon_mechanism": "price_driven",
        # Carbon-pricing scope for ``price_driven``:
        #   system_plus_dc : lambda_c prices the whole-system generation emissions
        #                    AND keeps the CEF nodal intensity priced on data-centre
        #                    load (accounting + siting guidance); default;
        #   dc_only        : lambda_c prices only the data-centre consumption-side
        #                    nodal carbon (legacy Milestone-1 behaviour).
        "carbon_scope": "system_plus_dc",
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
        # ``carbon_mechanism`` selects how carbon enters the optimisation:
        #   price_driven  : lambda_c * nodal carbon intensity is written into the
        #                   objective ex ante (no ex-post budget calibration);
        #   exogenous_cap : a hard cap = (1 - exogenous_cap_reduction) * M0
        #                   benchmark emissions is imposed on the system.
        "carbon": {
            "mechanism": "price_driven",
            "scope": "system_plus_dc",           # system_plus_dc | dc_only
            "carbon_price_cny_per_t": 150.0,     # lambda_c (price_driven), Liu 2026 level
            "exogenous_cap_reduction": 0.03,     # relative to M0 benchmark emissions
            "budget_slack_penalty_cny_per_t": 500000.0,
            "nodal_signal_weight_t_per_mwh": 0.0002,  # legacy registry value
            # legacy fields kept so earlier analysis scripts keep loading
            "budget_enabled": False,
            "budget_reduction": 0.03,
        },

        # ------------------------------------------------------ thermal coupling
        # The electric-computing-carbon main experiments run without the heat
        # branch (``enable_heat = false``).  The heat-recovery / absorption-
        # cooling code is kept in ``model.py`` and is exercised only by the
        # dedicated heat appendix scripts (``run_heat_case.py`` etc.).
        "heat": {
            "enabled": False,
            "note": "main experiments are electric-computing-carbon only; heat code kept",
        },

        # ----------------------------------------------------- risk-aware layer
        # M5_risk_aware uses dro_reserve.py as an one-sided, WGAN-guided reserve
        # (it tightens the renewable input); it is NOT a full two-stage DRO.
        "risk_aware": {
            "label": "WGAN-guided risk-aware reserve",
            "reserve_alpha": 0.10,
            "reserve_epsilon": 0.0,
            "apply_to": "forecast",              # forecast | both
            "profiles_path": "data_processed/wgan_scenarios_v4.npz",
            "profile_source": "empirical",       # empirical | wgan
        },

        # ------------------------------------------------------------- objective
        "objective": {
            # J = w_curtail*(MWh) + w_cost*(CNY) + w_emis*(tCO2)
            #     + w_nodal*(tCO2 consumption-side) + penalties   [ASSUMPTION]
            "w_curtail": 1.0,
            "w_cost": 1.0e-6,               # 1e6 CNY == 1 curtailment-MWh equivalent
            "w_emissions": 5.0e-5,          # 50 CNY/tCO2 == 0.05 curtailment-MWh/t
            "w_migration": 1.0e-6,
            "w_nodal": 0.0,                 # legacy signal tie-breaker; the explicit
                                            # lambda_c price term replaces it
            "w_drop": 5.0e-3,               # batch backlog: 1 MWh == 5e-3 objective units
            "w_interactive_miss": 0.5,      # interactive miss must be prohibitive
            "w_slack": 1.0e6,
        },

        # ---------------------------------------------------------- AC feedback
        "ac_feedback": {
            "enabled": True,
            # The planning-side feedback loop uses the SAME zero-tolerance
            # criterion as the final delivered check, so that a plan is only
            # accepted when its AC audit is strictly inside all limits.
            "max_iterations": 10,
            "violation_tolerance": 0.0,     # [ASSUMPTION] zero tolerance in planning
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
            "modes": list(MODE_SEQUENCE),
            "run_stress_case": False,
            "stress_config": "v70_lcc_v4/configs/stress.json",
            "write_excel": False,
            "log_level": "INFO",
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


# --------------------------------------------------------------------------- #
# IEEE 14-bus FIVE data-centre split of the exp1_main 3-DC case
# --------------------------------------------------------------------------- #
# ``configs/base_5dc.json`` and ``configs/stress_5dc.json`` are the frozen
# artifacts; the helpers below are the code-side access points used by the
# runner, the tests and the comparison export.  The split is a strict
# *total-conservation* re-partition of the 3-DC system:
#
#   interactive energy  150 MWh/day = 60 + 50 + 40            (3-DC)
#                                    = 25 + 35 + 30 + 30 + 30  (5-DC)
#   batch tasks          30         = 3 x 10                  (3-DC)
#                                    = 5 x 6                   (5-DC)
#   server ceiling     6400         = 2400 + 2200 + 1800       (3-DC)
#                                    = 1200 + 1400 + 1400 + 1200 + 1200 (5-DC)
#   EES capacity        19 MW / 76 MWh   (battery, 5-DC)
#   ISAC capacity      9.5 MW / 57 MWh   (ice storage, 5-DC)
#
# Everything else that drives the physics - IEEE14 branch ratings, generator
# cost/emission data, renewable sites and capacities, storage efficiencies and
# SOC limits, lambda_c = 150 CNY/t, carbon_scope = system_plus_dc,
# heat.enabled = false - is inherited unchanged from ``configs/base.json`` /
# ``configs/stress.json`` so that 3-DC and 5-DC share one grid boundary.
FIVE_DC_CONFIG = ROOT / "v70_lcc_v4" / "configs" / "base_5dc.json"
FIVE_DC_STRESS_CONFIG = ROOT / "v70_lcc_v4" / "configs" / "stress_5dc.json"
FIVE_DC_STRESS_MATCHED_CONFIG = (ROOT / "v70_lcc_v4" / "configs"
                                 / "stress_5dc_matched.json")

# Per-site batch-task counts of the workload-matched 5-DC stress case.  The
# frozen 3-DC ``exp1_main/stress`` case runs ``task_count_override = 7`` on three
# sites, i.e. exactly 21 batch tasks; the matched 5-DC case reproduces that
# number so the 3-DC vs 5-DC congested comparison is task-count aligned.
FIVE_DC_MATCHED_TASK_COUNTS = {"DC-NW": 4, "DC-N": 5, "DC-C": 4,
                               "DC-S": 4, "DC-E": 4}
FIVE_DC_MATCHED_TASKS = sum(FIVE_DC_MATCHED_TASK_COUNTS.values())   # 21

# Canonical total-conservation targets of the 5-DC split (used by
# ``tests/test_5dc_config.py`` and by ``export_5dc_comparison.py``).
FIVE_DC_TOTALS = {
    "interactive_daily_mwh": 150.0,
    "task_count": 30,
    "server_max": 6400,
    "battery_power_mw": 19.0,
    "battery_energy_mwh": 76.0,
    "ice_power_mw": 9.5,
    "ice_energy_mwh": 57.0,
    "n_sites": 5,
    "n_wan_links": 10,
}

# The 10 bidirectional WAN links between the five sites.  Near / adjacent links
# carry 180-200 GB/h, the four long north-south links 140-160 GB/h; the three
# pairs that also exist in the 3-DC case keep their exp1_main value
# (DC-N|DC-C = 200, DC-C|DC-S = 180, DC-N|DC-S = 160).
FIVE_DC_WAN_LINKS = (
    ("DC-NW", "DC-N", 190.0, "near"),
    ("DC-NW", "DC-C", 185.0, "near"),
    ("DC-NW", "DC-S", 150.0, "long"),
    ("DC-NW", "DC-E", 155.0, "long"),
    ("DC-N", "DC-C", 200.0, "near"),
    ("DC-N", "DC-S", 160.0, "long"),
    ("DC-N", "DC-E", 145.0, "long"),
    ("DC-C", "DC-S", 180.0, "near"),
    ("DC-C", "DC-E", 195.0, "near"),
    ("DC-S", "DC-E", 185.0, "near"),
)


def five_dc_site_names() -> list:
    """Site order of the 5-DC case (also the order of the model's site index)."""
    return ["DC-NW", "DC-N", "DC-C", "DC-S", "DC-E"]


def five_dc_config_path(stress: bool = False, matched_stress: bool = False) -> Path:
    """Path of the 5-DC configuration (base, 30-task stress, 21-task stress)."""
    if matched_stress:
        return FIVE_DC_STRESS_MATCHED_CONFIG
    return FIVE_DC_STRESS_CONFIG if stress else FIVE_DC_CONFIG


def build_5dc_config(stress: bool = False, matched_stress: bool = False) -> dict:
    """Return the IEEE-14 five-data-centre configuration.

    ``stress``         : congested case whose south-corridor ratings are *the same
                         numbers* as :func:`stress_overrides` (i.e.
                         ``configs/stress.json``), so the 3-DC and 5-DC
                         comparisons live on one physical network boundary.
    ``matched_stress`` : the same congested case with the workload of the frozen
                         3-DC stress arm - exactly 21 batch tasks
                         (4/5/4/4/4 across the five sites) instead of 5x6 = 30 -
                         so that the congested 3-DC vs 5-DC comparison is
                         task-count aligned.  Implies ``stress=True``.

    Both boundaries are re-checked here instead of trusted: a drifted JSON file
    (branch ratings, task counts) raises.
    """
    if matched_stress:
        stress = True
    cfg = load_config(str(five_dc_config_path(stress, matched_stress)))
    if stress:
        expected = list(stress_overrides()["network"]["branch_rating_mva"])
        got = [float(v) for v in cfg["network"]["branch_rating_mva"]]
        if got != [float(v) for v in expected]:
            raise ValueError(
                "stress_5dc.json branch ratings differ from the 3-DC stress "
                "boundary in stress_overrides(): %r != %r" % (got, expected))
    if matched_stress:
        counts = {s["name"]: int(s["task_count"]) for s in cfg["sites"]}
        if counts != dict(FIVE_DC_MATCHED_TASK_COUNTS):
            raise ValueError(
                "stress_5dc_matched.json per-site task_count %r differs from the "
                "3-DC stress workload alignment %r"
                % (counts, dict(FIVE_DC_MATCHED_TASK_COUNTS)))
        if "task_count_override" in (cfg.get("workload") or {}):
            raise ValueError(
                "stress_5dc_matched.json must not set workload.task_count_override; "
                "the 21 tasks are specified per site so the 5-DC split is explicit")
    return cfg


def build_5dc_matched_stress_config() -> dict:
    """5-DC congested case with the frozen 3-DC stress workload (21 tasks)."""
    return build_5dc_config(stress=True, matched_stress=True)


def five_dc_totals(cfg: dict = None) -> dict:
    """Compute the conserved aggregates of a 5-DC config (for tests / exports)."""
    cfg = build_5dc_config() if cfg is None else cfg
    sites = list(cfg["sites"])
    return {
        "n_sites": len(sites),
        "site_names": [s["name"] for s in sites],
        "interactive_daily_mwh": float(
            sum(float(cfg["workload"]["interactive_daily_mwh"][s["name"]])
                for s in sites)),
        "task_count": int(sum(int(s["task_count"]) for s in sites)),
        "server_min": int(sum(int(s["s_min"]) for s in sites)),
        "server_max": int(sum(int(s["s_max"]) for s in sites)),
        "battery_power_mw": float(sum(float(s["battery"]["power_mw"]) for s in sites)),
        "battery_energy_mwh": float(sum(float(s["battery"]["energy_mwh"]) for s in sites)),
        "ice_power_mw": float(sum(float(s["ice"]["power_mw"]) for s in sites)),
        "ice_energy_mwh": float(sum(float(s["ice"]["energy_mwh"]) for s in sites)),
        "n_wan_links": len(cfg["workload"]["wan_bandwidth_gb_per_h"]),
        "wan_links": sorted(cfg["workload"]["wan_bandwidth_gb_per_h"]),
    }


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
    add("carbon", "carbon_mechanism (top-level)", cfg["carbon_mechanism"], "-",
        "[ASSUMPTION]", "paper-level switch named exactly as in the task book; it wins "
        "over carbon.mechanism when both are present")
    add("carbon", "carbon_scope (top-level)", cfg["carbon_scope"], "-", "[ASSUMPTION]",
        "price_driven scope: system_plus_dc prices the whole-system generation emissions "
        "at lambda_c and keeps the CEF nodal intensity priced on DC load; dc_only is the "
        "legacy DC-consumption-only pricing kept for comparison")
    add("carbon", "mechanism", cfg["carbon"]["mechanism"], "-", "[ASSUMPTION]",
        "price_driven = lambda_c * nodal carbon intensity written into the objective "
        "ex ante; exogenous_cap = hard cap (1 - r) x M0 benchmark emissions; the "
        "former 'ex-post 97% of no-budget emissions' calibration is removed")
    add("carbon", "carbon_price_cny_per_t", cfg["carbon"]["carbon_price_cny_per_t"],
        "CNY/tCO2", "[SUBSTITUTE]",
        "lambda_c: ex-ante carbon price applied to the consumption-side nodal carbon "
        "intensity of data-centre load in the price_driven mechanism")
    add("carbon", "exogenous_cap_reduction", cfg["carbon"]["exogenous_cap_reduction"], "-",
        "[ASSUMPTION]", "hard cap = (1 - reduction) x M0 benchmark executed emissions "
        "(exogenous input, no ex-post calibration)")
    add("carbon", "budget_reduction (legacy)", cfg["carbon"]["budget_reduction"], "-",
        "[ASSUMPTION]", "legacy field kept only so earlier auxiliary scripts load; it is "
        "not used by the M0-M5 main protocol")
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
        "w_nodal is a legacy nodal tie-breaker (0 by default, the explicit lambda_c "
        "price term is used instead)")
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
    add("model", "emergency task-gap penalty", 50.0, "MWh-equiv/MWh", "[ASSUMPTION]",
        "only activated when a rolling window is otherwise infeasible; normal windows enforce "
        "hard task completion")
    add("experiment", "modes", cfg["experiment"]["modes"], "-", "[ASSUMPTION]",
        "fixed M0-M5 ablation protocol: benchmark, fixed-task, no-carbon, no-AC-feedback, "
        "linked, risk-aware")
    add("experiment", "mode specs", MODE_SPECS, "-", "[ASSUMPTION]",
        "single source of truth for the six comparison modes; legacy arm names are mapped "
        "through config.MODE_ALIASES")
    add("experiment", "heat_enabled", cfg["heat"]["enabled"], "-", "[ASSUMPTION]",
        "main experiments strip the electric-computing-heat branch; the heat-recovery code "
        "is kept in model.py and used only in the dedicated heat appendix scripts")
    add("experiment", "risk_aware", cfg["risk_aware"], "-", "[ASSUMPTION]",
        "M5 one-sided WGAN-guided risk-aware reserve (dro_reserve.py); labelled risk_aware, "
        "not a full two-stage Wasserstein DRO")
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
    return rows







