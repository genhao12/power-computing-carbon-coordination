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

### 2.6 Metrics and statistics

Curtailment is available renewable energy minus actual accommodation; emissions are final AC generator output times emission factors; cost includes generation, servers, storage, and migration but not the SLA penalty; completion is served/planned energy; fallback counts AC re-dispatch events. Paired comparisons use the same date/scenario as the pairing unit. The paper reports median and mean differences, 5000-resample bootstrap 95% confidence intervals, and Wilcoxon signed-rank p-values; the sign is always "left strategy − right strategy".

---

### 2.7 Risk metrics and WGAN-GP stress scenarios

For a daily metric $X$, $\mathrm{VaR}_{95}(X)=\inf\{x:P(X\le x)\ge0.95\}$ and $\mathrm{CVaR}_{95}(X)=\mathbb E[X\mid X\ge\mathrm{VaR}_{95}(X)]$. CVaR captures tail days rather than the mean.

WGAN-GP is used only for stress-scenario generation, not as a DRO optimizer. A Conv1D WGAN-GP is trained on 730 ERA5 daily profiles (2022–2023) and generates 800 24 h wind/PV/temperature scenarios. After mean/std, KS, MMD and Wasserstein checks, low-wind/high-PV extremes replace one day's renewable input to stress-test the four strategies.

### 2.8 Heat-recovery simplification

Server waste heat is $H_{s,t}=\eta^{heat}P^{IT}_{s,t}$; absorption cooling satisfies $Q^{abs}_{s,t}\le COP^{abs}H^{use}_{s,t}$; electric cooling is

$$
P^{cool}_{s,t}=(PUE_s-1)P^{IT}_{s,t}+P^{ice,ch}_{s,t}-P^{ice,dis}_{s,t}-Q^{abs}_{s,t}.
$$

Thermal storage follows an SOC recursion with capacity and terminal constraints, and $H_{s,t}+P^{h,dis}_{s,t}=P^{h,ch}_{s,t}+H^{use}_{s,t}$. Parameters (η=0.9, COP=0.7, 12 MWh/3 MW) are substitutes; CHP, heat exchangers and a full heat network are not modeled.

## 3. Case setup and comparison design

### 3.1 Test system

The proposed electricity–computing–carbon co-scheduling framework is tested on the IEEE 14-bus system. The system has 14 buses and 5 generators, and its line parameters, load profiles, and generator costs are all taken from MATPOWER case14 [4], which makes independent third-party verification straightforward. The system is also well suited to the two mechanisms of interest here. The five generators differ clearly in fuel and cost, and nodal carbon intensity changes with the direction of power flow, so it can be tested whether the nodal carbon signal shifts where tasks are placed. At the same time, the transmission corridors of the 14-bus network are narrow, so when data-center load is connected in a concentrated way branch limits are easily violated, which provides genuine trigger conditions for AC power-flow feedback.

Three data centers, DC-N, DC-C, and DC-S, are connected to buses 4, 9, and 13, respectively. Each center is equipped with servers, battery storage, and ice storage. The number of servers can be adjusted within the day in the ranges 400–2400, 400–2200, and 400–1800; idle and full-load power per server are 2.5 kW and 7.5 kW; the PUE values are 1.35, 1.30, and 1.40; battery storage is 8 MW/32 MWh, 6 MW/24 MWh, and 5 MW/20 MWh; and ice storage is 4 MW/24 MWh, 3 MW/18 MWh, and 2.5 MW/15 MWh. All of these parameters are substitutes: the 300 W/750 W server power and 1.5 MWh storage reported by Liu et al. correspond to a campus with 10,000 servers, which is not on the same order of magnitude as the public trace sample used here, and copying them directly would create a severe mismatch between compute load and network capacity. The registry of the substitutes and their effects is given in Appendix A.

