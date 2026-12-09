# Table 1  IEEE 14-bus base/congested day: M0-M4 metrics and ablation

| Case | Mode | Curtailment MWh | Curtailment rate % | Emissions t | Emissions vs M0 % | DC carbon t | Green matching % | Cost CNY | Cost vs M0 % | Completion % | SLA | Fallbacks | AC-insecure | Runtime s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| IEEE14-base | M0 Benchmark | 80.72 | 2.79 | 3251.1 | +0.00 | 477.7 | 33.71 | 154684 | +0.00 | 100.00 | met | 8 | 0 | 1.4 |
| IEEE14-base | M1 Fixed-task | 27.78 | 0.96 | 1215.2 | -62.62 | 142.6 | 40.81 | 218620 | +41.33 | 100.00 | met | 0 | 0 | 25.3 |
| IEEE14-base | M2 No-carbon | 2.97 | 0.10 | 3302.3 | +1.57 | 533.4 | 32.00 | 148498 | -4.00 | 100.00 | met | 0 | 0 | 9.2 |
| IEEE14-base | M3 No-AC-feedback | 35.74 | 1.24 | 1152.4 | -64.55 | 105.8 | 46.78 | 199652 | +29.07 | 95.56 | unmet | 24 | 0 | 17.6 |
| IEEE14-base | M4 Linked | 23.25 | 0.80 | 1126.3 | -65.36 | 107.5 | 46.04 | 201307 | +30.14 | 100.00 | met | 0 | 0 | 36.5 |
| IEEE14-stress | M0 Benchmark | 7.24 | 0.25 | 3060.2 | +0.00 | 304.9 | 38.52 | 133768 | +0.00 | 100.00 | met | 6 | 0 | 1.6 |
| IEEE14-stress | M1 Fixed-task | 24.11 | 0.83 | 1067.5 | -65.12 | 89.9 | 44.63 | 198286 | +48.23 | 100.00 | met | 0 | 0 | 19.5 |
| IEEE14-stress | M2 No-carbon | 3.12 | 0.11 | 3128.6 | +2.24 | 348.5 | 36.26 | 132649 | -0.84 | 100.00 | met | 0 | 0 | 29.2 |
| IEEE14-stress | M3 No-AC-feedback | 27.00 | 0.93 | 1077.4 | -64.79 | 87.1 | 44.24 | 181524 | +35.70 | 99.06 | unmet | 24 | 0 | 16.0 |
| IEEE14-stress | M4 Linked | 25.56 | 0.88 | 1041.5 | -65.97 | 88.0 | 44.09 | 182336 | +36.31 | 100.00 | met | 0 | 0 | 105.0 |

Note: M0 runtime is taken from benchmark/runtime_metrics.json; all Δ columns are relative to the same-case M0.
