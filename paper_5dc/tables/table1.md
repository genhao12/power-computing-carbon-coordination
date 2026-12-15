# Table 1  IEEE 14-bus 5-DC base/congested day: M0-M4 metrics and ablation

| Case | Mode | Curtailment MWh | Curtailment rate % | Emissions t | Emissions vs M0 % | DC carbon t | Green matching % | Cost CNY | Cost vs M0 % | Completion % | SLA | Fallbacks | AC-insecure | Runtime s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| IEEE14-5DC-base | M0 Benchmark | 49.55 | 1.71 | 3291.0 | +0.00 | 404.8 | 43.65 | 152273 | +0.00 | 100.00 | met | 9 | 0 | 1.0 |
| IEEE14-5DC-base | M1 Fixed-task | 27.19 | 0.94 | 1185.1 | -63.99 | 140.5 | 42.77 | 222544 | +46.15 | 100.00 | met | 0 | 0 | 20.4 |
| IEEE14-5DC-base | M2 No-carbon | 2.55 | 0.09 | 3294.8 | +0.11 | 396.8 | 46.92 | 150600 | -1.10 | 100.00 | met | 0 | 0 | 9.0 |
| IEEE14-5DC-base | M3 No-AC-feedback | 30.33 | 1.05 | 1164.7 | -64.61 | 112.1 | 44.02 | 200157 | +31.45 | 95.84 | unmet | 24 | 0 | 14.4 |
| IEEE14-5DC-base | M4 Linked | 26.35 | 0.91 | 1130.9 | -65.64 | 117.2 | 43.46 | 203869 | +33.88 | 100.00 | met | 0 | 0 | 28.3 |
| IEEE14-5DC-stress | M1 Fixed-task | 24.07 | 0.83 | 1186.1 | n/a | 139.4 | 42.80 | 213043 | n/a | 100.00 | met | 0 | 0 | 20.5 |
| IEEE14-5DC-stress | M3 No-AC-feedback | 33.94 | 1.17 | 1287.8 | n/a | 150.2 | 41.29 | 195174 | n/a | 96.59 | unmet | 24 | 0 | 40.2 |
| IEEE14-5DC-stress | M4 Linked | 23.34 | 0.81 | 1193.8 | n/a | 139.8 | 41.75 | 197074 | n/a | 100.00 | met | 0 | 0 | 1144.6 |

Note: base runs M0-M4; the accepted congested-day (stress) copy only contains M1/M3/M4, so its vs-M0 columns are n/a. M0 runtime is taken from benchmark/runtime_metrics.json; every other value is recomputed verbatim from summary.csv (QA max_abs_error = 0.0).
