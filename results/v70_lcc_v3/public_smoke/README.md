# Public-data interface smoke

This is a smoke test, not the full 50-day public-data experiment.

- renewable input: Liu Appendix A Fig. A2 digitized first pass (`data_processed/liu_a2_curves.csv`), wind + PV-station curves; five IDC irradiance curves currently approximated as a shared PV shape;
- compute input: 30-job stratified sample from the official Alibaba cluster-trace-gpu-v2020 `pai_task_table` + `pai_job_table` + `pai_sensor_table` (`data_processed/alibaba_v2020_24h.csv`);
- energy scale: 1.000 (raw sample 35.4 MWh; scaling is a documented simulation parameter, not part of the trace);
- ERA5 not used in this smoke (CDS API credentials absent);
- forecast = realised (zero-error interface test).
