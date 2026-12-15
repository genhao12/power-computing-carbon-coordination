# Cost breakdown of M0-M4 (5-DC base and stress cases)

All cost items are the frozen `summary.csv` / `metrics.json` values. `landed_subtotal_cny` is the reported objective cost basis (generation + server + storage + migration); the carbon-price term is a derived accounting term (the model prices emissions ex ante rather than adding the price bill to the dispatch cost). `grand_total_incl_carbon_cny` = landed cost (with SLA) + carbon-price term and is labelled **derived**.

## Base case

| Item | M0 benchmark | M1 fixed-task | M2 no-carbon | M3 no-AC-feedback | M4 linked (proposed) |
|---|---|---|---|---|---|
| Generation cost (CNY) | 113400 | 167344 | 110799 | 159994 | 163629 |
| Server cost (CNY) | 38873 | 54453 | 39343 | 39316 | 39316 |
| Storage / cooling cost (CNY) | 0.0 | 746.9 | 344.4 | 689.6 | 766.2 |
| Migration overhead (CNY) | 0.0 | 0.0 | 114.0 | 156.8 | 157.6 |
| Landed subtotal (CNY) | 152273 | 222544 | 150600 | 200157 | 203869 |
| Carbon-price term, derived (CNY) | 0 | 198847 | 0 | 191517 | 187213 |
| SLA penalty (CNY) | 0.0 | 0.0 | 0.0 | 74216.7 | 0.0 |
| Derived grand total (CNY) | 152273 | 421391 | 150600 | 465891 | 391081 |
| Generation share (%) | 74.5 | 39.7 | 73.6 | 34.3 | 41.8 |
| Server share (%) | 25.5 | 12.9 | 26.1 | 8.4 | 10.1 |
| Storage share (%) | 0.00 | 0.18 | 0.23 | 0.15 | 0.20 |
| Migration share (%) | 0.00 | 0.00 | 0.08 | 0.03 | 0.04 |
| Carbon-price share (%) | 0.0 | 47.2 | 0.0 | 41.1 | 47.9 |
| Cost per DC MWh (CNY/MWh) | 165.1 | 216.6 | 162.2 | 223.9 | 217.6 |

## Stress case

| Item | M1 fixed-task | M3 no-AC-feedback | M4 linked (proposed) |
|---|---|---|---|
| Generation cost (CNY) | 160692 | 155197 | 157075 |
| Server cost (CNY) | 51282 | 38646 | 38646 |
| Storage / cooling cost (CNY) | 1069.1 | 1203.7 | 1228.0 |
| Migration overhead (CNY) | 0.0 | 127.3 | 125.4 |
| Landed subtotal (CNY) | 213043 | 195174 | 197074 |
| Carbon-price term, derived (CNY) | 198828 | 215688 | 200032 |
| SLA penalty (CNY) | 0.0 | 50785.0 | 0.0 |
| Derived grand total (CNY) | 411871 | 461647 | 397106 |
| Generation share (%) | 39.0 | 33.6 | 39.6 |
| Server share (%) | 12.5 | 8.4 | 9.7 |
| Storage share (%) | 0.26 | 0.26 | 0.31 |
| Migration share (%) | 0.00 | 0.03 | 0.03 |
| Carbon-price share (%) | 48.3 | 46.7 | 50.4 |
| Cost per DC MWh (CNY/MWh) | 228.2 | 229.3 | 229.1 |

Reading notes

- M0 is the fixed-load benchmark: no storage dispatch, no migration and no carbon price, so those columns are exactly zero.

- The stress case runs M1 / M3 / M4 only (no M0 / M2), matching the 3-DC stress study.

- In the base case migration overhead stays below 0.3 % of the landed cost; in the stress case it is ~0.06 % of the landed M4 cost.
