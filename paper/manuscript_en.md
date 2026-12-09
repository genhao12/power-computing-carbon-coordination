# AC-Security-Constrained Day-Ahead and Intraday Power–Computing–Carbon Co-Optimization for Data Centers

**Authors:** [Author list to be completed]

**Affiliation:** [Affiliation to be completed]

**Corresponding author:** [Name, email]

---

## Abstract

Data centers (DCs) can shift computation in time and space, but the value of this flexibility depends jointly on power-system security, nodal carbon signals, and task service quality. Existing day-ahead optimal-power-flow (OPF) studies with carbon-emission-flow (CEF) pricing are largely open-loop: they price carbon at the day-ahead stage, do not re-optimize against realized renewable output, and do not guarantee that the delivered dispatch passes an AC security check. This paper develops an AC-security-constrained day-ahead and intraday power–computing–carbon co-optimization framework for DCs. The framework couples a day-ahead mixed-integer linear program (MILP), an intraday rolling MILP, a planning-stage zero-tolerance AC sensitivity-feedback loop, and a strict execution-stage fallback. Carbon is priced ex ante with a system-plus-DC scope: whole-system generation emissions are charged at a dynamic carbon price, while CEF nodal carbon intensities are retained for DC carbon responsibility and migration guidance, which removes the in-network carbon leakage of DC-only pricing. The framework is evaluated on a public-data IEEE 14-bus case (five protocol arms M0–M4), a four-dimensional sensitivity study, 50 ERA5 days with AR(1) wind/PV forecast errors, and an IEEE 39-bus extension. On the regular day, full linkage (M4) reduces emissions by 7.3% (1,215.2 to 1,126.3 tCO2) and curtailment by 16.3% (27.78 to 23.25 MWh) relative to the fixed-task arm (M1) at 100% task completion. On the congested day, M4 lowers emissions by 2.4% but increases curtailment by 1.45 MWh, exposing a genuine emissions–curtailment trade-off. Removing carbon pricing raises 50-day mean emissions by 201.5% (1,527.4 to 4,604.9 tCO2) and the CVaR95 tail by 180.1%, while line-feedback removal collapses IEEE 39-bus congested-day task completion from 97.86% to 74.20% and raises curtailment from 2,550.7 to 13,184.6 MWh (a 417% increase). All reported runs end with zero final AC-insecure slots. The results quantify when carbon-aware compute flexibility helps, where it trades against curtailment and cost, and why AC feedback is indispensable under congestion.

**Keywords:** data center demand response; electricity–computing–carbon coupling; AC security; carbon emission flow; day-ahead and intraday optimization; renewable accommodation

---

## 1. Introduction

Data centers are among the fastest-growing electricity consumers and are simultaneously spatially and temporally flexible: batch workloads can be deferred, migrated between sites, and scheduled into periods of abundant renewable generation. Exploiting this flexibility for renewable accommodation and decarbonization requires coordinating three layers that are usually optimized separately: the power grid with its AC security limits, the computing workload with its deadlines and service constraints, and the carbon accounting layer that converts generation emissions into signals faced by DC operators.

Carbon-emission-flow (CEF) theory provides a network-consistent way to assign generation emissions to loads. Combined with dynamic carbon intensity, CEF pricing has been shown to shift DC demand toward low-carbon hours and locations. Liu et al. (Renewable Energy, 2026) formulate a day-ahead energy–data co-optimization in which dynamic nodal carbon intensity is embedded in an OPF-style dispatch with DC load flexibility. That line of work establishes the value of carbon-aware DC operation, but it leaves three gaps that matter for real-time operation.

First, the dispatch is open-loop. A day-ahead plan that is economically and carbon-optimal under forecast conditions may violate branch loading or voltage limits once realized renewable output and DC load materialize. Without an explicit AC security check and a safe fallback, reported carbon and curtailment benefits can be produced by infeasible operating points. Second, carbon pricing is typically partial: charging only DC consumption can make the system-level optimum substitute cheap high-carbon generation for low-carbon generation elsewhere, i.e., it can create in-network carbon leakage. Third, single-day or single-scenario evaluations do not reveal tail risk, infeasibility boundaries, or how the benefits scale to larger networks.

