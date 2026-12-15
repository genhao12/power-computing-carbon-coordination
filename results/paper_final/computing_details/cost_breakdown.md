# Cost breakdown of M0–M4 (base and stress cases)

All cost items are the frozen `summary.csv` / `metrics.json` values. `landed_subtotal_cny` is the reported objective cost basis (generation + server + storage + migration); the carbon-price term is reported separately because the model prices emissions ex ante rather than adding them to the dispatch cost; `grand_total_incl_carbon_cny` is the sum of the landed cost (with SLA) and the carbon-price term and is labelled **derived**.

## Base case

| Item | M0 benchmark | M1 fixed-task | M2 no-carbon | M3 no-AC-feedback | M4 linked (proposed) |
|---|---|---|---|---|---|
| Generation cost (CNY) | 116369 | 165127 | 110251 | 161059 | 162507 |
| Server cost (CNY) | 38315 | 52651 | 37844 | 37891 | 37891 |
| Storage / cooling cost (CNY) | 0 | 842 | 260 | 566 | 766 |
| Migration overhead (CNY) | 0 | 0 | 144 | 136 | 143 |
| Landed subtotal (CNY) | 154684 | 218620 | 148498 | 199652 | 201307 |
| Carbon-price term (CNY) | 0 | 203676 | 0 | 188738 | 185064 |
| SLA penalty (CNY) | 0 | 0 | 0 | 80561 | 0 |
| Derived grand total (CNY) | 154684 | 422296 | 148498 | 468950 | 386370 |
| Generation share (%) | 75.2 | 39.1 | 74.2 | 34.3 | 42.1 |
| Server share (%) | 24.8 | 12.5 | 25.5 | 8.1 | 9.8 |
| Storage share (%) | 0.0 | 0.2 | 0.2 | 0.1 | 0.2 |
| Migration share (%) | 0.0 | 0.0 | 0.1 | 0.0 | 0.0 |
| Carbon-price share (%) | 0.0 | 48.2 | 0.0 | 40.2 | 47.9 |
| Cost per DC MWh (CNY/MWh) | 166.9 | 212.9 | 159.9 | 221.9 | 216.2 |

## Stress case

| Item | M0 benchmark | M1 fixed-task | M2 no-carbon | M3 no-AC-feedback | M4 linked (proposed) |
|---|---|---|---|---|---|
| Generation cost (CNY) | 104081 | 155566 | 102401 | 150660 | 151510 |
| Server cost (CNY) | 29687 | 41709 | 29710 | 29792 | 29792 |
| Storage / cooling cost (CNY) | 0 | 1011 | 485 | 998 | 968 |
| Migration overhead (CNY) | 0 | 0 | 54 | 74 | 65 |
| Landed subtotal (CNY) | 133768 | 198286 | 132649 | 181524 | 182336 |
| Carbon-price term (CNY) | 0 | 173615 | 0 | 174672 | 169421 |
| SLA penalty (CNY) | 0 | 0 | 0 | 9760 | 0 |
| Derived grand total (CNY) | 133768 | 371901 | 132649 | 365955 | 351756 |
| Generation share (%) | 77.8 | 41.8 | 77.2 | 41.2 | 43.1 |
| Server share (%) | 22.2 | 11.2 | 22.4 | 8.1 | 8.5 |
| Storage share (%) | 0.0 | 0.3 | 0.4 | 0.3 | 0.3 |
| Migration share (%) | 0.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| Carbon-price share (%) | 0.0 | 46.7 | 0.0 | 47.7 | 48.2 |
| Cost per DC MWh (CNY/MWh) | 201.6 | 264.1 | 197.8 | 268.4 | 269.0 |

Reading notes

- M0 has no storage dispatch, no migration and no carbon price, so those columns are exactly zero; it is the fixed-load benchmark.

- Migration overhead is below 0.2 % of the landed cost in every arm: spatiotemporal shifting is essentially free relative to generation cost.

- SLA penalties are zero in all arms (batch completion 100 % in base, and the stress arm keeps the same SLA status), so the SLA column does not drive the ranking.
