# Risk-Constrained Electricity–Computing–Heat–Carbon Co-Scheduling for Data Centers: A Public-Data IEEE 14-Bus Study

**Authors:** [Author 1]<sup>1</sup>, [Author 2]<sup>1</sup>, [Corresponding Author]<sup>1,*</sup>

**Affiliations:** 1. [Affiliation], [City], [Postal code], China

**Corresponding author:** [Name], [Email]

---

## Abstract

Data centers are spatially and temporally flexible, yet their dispatch is jointly constrained by nodal carbon intensity, system carbon budgets, and AC security. Existing studies often treat compute flexibility, nodal carbon signals, carbon budgets, and line feedback separately. This paper builds an integrated electricity–computing–carbon dispatch model on the IEEE 14-bus system, combining day-ahead/intraday rolling optimization, nodal carbon intensity and carbon responsibility, compute-load feedback, renewable accommodation, a system carbon budget, and AC line feedback in one entry point. A public-data case is constructed from 30 traceable jobs in the Alibaba cluster-trace-gpu-v2020, 50 ERA5 days, and the Liu Appendix-A A2 curves. Four strategies—fixed-task same-objective, flexible without feedback, full linkage, and full linkage without a carbon budget—are evaluated in five batches (410 primary runs).

Full linkage reduces the paired median curtailment by 87.11 MWh and emissions by 741.79 tCO₂ relative to the no-budget case across 50 days, winning on 50/50 days, at an average cost increase of about CNY 12.7 thousand. Without the carbon budget, the task completion rate drops to 82.13%. Line feedback substantially reduces curtailment and protects task completion in the A2, congestion, and deviation batches; on the 50 ERA5 days no line limit is binding, so feedback-on and feedback-off coincide. The fixed-task same-objective strategy is not automatically lower-carbon: its mean emissions are 2300.85 tCO₂ versus 2268.33 tCO₂ for full linkage. The flexibility–carbon boundary experiment shows that zero waiting is infeasible for all three budget levels, 1–2 h is feasible but often exceeds the cap at 3%/6% reduction, and 4 h exceeds the cap even without reduction. The four-lever coupling is therefore conditionally beneficial: gains in curtailment and emissions are paid for by cost, task service, and feasibility, and the carbon budget also changes AC fallback paths.

Tail risk is measured by CVaR: the emissions CVaR95 is 2770.22 tCO₂ for full linkage and 5350.20 tCO₂ without a carbon budget. WGAN-GP is used only as a stress-scenario generator, not as a full DRO optimizer. Heat recovery lowers curtailment (290.22 to 253.78 MWh) and cost in one A2 case but raises emissions (1567.09 to 1810.39 tCO₂); thermal storage of 0/12/24 MWh has little effect.

**Keywords:** electricity–computing–heat–carbon coupling; compute flexibility; nodal carbon intensity; carbon budget; CVaR; WGAN-GP; AC power flow; public data; IEEE 14-bus

---

## 1. Introduction

Data centers are growing rapidly and are increasingly viewed as flexible resources for renewable integration. Their workloads can be migrated across campuses or deferred within deadlines, while different buses have different renewable output, generation mix, and power-flow states. Dispatching compute load by a system-average carbon signal can move work from a low-carbon bus to a high-carbon bus; optimizing only local green matching can create congestion or curtailment. Compute flexibility, nodal carbon signals, system carbon budgets, and AC line feedback therefore need to be evaluated together.

Liu et al. [1] introduced dynamic carbon intensity into energy–data co-optimization for internet data centers and reported improvements in cost, curtailment, carbon responsibility, and wind–PV complementarity. Their work provides important mechanism-level evidence, but the data, parameters, and appendix curves are not fully open, so direct numerical replication is difficult. This paper does not claim to reproduce Liu's numbers. It reconstructs the coupled mechanism with public data and asks a more specific question: when the four levers are dispatched together, is the result actually better, and where are the boundaries?