On the supply side, the five case14 generators and their cost curves are retained, with emission factors assigned by fuel type of 0.95, 0.55, 0.45, 0.20, and 0.05 tCO₂/MWh (coal, gas, gas, hydro, and low-emission), respectively; this set of factors is a substitute. Renewables are connected as four plants: 120 MW of wind at bus 3 and 50 MW at bus 8, and 40 MW of PV at bus 12 and 30 MW at bus 6, for a total of 240 MW. The system load follows the case14 daily load profile with a scaling factor of 1.0.

The scheduling horizon is 24 h with a 1 h step. The day-ahead stage determines generator output, renewable accommodation, the storage and ice-storage schedules, and the spatiotemporal allocation of tasks; the intraday stage is executed over rolling slots and corrects the plan with the latest state. All cases are solved with Python 3.9 and Gurobi 10.0.1, and one 24 h case takes a few tens of seconds. The code, configurations, execution commands, and per-run logs are given in Appendix C.

### 3.2 Comparison strategies

With the nodal carbon signal always on, four strategies are set up by switching three capabilities—compute flexibility, AC power-flow feedback, and the system carbon budget—under the same model entry point, the same AC acceptance rule, and the same objective weights (Table 1), so that the contribution of each capability can be isolated. The fixed-task same-objective strategy locks tasks to their origin sites and original slots with both feedback and the budget on, and tests whether the remaining levers are still effective when tasks are inflexible. The flexible-without-feedback strategy allows task migration and deferral but switches AC feedback off, isolating the effect of feedback. The full-linkage strategy switches all three capabilities on. The full-linkage-without-budget strategy keeps task flexibility and feedback and removes only the system carbon budget, isolating the effect of the budget.

The four strategies share exactly the same initial states, forecast inputs, AC check rules, and final security criteria; they differ only in the three capabilities above. This arrangement avoids the comparison bias caused by different strategies using different security standards: if the flexible strategy could gain an advantage by relaxing power-flow constraints, the so-called flexibility benefit could not be distinguished from a security margin. Table 1 lists the on/off combinations of the four strategies.

**Table 1. Four dispatch strategies.**

| Strategy | Tasks | Line feedback | Carbon budget | Purpose |
|---|---|---|---|---|
| Fixed-task same-objective | Origin site, fixed execution | On | On | Control for "tasks inflexible but other levers equal" |
| Flexible without feedback | Migrate/defer | Off | On | Control for line feedback |
| Full linkage | Migrate/defer | On | On | Main strategy |
| Full linkage without budget | Migrate/defer | On | Off | Control for the carbon budget |

### 3.3 Data and substitute inputs

**Table 2. Public data and substitute inputs.**

| Data | Source/version | Use | Status |
|---|---|---|---|
| Alibaba GPU v2020 | Official seven tables (OSS v2020GPUTraces) | 30 traceable GPU jobs | Downloaded, SHA256 verified |
| ERA5 | Open-Meteo archive (ERA5/ERA5-Land) | 50 days of hourly wind/PV/temperature | **Not raw CDS data** |
| Liu A2 | Elsevier supplementary Fig. A2 | 1 wind-speed + 6 irradiance series | IDC curves approximated by a shared shape |
| IEEE 14-bus | MATPOWER case14 | Network, load, generators | Branch ratings substituted |
| GPU power | Project calibration table | Job energy conversion | MISC default 300 W |

On the compute side, the official `pai_task_table`, `pai_job_table`, `pai_sensor_table`, and four other tables of the Alibaba cluster-trace-gpu-v2020 are used [2], with SHA256 values consistent with the official description. Thirty complete jobs are sampled by stratification over 4 h arrival segments and GPU·h terciles, with the window taken as relative time 1350–1374 h. Job energy is estimated from the GPU count, execution duration, and calibrated card power, and data volume is taken from sensor read/write bytes. The raw sample totals about 35.4 MWh, and `energy_scale=1.0` is used here, i.e. no upscaling. This is a traceable public-trajectory sample, not the full campus load.