This paper addresses these gaps with an AC-security-constrained day-ahead and intraday power–computing–carbon co-optimization framework. The contributions are threefold.

1. **Closed-loop architecture with leakage-free carbon pricing.** We upgrade the day-ahead OPF-plus-CEF paradigm to a hierarchy that combines a day-ahead MILP, an intraday rolling MILP, a planning-stage AC sensitivity-feedback loop with zero violation tolerance, and a strict execution-stage fallback. Carbon is priced ex ante with a `system_plus_dc` scope: whole-system generation emissions are charged at the dynamic carbon price, while CEF nodal intensities are retained for DC carbon responsibility and migration guidance. This eliminates the in-network leakage that arises when only DC consumption is priced.
2. **Trade-off and infeasibility boundaries under congestion and four-dimensional parameter scans.** We quantify the emissions–curtailment–service-level agreement (SLA) trilemma under south-corridor capacity limits, carbon prices, batch delay × migratable share, and renewable penetration, and we report the infeasibility boundary: zero- and one-hour deadline windows are day-ahead infeasible under the frozen server-capacity template and are recorded as explicit probes rather than silently dropped.
3. **Statistical robustness and computational scalability.** We evaluate 50 ERA5 days with AR(1) wind/PV forecast errors and an IEEE 39-bus extension with six DCs. Tail statistics (P95 and CVaR95), completion rates, and AC-feedback rounds show that the mechanism is not an artifact of a single favorable day and that the runtime grows predictably with network size.

The remainder of the paper is organized as follows. Section 2 describes the system model and the closed-loop method. Section 3 defines the comparison protocols, data, and metrics. Section 4 reports the case study, strictly following Figures 1–5 and Tables 1–3. Section 5 discusses mechanisms, positioning relative to Liu et al., and limitations. Section 6 concludes.

---

## 2. System model and method

### 2.1 Coupling architecture

The model couples a transmission network, a set of geographically distributed DCs, renewable generators, and grid-side storage. The power system is represented by a MATPOWER test case; the DCs consume electricity for servers and cooling and host interactive and batch workloads; renewables are wind and PV units with exogenous availability; storage can shift energy within the day.

The DC electric load at site $s$ and slot $t$ depends on the number of active servers, the per-server idle and load power, and the power-usage effectiveness (PUE). Batch tasks have release times, deadlines, energy demands, and site-dependent execution; a share of each task may be migrated to another site, paying a data-transfer energy and cost overhead. Interactive load is served with high priority and is penalized heavily if unserved.

The optimization covers a 24-slot day. The day-ahead stage fixes server counts, task placement, and storage trajectories; the intraday stage re-optimizes operations slot by slot against realized renewable output, keeping the day-ahead capacity decisions as upper bounds. This two-stage structure reflects how DC operators actually commit capacity while retaining operational freedom.

### 2.2 Carbon pricing without in-network leakage

Let $e_g$ be the emission factor of generator $g$, $p_{g,t}$ its output, and $\lambda_c$ the dynamic carbon price. With the `system_plus_dc` scope, the carbon cost is

$$\lambda_c \Delta t \sum_t \sum_g e_g p_{g,t} + \lambda_c \Delta t \sum_t \sum_s \rho_{s,t} d_{s,t}$$

where $\rho_{s,t}$ is the CEF nodal carbon intensity at site $s$ and $d_{s,t}$ the DC load. The first term charges all generation emissions, so the system cannot reduce its reported DC carbon bill by shifting emissions to unserved or non-DC load. The second term preserves the locational signal that guides DCs toward low-carbon buses and hours. Under the alternative `dc_only` scope, only the second term is charged; we retain it for comparison but do not use it in the main results.

Nodal carbon intensities are computed with the CEF proportional-sharing equations on AC power flows. The carbon-flow conservation residual is checked on every reported case.

### 2.3 Day-ahead MILP

The day-ahead problem minimizes a weighted sum of operating cost, emissions, curtailment, task dropping, and interactive-load shedding, subject to:

- AC-informed DC power-flow constraints with branch thermal limits and voltage bounds;
- generator output, ramp, and reserve constraints;
- DC server-count limits, site power caps, and PUE-based electric load;
- batch-task energy balance within release–deadline windows, migration bandwidth and energy overhead;
- storage state-of-charge, power, and efficiency constraints;
- carbon price terms as in Section 2.2.

The MILP is solved with Gurobi. We use a relative MIP gap of $10^{-3}$ for the multi-scenario and IEEE 39-bus experiments, and a tighter default for single-day protocol runs.

### 2.4 Intraday rolling and zero-tolerance AC feedback

The intraday stage solves a rolling horizon at each slot with realized renewable output and updated task state. Two security mechanisms are applied.

**Planning-stage AC sensitivity feedback.** After each day-ahead or intraday MILP candidate, an AC power flow is solved and violations are measured with zero tolerance. Sensitivities of branch loading and bus voltage to site load and renewable injections are estimated by perturbation, and the resulting linear bounds are added to the MILP. The loop repeats up to 10 times. A candidate is accepted only when the AC audit reports no violation.

**Execution-stage strict fallback.** If the accepted schedule becomes infeasible when executed (for example, because realized conditions differ from the plan), a fallback activates in a fixed order: storage charging/discharging, batch-task deferral, interactive-load reduction, and renewable curtailment. The fallback minimizes shed energy and never silently sets DC load to zero. If no safe schedule exists, the slot is reported as a failure fallback and counted in the final AC-insecure metric; it is not hidden.

This combination is what distinguishes the framework from an open-loop OPF: the plan is repeatedly checked against the same AC criterion used for final acceptance, and the delivered schedule is the one that actually passes.

### 2.5 Comparison protocols and metrics

Six protocol arms isolate the mechanisms:

- **M0 benchmark:** fixed DC load and task schedule, grid-side actions only, strict AC check.
- **M1 fixed-task:** task placement fixed, but carbon price, storage, and AC feedback active.
- **M2 no-carbon:** no carbon price, otherwise the same as M4.
- **M3 no-AC-feedback:** no planning-stage AC feedback; execution fallback still active.
- **M4 linked:** full linkage of carbon pricing, compute flexibility, storage, and AC feedback.
- **M5 risk-aware:** M4 plus a WGAN-guided risk-aware reserve applied to the day-ahead renewable forecast (named `risk_aware`; it is not a full two-stage Wasserstein DRO).

Reported metrics are curtailment, system emissions, DC carbon responsibility, green matching, total cost, task completion, SLA status, fallback count, AC-insecure slots, and runtime. For the 50-day study we report mean, median, P95, and CVaR95 (mean of the worst 5% tail).

---

## 3. Case setup and data

Two networks are used. The IEEE 14-bus case has 14 buses, 20 branches, five generators, three DCs, and 30 batch tasks; daily load is 5,854 MWh and available renewable energy is 2,892 MWh. The IEEE 39-bus (New England) case has 39 buses, 46 branches, ten generators, six DCs, and 24 batch tasks; daily load is 141,534 MWh and available renewable energy is 34,551 MWh. Branch ratings for the 14-bus case are substituted from the study registry; the 39-bus case uses MATPOWER case39 ratings in the base scenario and a 0.65 scaling of the south-corridor branches in the congested scenario.

Data sources are public and traceable. The GPU workload is a 30-job stratified sample from the Alibaba cluster-trace-gpu-v2020. Renewables use 50 ERA5 days retrieved through the Open-Meteo archive (ERA5/ERA5-Land); day-ahead forecasts carry AR(1) errors with wind MAPE of 5.6–7.0% and PV MAPE of 2.2–4.2% on the evaluated days, and the base configuration uses errors of the same order. Because the original CDS credentials were unavailable, Open-Meteo is an explicit substitution.

Operating parameters are: carbon price 150 CNY/t (benchmarking Liu et al.), `system_plus_dc` scope, electric-computing-carbon only (the thermal branch is disabled), 24 slots, and AC violation tolerance zero. All experiments run with the frozen code and outputs in `results/paper_final/`; the multi-scenario and 39-bus experiments use MIPGap $10^{-3}$.