The contributions are threefold. First, a traceable public-data case is built from the Alibaba cluster-trace-gpu-v2020, 50 ERA5 days, and the Liu Appendix-A A2 curves. Second, four strategies are placed under one rolling day-ahead/intraday entry point and the same final AC acceptance rule, avoiding comparisons with different security standards. Third, the paper reports curtailment, emissions, cost, task completion, carbon-budget status, and AC fallback counts, with 50-day paired statistics rather than favorable single-day results.

The answer is conditional. Full linkage lowers curtailment and emissions on most days, but costs more; the no-budget case is cheaper but serves fewer tasks; line feedback matters only when lines bind; fixed tasks are not automatically lower-carbon; and flexibility is not monotonically beneficial under a tight carbon budget.

---

## 2. Model and Methods

### 2.1 Framework

The system couples an IEEE 14-bus AC network, three data centers (DCs), and compute tasks. Each DC has servers, battery storage, and ice storage. Interactive load is served locally; batch jobs can migrate across sites and be deferred within deadlines. Carbon emission flow (CEF) allocates generator emissions to buses and loads, producing nodal carbon intensity and DC carbon responsibility. At each day-ahead and intraday slot, an AC power-flow check is performed; if the candidate dispatch violates voltage or branch limits, voltage set-point adjustment, branch derating, renewable curtailment, or task fallback is applied.

![Figure 1. Electricity–computing–carbon co-scheduling framework.](figures/fig1_framework.png)

### 2.2 Power network and data centers

The IEEE 14-bus data (lines, loads, generators) follow MATPOWER case14 [4]. Branch ratings are not given in the source and are registered as substitute values. The three DCs connect to buses 4, 9, and 13; each has server capacity, PUE, battery, and ice storage. DC station power equals IT load plus cooling load, where cooling is derived from PUE.

### 2.3 Compute tasks

For task $j$, release time $r_j$, deadline $d_j$, and energy $E_j$ are given. The decision variable $x_{j,s,t}$ is the energy of task $j$ executed at site $s$ in slot $t$, and $y_{j,s}$ indicates whether the task is assigned to site $s$. The constraints are

$$
\sum_s\sum_{t=r_j}^{d_j}x_{j,s,t}=E_j,\qquad
x_{j,s,t}\le E_j y_{j,s},\qquad
\sum_s y_{j,s}=1.
$$

Non-migratable tasks stay at their origin site; migratable tasks incur WAN migration energy and cost proportional to data volume. The number of servers $n_{s,t}$ is bounded by $[n_s^{\min},n_s^{\max}]$, and batch plus interactive load cannot exceed server capacity. Task completion is the served energy divided by planned energy; unfinished energy incurs a uniform SLA penalty.

### 2.4 Nodal carbon intensity, responsibility, and budget

CEF [6] is used. For bus $n$, let $P_n$ be the injected power and $C_n^G$ the carbon flow from generators. The bus carbon intensity is $e_n=C_n/P_n$, and the carbon responsibility of load $L_n$ is $e_nL_n$. DC responsibility is integrated over its load; green matching is the ratio of attributed green energy to DC consumption.

The carbon budget is $Cap=(1-\beta)E^{ref}$, where $E^{ref}$ is the emissions of the same scenario with fixed tasks, no carbon budget, and line feedback on; $\beta$ is the reduction ratio. The remaining budget is rolled forward in the day-ahead stage and settled against actual emissions in the intraday stage. If final emissions exceed $Cap$, the run is recorded as `over` and is not silently removed.

### 2.5 Rolling optimization and AC feedback

The day-ahead stage optimizes generation, renewable accommodation, storage/ice storage, task migration, and deferral over 24 h. The intraday stage re-optimizes with updated state. Each candidate is checked by Newton–Raphson AC power flow. Violations trigger voltage set-point adjustment, branch-derating redispatch, renewable curtailment, and task fallback. The final AC check is the basis for reported security; candidate violations are counted separately.

### 2.6 Strategies

**Table 1. Four dispatch strategies.**

| Strategy | Tasks | Line feedback | Carbon budget | Purpose |
|---|---|---|---|---|
| Fixed-task same-objective | Origin site, fixed execution | On | On | Same objective without task flexibility |
| Flexible without feedback | Migrate/defer | Off | On | Isolate line feedback |
| Full linkage | Migrate/defer | On | On | Main strategy |
| Full linkage without budget | Migrate/defer | On | Off | Isolate carbon budget |

