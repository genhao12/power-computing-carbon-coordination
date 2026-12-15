# Section 4 parameter tables — IEEE 14-bus electricity–computing–carbon case

Everything below is read from `v70_lcc_v4/configs/base.json`, `v70_lcc_v4/configs/stress.json`, the `v70_lcc_v4/config.py` defaults, `v70_lcc_v4/network14.py` and the frozen `config_used.json` written by the run. No value is re-estimated here.

## A1. Conventional generation (IEEE 14-bus, 5 units)

| Unit | Bus | Pmin (MW) | Pmax (MW) | Fuel | Emission factor (tCO2/MWh) | Ramp (MW/h) | Cost a (CNY/MW$^2$h) | Cost b (CNY/MWh) | Cost c (CNY/h) |
|---|---|---|---|---|---|---|---|---|---|
| G1 | 1 | 0.0 | 332.4 | coal | 0.95 | 120 | 0.043 | 20.0 | 0.0 |
| G2 | 2 | 0.0 | 140.0 | gas | 0.55 | 80 | 0.250 | 20.0 | 0.0 |
| G3 | 3 | 0.0 | 100.0 | gas | 0.45 | 60 | 0.010 | 40.0 | 0.0 |
| G4 | 6 | 0.0 | 100.0 | hydro | 0.20 | 60 | 0.010 | 40.0 | 0.0 |
| G5 | 8 | 0.0 | 100.0 | low-carbon | 0.05 | 60 | 0.010 | 40.0 | 0.0 |

The quadratic MATPOWER cost curve above is converted to a 3-segment piecewise-linear marginal-cost curve inside the MILP (`generation.cost_segments = 3`), so the dispatch problem stays LP/MILP.

## A2. Renewable units (bus, kind, capacity, profile)

| Unit | Bus | Kind | Capacity (MW) | Profile | Source |
|---|---|---|---|---|---|
| W1 | 3 | wind | 120 | wind_a | SUBSTITUTE |
| W2 | 8 | wind | 50 | wind_b | SUBSTITUTE |
| PV1 | 12 | pv | 40 | pv_a | SUBSTITUTE |
| PV2 | 6 | pv | 30 | pv_b | SUBSTITUTE |

Installed renewable capacity: **240 MW**; daily conventional demand 5854 MWh (scenario metadata), daily renewable availability 2892 MWh, daily batch IT energy 362 MWh and interactive IT energy 150 MWh.

## A3. Data centres: IT equipment, battery (EES) and ice storage (ISAC)

| Parameter | DC-N | DC-C | DC-S |
|---|---|---|---|
| Bus | 4 | 9 | 13 |
| Region | north | central | south |
| PUE | 1.35 | 1.30 | 1.40 |
| Idle power per server (kW) | 2.5 | 2.5 | 2.5 |
| Load power per server (kW) | 7.5 | 7.5 | 7.5 |
| Server bounds $s_{min}$ / $s_{max}$ | 400 / 2400 | 400 / 2200 | 400 / 1800 |
| Server cost (CNY/server/h) | 0.55 | 0.55 | 0.55 |
| Interactive share of daily IT energy | 0.55 | 0.50 | 0.45 |
| Batch tasks assigned | 10 | 10 | 10 |
| Battery power (MW) | 8.00 | 6.00 | 5.00 |
| Battery energy (MWh) | 32.00 | 24.00 | 20.00 |
| Battery $\eta_{ch}$ (-) | 0.95 | 0.95 | 0.95 |
| Battery $\eta_{dis}$ (-) | 0.95 | 0.95 | 0.95 |
| Battery SOC min (-) | 0.10 | 0.10 | 0.10 |
| Battery SOC max (-) | 0.90 | 0.90 | 0.90 |
| Battery initial SOC (-) | 0.50 | 0.50 | 0.50 |
| Battery cycle cost (CNY/MWh) | 6.00 | 6.00 | 6.00 |
| Ice-storage power (MW) | 4.00 | 3.00 | 2.50 |
| Ice-storage energy (MWh) | 24.00 | 18.00 | 15.00 |
| Ice $\eta_{ch}$ (-) | 0.90 | 0.90 | 0.90 |
| Ice $\eta_{dis}$ (-) | 0.90 | 0.90 | 0.90 |
| Ice SOC min (-) | 0.05 | 0.05 | 0.05 |
| Ice SOC max (-) | 0.95 | 0.95 | 0.95 |
| Ice initial SOC (-) | 0.50 | 0.50 | 0.50 |
| Ice cycle cost (CNY/MWh) | 4.00 | 4.00 | 4.00 |
| Cooling ratio (-) | 0.35 | 0.35 | 0.35 |