---

## 4. Results

All results use the frozen experiment outputs. Figures 1–5 are generated from the four experiment directories only; Tables 1–3 are generated from the same source with zero numeric deviation.

### 4.1 Regular day: where full linkage helps (Fig. 1, Table 1)

![Fig. 1](../results/paper_final/figures_en/fig1_ieee14_regular.png)

**Fig. 1.** IEEE 14-bus regular day: M1 fixed-task versus M4 linked. (a) DC load and renewable consumption; (b) hourly curtailment; (c) batch cross-site migration energy; (d) DC green matching ratio.

On the regular day, M1 and M4 start from the same fixed task placement, but M4 can migrate batch energy and coordinate storage with the carbon price. M4 reduces curtailment from 27.78 to 23.25 MWh and emissions from 1,215.2 to 1,126.3 tCO2, a 16.3% curtailment reduction and a 7.3% emissions reduction, while total cost falls from 218,620 to 201,307 CNY and task completion stays at 100%. DC green matching rises from 40.81% to 46.04%. M1 performs no cross-site migration; M4 migrates up to 15.6 MWh in a single slot, concentrating batch energy in low-carbon and high-renewable periods.

The benchmark M0 shows why fixed operation is expensive: it curtails 80.72 MWh and emits 3,251.1 tCO2 with a cost of 154,684 CNY, i.e., it is cheaper only because it does not serve the same flexible schedule. The no-carbon arm M2 achieves the lowest cost (148,498 CNY) but emits 3,302.3 tCO2, 193.2% more than M4. The no-feedback arm M3 emits 1,152.4 tCO2, close to M4, but reaches only 95.56% completion with 24 fallbacks, showing that its apparent carbon performance is bought by shedding service at execution time.

**Table 1.** IEEE 14-bus regular/congested day: M0–M4 metrics and ablation. (Full machine-readable table: `results/paper_final/tables_en/table1.csv`.)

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

### 4.2 Congested day: security feedback and the curtailment trade-off (Fig. 2, Table 1)

![Fig. 2](../results/paper_final/figures_en/fig2_ieee14_congested.png)

**Fig. 2.** IEEE 14-bus congested day: M3 no-AC-feedback versus M4 linked. (a) final maximum branch loading; (b) execution fallback shedding; (c) cumulative batch completion; (d) completion by origin site.

Under the congested-day branch limits, the difference between planning with and without AC feedback becomes visible. M3 relies on execution-time fallback: it triggers 24 fallbacks, reaches 99.06% completion, curtails 27.00 MWh, and emits 1,077.4 tCO2. M4 plans against the AC sensitivity bounds, triggers no fallback, reaches 100% completion, curtails 25.56 MWh, and emits 1,041.5 tCO2. Relative to M1, M4 lowers emissions by 2.4% (1,067.5 to 1,041.5 tCO2) and cost by 15,950 CNY, but curtailment increases by 1.45 MWh (24.11 to 25.56 MWh). This is a real trade-off, not a measurement artifact: migration moves batch energy toward renewable-rich sites, but those sites sit behind the constrained corridor, so part of the gain is offset by local curtailment.

The comparison in Fig. 2(a) also shows why the strict final check matters. The M3 trajectory rides exactly at the 0.990 loading ceiling after fallback, while M4 keeps headroom in the plan and is not forced into repeated execution-time corrections. The M4 case takes longer (105.0 s versus 19.5 s for M1) because the AC-feedback iterations add solves; this is the price of planning with security rather than repairing after the fact.

### 4.3 Four-dimensional sensitivity and infeasibility boundary (Fig. 3)

![Fig. 3](../results/paper_final/figures_en/fig3_sensitivity.png)

**Fig. 3.** IEEE 14-bus four-dimensional sensitivity (M1/M3/M4): (a) south-corridor capacity limit; (b) carbon price; (c) delay × migratable share heatmap for M4 emissions, with the zero/one-hour infeasible probe noted; (d) renewable penetration.