On the meteorological side, hourly ERA5/ERA5-Land reanalysis from the Open-Meteo archive is used [3,5], with coordinates set as in the design document: system wind 41.00°N/113.00°E, system PV 37.75°N/106.00°E, and IDC PV at 39°N/117°E, 31°N/121°E, and 23°N/113.25°E. Wind power is converted with a 3/12/25 m/s piecewise curve, and PV with NOCT = 45 °C and γ = −0.004/°C. The 50 dates are frozen according to the four-season list in Appendix A of the design document. Raw CDS data were unavailable, so a reanalysis product from the same source is used as a substitute; the two are homologous but not equivalent, and this is the primary data-side limitation of this paper.

The external wind and PV curves are taken from Fig. A2 of the Liu supplementary material `mmc1.docx`, digitized into one wind-speed and six irradiance curves. The five IDC irradiance curves overlap heavily in the source figure and are approximated here by a shared shape; this is marked explicitly in the results, and the curves cannot be regarded as an accurate curve-by-curve reproduction. Together, the A2 and v2 curve sets form the input-interface comparison of this paper (Batch A).

### 3.4 Experimental batches

**Table 3. Five experimental batches.**

| Batch | Content | Primary runs | Purpose |
|---|---|---:|---|
| A Input interface | 2 renewable sets (v2 curves, Liu A2) × 4 strategies | 8 | Verify that the substitution affects only the wind/PV input |
| B Main | 50 ERA5 days × 4 strategies | 200 | Main effects and paired statistics |
| C Congestion | 2 input sets × 5 line-rating levels × 3 strategies | 30 | Threshold behavior of line feedback |
| D Forecast/deviation | 10 days × 4 cases (zero/grid/compute/two-sided) × 4 strategies | 160 | Robustness to forecast and task deviation |
| E Flexibility and carbon boundary | 4 waiting levels × 3 budget reductions | 12 | Feasible region and carbon-budget conflict |

Batch A replaces only the renewable input and tests whether the interface substitution changes the mechanism-level conclusions; Batch B runs the four strategies over the 50 ERA5 dates and is the source of the main effects and paired statistics; Batch C steps the line rating down from 110% to 85% to examine the threshold behavior of feedback; Batch D sets four cases—zero deviation, grid-side, compute-side, and two-sided—on 10 validation days to test the robustness of the conclusions to forecast error; and Batch E sweeps the waiting time and the budget reduction to delimit the feasible region and the carbon-budget conflict boundary.

In Batch B, each date first runs a "fixed-task and no-budget" reference arm to obtain $E^{ref}$, and then the four main strategies; in Batch C the reference arm is likewise run first for each line-rating level. The five batches comprise 410 primary runs in total, all using the same model entry point, the same final AC check, and the same parameter version. In Batch E the three runs with 0 h waiting are day-ahead infeasible and are retained as "infeasible" without removal or substitution.

---

## 4. Case analysis

### 4.1 Overall effects: curtailment, emissions, cost and task service

Table 4 gives the curtailment, emissions, cost, and task service of Batch B averaged by strategy over the 50 dates, Table 5 gives the cost decomposition, and Table 6 gives the paired statistics.

**Table 4. Batch B 50-day mean by strategy.**

| Strategy | Curtail. MWh | Median MWh | Curtail. rate % | Emissions tCO₂ | DC carbon t | Green match % | Total cost CNY | Completion % | Fallbacks/day |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Fixed-task same-objective | 57.60 | 30.74 | 5.361 | 2300.85 | 101.80 | 17.55 | 215,272 | 100.00 | 0.00 |
| Full linkage | 61.46 | 28.82 | 5.720 | 2268.33 | 97.44 | 17.49 | 213,587 | 100.00 | 0.00 |
| Flexible without feedback | 61.46 | 28.82 | 5.720 | 2268.33 | 97.44 | 17.49 | 213,587 | 100.00 | 0.00 |
| Full linkage without budget | 153.00 | 134.11 | 14.239 | 3196.52 | 127.45 | 17.29 | 200,908 | 82.13 | 16.44 |

