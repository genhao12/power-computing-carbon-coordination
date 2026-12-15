# Table 3  IEEE 14 5-DC vs IEEE 39 6-DC: scale, AC-feedback rounds, solve time and core metrics (M1/M3/M4)

| Case | Mode | Buses | Branches | Generators | Sites | DC layout | Tasks | Daily load MWh | Renewable MWh | AC-feedback rounds | MILP s | Runtime s | Curtailment MWh | Emissions t | Completion % | SLA | AC-insecure |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| IEEE14-5DC-base | M1 Fixed-task | 14 | 20 | 5 | 5 | DC-NW/DC-N/DC-C/DC-S/DC-E | 30 | 5854 | 2892 | 35 | 2.4 | 20.4 | 27.2 | 1185 | 100.00 | met | 0 |
| IEEE14-5DC-base | M3 No-AC-feedback | 14 | 20 | 5 | 5 | DC-NW/DC-N/DC-C/DC-S/DC-E | 30 | 5854 | 2892 | 0 | 8.4 | 14.4 | 30.3 | 1165 | 95.84 | unmet | 0 |
| IEEE14-5DC-base | M4 Linked | 14 | 20 | 5 | 5 | DC-NW/DC-N/DC-C/DC-S/DC-E | 30 | 5854 | 2892 | 33 | 13.1 | 28.3 | 26.3 | 1131 | 100.00 | met | 0 |
| IEEE14-5DC-stress | M1 Fixed-task | 14 | 20 | 5 | 5 | DC-NW/DC-N/DC-C/DC-S/DC-E | 30 | 5854 | 2892 | 35 | 2.4 | 20.5 | 24.1 | 1186 | 100.00 | met | 0 |
| IEEE14-5DC-stress | M3 No-AC-feedback | 14 | 20 | 5 | 5 | DC-NW/DC-N/DC-C/DC-S/DC-E | 30 | 5854 | 2892 | 0 | 33.6 | 40.2 | 33.9 | 1288 | 96.59 | unmet | 0 |
| IEEE14-5DC-stress | M4 Linked | 14 | 20 | 5 | 5 | DC-NW/DC-N/DC-C/DC-S/DC-E | 30 | 5854 | 2892 | 52 | 1125.7 | 1144.6 | 23.3 | 1194 | 100.00 | met | 0 |
| IEEE39-6DC-base | M1 Fixed-task | 39 | 46 | 10 | 6 | DC-1/DC-2/DC-3/DC-4/DC-5/DC-6 | 24 | 141534 | 34551 | 6 | 4.6 | 301.9 | 2.9 | 31998 | 100.00 | met | 0 |
| IEEE39-6DC-base | M3 No-AC-feedback | 39 | 46 | 10 | 6 | DC-1/DC-2/DC-3/DC-4/DC-5/DC-6 | 24 | 141534 | 34551 | 0 | 22.1 | 105.3 | 41.9 | 33204 | 98.33 | unmet | 0 |
| IEEE39-6DC-base | M4 Linked | 39 | 46 | 10 | 6 | DC-1/DC-2/DC-3/DC-4/DC-5/DC-6 | 24 | 141534 | 34551 | 6 | 17.1 | 189.2 | 4.9 | 31754 | 100.00 | met | 0 |
| IEEE39-6DC-stress | M1 Fixed-task | 39 | 46 | 10 | 6 | DC-1/DC-2/DC-3/DC-4/DC-5/DC-6 | 24 | 141534 | 34551 | 134 | 16.8 | 1524.9 | 2403.6 | 36843 | 95.94 | unmet | 0 |
| IEEE39-6DC-stress | M3 No-AC-feedback | 39 | 46 | 10 | 6 | DC-1/DC-2/DC-3/DC-4/DC-5/DC-6 | 24 | 141534 | 34551 | 0 | 26.3 | 610.9 | 13184.6 | 49032 | 74.20 | unmet | 0 |
| IEEE39-6DC-stress | M4 Linked | 39 | 46 | 10 | 6 | DC-1/DC-2/DC-3/DC-4/DC-5/DC-6 | 24 | 141534 | 34551 | 132 | 58.3 | 2194.3 | 2550.7 | 36918 | 97.86 | unmet | 0 |

Note: scale, DC layout, load and renewables come from config_used.json / scenario_metadata.json; AC-feedback rounds and MILP time come from runtime_metrics.json; the remaining columns are recomputed verbatim from summary.csv (QA max_abs_error = 0.0).