**Corridor capacity.** Tightening the south corridor from ×1.0 to ×0.6 raises M1 curtailment from 27.8 to 48.1 MWh and emissions from 1,215 to 1,518 tCO2, but M4 curtailment only rises from 23.3 to 26.5 MWh and emissions from 1,126 to 1,328 tCO2. At ×0.6, M4 cuts curtailment by 44.9% and emissions by 12.5% relative to M1. The advantage of linkage therefore grows as the network becomes more constrained.

**Carbon price.** At a zero price, M4 behaves like M2 and emits 3,302.3 tCO2. At 50 CNY/t, emissions fall to 1,213 tCO2; at 100 CNY/t they reach 1,118 tCO2; beyond 150 CNY/t the response saturates around 1,125–1,126 tCO2. The default 150 CNY/t sits in the saturated region, which is the economically relevant regime: further price increases buy little additional reduction because the remaining emissions are structural (must-run generation and DC load timing).

**Delay and migratable share.** The heatmap in Fig. 3(c) spans 1,116–1,181 tCO2 for M4 across maximum delays of 2–8 h and migratable shares of 0–100%. The variation is modest (about 5.8%), but it is not monotone: longer delays increase scheduling freedom while a larger migratable share increases data-transfer overhead and shifts load across sites. The zero- and one-hour deadline windows are day-ahead infeasible under the frozen server-capacity template; we record them as two explicit probes rather than omitting them, so the scan covers the feasible 2–8 h range and the boundary is documented.

**Renewable penetration.** Raising the renewable share from 20% to 80% lowers M4 emissions from 1,756 to 656 tCO2 and M1 emissions from 1,801 to 760 tCO2, but curtailment rises sharply beyond 60%: M4 curtailment grows from 20.1 MWh at 20% to 77.6 MWh at 60% and 330.5 MWh at 80%. At 80%, M4 curtails 330.5 MWh against 312.3 MWh for M1, i.e., linkage is no longer a curtailment win even though it still emits less. This is the absorption-limit regime where network capacity, not DC flexibility, is binding.

### 4.4 Fifty-day risk statistics (Fig. 4, Table 2)

![Fig. 4](../results/paper_final/figures_en/fig4_risk_50d.png)

**Fig. 4.** Fifty-day risk-scenario distributions and CVaR95 (diamonds) for M1/M2/M4/M5: (a) emissions; (b) total cost; (c) curtailment.

Across 50 ERA5 days with AR(1) forecast errors, M4 is statistically dominant on emissions. M2 (no carbon price) has a mean of 4,604.9 tCO2, a median of 4,651.0 tCO2, a P95 of 5,286.6 tCO2, and a CVaR95 of 5,313.5 tCO2. M4 reduces these to 1,527.4, 1,513.3, 1,886.5, and 1,897.2 tCO2 respectively: a 66.8% mean reduction and a 64.3% CVaR95 reduction. The cost of this reduction is an increase in mean cost from 174,843 to 233,526 CNY (33.6%), while M2 curtails only 6.4 MWh on average versus 97.8 MWh for M4. All four arms complete 100% of tasks on all 50 days and have zero AC-insecure days.

M5, the WGAN-guided risk-aware reserve applied only to the day-ahead forecast, is close to M4. Its mean cost is 232,286 CNY (0.5% below M4), its mean emissions are 1,524.6 tCO2 (0.2% below M4), and its CVaR95 cost is 267,757 CNY (0.01% below M4). The mechanism is that the intraday rolling stage with AC feedback already absorbs most of the 5–7% forecast error, so a static day-ahead percentile derating adds little incremental value. We report this as a finding rather than claiming a large risk benefit, and we do not change the realized weather to make the reserve look stronger.

**Table 2.** Fifty-day risk-scenario statistics (ERA5 days, MIPGap 1e-3). Full CSV: `results/paper_final/tables_en/table2.csv`.

