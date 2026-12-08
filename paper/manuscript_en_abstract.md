# English Title, Abstract and Keywords

**Title:** Risk-Constrained Electricity–Computing–Heat–Carbon Co-Scheduling for Data Centers: A Public-Data IEEE 14-Bus Study

**Abstract:** Data centers are spatially and temporally flexible, yet their dispatch is jointly constrained by nodal carbon intensity, system carbon budgets, and AC security. Existing studies often treat compute flexibility, nodal carbon signals, carbon budgets, and line feedback separately. This paper builds an integrated electricity–computing–carbon dispatch model on the IEEE 14-bus system, combining day-ahead/intraday rolling optimization, nodal carbon intensity and carbon responsibility, compute-load feedback, renewable accommodation, a system carbon budget, and AC line feedback in one entry point. A public-data case is constructed from 30 traceable jobs in the Alibaba cluster-trace-gpu-v2020, 50 ERA5 days, and the Liu Appendix-A A2 curves. Four strategies—fixed-task same-objective, flexible without feedback, full linkage, and full linkage without a carbon budget—are evaluated in five batches (410 primary runs).

Full linkage reduces the paired median curtailment by 87.11 MWh and emissions by 741.79 tCO₂ relative to the no-budget case across 50 days, winning on 50/50 days, at an average cost increase of about CNY 12.7 thousand. Without the carbon budget, the task completion rate drops to 82.13%. Line feedback substantially reduces curtailment and protects task completion in the A2, congestion, and deviation batches; on the 50 ERA5 days no line limit is binding, so feedback-on and feedback-off coincide. The fixed-task same-objective strategy is not automatically lower-carbon: its mean emissions are 2300.85 tCO₂ versus 2268.33 tCO₂ for full linkage. The flexibility–carbon boundary experiment shows that zero waiting is infeasible for all three budget levels, 1–2 h is feasible but often exceeds the cap at 3%/6% reduction, and 4 h exceeds the cap even without reduction. The four-lever coupling is therefore conditionally beneficial: gains in curtailment and emissions are paid for by cost, task service, and feasibility, and the carbon budget also changes AC fallback paths.

**Keywords:** electricity–computing–carbon coupling; compute flexibility; nodal carbon intensity; carbon budget; AC power flow; public data; IEEE 14-bus

**Highlights:**
- Four levers are co-scheduled in a single rolling MILP/AC entry point on IEEE 14-bus.
- A traceable public-data benchmark uses Alibaba GPU-v2020, 50 ERA5 days, and Liu A2.
- Full linkage cuts median curtailment by 87.11 MWh and emissions by 741.79 tCO₂.
- No budget is cheaper but cuts task completion to 82.13%; line feedback binds only when lines bind.
- Zero waiting is infeasible; fixed-task is not automatically lower-carbon.

**Data and code availability:** Code, configurations, exact commands, per-run metrics, logs, figures, tables, and an acceptance report are provided in the supplementary package. Alibaba and ERA5 raw data follow their original licenses; derived inputs and SHA256 manifests are included. ERA5 was retrieved via the Open-Meteo archive (ERA5/ERA5-Land); this substitution is disclosed in the manuscript.