### 2.7 Data

**Table 2. Public data and substitute inputs.**

| Data | Source/version | Use | Status |
|---|---|---|---|
| Alibaba GPU v2020 | Official seven tables (OSS v2020GPUTraces) | 30 traceable GPU jobs | Downloaded, SHA256 verified |
| ERA5 | Open-Meteo archive (ERA5/ERA5-Land) | 50 days of hourly wind/solar/temperature | Not raw CDS |
| Liu A2 | Elsevier supplementary Fig. A2 | 1 wind + 6 irradiance series | IDC curves approximated |
| IEEE 14-bus | MATPOWER case14 | Network, load, generators | Branch ratings substituted |
| GPU power | Calibration table in source project | Job energy conversion | MISC default 300 W |

**Alibaba GPU v2020 [2].** The official `pai_task_table`, `pai_job_table`, `pai_sensor_table`, and four other tables are used; SHA256 values match the official README. Thirty complete jobs are sampled by stratification over 4 h arrival segments and GPU·h terciles; the window is relative time 1350–1374 h. Job energy is estimated from GPU count, duration, and calibrated card power; data volume comes from sensor read/write bytes. The raw sample totals about 35.4 MWh, and `energy_scale=1.0`, i.e. no upscaling. This is a trace sample, not the full campus load.

**ERA5.** Because CDS API credentials were unavailable, hourly ERA5/ERA5-Land reanalysis is retrieved through the Open-Meteo archive [3,5]. Coordinates follow the design table: system wind 41.00°N/113.00°E, system PV 37.75°N/106.00°E, and IDC PV 39/117, 31/121, 23/113.25. Wind power uses a 3/12/25 m/s piecewise curve; PV uses NOCT=45°C and γ=−0.004/°C. The 50 dates follow the frozen four-season list in Appendix A of the design document.

**Liu A2.** From the Elsevier supplementary `mmc1.docx`, Fig. A2 is digitized into one wind-speed and six irradiance series. The wind and PV-station curves are traced from markers; the five IDC irradiance curves overlap heavily in the source figure and are approximated by a shared shape. A2 is therefore used for interface validation, not the main quantitative claim.

### 2.8 Metrics and statistics

Curtailment is available renewable energy minus actual accommodation; emissions are final AC generator output times emission factors; cost includes generation, servers, storage, and migration but not the SLA penalty; completion is served/planned energy; fallback counts AC re-dispatch events. Paired comparisons use the same date/scenario as the pairing unit. The paper reports median and mean differences, 5000-resample bootstrap 95% confidence intervals, and Wilcoxon signed-rank p-values; the sign is always "left strategy − right strategy".

---

### 2.9 Risk metrics and WGAN-GP stress scenarios

For a daily metric $X$, $\mathrm{VaR}_{95}(X)=\inf\{x:P(X\le x)\ge0.95\}$ and $\mathrm{CVaR}_{95}(X)=\mathbb E[X\mid X\ge\mathrm{VaR}_{95}(X)]$. CVaR captures tail days rather than the mean.

WGAN-GP is used only for stress-scenario generation, not as a DRO optimizer. A Conv1D WGAN-GP is trained on 730 ERA5 daily profiles (2022–2023) and generates 800 24 h wind/PV/temperature scenarios. After mean/std, KS, MMD and Wasserstein checks, low-wind/high-PV extremes replace one day's renewable input to stress-test the four strategies.

### 2.10 Heat-recovery simplification

Server waste heat is $H_{s,t}=\eta^{heat}P^{IT}_{s,t}$; absorption cooling satisfies $Q^{abs}_{s,t}\le COP^{abs}H^{use}_{s,t}$; electric cooling is

$$
P^{cool}_{s,t}=(PUE_s-1)P^{IT}_{s,t}+P^{ice,ch}_{s,t}-P^{ice,dis}_{s,t}-Q^{abs}_{s,t}.
$$