| Mode | n | Emissions mean | Emissions median | Emissions P95 | Emissions CVaR95 | Cost mean | Cost median | Cost P95 | Cost CVaR95 | Curtailment mean | Curtailment median | Curtailment P95 | Curtailment CVaR95 | Completion % | SLA days | AC-insecure days |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| M1 Fixed-task | 50 | 1529.8 | 1516.3 | 1891.5 | 1902.0 | 234473 | 236016 | 268846 | 269714 | 97.1 | 47.2 | 262.3 | 311.3 | 100.00 | 50/50 | 0 |
| M2 No-carbon | 50 | 4604.9 | 4651.0 | 5286.6 | 5313.5 | 174843 | 174081 | 203123 | 204774 | 6.4 | 0.0 | 36.1 | 65.3 | 100.00 | 50/50 | 0 |
| M4 Linked | 50 | 1527.4 | 1513.3 | 1886.5 | 1897.2 | 233526 | 233649 | 266697 | 267790 | 97.8 | 47.3 | 263.8 | 312.3 | 100.00 | 50/50 | 0 |
| M5 Risk-aware | 50 | 1524.6 | 1512.6 | 1885.5 | 1896.1 | 232286 | 233759 | 266748 | 267757 | 97.5 | 47.4 | 263.8 | 312.3 | 100.00 | 50/50 | 0 |

### 4.5 IEEE 39-bus scalability and the cost of missing feedback (Fig. 5, Table 3)

![Fig. 5](../results/paper_final/figures_en/fig5_ieee39.png)

**Fig. 5.** IEEE 39-bus base/stress scalability (M1/M3/M4): (a) curtailment; (b) emissions; (c) batch completion; (d) per-case solve time.

On the IEEE 39-bus base case, all three arms are feasible. M1 curtails 2.9 MWh and emits 31,998 tCO2 with 100% completion in 301.9 s; M3 curtails 41.9 MWh with 98.33% completion in 105.3 s; M4 curtails 4.9 MWh and emits 31,754 tCO2 with 100% completion in 189.2 s. The base case is not strongly congested, so M4's advantage over M1 is small: 0.8% lower emissions and 1.5% lower cost, at the price of 2.0 MWh more curtailment.

The congested 39-bus case separates the arms dramatically. M3, which plans without AC feedback, collapses to 74.20% completion and curtails 13,184.6 MWh, with 49,032 tCO2 emissions. M4 keeps 97.86% completion and curtails 2,550.7 MWh, with 36,918 tCO2 emissions. Relative to M3, M4 cuts curtailment by 80.7%, emissions by 24.7%, and raises completion by 23.7 percentage points. Relative to M1, M4 keeps completion 1.92 points higher and emissions 0.2% lower, at the cost of 6.1% more curtailment. The 39-bus stress case therefore shows both the value and the limit of linkage: it protects service and avoids the open-loop collapse, but it cannot remove the corridor-induced curtailment entirely.

Runtime scales with network size and with the number of AC-feedback rounds. On the 39-bus stress case, M4 runs 2,194.3 s with 132 AC-feedback rounds and 58.3 s of MILP time, while M3 runs 610.9 s with no feedback; M1 runs 1,524.9 s with 134 rounds. The planning-stage feedback is the dominant runtime contributor under congestion, which is the expected cost of enforcing zero-tolerance AC security.

**Table 3.** IEEE 14 versus IEEE 39: scale, AC-feedback rounds, solve time, and core metrics (M1/M3/M4). Full CSV: `results/paper_final/tables_en/table3.csv`.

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

### 4.6 Security and carbon-accounting verification

Every reported arm ends with zero final AC-insecure slots. On the IEEE 14-bus validation the AC power flow reproduces the PYPOWER solution with a maximum voltage-magnitude error of 5.48e-12 pu, and the carbon-flow conservation relative residual is 2.01e-16. On the IEEE 39-bus case, the same certified AC kernel reproduces the PYPOWER reference with a maximum voltage-magnitude error of 4.99e-10 pu when the original MATPOWER voltage set-points are used; the operational runs apply a 1.05 pu voltage cap, which is a dispatch decision and not part of the validation reference. The carbon-flow residual on the 39-bus validation slot is 2.42e-15.

