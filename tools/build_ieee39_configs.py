# -*- coding: utf-8 -*-
"""Build configs/ieee39_base.json and ieee39_stress.json (Milestone 2)."""
import copy
import json
import io

from v70_lcc_v4.config import load_config

base = load_config("v70_lcc_v4/configs/base.json")
from v70_lcc_v4.network39 import RATE_A, BRANCH, BUS  # noqa: E402

rate = [float(x) for x in RATE_A]
# southern-corridor stress: branches touching buses {14,15,16,17,18} scaled
corridor = {14, 15, 16, 17, 18}
stress_rate = [round(v * 0.65, 3) if (int(f) in corridor or int(t) in corridor) else v
               for v, f, t in zip(rate, BRANCH[:, 0], BRANCH[:, 1])]

sites = [
    {"name": "DC-1", "bus": 4, "pue": 1.36, "p_idle_kw_per_server": 2.5,
     "p_load_kw_per_server": 7.5, "s_min": 1000, "s_max": 6000,
     "server_cost_cny_per_server_h": 0.55,
     "battery": {"power_mw": 30.0, "energy_mwh": 120.0, "eta_ch": 0.95,
                 "eta_dis": 0.95, "soc_min": 0.1, "soc_max": 0.9,
                 "soc_init": 0.5, "cost_cny_per_mwh": 6.0},
     "ice": {"power_mw": 15.0, "energy_mwh": 90.0, "eta_ch": 0.9,
             "eta_dis": 0.9, "soc_min": 0.05, "soc_max": 0.95,
             "soc_init": 0.5, "cost_cny_per_mwh": 4.0,
             "cooling_ratio": 0.35, "enabled": False},
     "interactive_share": 0.55, "task_count": 4, "region": "north"},
    {"name": "DC-2", "bus": 12, "pue": 1.32, "p_idle_kw_per_server": 2.5,
     "p_load_kw_per_server": 7.5, "s_min": 800, "s_max": 5500,
     "server_cost_cny_per_server_h": 0.55,
     "battery": {"power_mw": 26.0, "energy_mwh": 104.0, "eta_ch": 0.95,
                 "eta_dis": 0.95, "soc_min": 0.1, "soc_max": 0.9,
                 "soc_init": 0.5, "cost_cny_per_mwh": 6.0},
     "ice": {"power_mw": 13.0, "energy_mwh": 78.0, "eta_ch": 0.9,
             "eta_dis": 0.9, "soc_min": 0.05, "soc_max": 0.95,
             "soc_init": 0.5, "cost_cny_per_mwh": 4.0,
             "cooling_ratio": 0.35, "enabled": False},
     "interactive_share": 0.5, "task_count": 4, "region": "central"},
    {"name": "DC-3", "bus": 15, "pue": 1.40, "p_idle_kw_per_server": 2.5,
     "p_load_kw_per_server": 7.5, "s_min": 700, "s_max": 5000,
     "server_cost_cny_per_server_h": 0.55,
     "battery": {"power_mw": 24.0, "energy_mwh": 96.0, "eta_ch": 0.95,
                 "eta_dis": 0.95, "soc_min": 0.1, "soc_max": 0.9,
                 "soc_init": 0.5, "cost_cny_per_mwh": 6.0},
     "ice": {"power_mw": 12.0, "energy_mwh": 72.0, "eta_ch": 0.9,
             "eta_dis": 0.9, "soc_min": 0.05, "soc_max": 0.95,
             "soc_init": 0.5, "cost_cny_per_mwh": 4.0,
             "cooling_ratio": 0.35, "enabled": False},
     "interactive_share": 0.5, "task_count": 4, "region": "south"},
    {"name": "DC-4", "bus": 20, "pue": 1.30, "p_idle_kw_per_server": 2.5,
     "p_load_kw_per_server": 7.5, "s_min": 900, "s_max": 5800,
     "server_cost_cny_per_server_h": 0.55,
     "battery": {"power_mw": 28.0, "energy_mwh": 112.0, "eta_ch": 0.95,
                 "eta_dis": 0.95, "soc_min": 0.1, "soc_max": 0.9,
                 "soc_init": 0.5, "cost_cny_per_mwh": 6.0},
     "ice": {"power_mw": 14.0, "energy_mwh": 84.0, "eta_ch": 0.9,
             "eta_dis": 0.9, "soc_min": 0.05, "soc_max": 0.95,
             "soc_init": 0.5, "cost_cny_per_mwh": 4.0,
             "cooling_ratio": 0.35, "enabled": False},
     "interactive_share": 0.5, "task_count": 4, "region": "east"},
    {"name": "DC-5", "bus": 24, "pue": 1.38, "p_idle_kw_per_server": 2.5,
     "p_load_kw_per_server": 7.5, "s_min": 600, "s_max": 4500,
     "server_cost_cny_per_server_h": 0.55,
     "battery": {"power_mw": 22.0, "energy_mwh": 88.0, "eta_ch": 0.95,
                 "eta_dis": 0.95, "soc_min": 0.1, "soc_max": 0.9,
                 "soc_init": 0.5, "cost_cny_per_mwh": 6.0},
     "ice": {"power_mw": 11.0, "energy_mwh": 66.0, "eta_ch": 0.9,
             "eta_dis": 0.9, "soc_min": 0.05, "soc_max": 0.95,
             "soc_init": 0.5, "cost_cny_per_mwh": 4.0,
             "cooling_ratio": 0.35, "enabled": False},
     "interactive_share": 0.5, "task_count": 4, "region": "west"},
    {"name": "DC-6", "bus": 29, "pue": 1.34, "p_idle_kw_per_server": 2.5,
     "p_load_kw_per_server": 7.5, "s_min": 700, "s_max": 5200,
     "server_cost_cny_per_server_h": 0.55,
     "battery": {"power_mw": 24.0, "energy_mwh": 96.0, "eta_ch": 0.95,
                 "eta_dis": 0.95, "soc_min": 0.1, "soc_max": 0.9,
                 "soc_init": 0.5, "cost_cny_per_mwh": 6.0},
     "ice": {"power_mw": 12.0, "energy_mwh": 72.0, "eta_ch": 0.9,
             "eta_dis": 0.9, "soc_min": 0.05, "soc_max": 0.95,
             "soc_init": 0.5, "cost_cny_per_mwh": 4.0,
             "cooling_ratio": 0.35, "enabled": False},
     "interactive_share": 0.5, "task_count": 4, "region": "north-west"},
]