Thermal storage follows an SOC recursion with capacity and terminal constraints, and $H_{s,t}+P^{h,dis}_{s,t}=P^{h,ch}_{s,t}+H^{use}_{s,t}$. Parameters (η=0.9, COP=0.7, 12 MWh/3 MW) are substitutes; CHP, heat exchangers and a full heat network are not modeled.


## 3. Experimental Design

**Table 3. Five experimental batches.**

| Batch | Content | Primary runs | Purpose |
|---|---|---:|---|
| A Interface | 2 renewable sets (v2 curves, Liu A2) × 4 strategies | 8 | Verify that only renewable input changes |
| B Main | 50 ERA5 days × 4 strategies | 200 | Main effects and paired statistics |
| C Congestion | 2 input sets × 5 line-rating levels × 3 strategies | 30 | Threshold behavior of line feedback |
| D Deviation | 10 days × 4 cases × 4 strategies | 160 | Robustness to forecast/task deviation |
| E Flexibility–carbon | 4 waiting levels × 3 budget reductions | 12 | Feasibility and carbon-budget conflict |

All batches share the same model entry point, final AC check, and parameter version. In Batch B, each day first runs a fixed-task, no-budget reference to obtain $E^{ref}$; the four main strategies are then run. In Batch C, the same reference is run for each line-rating level. Gurobi 10.0.1 and Python 3.9 are used; a 24 h run takes tens of seconds.

---

## 4. Results

### 4.1 Interface validation (Batch A)

Batch A changes only the renewable input. With A2, full linkage has 290.59 MWh curtailment, 1565.50 tCO₂ emissions, and 100% completion; without line feedback, curtailment is 497.15 MWh, emissions 3008.00 tCO₂, and completion 70.2%. With the v2 curves, full linkage has 8.55 MWh curtailment and 1370.25 tCO₂ emissions; without feedback, curtailment is 199.28 MWh. The direction is consistent across the two renewable sets, so the interface replacement does not change the mechanism.

### 4.2 Main experiment (Batch B): is joint dispatch better?

**Table 4. Batch B, 50-day mean by strategy.**

| Strategy | Curtailment MWh | Median curtailment | Emissions tCO₂ | Cost CNY | Completion | Fallbacks/day |
|---|---:|---:|---:|---:|---:|---:|
| Fixed-task same-objective | 57.60 | 30.74 | 2300.85 | 215,271.51 | 100% | 0 |
| Full linkage | 61.46 | 28.82 | 2268.33 | 213,586.82 | 100% | 0 |
| Flexible without feedback | 61.46 | 28.82 | 2268.33 | 213,586.82 | 100% | 0 |
| Full linkage without budget | 153.00 | 134.11 | 3196.52 | 200,908.49 | 82.13% | 16.44 |

**Table 5. Batch B paired differences (left − right).**

| Left vs right | Metric | Median diff | 95% CI | p | Left/right/tie |
|---|---|---:|---|---:|---:|
| Full linkage vs no budget | Curtailment MWh | −87.11 | [−105.23, −70.39] | <0.001 | 50/0/0 |
| Full linkage vs no budget | Emissions tCO₂ | −741.79 | [−1058.11, −373.60] | <0.001 | 50/0/0 |
| Full linkage vs no budget | Cost CNY | +7,822.10 | [3,588.68, 16,629.41] | <0.001 | 5/45/0 |
| Full linkage vs no budget | Completion | 0.00 | [0.00, 0.28] | <0.001 | 0/21/29 |
| Fixed task vs full linkage | Curtailment MWh | −0.11 | [−0.30, −0.07] | <0.001 | 37/13/0 |
| Fixed task vs full linkage | Emissions tCO₂ | +2.82 | [0.25, 8.68] | <0.001 | 18/32/0 |

Full linkage improves both curtailment and emissions on 50/50 days, with paired median reductions of 87.11 MWh and 741.79 tCO₂. The cost is about CNY 12.7 thousand on average (median +7,822). The no-budget case is cheaper but serves only 82.13% of tasks and incurs 16.44 fallbacks per day; full linkage serves 100% with zero fallbacks. In this case, the carbon budget is not merely an expensive constraint: it changes the unit commitment and power-flow path and reduces AC fallback and task loss.