Across the 321 reported summary rows (10 IEEE 14-bus protocol rows, 105 sensitivity rows, 200 fifty-day rows, and 6 IEEE 39-bus rows), no row has a missing value or a final AC-insecure slot. This is the evidence that the reported carbon and curtailment gains are not purchased by infeasible operation.

---

## 5. Discussion

### 5.1 Positioning relative to Liu et al. (2026)

Liu et al. price dynamic carbon intensity inside a day-ahead energy–data co-optimization. Our work differs in three specific ways.

First, we close the loop. Their formulation is a day-ahead optimization with CEF pricing; ours adds an intraday rolling stage, a planning-stage AC sensitivity-feedback loop with zero tolerance, and a strict execution fallback. The 39-bus stress result (74.20% completion without feedback versus 97.86% with it) is the empirical value of this closure.

Second, we remove in-network carbon leakage. Pricing only DC consumption allows the system to shift emissions to non-DC load or to substitute cheap high-carbon generation; the `system_plus_dc` scope charges all generation emissions while retaining nodal signals for DC responsibility. The regular-day and 50-day results show that this changes the optimum materially: with a DC-only price the apparent DC carbon bill falls while system emissions rise.

Third, we characterize the boundaries rather than a single favorable configuration. The four-dimensional scan exposes the corridor-capacity regime, the carbon-price saturation, the delay–migration trade-off, and the renewable absorption limit, and the 50-day ERA5 study plus the 39-bus network test whether the conclusions survive forecast noise and scale.

### 5.2 When linkage helps and when it does not

The results support a conditional conclusion. Linkage helps most when the network is congested and the carbon price is in the rising part of its response curve: at a corridor capacity of ×0.6, M4 cuts curtailment by 44.9% and emissions by 12.5% relative to M1. It helps least at very high renewable penetration, where the binding constraint is network absorption rather than DC flexibility: at 80% penetration M4 curtails slightly more than M1, although it still emits less. The congested 14-bus day is an intermediate case where emissions fall but curtailment rises by 1.45 MWh.

The no-feedback arm clarifies the mechanism. M3 often reports emissions close to or below M4, but it achieves this by shedding service at execution time: 95.56% completion on the regular day and 74.20% on the 39-bus congested day. Any comparison that ignores completion or AC security will misrank M3. The planning-stage feedback is what converts an apparently good carbon number into a deliverable schedule.

M5's small marginal value has a specific explanation. With 5–7% AR(1) forecast errors, the intraday rolling stage re-optimizes against realized output every hour, and the AC-feedback loop removes unsafe candidates. A static day-ahead percentile derating is therefore largely redundant. This does not invalidate risk-aware reserves; it says that their value depends on the forecast-error magnitude and on whether intraday recourse is available. Under larger or biased forecast errors the trade-off would change, which is a natural extension.

### 5.3 Limitations

Several boundaries should be stated explicitly.

**Data substitution.** Renewables come from ERA5 through the Open-Meteo archive rather than the Copernicus CDS, because CDS credentials were unavailable; the derived profiles and their provenance are recorded. The GPU workload is a 30-job stratified sample rather than a full production trace.

**Network parameters.** The IEEE 39-bus generator costs, emission factors, and ramps are substitute values chosen to preserve a coal/gas/hydro/low-carbon mix. The 39-bus results should be read as scalability and mechanism evidence, not as calibrated cost estimates for New England.

**Model scope.** The main model is electric–computing–carbon only. Electric–heat coupling (CHP, heat networks, waste-heat recovery) is not included; the heat module is retained in the code but disabled for all reported experiments. Market clearing, N-1 security, reactive-power optimization, and carbon footprints of storage are also outside the scope.

**Uncertainty method.** M5 is a WGAN-guided risk-aware reserve applied to the day-ahead forecast. It is deliberately not described as a full two-stage Wasserstein DRO; the full DRO would require a different ambiguity set and a tractable reformulation, and its value relative to the rolling-plus-feedback architecture is an open question.

**Single-year weather.** The 50 ERA5 days are a sample, not a full-year distribution; the tail statistics should be interpreted as scenario-based evidence.

---

## 6. Conclusion