Table 4 shows that full linkage has a daily mean curtailment of 61.46 MWh, a curtailment rate of 5.72%, and emissions of 2268.33 tCO₂; once the carbon budget is switched off, curtailment rises to 153.00 MWh, the curtailment rate to 14.24%, and emissions to 3196.52 tCO₂. The curtailment rate and the green matching rate in the table are weighted by 50-day energy, not the arithmetic mean of the daily ratios. The paired test shows that full linkage lowers both curtailment and emissions on 50/50 dates: the median curtailment difference is −87.11 MWh (95% CI [−105.23, −70.39]) and the median emissions difference is −741.79 tCO₂ ([−1058.11, −373.60]), with a Wilcoxon signed-rank p < 0.001. The box plots in Fig. 2(a)(b) show that this improvement comes from a shift of the whole distribution rather than from a few extreme days.

**Table 5. Batch B cost decomposition (50-day mean).**

| Strategy | Generation cost CNY | Server cost CNY | Storage cost CNY | Migration cost CNY | Total CNY |
|---|---:|---:|---:|---:|---:|
| Fixed-task same-objective | 194,733 | 19,876 | 663 | 0 | 215,272 |
| Full linkage | 194,807 | 18,175 | 601 | 4 | 213,587 |
| Flexible without feedback | 194,807 | 18,175 | 601 | 4 | 213,587 |
| Full linkage without budget | 182,426 | 18,182 | 296 | 5 | 200,908 |

The cost items in Table 5 are rounded to the yuan, and the total follows the total-cost column.

The improvement in curtailment and emissions is paid for by cost. The daily mean cost of full linkage is CNY 213,587, about CNY 12.7 thousand higher than the CNY 200,908 of the no-budget case; the paired median difference is +CNY 7,822 ([3,589, 16,629], p < 0.001), and 45 of the 50 dates are more expensive. The decomposition in Table 5 shows that the cost difference comes almost entirely from generation cost (CNY 194,807 versus 182,426), while the changes in server, storage, and migration costs are all within CNY 1,000. In other words, what the carbon budget changes is mainly the unit commitment and the power-purchase structure, not the intensity of equipment use.

The cost advantage of the no-budget case is paid for by task service. Its mean task completion rate is only 82.13%, and it triggers 16.44 AC fallbacks per day on average; full linkage and the fixed-task strategy both reach 100% completion with zero fallbacks. The cheaper scheme pushes part of the task processing outside the safe region, and this cost is not included in the cost measure—the cost in this paper excludes the SLA penalty.

The difference between fixed-task same-objective and full linkage is small, but its direction is not intuitive: the median curtailment of the fixed-task strategy is 0.11 MWh lower ([−0.30, −0.07], p < 0.001), its median emissions are 2.82 tCO₂ higher ([0.25, 8.68], p < 0.001), and its median cost is CNY 1,771 higher. Reducing migration does not automatically lead to lower emissions; locking tasks to their origin sites and slots also locks in the generation mix they are paired with.

**Table 6. Batch B paired differences (left − right).**

| Left vs right | Metric | Median diff. | 95% CI | p | Left/right/tie |
|---|---|---:|---|---:|---:|
| Full linkage vs no budget | Curtailment MWh | −87.11 | [−105.23, −70.39] | <0.001 | 50/0/0 |
| Full linkage vs no budget | Emissions tCO₂ | −741.79 | [−1058.11, −373.60] | <0.001 | 50/0/0 |
| Full linkage vs no budget | Cost CNY | +7,822.10 | [3,588.68, 16,629.41] | <0.001 | 5/45/0 |
| Full linkage vs no budget | Completion | 0.00 | [0.00, 0.28] | <0.001 | 0/21/29 |
| Fixed task vs full linkage | Curtailment MWh | −0.11 | [−0.30, −0.07] | <0.001 | 37/13/0 |
| Fixed task vs full linkage | Emissions tCO₂ | +2.82 | [0.25, 8.68] | <0.001 | 18/32/0 |
| Fixed task vs full linkage | Cost CNY | +1,771.07 | [1,525.12, 2,109.77] | <0.001 | 6/44/0 |