Site-level electricity balance implemented in the model: $P^{net}_{s,t}=PUE_s\,P^{IT}_{s,t}+P^{batt,ch}_{s,t}-P^{batt,dis}_{s,t}+P^{ice,ch}_{s,t}-P^{ice,dis}_{s,t}$, with $P^{IT}_{s,t}=p_{idle}s_{s,t}+(x^{int}_{s,t}+x^{bat}_{s,t})/\Delta t$.

## A4. Carbon price, budget and SLA parameters

| Parameter | Base | Stress |
|---|---|---|
| Carbon mechanism | price_driven | price_driven |
| Carbon scope | system_plus_dc | system_plus_dc |
| Carbon price $\lambda_c$ (CNY/t) | 150 | 150 |
| Exogenous cap reduction | 0.03 | 0.03 |
| Carbon budget enabled | False | False |
| Nodal signal weight (t/MWh) | 0.0002 | 0.0002 |
| Budget slack penalty (CNY/t) | 500000 | 500000 |
| Batch drop penalty (CNY/MWh) | 5000 | 5000 |
| Interactive miss penalty (CNY/MWh) | 500000 | 500000 |
| Migration cost (CNY/GB) | 0.50 | 0.50 |
| Migration energy overhead (MWh/GB) | 0.002 | 0.002 |
| WAN bandwidth N-C / N-S / C-S (GB/h) | 200 / 160 / 180 | 200 / 160 / 180 |

## A5. Base vs stress case definition

| Item | Base | Stress |
|---|---|---|
| Case name | liu_ieee14_lcc_reconstruction | liu_ieee14_lcc_stress |
| Batch energy range (MWh) | [6.0, 18.0] | [6.0, 14.0] |
| Batch arrival range (h) | [0, 19] | [8, 14] |
| Batch deadline window (h) | [2, 8] | [3, 8] |
| Batch tasks per site | 10 | 7 |
| MIP gap | 1e-03 | 5e-04 |
| Tightened corridors | – | branch 6 (3-4): 65 → 45 MVA; branch 9 (4-9): 45 → 30 MVA; branch 13 (6-13): 55 → 40 MVA; branch 19 (12-13): 30 → 24 MVA; branch 20 (13-14): 30 → 26 MVA |

The stress case keeps the same load/renewable/DC parameters and only tightens the corridors feeding the south data centre, so the difference between cases is network-driven, not parameter-driven.

## A6. Input provenance registry (frozen `parameter_registry.csv`)

