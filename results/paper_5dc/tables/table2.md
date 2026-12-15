# Table 2  5-DC 50-day risk-scenario statistics (ERA5 days, MIPGap=1e-3)

| Mode | n | Emissions mean | Emissions median | Emissions P95 | Emissions CVaR95 | Cost mean | Cost median | Cost P95 | Cost CVaR95 | Curtailment mean | Curtailment median | Curtailment P95 | Curtailment CVaR95 | Completion % | SLA days | AC-insecure days |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| M1 Fixed-task | 50 | 1532.4 | 1520.4 | 1892.5 | 1903.2 | 235267 | 236707 | 269914 | 270803 | 98.5 | 48.1 | 262.5 | 311.6 | 100.00 | 50/50 | 0 |
| M2 No-carbon | 50 | 4611.9 | 4657.8 | 5289.4 | 5315.7 | 175545 | 175159 | 204135 | 205850 | 6.4 | 0.0 | 36.1 | 65.3 | 100.00 | 50/50 | 0 |
| M4 Linked | 50 | 1530.6 | 1516.2 | 1890.2 | 1899.6 | 234820 | 235047 | 268445 | 269130 | 98.3 | 47.5 | 268.6 | 315.0 | 100.00 | 50/50 | 0 |
| M5 Risk-aware | 50 | 1528.6 | 1516.4 | 1889.3 | 1899.7 | 233715 | 235201 | 267915 | 268934 | 97.7 | 47.4 | 264.6 | 312.9 | 100.00 | 50/50 | 0 |

Note: statistics over the 50 frozen ERA5 days of exp3_5dc_risk_50d (M1/M2/M4/M5, MIPGap=1e-3). CVaR95 is the mean of the worst 5% order-statistic tail; every value is recomputed from summary.csv and cross-checked against risk_stats.json (QA max_abs_error = 0.0).