![Figure 2. Batch B 50-day curtailment, emissions, and paired differences.](figures/fig2_batch_b.png)

In Figure 2, L, N, F, and S denote full linkage, no carbon budget, flexible without feedback, and fixed-task same-objective, respectively; (a) and (b) are box plots over the 50 dates, and (c) is the day-by-day curtailment difference of "full linkage − no budget".

### 4.2 Where line feedback matters

Batch A replaces only the renewable input, while the tasks, network, strategies, and AC rules remain unchanged. Under the Liu A2 scenario, full linkage has 290.59 MWh curtailment, 1565.50 tCO₂ emissions, and 100% task completion; with line feedback switched off, curtailment rises to 497.15 MWh and emissions to 3008.00 tCO₂, and completion falls to 70.2%. The v2 curve scenario degrades as well: full linkage has 8.55 MWh curtailment and 1370.25 tCO₂ emissions, while without feedback curtailment rises to 199.28 MWh and emissions to 1602.50 tCO₂. The degradation takes a different form under the two renewable sets—the A2 scenario shows it first as curtailed tasks, and the v2 scenario first as higher curtailment—but both share one feature: once the redispatch path provided by feedback is lost, the system can maintain security only by curtailing tasks or renewables.

Batch C steps the line rating down from 110% to 85% and further exposes the threshold character of feedback. In Fig. 3 the left column is the A2 scenario and the right column the 2023-01-04 ERA5 scenario. Under A2, full-linkage curtailment rises from 287.61 MWh at the 110% level to 346.21 MWh at the 90% level while completion stays at 100%; with feedback off, curtailment is 484.39–563.22 MWh and completion fluctuates between 47.8% and 70.2%. On the single ERA5 day, full-linkage curtailment is 3.84–5.68 MWh, versus 93.68–105.72 MWh without feedback, and completion falls to 91.8%–100%.

The tighter the lines, the larger the gap between the two schemes; the gap is small at the 110% level, which shows that the value of feedback is concentrated in the range at or above rated capacity. Feedback is not "one more check": it provides a redispatch path when the candidate solution violates limits—first the generator voltage set-points are adjusted, then the constrained branches are derated and redispatched, and only then are renewables or tasks curtailed. None of the 50 ERA5 dates in Batch B violates a line limit, so "flexible without feedback" and "full linkage" give exactly the same results (Table 4); this is not because feedback is useless, but because this batch gives feedback nothing to act on.

![Figure 3. Curtailment and emissions under a line-rating scan.](figures/fig3_congestion.png)

In Figure 3 the left column is the A2 scenario and the right column the 2023-01-04 ERA5 scenario; the top row is curtailment and the bottom row emissions; the horizontal axis is the line-rating scaling factor (1.10 to 0.85, tighter to the right).

### 4.3 How the carbon budget acts

Table 4 has already shown that once the carbon budget is switched off the system moves to an operating point that is cheaper but higher-emitting. Take 2023-01-04 as an example: full linkage has emissions of 2409.25 tCO₂ and a cost of CNY 212,601; with the budget off, emissions rise to 3586.90 tCO₂ and cost falls to CNY 199,539. The hourly records give the following chain: after the budget is removed, the day-ahead unit commitment shifts toward low-cost units, nodal injections and branch flows change accordingly, and the number of candidate violations rises; none of the 17 candidate violations on that day can be resolved by feedback alone, and the day ends with 17 fallbacks and curtailment of 106.94 MWh of renewables and 3.12 MWh of batch tasks. On the same day, all 18 candidate violations of full linkage are resolved by feedback, with zero fallbacks.

