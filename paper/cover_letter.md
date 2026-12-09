# Cover Letter

**Manuscript title:** AC-Security-Constrained Day-Ahead and Intraday Power–Computing–Carbon Co-Optimization for Data Centers

**Journal:** Renewable Energy

**Corresponding author:** [Name], [Affiliation], [Email]

Dear Editor,

We submit the enclosed manuscript for consideration as a research article in *Renewable Energy*. The work addresses a practical gap in carbon-aware data-center operation: compute flexibility, dynamic carbon signals, and AC security are often optimized separately, so the joint value and the failure modes of coordination remain unclear.

The manuscript makes three contributions relative to the day-ahead OPF-plus-carbon-emission-flow paradigm represented by Liu et al. (*Renewable Energy*, 2026):

1. **Closed-loop architecture.** We upgrade the day-ahead open-loop formulation to a hierarchy of day-ahead MILP, intraday rolling MILP, planning-stage zero-tolerance AC sensitivity feedback, and strict execution fallback, with carbon priced ex ante under a system-plus-DC scope that removes in-network carbon leakage.
2. **Trade-off and infeasibility boundaries.** We quantify the emissions–curtailment–SLA trilemma under corridor congestion, carbon price, batch delay × migratable share, and renewable penetration, and we report the zero/one-hour deadline windows as explicit infeasibility probes rather than dropping them.
3. **Statistical robustness and scalability.** We evaluate 50 ERA5 days with AR(1) wind/PV forecast errors and an IEEE 39-bus network with six data centers, reporting mean/median/P95/CVaR95 and AC-feedback/solve-time scaling.

The main findings are conditional and, we believe, useful to both power-system and data-center researchers. On a regular IEEE 14-bus day, full linkage reduces emissions by 7.3% (1,215.2 to 1,126.3 tCO2) and curtailment by 16.3% (27.78 to 23.25 MWh) at 100% completion. On a congested day, emissions fall by 2.4% but curtailment rises by 1.45 MWh. Across 50 days, removing carbon pricing raises mean emissions by 201.5% and CVaR95 by 180.1%. On the congested IEEE 39-bus case, removing AC feedback collapses task completion from 97.86% to 74.20% and raises curtailment by 417%. All reported runs end with zero final AC-insecure slots.

We disclose the boundaries of the study. ERA5 was retrieved through the Open-Meteo archive (ERA5/ERA5-Land) because CDS credentials were unavailable; IEEE 39-bus generator costs, emission factors, and ramps are labelled substitute values; the main model is electric–computing–carbon only, and electric–heat coupling is not included; and the risk-aware arm is a WGAN-guided day-ahead reserve, not a full two-stage Wasserstein DRO. Code, configurations, per-run metrics, figures, tables, acceptance checks, and a numeric audit report are provided with the submission.

The manuscript is original, is not under consideration elsewhere, and all authors approve the submission. We declare no competing interests.

Sincerely,

[Name], on behalf of all authors
