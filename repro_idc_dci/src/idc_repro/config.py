"""Master parameter set for the reproduction of

    T. Liu, R. Yan, J. Zhang, J. Fan, G. Yan, P. Li,
    "Harnessing dynamic carbon intensity for energy-data co-optimization in
    internet data centers", Renewable Energy 256 (2026) 124626.

Every entry is tagged with the source in the paper:

    [T1] Table 1   plant / line parameters
    [T2] Table 2   IT equipment parameters
    [T3] Table 3   power unit parameters of one IDC
    [T4] Table 4   electricity and carbon prices
    [T5] Table 5   case definition
    [A1] Fig. A1   per-unit load-type profiles  (digitised)
    [A2] Fig. A2   irradiance / wind speed      (digitised)
    [A3] Fig. A3   data load requests           (digitised)
    [F5] Fig. 5    IDC power balance in MW
    [F6] Fig. 6    processed data and active servers
    [X]  not stated in the paper -> documented reconstruction assumption

See docs/02_assumptions.md for the reasoning behind every [X] entry and
docs/03_unit_reconciliation.md for the parameter reconciliation that the
paper's own figures force (notably the CPU service rate).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

HOURS = list(range(1, 25))          # the paper's figures plot t = 1..24

# ---------------------------------------------------------------------------
# [T4] time-of-use tariff, Yuan/kWh
# ---------------------------------------------------------------------------
TOU_BANDS = {
    "valley": dict(hours=(24, 1, 2, 3, 4, 5, 6, 7), price=0.475),
    "flat": dict(hours=(8, 12, 13, 14, 15, 16, 17, 18), price=0.903),
    "peak": dict(hours=(9, 10, 11, 19, 20, 21, 22, 23), price=1.346),
}
CARBON_PRICE = 150.0                 # [T4] Yuan/tCO2


def tou_price(t: int) -> float:
    for band in TOU_BANDS.values():
        if t in band["hours"]:
            return band["price"]
    raise KeyError(t)


VALLEY_HOURS = set(TOU_BANDS["valley"]["hours"])
PEAK_HOURS = set(TOU_BANDS["peak"]["hours"])

# ---------------------------------------------------------------------------
# [T1] grid: 5 generating units, one uniform line rating
# ---------------------------------------------------------------------------
# bus: (capacity MW, carbon intensity tCO2/MWh, fuel)
GENERATORS = {
    1: dict(kind="coal", cap=20.0, ci=0.944),
    2: dict(kind="gas", cap=10.0, ci=0.479),
    3: dict(kind="pv", cap=20.0, ci=0.0),
    6: dict(kind="coal", cap=20.0, ci=0.944),
    8: dict(kind="wind", cap=15.0, ci=0.0),
}
LINE_RATING_MW = 13.0                # [T1] "Transmission line ... 13"

# Variable generation cost of the dispatchable units, Yuan/MWh.
# [X] the paper reports no fuel cost; these values set the merit order
#     renewables -> coal -> gas, which is what Fig. B1 shows.
FUEL_COST = {"coal": 320.0, "gas": 560.0, "pv": 0.0, "wind": 0.0}

# ---------------------------------------------------------------------------
# [T2] IT equipment
# ---------------------------------------------------------------------------
P_PEAK_MW = 0.00075                  # 750 W per server
P_IDLE_MW = 0.00030                  # 300 W per server
N_SERVERS = 10_000                   # servers per IDC
U_MAX = 0.9                          # max CPU utilisation
T_MAX_S = 0.1                        # SLA delay, s
LAMBDA_TABLE = 72_000.0              # [T2] nominal CPU service rate, 1/h
# Reconciled effective CPU service rate, 1/h.  See docs/03_unit_reconciliation.md:
# with the tabulated 72 000 the supplementary data scale (10^7 requests/h) gives
# an IDC load of ~0.11 MW, whereas Fig. 5 shows ~1 MW per IDC; the ratio of the
# processed data to the active-server count in Fig. 6 implies ~5 000.
LAMBDA_EFF = 7_000.0
# working unit of the data volume: 1 unit = 10^6 requests per hour
REQ_PER_UNIT = 1e6
IT_HEAT_EFF = 0.97                   # [T2] electricity-to-heat efficiency
BATCH_DELAY_MAX = 2                  # [T2] maximum delay time of batch data, h
INTERACTIVE_SHARE = 0.7              # 7:3 split stated in Section 4
CS_START_STOP = 0.015                # [T2] server start/stop cost, Yuan/time

# ---------------------------------------------------------------------------
# [T3] power units inside one IDC
# ---------------------------------------------------------------------------
Q_PV = 1.5                           # MW
EES_CAP = 1.5                        # MWh
EES_EFF = 0.95
EES_SOC_MIN = 0.15                   # MWh  (Table 3 lower limit)
EES_SOC_MAX = 1.35                   # MWh  (Table 3 upper limit)
EES_SOC_INIT = 0.15
AC_CAP = 5.5                         # MW electric
AC_COP = 5.0                         # cooling efficiency
IS_CAP = 1.5                         # MWh
IS_SOC_MIN = 0.15
IS_SOC_MAX = 1.35
IS_SOC_INIT = 0.15
IS_LOSS = 0.03                       # self-cooling loss coefficient
IS_MAKING_EFF = 0.92                 # cooling efficiency (ice making)
IS_MELTING_EFF = 0.92
# maintenance costs, Yuan per unit throughput [T3]
C_PV_MAINT = 10.0                    # Yuan/MW
C_EES_MAINT = 83.0                   # Yuan/MW
C_AC_MAINT = 9.7                     # Yuan/MWh
C_IS_MAINT = 20.0                    # Yuan/MWh

# PV model constants, Eq. (15)-(16)  [T3]/[40]
PV_MODULE_EFF = 0.18
PV_TEMP_COEF = -0.0045               # 1/K
PV_T_STD = 25.0                      # degC
PV_T_SURF_STD = 45.0                 # degC
PV_T_AMB_STD = 25.0                  # degC
G_STD = 1.0                          # kW/m2

# ---------------------------------------------------------------------------
# [A2] wind power conversion
# ---------------------------------------------------------------------------
# [X] the paper gives wind *speed* only; a standard cubic power curve with
#     cut-in 3 m/s, rated 12 m/s, cut-out 25 m/s is used.
WIND_CUT_IN = 3.0
WIND_RATED = 12.0
WIND_CUT_OUT = 25.0

# ---------------------------------------------------------------------------
# IDC -> bus placement
# ---------------------------------------------------------------------------
# [X] Section 4.2 places IDC 2 next to the PV station and IDC 3 next to the
#     wind farm; the remaining three IDCs sit on load buses.
IDC_BUS = {1: 4, 2: 3, 3: 8, 4: 11, 5: 14}

# ---------------------------------------------------------------------------
# non-IDC demand
# ---------------------------------------------------------------------------
# [X] the paper only supplies per-unit load shapes (Fig. A1); the bus-level
#     peak demand below reproduces a system whose peak load is compatible with
#     the 13 MW line rating and the 85 MW installed capacity.
LOAD_TYPE_OF_BUS = {
    2: "Commerce", 5: "Resident", 6: "Industry",
    9: "Commerce", 10: "Commerce", 12: "Resident", 13: "Resident",
}
PEAK_DEMAND_MW = {
    2: 6.0,      # Commerce
    5: 3.0,      # Resident
    6: 19.5,     # Industry
    9: 7.5,      # Commerce
    10: 3.75,    # Commerce
    12: 2.25,    # Resident
    13: 6.0,     # Resident
}                       # total 48.0 MW of non-IDC peak demand

# ---------------------------------------------------------------------------
# data volume reconciliation
# ---------------------------------------------------------------------------
# [A3] plots requests in units of 1e7; [F6] then shows ~6.5 in the same unit at
# the busiest hour together with ~16 500 active servers.  Multiplying the
# digitised Fig. A3 by this factor gives the data volume actually used by the
# model (see docs/03_unit_reconciliation.md).
DATA_SCALE = 0.93

# ---------------------------------------------------------------------------
# optimisation
# ---------------------------------------------------------------------------
CARBON_MODE = "cef"                  # 'cef' | 'average'
CYCLIC_STORAGE = True
P_GRID_MAX_MW = 12.0
CV_TOL = 1e-6                        # convergence threshold on delta e
CV_MAX_ITER = 40
CV_DAMPING = 0.5                     # damped fixed-point update on e
# negligible data-movement penalty, Yuan per data unit (10^6 requests); it only
# removes the LP degeneracy of the fleet-wide allocation of Eq. (2)
TRANSFER_PENALTY = 0.01


@dataclass
class CaseSwitch:
    """[T5] one of the eight cases."""
    name: int
    power: bool          # EES dispatch
    cooling: bool        # ice-storage air-conditioner
    data: bool           # spatio-temporal data dispatch
    carbon: bool         # carbon-aware second stage

    @property
    def label(self) -> str:
        return f"Case {self.name}"


CASES = {c.name: c for c in [
    CaseSwitch(1, power=True, cooling=False, data=False, carbon=False),
    CaseSwitch(2, power=True, cooling=False, data=False, carbon=True),
    CaseSwitch(3, power=True, cooling=True, data=False, carbon=False),
    CaseSwitch(4, power=True, cooling=True, data=False, carbon=True),
    CaseSwitch(5, power=True, cooling=False, data=True, carbon=False),
    CaseSwitch(6, power=True, cooling=False, data=True, carbon=True),
    CaseSwitch(7, power=True, cooling=True, data=True, carbon=False),
    CaseSwitch(8, power=True, cooling=True, data=True, carbon=True),
]}

# reference results of the paper, Tables 6 and 7
PAPER_TABLE6 = {
    # case: (operating, purchased, maintenance, startup/shutdown, carbon)
    1: (100870.913, 90299.286, 2157.477, 2279.745, 6134.405),
    2: (100750.548, 90279.060, 2162.792, 2314.215, 5994.481),
    3: (99203.689, 88264.982, 2504.737, 2342.145, 6091.825),
    4: (99062.340, 88243.297, 2523.912, 2312.505, 5982.626),
    5: (83927.310, 76030.976, 2091.517, 1054.305, 4750.512),
    6: (81649.433, 76570.428, 2111.435, 1280.520, 1687.051),
    7: (83551.529, 75117.712, 2352.533, 1063.605, 5017.678),
    8: (80921.043, 75606.276, 2348.026, 1249.515, 1717.227),
}
PAPER_TABLE7 = {
    # case: (curtailment %, carbon responsibility tCO2, complementarity)
    1: (5.996, 40.896, 0.449),
    2: (5.858, 39.963, 0.450),
    3: (6.007, 40.612, 0.449),
    4: (5.858, 39.884, 0.450),
    5: (5.874, 31.670, 0.459),
    6: (0.926, 11.247, 0.466),
    7: (5.779, 33.451, 0.454),
    8: (1.210, 11.448, 0.465),
}
