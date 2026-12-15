# 5-DC migration and server-side mechanism indicators (base / stress)

The migration matrix joins the frozen `task_schedule.csv` (executed energy by site and slot) to `tasks.csv` (origin site). The diagonal is the energy executed at the origin site; off-diagonal entries are cross-site migration (MWh). `turnaround_h = finish slot - arrival slot`; `lateness_h = max(0, finish slot - deadline slot)`. No simulation is involved.

## Base case

### Migration matrix, M1 fixed-task (MWh)

| From \ To | DC-NW | DC-N | DC-C | DC-S | DC-E | Origin total |
|---|---|---|---|---|---|---|
| DC-NW | 66.27 | 0.00 | 0.00 | 0.00 | 0.00 | 66.27 |
| DC-N | 0.00 | 84.59 | 0.00 | 0.00 | 0.00 | 84.59 |
| DC-C | 0.00 | 0.00 | 69.97 | 0.00 | 0.00 | 69.97 |
| DC-S | 0.00 | 0.00 | 0.00 | 61.10 | 0.00 | 61.10 |
| DC-E | 0.00 | 0.00 | 0.00 | 0.00 | 74.53 | 74.53 |
| **Destination total** | 66.27 | 84.59 | 69.97 | 61.10 | 74.53 | **356.45** |

### Migration matrix, M4 linked (MWh)

| From \ To | DC-NW | DC-N | DC-C | DC-S | DC-E | Origin total |
|---|---|---|---|---|---|---|
| DC-NW | 15.61 | 0.00 | 35.93 | 0.00 | 14.72 | 66.27 |
| DC-N | 4.41 | 20.19 | 28.34 | 10.54 | 21.11 | 84.59 |
| DC-C | 4.84 | 15.03 | 20.20 | 29.90 | 0.00 | 69.97 |
| DC-S | 0.00 | 0.00 | 9.13 | 41.60 | 10.37 | 61.10 |
| DC-E | 0.00 | 26.73 | 10.12 | 0.00 | 37.68 | 74.53 |
| **Destination total** | 24.86 | 61.95 | 103.71 | 82.05 | 83.88 | **356.45** |

### Task delay and throughput

| Mode | Tasks | Batch (MWh) | Migrated (MWh) | Migrated share | Migrated tasks | Turnaround mean / max (h) | Max lateness (h) | On time |
|---|---|---|---|---|---|---|---|---|
| M1 fixed-task | 87 | 356.45 | 0.00 | 0.0 % | 0 / 87 | 0.00 / 0 | 0 | 87 |
| M3 no-AC-feedback | 30 | 356.45 | 194.09 | 54.5 % | 19 / 30 | 3.57 / 7 | 0 | 27 |
| M4 linked (proposed) | 30 | 356.45 | 221.18 | 62.0 % | 19 / 30 | 3.63 / 7 | 0 | 30 |

### Active servers per site

| Site | M1 mean | M4 mean | Mean change | M1 peak | M4 peak | Peak change | M1 server-h | M4 server-h | server-h change |
|---|---|---|---|---|---|---|---|---|---|
| DC-NW | 678.0 | 321.5 | -52.6% | 1200 | 499 | -58.4% | 16272 | 7716 | -52.6% |
| DC-N | 904.8 | 575.2 | -36.4% | 1400 | 1400 | +0.0% | 21714 | 13806 | -36.4% |
| DC-C | 905.0 | 772.0 | -14.7% | 1053 | 1379 | +31.0% | 21720 | 18528 | -14.7% |
| DC-S | 782.8 | 651.2 | -16.8% | 1142 | 1200 | +5.1% | 18786 | 15630 | -16.8% |
| DC-E | 854.8 | 658.5 | -23.0% | 1200 | 1198 | -0.2% | 20514 | 15804 | -23.0% |

## Stress case

### Migration matrix, M1 fixed-task (MWh)

| From \ To | DC-NW | DC-N | DC-C | DC-S | DC-E | Origin total |
|---|---|---|---|---|---|---|
| DC-NW | 56.18 | 0.00 | 0.00 | 0.00 | 0.00 | 56.18 |
| DC-N | 0.00 | 68.39 | 0.00 | 0.00 | 0.00 | 68.39 |
| DC-C | 0.00 | 0.00 | 58.65 | 0.00 | 0.00 | 58.65 |
| DC-S | 0.00 | 0.00 | 0.00 | 52.73 | 0.00 | 52.73 |
| DC-E | 0.00 | 0.00 | 0.00 | 0.00 | 61.69 | 61.69 |
| **Destination total** | 56.18 | 68.39 | 58.65 | 52.73 | 61.69 | **297.63** |

### Migration matrix, M4 linked (MWh)

| From \ To | DC-NW | DC-N | DC-C | DC-S | DC-E | Origin total |
|---|---|---|---|---|---|---|
| DC-NW | 37.14 | 0.00 | 9.13 | 0.00 | 9.91 | 56.18 |
| DC-N | 5.52 | 48.70 | 5.72 | 8.45 | 0.00 | 68.39 |
| DC-C | 2.01 | 7.82 | 32.13 | 16.69 | 0.00 | 58.65 |
| DC-S | 8.78 | 0.00 | 3.60 | 37.27 | 3.08 | 52.73 |
| DC-E | 0.00 | 0.00 | 8.29 | 13.53 | 39.86 | 61.69 |
| **Destination total** | 53.44 | 56.52 | 58.88 | 75.94 | 52.85 | **297.63** |

### Task delay and throughput

| Mode | Tasks | Batch (MWh) | Migrated (MWh) | Migrated share | Migrated tasks | Turnaround mean / max (h) | Max lateness (h) | On time |
|---|---|---|---|---|---|---|---|---|
| M1 fixed-task | 63 | 297.63 | 0.00 | 0.0 % | 0 / 63 | 0.00 / 0 | 0 | 63 |
| M3 no-AC-feedback | 30 | 297.63 | 104.04 | 35.0 % | 15 / 30 | 4.50 / 8 | 0 | 25 |
| M4 linked (proposed) | 30 | 297.63 | 102.53 | 34.4 % | 15 / 30 | 4.50 / 8 | 0 | 30 |

### Active servers per site

| Site | M1 mean | M4 mean | Mean change | M1 peak | M4 peak | Peak change | M1 server-h | M4 server-h | server-h change |
|---|---|---|---|---|---|---|---|---|---|
| DC-NW | 710.2 | 512.5 | -27.8% | 1200 | 1200 | +0.0% | 17046 | 12300 | -27.8% |
| DC-N | 937.2 | 569.0 | -39.3% | 1400 | 1400 | +0.0% | 22494 | 13656 | -39.3% |
| DC-C | 792.2 | 589.2 | -25.6% | 1400 | 1206 | -13.9% | 19014 | 14142 | -25.6% |
| DC-S | 685.8 | 718.0 | +4.7% | 1200 | 1068 | -11.0% | 16458 | 17232 | +4.7% |
| DC-E | 759.5 | 539.0 | -29.0% | 1200 | 1200 | +0.0% | 18228 | 12936 | -29.0% |

Notes

- The fixed-task arm (M1) pins every batch job to its origin site, so its migration matrix is diagonal by construction; the base case re-partitions the daily batch into 87 local jobs.

- The linked arm (M4) defers part of the batch demand but never misses a deadline: max lateness is 0 h in every 5-DC arm.
