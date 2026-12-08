# Mock Peer Review and Author Response

## Reviewer 1

**R1.1 (major). The paper claims public-data evidence but uses Open-Meteo ERA5-derived data rather than raw CDS ERA5. This should be either replaced or clearly framed as a limitation.**

Response: We agree and have made this a first-order disclosure, not a footnote. The manuscript states that CDS API credentials were unavailable, that the ERA5/ERA5-Land reanalysis was retrieved through the Open-Meteo archive, and that this is not raw CDS NetCDF. The data manifest records the source and hashes. We do not claim raw-CDS reproducibility. If the editor requires raw CDS, the ERA5 input layer can be replaced without changing the model interface; Batch B/C/D would need to be rerun.

**R1.2 (major). The five IDC A2 irradiance curves are approximated by a shared shape; this undermines the "Liu A2 validation".**

Response: We have narrowed the claim: A2 is used for interface validation (Batch A) and the two renewable sets are compared only for directional consistency. The main quantitative claims use the 50 ERA5 days. The shared-shape approximation is stated in the abstract, data table, method section, and limitations. We do not describe A2 as an exact reproduction.

**R1.3 (major). A 30-job sample at energy_scale=1.0 is too small to support system-level conclusions.**

Response: The paper now reports the raw sample (35.4 MWh), states that it is a trace sample not full campus load, and adds a 0.5/1/2/5 scale sensitivity. At 5.0, the flexible arms become infeasible, which supports the conservative choice of 1.0. We agree that larger-scale (IEEE 118 or provincial) tests are needed before operational claims; this is in the limitations.

**R1.4 (major). The compute-side forecast-error case is not a true forecast/realized separation.**

Response: Correct. We have renamed the case as a task-energy deviation proxy and explicitly state that v3 does not separate task forecast and execution values. We do not use it to claim a strict two-sided forecast-error result. A proper two-stage task forecast layer is left for future work.

**R1.5 (minor). Why does the no-budget case have a lower cost but a lower completion rate?**

Response: The no-budget arm minimizes cost without the carbon cap; in this case it selects a dispatch that triggers more AC fallback and task shedding. The linked arm's carbon budget changes unit commitment and power-flow paths, reducing fallback. We present this as an empirical mechanism, not a universal law; the cost/SLA accounting is explained in Section 2.8 and Section 5.3.

**R1.6 (minor). The line-feedback result is null in Batch B; is the experiment informative?**

Response: Yes, but conditionally. Batch B has sufficient line margin, so feedback has no object; A2, C, and D provide binding cases. We report the null result and explain it rather than selecting only binding days.

**R1.7 (minor). Statistical inference from 50 days is limited.**

Response: We use paired median differences, 5000-resample bootstrap 95% CI, and Wilcoxon signed-rank tests; the conclusions are framed as mechanism-level evidence. We agree that multi-year and multi-system replication is needed for generalizability.

**R1.8 (minor). The fixed-task strategy is only slightly different from full linkage; is the comparison meaningful?**

Response: The paired differences are small but statistically distinguishable over 50 days (median emissions +2.82 tCO₂, median curtailment −0.11 MWh). We interpret this as "fixed tasks do not automatically lower carbon", not as a large effect. The result is consistent with the task windows being relatively wide in this case.

## Reviewer 2

**R2.1. Novelty relative to Liu et al. is unclear.**

Response: The paper does not claim a new optimization algorithm. Its contribution is a public-data, four-lever benchmark under one entry point and the same AC rule, with paired statistics and explicit negative/boundary cases. The relation to Liu et al. is stated in Section 1 and Section 5.2.

**R2.2. The AC feedback is heuristic, not an AC-OPF; does it support the "AC feedback" claim?**

Response: We describe it as a heuristic redispatch with a final AC check, not a global AC-OPF. The claim is limited to "AC line feedback as implemented"; the limitation is explicit. A full AC-OPF/scenario-based extension is future work.

**R2.3. The carbon budget is calibrated from a fixed-task no-budget reference; is this fair?**

Response: It is a deliberate choice to avoid using the flexible no-budget arm's ex-post emissions. The reference is run before the budget arms and recorded per date. The remaining limitation is that $E^{ref}$ is data-dependent; this is stated.

**R2.4. Figures and tables are sufficient for a submission, but the manuscript needs language editing.**

Response: The English manuscript is provided as a full draft; it should still receive professional language editing and target-journal formatting before submission.

## Summary

The revised package keeps the following claims:

- Full linkage improves curtailment and emissions on 50/50 paired days, at a cost.
- No-budget is cheaper but has lower task completion; line feedback matters when lines bind.
- Fixed tasks are not automatically lower-carbon; zero waiting is infeasible.

It does **not** claim:

- exact reproduction of Liu's numerical results;
- raw-CDS ERA5 reproducibility;
- exact digitization of the five IDC A2 curves;
- a strict task forecast/realized experiment;
- universal validity beyond the IEEE 14-bus, 50-day, 30-job case.
