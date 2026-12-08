# Cover Letter

**Manuscript title:** Risk-Constrained Electricity–Computing–Heat–Carbon Co-Scheduling for Data Centers: A Public-Data IEEE 14-Bus Study

**Corresponding author:** [Name], [Affiliation], [Email]

Dear Editor,

We submit the enclosed manuscript for consideration as a research article. The work addresses a practical gap in data-center demand response: compute flexibility, nodal carbon signals, system carbon budgets, and AC line feedback are often studied separately, so their joint value and their failure modes are unclear.

The manuscript makes three contributions:

1. It builds a traceable public-data benchmark on the IEEE 14-bus system, combining 30 jobs from the Alibaba cluster-trace-gpu-v2020, 50 ERA5 days, and the Liu Appendix-A A2 curves.
2. It places four strategies under one rolling day-ahead/intraday entry point and the same final AC acceptance rule, so the comparison is not confounded by different security standards.
3. It reports paired statistics over 50 days plus congestion, deviation, and flexibility–carbon boundary experiments, including negative and infeasible cases rather than only favorable single-day results.

The main finding is conditional: full linkage reduces paired median curtailment by 87.11 MWh and emissions by 741.79 tCO₂ across 50/50 days, but increases cost and is not uniformly better than the no-budget case, which has lower cost but a task-completion rate of 82.13%. Line feedback matters when lines bind; the fixed-task strategy is not automatically lower-carbon; and zero waiting is infeasible under site capacity. We believe these boundary results are useful to both power-system and data-center researchers.

We have disclosed all data substitutions: ERA5 was retrieved through the Open-Meteo archive (ERA5/ERA5-Land) because CDS credentials were unavailable; the five IDC irradiance curves in Liu A2 overlap in the source figure and are approximated; the compute-side deviation case is a task-energy proxy rather than a strict forecast/realized separation. Code, configurations, commands, logs, per-run metrics, figures, tables, and an acceptance report are provided.

The manuscript is original, is not under consideration elsewhere, and all authors approve the submission. We declare no competing interests.

Sincerely,

[Name], on behalf of all authors
