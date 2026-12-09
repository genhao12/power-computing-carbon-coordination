# Table 3  IEEE 14 vs IEEE 39: scale, AC-feedback rounds, solve time and core metrics (M1/M3/M4)

| Case | Mode | Buses | Branches | Generators | Sites | Tasks | Daily load MWh | Renewable MWh | AC-feedback rounds | MILP s | Runtime s | Curtailment MWh | Emissions t | Completion % | SLA | AC-insecure |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| IEEE14-base | M1 Fixed-task | 14 | 20 | 5 | 3 | 30 | 5854 | 2892 | 52 | 2.6 | 25.3 | 27.8 | 1215 | 100.00 | met | 0 |
| IEEE14-base | M3 No-AC-feedback | 14 | 20 | 5 | 3 | 30 | 5854 | 2892 | 0 | 10.0 | 17.6 | 35.7 | 1152 | 95.56 | unmet | 0 |
| IEEE14-base | M4 Linked | 14 | 20 | 5 | 3 | 30 | 5854 | 2892 | 49 | 13.8 | 36.5 | 23.3 | 1126 | 100.00 | met | 0 |
| IEEE14-stress | M1 Fixed-task | 14 | 20 | 5 | 3 | 21 | 5854 | 2892 | 32 | 2.3 | 19.5 | 24.1 | 1068 | 100.00 | met | 0 |
| IEEE14-stress | M3 No-AC-feedback | 14 | 20 | 5 | 3 | 21 | 5854 | 2892 | 0 | 8.1 | 16.0 | 27.0 | 1077 | 99.06 | unmet | 0 |
| IEEE14-stress | M4 Linked | 14 | 20 | 5 | 3 | 21 | 5854 | 2892 | 34 | 89.8 | 105.0 | 25.6 | 1041 | 100.00 | met | 0 |
| IEEE39-base | M1 Fixed-task | 39 | 46 | 10 | 6 | 24 | 141534 | 34551 | 6 | 4.6 | 301.9 | 2.9 | 31998 | 100.00 | met | 0 |
| IEEE39-base | M3 No-AC-feedback | 39 | 46 | 10 | 6 | 24 | 141534 | 34551 | 0 | 22.1 | 105.3 | 41.9 | 33204 | 98.33 | unmet | 0 |
| IEEE39-base | M4 Linked | 39 | 46 | 10 | 6 | 24 | 141534 | 34551 | 6 | 17.1 | 189.2 | 4.9 | 31754 | 100.00 | met | 0 |
| IEEE39-stress | M1 Fixed-task | 39 | 46 | 10 | 6 | 24 | 141534 | 34551 | 134 | 16.8 | 1524.9 | 2403.6 | 36843 | 95.94 | unmet | 0 |
| IEEE39-stress | M3 No-AC-feedback | 39 | 46 | 10 | 6 | 24 | 141534 | 34551 | 0 | 26.3 | 610.9 | 13184.6 | 49032 | 74.20 | unmet | 0 |
| IEEE39-stress | M4 Linked | 39 | 46 | 10 | 6 | 24 | 141534 | 34551 | 132 | 58.3 | 2194.3 | 2550.7 | 36918 | 97.86 | unmet | 0 |

Note: scale and load from config_used.json / scenario_metadata.json; AC-feedback rounds and MILP time from runtime_metrics.json; M0/M2/M5 are reported in Tables 1-2.
