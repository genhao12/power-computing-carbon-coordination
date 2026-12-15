# Migration and server-side mechanism indicators (base / stress)

Flow matrix entries are the batch energy executed away from the origin site, derived by joining the frozen `task_schedule.csv` with `tasks.csv` (origin site).  `turnaround_h = finish slot - arrival slot`; `lateness_h = max(0, finish slot - deadline slot)`.  Both are exact partitions of the landed schedule, no simulation involved.

## Base case

### Migration flow matrix (MWh)

| From \ To | DC-N | DC-C | DC-S | Row total |
|---|---|---|---|---|
| DC-N | – | 29.63 | 41.42 | 71.05 |
| DC-C | 11.86 | – | 22.14 | 34.00 |
| DC-S | 17.11 | 57.00 | – | 74.11 |
| Column total | 28.97 | 86.63 | 63.56 | **179.15** |

### Task delay and throughput

| Mode | Tasks | Batch (MWh) | Migrated (MWh) | Migrated share | Migrated tasks | Turnaround mean / max (h) | Max lateness (h) | On time |
|---|---|---|---|---|---|---|---|---|
| M1 fixed-task | 62 | 362.49 | 0.00 | 0.0 % | 0 | 0.00 / 0 | 0 | 62 |
| M4 linked (proposed) | 30 | 362.49 | 179.15 | 49.4 % | 16 | 4.00 / 8 | 0 | 30 |

### Active servers per site

| Site | M1 mean | M4 mean | Mean change | M1 peak | M4 peak | Peak change |
|---|---|---|---|---|---|---|
| DC-N | 1247 | 734 | -41.1 % | 1526 | 1039 | -31.9 % |
| DC-C | 1354 | 1243 | -8.3 % | 2200 | 2123 | -3.5 % |
| DC-S | 1387 | 893 | -35.6 % | 1800 | 1800 | +0.0 % |

## Stress case

### Migration flow matrix (MWh)

| From \ To | DC-N | DC-C | DC-S | Row total |
|---|---|---|---|---|
| DC-N | – | 9.54 | 7.55 | 17.09 |
| DC-C | 22.46 | – | 10.65 | 33.10 |
| DC-S | 19.32 | 9.91 | – | 29.22 |
| Column total | 41.78 | 19.44 | 18.20 | **79.42** |

### Task delay and throughput

| Mode | Tasks | Batch (MWh) | Migrated (MWh) | Migrated share | Migrated tasks | Turnaround mean / max (h) | Max lateness (h) | On time |
|---|---|---|---|---|---|---|---|---|
| M1 fixed-task | 37 | 206.93 | 0.00 | 0.0 % | 0 | 0.00 / 0 | 0 | 37 |
| M4 linked (proposed) | 21 | 206.93 | 79.42 | 38.4 % | 8 | 4.19 / 7 | 0 | 21 |

### Active servers per site

| Site | M1 mean | M4 mean | Mean change | M1 peak | M4 peak | Peak change |
|---|---|---|---|---|---|---|
| DC-N | 1058 | 892 | -15.7 % | 1520 | 2307 | +51.8 % |
| DC-C | 1157 | 694 | -40.0 % | 2178 | 1575 | -27.7 % |
| DC-S | 945 | 671 | -28.9 % | 1259 | 1481 | +17.6 % |

Notes

- M1 pins every batch job to its origin site (the fixed-task arm re-partitions the same daily batch energy into 62 local jobs for the base case), so its flow matrix is structurally zero and its turnaround is 0 h.

- M4 defers part of the batch demand (mean turnaround ≈ 4 h) but never misses a deadline: max lateness is 0 h in both cases.