The fixed-task same-objective strategy is statistically different but small: its median curtailment is 0.11 MWh lower, while its median emissions are 2.82 tCO₂ higher. Fixed tasks are not automatically lower-carbon; their advantage is only slightly less curtailment.

Flexible-without-feedback and full linkage are identical in Batch B. The AC records show that none of the 50 ERA5 days binds a line limit, so feedback has no object to act on. This does not mean feedback is useless; it means Batch B has sufficient line margin. A2, C, and D provide binding cases.

![Figure 2. Batch B daily curtailment, emissions, and paired differences.](figures/fig2_batch_b.png)

### 4.3 Congestion (Batch C)

Batch C reduces line ratings from 110% to 85%. In A2, full-linkage curtailment rises from 287.61 MWh to about 346 MWh at the 90% level; without feedback it rises from 484.39 to 563.22 MWh, and completion falls to 47.8%–70.2%. Full linkage keeps 100% completion at all levels. On the ERA5 day, full-linkage curtailment is about 4–6 MWh, versus 93–105 MWh without feedback. The gap grows as lines tighten; at 110% the gap is smaller, so the value of feedback is concentrated near or above rated capacity.

![Figure 3. Line-rating scan: curtailment and emissions.](figures/fig3_congestion.png)

### 4.4 Deviation (Batch D)

Batch D uses 10 fixed validation days and four cases: zero, grid-side forecast deviation, a task-energy deviation proxy, and both. Across cases, full linkage has mean curtailment of about 24.0–24.3 MWh, emissions of 2294.7–2308.9 tCO₂, and 100% completion; without line feedback, curtailment is 109.1–110.0 MWh, emissions 3075–3089 tCO₂, and completion about 80%. The fixed-task strategy has 23.1–23.3 MWh curtailment and 2361–2362 tCO₂, still higher than full linkage. The ranking is stable across cases.

The compute-side case is a proxy: v3 does not separate task forecast and execution values, so it is not a strict two-sided forecast-error experiment. This is stated as a limitation.

![Figure 4. Deviation cases: curtailment and completion.](figures/fig4_deviation.png)

### 4.5 Flexibility and carbon boundary (Batch E)

**Table 6. Flexibility–carbon boundary (Batch E).**

| Waiting h | Budget reduction | Curtailment MWh | Emissions tCO₂ | Completion | Budget status |
|---:|---:|---:|---:|---:|---|
| 0 | 0/3/6% | — | — | — | DA infeasible |
| 1 | 0% | 267.14 | 1619.63 | 100% | within |
| 1 | 3% | 291.14 | 1575.47 | 100% | over |
| 1 | 6% | 285.68 | 1563.68 | 100% | over |
| 2 | 0% | 246.80 | 1605.60 | 100% | within |
| 2 | 3% | 268.41 | 1560.56 | 100% | over |
| 2 | 6% | 283.21 | 1555.32 | 100% | over |
| 4 | 0% | 268.74 | 1610.17 | 100% | over |
| 4 | 3% | 290.39 | 1567.99 | 100% | over |
| 4 | 6% | 296.79 | 1567.51 | 100% | over |

Zero waiting is infeasible for all three budgets: compressing task windows to one slot exceeds site capacity. One to two hours is feasible, but 3%/6% budget reductions exceed the cap; four hours exceeds the cap even without reduction. Longer waiting gives more choice of low-carbon slots but concentrates tasks into tighter capacity/flow periods, so it does not guarantee lower emissions. Under a tight budget, flexibility and carbon constraints conflict.

![Figure 5. Feasibility and carbon-budget status under waiting and budget reduction.](figures/fig5_flexibility.png)

### 4.6 Task-scale sensitivity

On 2023-01-04, the task energy scale is varied as 0.5, 1.0, 2.0, and 5.0. At 0.5–2.0, full linkage is feasible with 4.16–4.67 MWh curtailment and 2409–2510 tCO₂ emissions; without feedback, curtailment is 88–106 MWh and completion falls to 74%–100%. At 5.0, full linkage, no-feedback, and no-budget are infeasible; only the fixed-task arm returns, with 45.64 MWh curtailment, 3114.33 tCO₂, and 99.7% completion. The `energy_scale=1.0` used in the main experiment is therefore conservative; larger scales tighten the feasible region and require a larger system for extrapolation.