| Group | Parameter | Value | Unit | Source |
|---|---|---|---|---|
| network | case | MATPOWER case14 / IEEE 14-bus | - | [IEEE14] |
| network | base_mva | 100.0 | MVA | [IEEE14] |
| network | branch_rating_mva | [200.0, 120.0, 110.0, 95.0, 85.0, 65.0, 85.0, 55.0, 45.0, 75.0, 45.0, 45.0, 55.0, 40.0,... | MVA | [SUBSTITUTE] |
| network | vg_cap | 1.03 | pu | [SUBSTITUTE] |
| network | v_min/v_max | [0.94, 1.06] | pu | [IEEE14] |
| generation | quadratic cost coefficients (c2,c1,c0) | [[0.0430292599, 20.0, 0.0], [0.25, 20.0, 0.0], [0.01, 40.0, 0.0], [0.01, 40.0, 0.0], [0... | CNY/h per MW / CNY/h | [IEEE14] |
| generation | emission_factor_t_per_mwh | [0.95, 0.55, 0.45, 0.2, 0.05] | tCO2/MWh | [SUBSTITUTE] |
| time | slots, dt_hours | [24, 1.0] | slots, h | [SUBSTITUTE] |
| load | daily_shape | [0.82, 0.78, 0.75, 0.74, 0.76, 0.82, 0.9, 0.97, 1.02, 1.05, 1.06, 1.04, 1.0, 0.98, 0.99... | per-unit | [SUBSTITUTE] |
| renewables | capacity_mw | [['W1', 3, 'wind', 120.0], ['W2', 8, 'wind', 50.0], ['PV1', 12, 'pv', 40.0], ['PV2', 6,... | MW | [SUBSTITUTE] |
| workload | interactive_daily_mwh | {'DC-N': 60.0, 'DC-C': 50.0, 'DC-S': 40.0} | MWh(IT)/day | [SUBSTITUTE] |
| workload | batch_energy_mwh_range | [6.0, 18.0] | MWh(IT)/task | [SUBSTITUTE] |
| workload | batch_delay_range | [2, 8] | h | [SUBSTITUTE] |
| workload | wan_bandwidth_gb_per_h | {'DC-N/DC-C': 200.0, 'DC-N/DC-S': 160.0, 'DC-C/DC-S': 180.0} | GB/h | [SUBSTITUTE] |
| sites | bus assignment | [['DC-N', 4, 1.35], ['DC-C', 9, 1.3], ['DC-S', 13, 1.4]] | - / pu | [SUBSTITUTE] |
| sites | server_count_bounds | [['DC-N', 400, 2400], ['DC-C', 400, 2200], ['DC-S', 400, 1800]] | servers | [SUBSTITUTE] |
| sites | p_idle_kw_per_server / p_load_kw_per_server | [[2.5, 7.5], [2.5, 7.5], [2.5, 7.5]] | kW/server | [SUBSTITUTE] |
| sites | battery | [{'power_mw': 8.0, 'energy_mwh': 32.0, 'eta_ch': 0.95, 'eta_dis': 0.95, 'soc_min': 0.1,... | - | [LIU-ABS]/[SUBSTITUTE] |
| sites | ice storage | [{'power_mw': 4.0, 'energy_mwh': 24.0, 'eta_ch': 0.9, 'eta_dis': 0.9, 'soc_min': 0.05, ... | - | [LIU-ABS]/[SUBSTITUTE] |
| carbon | carbon_mechanism (top-level) | price_driven | - | [ASSUMPTION] |
| carbon | carbon_scope (top-level) | system_plus_dc | - | [ASSUMPTION] |
| carbon | mechanism | price_driven | - | [ASSUMPTION] |
| carbon | carbon_price_cny_per_t | 150.0 | CNY/tCO2 | [SUBSTITUTE] |
| carbon | exogenous_cap_reduction | 0.03 | - | [ASSUMPTION] |
| carbon | budget_reduction (legacy) | 0.03 | - | [ASSUMPTION] |
| carbon | cef_method | carbon emission flow (proportional sharing, receiving-end measured flows) | - | [LIU-ABS]/[C-OPF] |
| ac_feedback | max_iterations | 10 | - | [ASSUMPTION] |
| ac_feedback | violation_tolerance | 0.0 | - | [ASSUMPTION] |
| objective | weights | [1.0, 1e-06, 2e-06, 0.0] | - | [ASSUMPTION] |
| objective | loss_allowance | 3% of hourly load at slack bus | MW | [SUBSTITUTE] |
| ac_feedback | feedback weights | load cap : renewable curtailment = 1 : 50 | - | [ASSUMPTION] |
| ac_feedback | final strict check | loading <= 1.00, V in [0.94,1.06] (zero tolerance) | - | [ASSUMPTION] |
| storage | terminal SOC | end-of-day SOC >= initial SOC (0.50) | - | [ASSUMPTION] |
| model | emergency task-gap penalty | 50.0 | MWh-equiv/MWh | [ASSUMPTION] |
| experiment | modes | ['M0_benchmark', 'M1_fixed_task', 'M2_no_carbon', 'M3_no_ac_fb', 'M4_linked'] | - | [ASSUMPTION] |
| experiment | mode specs | {'M0_benchmark': {'kind': 'benchmark', 'label': 'M0_benchmark', 'description': 'pure co... | - | [ASSUMPTION] |
| experiment | heat_enabled | False | - | [ASSUMPTION] |
| experiment | risk_aware | {'label': 'WGAN-guided risk-aware reserve', 'reserve_alpha': 0.1, 'reserve_epsilon': 0.... | - | [ASSUMPTION] |
| experiment | package_version | v70_lcc_v4 | - | [ASSUMPTION] |
| benchmark | fixed-load policy | origin site, flattened over [arrival, deadline], no migration, no storage dispatch | - | [SUBSTITUTE] |
| benchmark | AC security | same renewable input, grid limits, final AC audit and fallback as linked arms; grid-sid... | - | [ASSUMPTION] |
| benchmark | task completion | served batch energy / planned batch energy | MWh | [ASSUMPTION] |
| benchmark | storage initial/final SOC | [0.5, 0.5] | fraction | [ASSUMPTION] |
| emissions | method | sum(emission_factor * final executed AC generation) * dt; external purchase = 0 | tCO2 | [ASSUMPTION] |
| green | matching rate | green attributable data-centre energy / data-centre energy; proportional green attribut... | fraction | [ASSUMPTION] |
| analysis | load rebound | positive executed-vs-plan batch deviation after a cumulative compute deficit, capped by... | MWh | [ASSUMPTION] |

`[IEEE14]` MATPOWER case14 data, `[SUBSTITUTE]` open-data substitute (no public value available in the cited source), `[ASSUMPTION]` modelling assumption. The registry is the single source of truth for input provenance in the paper.