This explains why "the no-budget case is cheaper" cannot be read directly as "the no-budget case is better": the saved cost corresponds to higher emissions, more curtailment, and a lower task completion rate. It should be noted that the cost measure excludes the SLA penalty; if the penalty were included, the cost advantage of the no-budget case would shrink further (see Section 5.4).

The carbon budget in this paper is therefore not merely a cap on the total. By changing the unit commitment and the power-flow distribution, it changes the probability that AC fallback is triggered and the fallback path, and hence the level of task service. This runs counter to the intuition that "a budget necessarily degrades service": in this case, fallbacks are actually fewer when the budget is on. One possible explanation is that the budget pushes the operating point away from heavily loaded boundaries; the paper does not claim to have identified every causal link, but the hourly records are consistent with this explanation.

### 4.4 Robustness under forecast deviations

Batch D sets four cases on 10 validation days: zero deviation, grid-side, compute-side (proxy), and two-sided deviation. Across the four cases, full linkage has 24.01–24.27 MWh curtailment, 2294.71–2308.88 tCO₂ emissions, and 100% completion; with feedback off, curtailment rises to 109.10–109.98 MWh and emissions to 3075.13–3088.77 tCO₂, and completion falls to 79.7%–80.5%; the fixed-task strategy has 23.11–23.27 MWh curtailment and 2360.99–2362.36 tCO₂ emissions, still higher than full linkage. Fig. 4 gives curtailment and completion under the four cases.

The deviation cases do not change the ranking of the strategies, which shows that the main conclusions are insensitive to forecast error within the given range. It should be noted that v3 does not yet separate "task forecast values" from "task execution values"; the compute-side case is a proxy for task energy deviation, not a strict two-sided forecast-error experiment, and this is listed as a limitation in Section 5.4.

![Figure 4. Curtailment and task completion under the four deviation cases.](figures/fig4_deviation.png)

In Figure 4 the four cases are zero deviation, grid-side, compute-side (proxy), and two-sided deviation; (a) is curtailment and (b) task completion, and the bar heights are 10-day means.

### 4.5 Boundary of flexibility and the carbon budget

**Table 7. Flexibility–carbon boundary (Batch E).**

| Waiting h | Budget reduction | Curtailment MWh | Emissions tCO₂ | Completion | Carbon budget |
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

All three 0 h waiting runs are day-ahead infeasible: once the task window is compressed to a single slot, site capacity cannot accommodate all the tasks. Waiting of 1–2 h is feasible, but both the 3% and the 6% budget reductions exceed the cap; waiting of 4 h exceeds the cap even without any budget reduction.

Three points can be read from this. First, the feasible region is not a rectangle: waiting time and budget reduction are not independently adjustable, and longer waiting changes the temporal distribution of tasks and hence the match between emissions and the budget. Second, longer waiting does not guarantee lower emissions: the emissions of the 4 h group (1567.51–1610.17 tCO₂) are comparable to those of the 1–2 h groups (1555.32–1619.63 tCO₂), because the tasks are concentrated into periods with tighter capacity and power flow, which in turn crowds out the room for accommodating low-carbon energy. Third, a tight budget and strong flexibility genuinely conflict: when the budget is reduced by 3%, all the 1–2 h groups exceed the cap, which shows that in this case "giving more time" is not enough to offset "a tighter carbon constraint".

![Figure 5. Feasibility and over-cap status under waiting time and carbon-budget reduction.](figures/fig5_flexibility.png)

In Figure 5, × denotes day-ahead infeasibility, and green/orange dots denote final emissions within/over the carbon budget.

### 4.6 Sensitivity: task scale

On the single day 2023-01-04, the Alibaba task energy scaling factor is set to 0.5, 1.0, 2.0, and 5.0 (Table A4). At 0.5–2.0 full linkage is feasible, with 4.16–4.67 MWh curtailment and 2409–2510 tCO₂ emissions; without feedback, curtailment is 87.87–105.85 MWh and completion falls to 74.0%–100%. At a scaling factor of 5.0, full linkage, no-feedback, and no-budget are all infeasible, and only the fixed-task arm returns, with 45.64 MWh curtailment, 3114.33 tCO₂, and 99.72% completion.