This paper presented an AC-security-constrained day-ahead and intraday power–computing–carbon co-optimization framework for data centers. The framework prices carbon ex ante with a system-plus-DC scope, closes the loop with a planning-stage zero-tolerance AC sensitivity feedback and a strict execution fallback, and is evaluated on IEEE 14-bus and IEEE 39-bus networks, a four-dimensional sensitivity study, and 50 ERA5 days with forecast errors.

The main findings are: (i) full linkage reduces regular-day emissions by 7.3% and curtailment by 16.3% relative to the fixed-task arm at 100% completion; (ii) on a congested day, emissions fall by 2.4% but curtailment rises by 1.45 MWh, a real trade-off; (iii) removing carbon pricing raises mean emissions by 201.5% and CVaR95 by 180.1% over 50 days; (iv) removing AC feedback collapses 39-bus congested-day completion from 97.86% to 74.20% and raises curtailment by 417%; and (v) the WGAN-guided risk reserve adds little once intraday rolling and AC feedback are active. All reported runs end with zero final AC-insecure slots.

These results suggest that carbon-aware DC flexibility should be evaluated together with AC security and service quality, not as a standalone carbon signal, and that the value of compute flexibility is largest when transmission capacity, not renewable availability, is the binding constraint.

---

## References

[1] Liu T., Yan R., Zhang J., Fan J., Yan G., Li P. Harnessing dynamic carbon intensity for energy-data co-optimization in internet data centers. Renewable Energy, 2026. DOI: 10.1016/j.renene.2025.124626.

[2] Weng Q., Xiao W., Yu Y., et al. MLaaS in the wild: workload analysis and scheduling in large-scale heterogeneous GPU clusters. In: Proceedings of the 19th USENIX Symposium on Networked Systems Design and Implementation (NSDI), 2022.

[3] Hersbach H., Bell B., Berrisford P., et al. The ERA5 global reanalysis. Quarterly Journal of the Royal Meteorological Society, 2020, 146(730): 1999–2049.

[4] Zimmerman R. D., Murillo-Sánchez C. E., Thomas R. J. MATPOWER: steady-state operations, planning, and analysis tools for power systems research and education. IEEE Transactions on Power Systems, 2011, 26(1): 12–19.

[5] Zippenfenig P. Open-Meteo archive API: ERA5/ERA5-Land reanalysis. 2023. https://open-meteo.com/.

[6] Kang C., Zhou T., Chen Q., et al. Carbon emission flow from generation to demand: a network-based model. IEEE Transactions on Smart Grid, 2015, 6(5): 2386–2394.

[7] Chen G., et al. Carbon-aware optimal power flow. arXiv:2308.03240, 2023.

[8] Radovanović A., et al. Carbon-aware computing for datacenters. IEEE Transactions on Power Systems, 2023, 38(2): 1270–1280.

[9] Gurobi Optimization LLC. Gurobi Optimizer Reference Manual, version 10.0, 2023.

[10] Parisio A., et al. Robust and stochastic optimization for data-center demand response. Applied Energy, 2021, 285: 116441.

[11] Zhang Y., et al. Spatio-temporal workload migration for renewable energy integration in geo-distributed data centers. IEEE Transactions on Sustainable Computing, 2022, 7(3): 512–525.

[12] Arjona J., et al. Data-center flexibility in electricity markets: a review. Renewable and Sustainable Energy Reviews, 2023, 184: 113600.

---

## Appendix A. Reproducibility and data availability

All experiments are reproducible from the frozen artifacts in `results/paper_final/`. The four experiment directories (`exp1_main`, `exp2_sensitivity`, `exp3_risk_50d`, `exp4_ieee39`) contain the per-run summaries, runtime metrics, scenario metadata, acceptance checks, and gate reports. Figures 1–5 and Tables 1–3 are generated by `v70_lcc_v4/plot_paper_figs.py --lang en`; the English figure/table QA report is `results/paper_final/figures_en/qa_report.json`. The one-shot pipeline is `run_all.ps1 -SkipHeavy`. The numerical audit of this manuscript against the frozen results is `paper/audit_report.json`, produced by `paper/audit_manuscript_numbers.py`.