site_names = [s["name"] for s in sites]
wan = {}
for a in site_names:
    for b in site_names:
        if a != b:
            wan["%s|%s" % (a, b)] = 400.0

cfg = copy.deepcopy(base)
cfg.update({
    "case_name": "liu_ieee39_lcc_extension",
    "network": {
        "case_id": "ieee39",
        "case_label": "IEEE 39 节点",
        "case": "MATPOWER case39 (IEEE 39-bus New England), 100 MVA",
        "base_mva": 100.0,
        "branch_rating_mva": rate,
        "branch_rating_source": "MATPOWER case39 rateA (substitute)",
        "vg_cap": 1.05,
        "v_min": 0.94,
        "v_max": 1.06,
        "flow_limit_factor": 1.0,
        "q_load_factor": 0.1,
    },
    "load": {
        "daily_shape": base["load"]["daily_shape"],
        "scale": 1.0,
        "forecast_noise_sigma": 0.02,
        "forecast_bias": 0.0,
    },
    "generation": {
        "emission_factor_t_per_mwh": [0.95, 0.95, 0.95, 0.95,
                                      0.45, 0.45, 0.45, 0.02, 0.02, 0.01],
        "fuel": ["coal", "coal", "coal", "coal", "gas", "gas", "gas",
                 "hydro", "hydro", "low-carbon"],
        "emission_factor_source": "SUBSTITUTE",
        "cost_segments": 3,
        "ramp_mw_per_h": [300.0, 300.0, 250.0, 250.0, 250.0,
                          250.0, 250.0, 400.0, 400.0, 500.0],
        "reserve_fraction": 0.0,
        "initial_pg_mw": [250.0, 650.0, 650.0, 632.0, 508.0,
                          650.0, 560.0, 540.0, 830.0, 1000.0],
    },
    "renewables": [
        {"name": "W1", "bus": 3, "kind": "wind", "capacity_mw": 900.0,
         "profile": "wind_a", "source": "SUBSTITUTE"},
        {"name": "W2", "bus": 8, "kind": "wind", "capacity_mw": 700.0,
         "profile": "wind_b", "source": "SUBSTITUTE"},
        {"name": "PV1", "bus": 16, "kind": "pv", "capacity_mw": 900.0,
         "profile": "pv_a", "source": "SUBSTITUTE"},
        {"name": "PV2", "bus": 23, "kind": "pv", "capacity_mw": 700.0,
         "profile": "pv_b", "source": "SUBSTITUTE"},
    ],
    "sites": sites,
    "workload": {
        "interactive_daily_mwh": {"DC-1": 400.0, "DC-2": 350.0, "DC-3": 300.0,
                                  "DC-4": 350.0, "DC-5": 300.0, "DC-6": 300.0},
        "interactive_shape": base["workload"]["interactive_shape"],
        "batch_energy_mwh_range": [20.0, 70.0],
        "batch_arrival_range": [0, 19],
        "batch_delay_range": [2, 8],
        "batch_data_gb_range": [40.0, 200.0],
        "batch_migratable_share": 0.6,
        "migration_cost_cny_per_gb": 0.5,
        "migration_energy_mwh_per_gb": 0.002,
        "wan_bandwidth_gb_per_h": wan,
        "drop_penalty_cny_per_mwh": 5000.0,
        "interactive_miss_penalty_cny_per_mwh": 500000.0,
    },
    "solver": {
        "mip_gap": 1e-3,
        "da_time_limit": 900.0,
        "id_time_limit": 900.0,
        "threads": 0,
    },
    "experiment": {
        "modes": ["M0_benchmark", "M1_fixed_task", "M2_no_carbon",
                  "M3_no_ac_fb", "M4_linked"],
        "run_stress_case": False,
        "log_level": "INFO",
    },
})
cfg["objective"]["w_emissions"] = 2e-6
cfg["objective"]["w_nodal"] = 0.0

io.open("v70_lcc_v4/configs/ieee39_base.json", "w", encoding="utf-8").write(
    json.dumps(cfg, ensure_ascii=False, indent=2))

stress = copy.deepcopy(cfg)
stress["case_name"] = "liu_ieee39_lcc_extension_stress"
stress["network"]["branch_rating_mva"] = stress_rate
stress["network"]["branch_rating_source"] = "SUBSTITUTE (south corridor x0.65)"
stress["experiment"]["modes"] = ["M0_benchmark", "M1_fixed_task", "M2_no_carbon",
                                 "M3_no_ac_fb", "M4_linked"]
io.open("v70_lcc_v4/configs/ieee39_stress.json", "w", encoding="utf-8").write(
    json.dumps(stress, ensure_ascii=False, indent=2))

print("wrote ieee39_base.json / ieee39_stress.json")
print("branches scaled in stress:", sum(1 for a, b in zip(rate, stress_rate) if a != b))