This sensitivity analysis shows two things. First, the `energy_scale=1.0` used in this paper is a conservative choice, and the main conclusions are not obtained by upscaling the compute load. Second, the feasible region tightens as the compute load increases further, so the conclusions of this paper need to be re-examined on a larger system.

### 4.7 Tail risk

**Table 8. 50-day tail risk (CVaR95).**

| Strategy | Curtailment MWh | Emissions tCO₂ | Cost CNY |
|---|---:|---:|---:|
| Fixed-task same-objective | 223.12 | 2799.85 | 250,976.55 |
| Full linkage | 242.05 | 2770.22 | 249,322.54 |
| Flexible without feedback | 242.05 | 2770.22 | 249,322.54 |
| Full linkage without budget | 339.44 | 5350.20 | 224,725.28 |

Table 8 gives the CVaR95 over the 50 dates. The curtailment CVaR95 of full linkage is 242.05 MWh, slightly higher than the 223.12 MWh of the fixed-task strategy; its emissions CVaR95 is 2770.22 tCO₂, lower than the 2799.85 tCO₂ of the fixed-task strategy. The emissions CVaR95 of the no-budget case reaches 5350.20 tCO₂, about 1.9 times that of full linkage.

In other words, "lower average cost" hides the high-emissions risk on extreme days: the no-budget case saves about CNY 12.7 thousand per day on average, but its emissions nearly double in the 5% tail days. CVaR and the mean point in the same direction—the emissions tail risk falls when the four levers are coordinated, but not every metric is better in the tail, and the curtailment tail is in fact slightly worse.

![Figure 6. CVaR95 tail risk of the four strategies.](figures/fig11_risk.png)

Figure 6 compares the CVaR95 of the four strategies for curtailment and emissions.

### 4.8 Heat–electricity–carbon trade-off

**Table 9. Heat recovery on/off, one case each.**

| Case | Heat recovery | Strategy | Curtailment MWh | Emissions tCO₂ | Cost CNY | Completion |
|---|---|---|---|---|---|---:|
| A2 | off | Full linkage | 290.22 | 1567.09 | 192,672 | 100% |
| A2 | on | Full linkage | 253.78 | 1810.39 | 177,936 | 100% |
| A2 | off | No budget | 270.13 | 1611.50 | 186,872 | 100% |
| A2 | on | No budget | 253.78 | 1810.42 | 177,936 | 100% |
| ERA5 01-04 | off | Full linkage | 4.54 | 2409.23 | 212,586 | 100% |
| ERA5 01-04 | on | Full linkage | 4.46 | 2459.31 | 206,381 | 100% |

Waste-heat recovery lowers curtailment and cost in both single cases but raises emissions. Take A2: with heat recovery on, full linkage reduces curtailment from 290.22 MWh to 253.78 MWh and cost from CNY 192,672 to 177,936, while emissions rise from 1567.09 tCO₂ to 1810.39 tCO₂; the ERA5 01-04 case moves in the same direction (curtailment 4.54→4.46 MWh, emissions 2409.23→2459.31 tCO₂). When the thermal storage capacity is set to 0, 12, or 24 MWh, the results are almost unchanged.

This result shows that "waste-heat recovery" cannot be equated directly with "low carbon": the recovered heat replaces electric cooling, reducing electricity use and cost, but it also changes the generator output mix and pushes emissions up. It also shows that thermal storage alone is not enough to form a substantive heat–electricity coupling; only a more complete heat network (joint operation of CHP, heat exchangers, absorption cooling, and thermal storage) can give a reliable heat–carbon conclusion, and this is the boundary of the paper.

![Figure 7. Curtailment–emissions trade-off with heat recovery on and off.](figures/fig8_heat.png)