---

### 4.7 Tail risk (CVaR)

**Table 7. 50-day CVaR95.**

| Strategy | Curtailment MWh | Emissions tCO₂ | Cost CNY |
|---|---:|---:|---:|
| Fixed task | 223.12 | 2799.85 | 250,976.55 |
| Full linkage | 242.05 | 2770.22 | 249,322.54 |
| No line feedback | 242.05 | 2770.22 | 249,322.54 |
| No carbon budget | 339.44 | 5350.20 | 224,725.28 |

Full linkage has a slightly higher curtailment CVaR95 than fixed task (242.05 vs 223.12 MWh), but lower emissions CVaR95 (2770.22 vs 2799.85 tCO₂); the no-budget case has the highest emissions tail risk (5350.20 tCO₂). Lower average cost therefore hides extreme-day emissions risk.

![Figure 11. CVaR95 tail risk by strategy.](figures/fig11_risk.png)

### 4.8 Heat–electricity–carbon trade-off

**Table 8. Heat recovery on/off, one case each.**

| Case | Heat | Strategy | Curtailment MWh | Emissions tCO₂ | Cost CNY | Completion |
|---|---|---|---:|---:|---:|---:|
| A2 | off | Full linkage | 290.22 | 1567.09 | 192,672 | 100% |
| A2 | on | Full linkage | 253.78 | 1810.39 | 177,936 | 100% |
| ERA5 01-04 | off | Full linkage | 4.54 | 2409.23 | 212,586 | 100% |
| ERA5 01-04 | on | Full linkage | 4.46 | 2459.31 | 206,381 | 100% |

Heat recovery lowers curtailment and cost but raises emissions in these two single cases; thermal storage of 0/12/24 MWh has little effect. Heat recovery is therefore not automatically low-carbon, and storage alone is insufficient for a real electricity–computing–heat coupling.

![Figure 8. Heat-recovery trade-off.](figures/fig8_heat.png)

### 4.9 WGAN-GP stress scenarios

**Table 9. Low-wind/high-PV WGAN-GP stress case.**

| Strategy | Curtailment MWh | Emissions tCO₂ | Completion | AC |
|---|---:|---:|---:|---|
| Fixed task | 155.60 | 2882.43 | 100% | pass |
| Full linkage | 162.29 | 2876.77 | 100% | pass |
| No line feedback | 193.48 | 5509.23 | 43.80% | pass |
| No carbon budget | 162.36 | 3036.90 | 100% | pass |

Without line feedback, task completion falls to 43.80% and emissions rise to 5509.23 tCO₂; full linkage keeps 100% completion and 2876.77 tCO₂. This supports the line-feedback protection result in stress scenarios. WGAN-GP is only a stress-scenario generator, not DRO evidence.


## 5. Discussion

### 5.1 Where joint dispatch helps and where it does not

It helps in two places. First, full linkage lowers both curtailment and emissions on 50/50 days, with paired median reductions of 87.11 MWh and 741.79 tCO₂; the result is not driven by a few extreme days. Second, line feedback prevents collapse of task completion when lines bind: A2 rises from 70.2% to 100%, Batch C from 47.8%–70.2% to 100%, and Batch D from about 80% to 100%.

It does not help unconditionally. Cost rises by about CNY 12.7 thousand on average. The no-budget case is cheaper but serves only 82.13% of tasks with 16.44 fallbacks per day. Fixed tasks are not lower-carbon. And zero waiting is infeasible; longer waiting can even increase emissions under a tight budget.

### 5.2 Relation to Liu et al.

Liu et al. [1] reported lower cost, lower curtailment, lower carbon responsibility, and higher wind–PV complementarity. This paper reconstructs the same direction of mechanism with public data: when compute flexibility, nodal carbon signals, carbon budgets, and AC feedback act together, curtailment and emissions fall. The numerical values, system scale, and data are different; the paper does not claim a numerical replication of Liu's percentages.

### 5.3 Mechanism

