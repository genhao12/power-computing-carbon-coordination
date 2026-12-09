# English Title, Abstract and Keywords

**Title:** AC-Security-Constrained Day-Ahead and Intraday Power–Computing–Carbon Co-Optimization for Data Centers

**Abstract:** Data centers can shift computation in time and space, but the value of this flexibility depends jointly on AC security, nodal carbon signals, and task service quality. Existing day-ahead optimal-power-flow studies with carbon-emission-flow pricing are largely open-loop and can report carbon benefits from infeasible operating points. This paper develops an AC-security-constrained day-ahead and intraday power–computing–carbon co-optimization framework. A day-ahead MILP is coupled with an intraday rolling MILP, a planning-stage zero-tolerance AC sensitivity-feedback loop, and a strict execution fallback. Carbon is priced ex ante with a system-plus-DC scope: all generation emissions are charged at a dynamic price while CEF nodal intensities are retained for DC carbon responsibility and migration guidance, removing the in-network leakage of DC-only pricing. The framework is evaluated on IEEE 14-bus protocol arms M0–M4, a four-dimensional sensitivity study, 50 ERA5 days with AR(1) wind/PV forecast errors, and an IEEE 39-bus extension. Full linkage reduces regular-day emissions by 7.3% (1,215.2 to 1,126.3 tCO2) and curtailment by 16.3% (27.78 to 23.25 MWh) at 100% task completion. On a congested day emissions fall by 2.4% but curtailment rises by 1.45 MWh, documenting a real trade-off. Removing carbon pricing raises 50-day mean emissions by 201.5% and CVaR95 by 180.1%, while removing AC feedback collapses IEEE 39-bus congested-day completion from 97.86% to 74.20% and raises curtailment by 417%. All reported runs end with zero final AC-insecure slots.

**Keywords:** data center demand response; electricity–computing–carbon coupling; AC security; carbon emission flow; day-ahead and intraday optimization; renewable accommodation

**Highlights:**
- A closed-loop day-ahead/intraday MILP couples zero-tolerance AC feedback with strict fallback.
- System-plus-DC carbon pricing removes in-network leakage while keeping nodal DC signals.
- Full linkage cuts regular-day emissions by 7.3% and curtailment by 16.3% at 100% completion.
- Congestion exposes an emissions–curtailment trade-off and a 74.20% completion collapse without feedback.
- Fifty ERA5 days and IEEE 39-bus tests show tail-risk and scalability limits.

**Data and code availability:** Code, configurations, exact commands, per-run metrics, logs, figures, tables, acceptance checks, and the numeric audit report are provided in the repository. Alibaba and ERA5 raw data follow their original licenses; derived inputs and provenance are recorded. ERA5 was retrieved via the Open-Meteo archive (ERA5/ERA5-Land), and this substitution is disclosed in the manuscript.