Figure 7 compares curtailment and emissions with heat recovery on and off.

### 4.9 Stress scenarios

WGAN-GP is used only to generate stress scenarios, not as a distributionally robust optimizer. A Conv1D generator is trained on 730 ERA5 daily profiles from 2022–2023 and produces 800 24 h wind/PV/temperature scenarios; after checking the mean, standard deviation, KS, MMD, and Wasserstein distance, a low-wind/high-PV extreme scenario replaces one day's renewable input to test the stress performance of the four strategies (Fig. 8, Table 10).

**Table 10. Low-wind/high-PV WGAN-GP stress case.**

| Strategy | Curtailment MWh | Emissions tCO₂ | Completion | AC |
|---|---:|---:|---:|---|
| Fixed-task same-objective | 155.60 | 2882.43 | 100% | pass |
| Full linkage | 162.29 | 2876.77 | 100% | pass |
| Flexible without feedback | 193.48 | 5509.23 | 43.80% | pass |
| Full linkage without budget | 162.36 | 3036.90 | 100% | pass |

In the extreme scenario, switching line feedback off drops task completion to 43.80% and raises emissions to 5509.23 tCO₂; full linkage still keeps 100% completion and 2876.77 tCO₂. This result is consistent with the finding in Section 4.2: the value of feedback is largest in samples where limits bind. It should be stressed that WGAN-GP is used only to generate stress scenarios and does not constitute evidence for DRO or distributionally robust optimization; the relevant parameters and scenario sources are disclosed in the same data manifest.

![Figure 8. Distribution comparison between WGAN-GP generated scenarios and historical scenarios.](figures/fig6_wgan.png)

Figure 8 compares the distributions of WGAN-GP generated scenarios and historical scenarios.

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

**Table A4. Task-energy scale sensitivity (single day, 2023-01-04).**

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

## Appendix D. List of figures and tables

| Figure/table | Content | File/location |
|---|---|---|
| Figure 1 | Framework | `paper/figures/fig1_framework.png` |
| Figure 2 | Batch B curtailment/emissions and paired differences | `paper/figures/fig2_batch_b.png` |
| Figure 3 | Line-rating scan | `paper/figures/fig3_congestion.png` |
| Figure 4 | Deviation cases | `paper/figures/fig4_deviation.png` |
| Figure 5 | Flexibility and carbon boundary | `paper/figures/fig5_flexibility.png` |
| Figure 6 | CVaR tail risk | `paper/figures/fig11_risk.png` |
| Figure 7 | Heat-recovery trade-off | `paper/figures/fig8_heat.png` |
| Figure 8 | WGAN-GP scenario distribution | `paper/figures/fig6_wgan.png` |
| Table 1 | Four strategies | Section 3.2 of this paper |
| Table 2 | Data sources | Section 3.3 of this paper |
| Table 3 | Experimental batches | Section 3.4 of this paper |
| Table 4 | Batch B main results | `paper/tables/table_b_decomposition.csv` |
| Table 5 | Batch B cost decomposition | `paper/tables/table_b_decomposition.csv` |
| Table 6 | Batch B paired statistics | `paper/tables/table_b_paired.csv` |
| Table 7 | Batch E boundary | `paper/tables/table_e_flexibility.csv` |
| Table 8 | CVaR tail risk | `results/v70_lcc_v4/risk_metrics/summary.csv` |
| Table 9 | Heat-recovery comparison | `paper/tables/table_heat_case.csv` |
| Table 10 | WGAN-GP stress scenarios | `results/v70_lcc_v4/wgan_stress1/summary.csv` |
| Table A1 | Batch A interface | `paper/tables/table_a_interface.csv` |
| Table A2 | Batch C congestion | `paper/tables/table_c_congestion.csv` |
| Table A3 | Batch D deviation | `paper/tables/table_d_deviation.csv` |
| Table A4 | Task-scale sensitivity | `paper/tables/table_s_scale_sensitivity.csv` |