The carbon budget is not only a cap. In this case, it changes unit commitment and the power-flow path, reducing AC fallback and indirectly protecting task completion, which runs against the intuition that a budget must reduce service. Line feedback is not just an extra check: it provides a redispatch path when the candidate violates limits, so tasks do not need to be curtailed; its value is largest in binding samples and invisible when margin is large. Fixed tasks reduce migration but lock work into origin sites and slots, potentially missing low-carbon periods, so they are not automatically lower-carbon.

### 5.4 Limitations

1. **Data substitution.** Raw CDS ERA5 was unavailable; the paper uses Open-Meteo's ERA5/ERA5-Land archive, which is not identical to raw CDS NetCDF. The five IDC A2 irradiance curves overlap in the source and are approximated; A2 is used for interface validation, not the main quantitative claim. The Alibaba sample contains 30 jobs at `energy_scale=1.0`, not full campus load.
2. **Model scope.** A single IEEE 14-bus system; no day-ahead energy–carbon market clearing, storage carbon footprint, reactive-power optimization, N-1, or green-certificate/transmission-right trading. AC feedback is a heuristic redispatch, not a global AC-OPF.
3. **Batch D proxy.** The compute-side case is a task-energy deviation proxy; forecast and realized task values are not separated.
4. **Statistical sample.** Fifty frozen days; the 95% CI resamples days. The conclusions are mechanism-level, not universal.
5. **Cost scope.** The cost excludes the SLA penalty; including it would narrow the no-budget cost advantage.
6. **Risk-method boundary.** CVaR is used only as a tail-risk metric; WGAN-GP is only a stress-scenario generator. No full two-stage Wasserstein DRO is implemented or claimed.
7. **Heat-model boundary.** Only waste-heat recovery + absorption cooling + thermal storage are modeled; CHP, heat exchangers and a full heat network are absent, and heat parameters are substitutes.

---

## 6. Conclusion

Using public data on the IEEE 14-bus system, this paper evaluates the joint dispatch of compute flexibility, nodal carbon signals, a system carbon budget, and AC line feedback. The main conclusions are:

1. Joint dispatch lowers curtailment and emissions on 50/50 validation days, with paired median reductions of 87.11 MWh and 741.79 tCO₂, at an average cost increase of about CNY 12.7 thousand.
2. The no-budget case is cheaper but serves only 82.13% of tasks and incurs many more fallbacks; "no budget is better" does not hold.
3. Line feedback restores task completion from 47.8%–80% to 100% in binding cases, and has no effect when lines do not bind.
4. Fixed-task same-objective is not automatically lower-carbon: 2300.85 tCO₂ versus 2268.33 tCO₂ for full linkage.
5. Flexibility has hard boundaries: zero waiting is infeasible; 1–2 h is feasible but often exceeds a 3%/6% budget cap; 4 h exceeds the cap even at 0% reduction.

Electricity–computing–carbon co-scheduling is therefore not a matter of "turning on four levers". It requires explicit trade-offs among cost, task service, carbon budget, and AC security; the carbon budget should be treated as a coordination mechanism that changes power-flow and fallback paths, not merely a cap.

**CRediT authorship contribution statement:** [Author 1]: conceptualization, methodology, software, writing—original draft; [Author 2]: data, validation, visualization; [Corresponding Author]: supervision, funding acquisition, writing—review and editing.

**Declaration of competing interest:** The authors declare no competing interests.

**Data and code availability:** Code, configurations, exact commands, per-run metrics, logs, figures, tables, and acceptance records are provided in the supplementary package. Alibaba and ERA5 raw data follow their original licenses; derived inputs and SHA256 manifests are included. The Open-Meteo ERA5 substitution is disclosed in the manuscript.

---

## References

[1] Liu T., Yan R., Zhang J., Fan J., Yan G., Li P. Harnessing dynamic carbon intensity for energy-data co-optimization in internet data centers[J]. Renewable Energy, 2025. DOI: 10.1016/j.renene.2025.124626.

[2] Weng Q., Xiao W., Yu Y., et al. MLaaS in the wild: workload analysis and scheduling in large-scale heterogeneous GPU clusters[C]//Proceedings of the 19th USENIX Symposium on Networked Systems Design and Implementation (NSDI). 2022.

[3] Hersbach H., Bell B., Berrisford P., et al. The ERA5 global reanalysis[J]. Quarterly Journal of the Royal Meteorological Society, 2020, 146(730): 1999–2049.

[4] Zimmerman R. D., Murillo-Sánchez C. E., Thomas R. J. MATPOWER: steady-state operations, planning, and analysis tools for power systems research and education[J]. IEEE Transactions on Power Systems, 2011, 26(1): 12–19.

[5] Zippenfenig P. Open-Meteo archive API: ERA5/ERA5-Land reanalysis[EB/OL]. 2023. https://open-meteo.com/.

[6] Kang C., Zhou T., Chen Q., et al. Carbon emission flow from generation to demand: a network-based model[J]. IEEE Transactions on Smart Grid, 2015, 6(5): 2386–2394.

---

## Appendix A. Data and parameter substitutes

| Data | Source/version | Processing | Status |
|---|---|---|---|
| Alibaba GPU v2020 | Official seven tables, OSS v2020GPUTraces | 30-job stratified sample, window 1350–1374 h | Downloaded, SHA256 verified |
| ERA5 | Open-Meteo archive (ERA5/ERA5-Land) | 5 coordinates, 50 days, 24 h | Not raw CDS |
| Liu A2 | Elsevier `mmc1.docx` Fig. A2 | Wind/PV-station traced; IDC curves shared-shape approximated | Approximate |
| Network/parameters | MATPOWER case14 + v2 registry | Branch ratings etc. substituted | Registered |
| GPU power | `gpu_power_calibration.csv` | MISC default 300 W | Calibrated |

## Appendix B. Scale sensitivity

| Scale | Strategy | Curtailment MWh | Emissions tCO₂ | Completion | Failed |
|---:|---|---:|---:|---:|---|
| 0.5 | Full linkage | 4.67 | 2499.17 | 100% | No |
| 0.5 | No feedback | 87.87 | 3114.32 | 100% | No |
| 0.5 | Fixed task | 4.59 | 2503.89 | 100% | No |
| 1.0 | Full linkage | 4.54 | 2409.25 | 100% | No |
| 1.0 | No feedback | 105.72 | 3298.63 | 91.78% | No |
| 1.0 | Fixed task | 4.43 | 2529.80 | 100% | No |
| 2.0 | Full linkage | 4.16 | 2509.82 | 100% | No |
| 2.0 | No feedback | 105.85 | 3559.14 | 73.99% | No |
| 2.0 | Fixed task | 3.87 | 2404.10 | 100% | No |
| 5.0 | Full linkage | — | — | — | Yes |
| 5.0 | No feedback | — | — | — | Yes |
| 5.0 | Fixed task | 45.64 | 3114.33 | 99.72% | No |

## Appendix C. Reproduction

```powershell
cd "R:\支撑绿电消纳的电-算-碳协同联动机制"
& "D:\Anaconda\python.exe" -m unittest discover -s v70_lcc_v3/tests
& "D:\Anaconda\python.exe" -m v70_lcc_v3.run_batch_a --out results/v70_lcc_v3/batch_a
& "D:\Anaconda\python.exe" -m v70_lcc_v3.run_batch_b --out results/v70_lcc_v3/batch_b
& "D:\Anaconda\python.exe" -m v70_lcc_v3.run_batch_c --out results/v70_lcc_v3/batch_c
& "D:\Anaconda\python.exe" -m v70_lcc_v3.run_batch_d --out results/v70_lcc_v3/batch_d
& "D:\Anaconda\python.exe" -m v70_lcc_v3.run_batch_e --out results/v70_lcc_v3/batch_e
& "D:\Anaconda\python.exe" -m v70_lcc_v3.acceptance_v3
```

Code: `v70_lcc_v3/`; results: `results/v70_lcc_v3/`; acceptance: `acceptance_checks.json`; full commands: `docs_v3/执行命令.md`; data/scenario manifests: `data_processed/data_manifest.csv`, `scenario_manifest.csv`.
