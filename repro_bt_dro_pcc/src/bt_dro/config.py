"""Master parameter set for the reproduction of

    C. Song, H. Chen, J. Wang, Y. Sun, C. Gong, D. Chauhan, C. Zhang, D. Srinivasan,
    "Bi-timescale distributionally robust optimization for power-computing-carbon
    coordination in multi-microgrids with data centers",
    Applied Energy 426 (2026) 128602.

Source tags used throughout the package
---------------------------------------
[T1]  Table 1  case design (7 cases, five MGs / five DCs)
[T2]  Table 2  coalition cost saving and Shapley allocation
[S]   text of Sections 3-6 (equations are referenced as Eq. (n))
[X]   not stated in the paper -> documented reconstruction assumption
      (see docs/02_assumptions.md)

The paper publishes **no parameter table** for the five-microgrid / five-datacenter
test system: only the case design (Table 1), the coalition totals (Table 2) and the
percentage improvements of Fig. 4 are given.  Every numeric input below is therefore
an [X] assumption with a documented reconstruction rationale, calibrated so that the
mechanism-level and aggregate outcomes of the paper can be compared (see
docs/04_verification_report.md).

Units: power MW, energy MWh, time h, money CNY, workload requests (req),
carbon tCO2.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

# ---------------------------------------------------------------------------
# Time structure  [S] Eq. (6)-(13), Fig. 3
# ---------------------------------------------------------------------------
HORIZON = 24            # |T_h| = 24 hourly periods
DT = 1.0                # h
SLOW_BLOCKS = 6         # |T_slow| = 6 day-ahead blocks of 4 h each  [X]
BLOCK_LEN = HORIZON // SLOW_BLOCKS
HOURS = list(range(1, HORIZON + 1))

# ---------------------------------------------------------------------------
# Electricity market  [X] TOU tariff in the spirit of the project conventions
# ---------------------------------------------------------------------------
BUY_PRICE = np.array([
    420, 420, 420, 420, 420, 420, 420, 420,      # 00-07 valley
    800, 1500, 1500, 1500, 800, 800, 800, 800,   # 08-15 flat / morning peak
    800, 800, 1500, 1500, 1500, 1500, 800, 420,  # 16-23 evening peak
], dtype=float)                                  # CNY/MWh
SELL_PRICE = 0.30 * BUY_PRICE                    # pi_sell < pi_buy  [S] Eq. (3)

# Grid emission factor by period (tCO2/MWh), lower around midday PV peak.
GRID_EF = np.array([
    0.78, 0.80, 0.82, 0.83, 0.82, 0.80, 0.78, 0.74,
    0.70, 0.65, 0.60, 0.56, 0.54, 0.55, 0.58, 0.62,
    0.68, 0.74, 0.80, 0.84, 0.86, 0.84, 0.81, 0.79,
], dtype=float)

# Carbon market  [X]
CER_PRICE = 260.0            # CNY/tCO2, carbon emission right
TGC_PRICE = 110.0            # CNY/certificate, tradable green certificate
GAMMA_TGC = 0.60             # tCO2 per TGC  [S] Eq. (16)
CARBON_QUOTA_FRAC = 0.85     # E_cap = frac * Case-1 emissions (binding but tradable)

# ---------------------------------------------------------------------------
# Data-center spatiotemporal flexibility  [S] Eq. (6)-(13), Section 2.2
# ---------------------------------------------------------------------------
SERVER_P_IDLE = 1.0e-4       # MW/active server = 100 W (idle)
SERVER_P_PEAK = 4.0e-4       # MW/active server = 400 W (IT load at service-rate saturation)
SERVER_MU = 1.944444          # requests per second per server ( = 7000 req/h )
SERVER_MU_H = 7000.0         # requests per hour per server (used for arrivals)
BATCH_MAX_DELAY = 3          # Wmax_d, periods [X]
INTERACTIVE_DATA_MB = 0.05   # b_req_int, MB per interactive request
BATCH_DATA_MB = 0.20         # b_req_bat, MB per batch request
P_DC_PLUS = 30.0             # pi_DC,+  CNY/MWh  [S] Eq. (18)
P_DC_MINUS = 10.0            # pi_DC,-  CNY/MWh  [S] Eq. (18)
C_MIG_INT = 2.0e-6           # CNY/request migrated (interactive)
C_MIG_BAT = 5.0e-7           # CNY/request deferred / migrated (batch)

# SLA penalties  [X] pi_drop_int > pi_drop_bat >= 0  [S] Eq. (19)
SLA_PENALTY_INT = 7.0e-4     # CNY/request dropped (interactive)
SLA_PENALTY_BAT = 2.0e-4     # CNY/request dropped (batch)

# Objective scalarisation weights  [S] Eq. (22) (values not stated -> 1)
W_CARBON = 1.0
W_SLA = 1.0

# Capacity-reserve price used to implement the risk-controlled supply margin [X].
# Eq. (1) is an energy balance with the forecast, so the DR-CVaR margin of
# Eq. (26) needs an explicit reserve variable (see docs/02_assumptions.md).
RESERVE_PRICE = 60.0         # CNY per MW of reserve capacity per hour

# ---------------------------------------------------------------------------
# Microgrid / data-center fleet  [X] heterogeneous 5 MG + 5 DC test system
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MGSpec:
    name: str
    pgen_max: float          # MW
    pbw_max: float           # MW
    psl_max: float           # MW
    pex_max: float           # MW mutual support
    pch_max: float           # MW
    pdis_max: float          # MW
    eess: float              # MWh
    soc0: float
    eta_ch: float
    eta_dis: float
    c_deg: float             # CNY/MWh throughput
    gen_a: float             # CNY/MW^2 h  (quadratic cost, Eq. (17))
    gen_b: float             # CNY/MWh
    gen_c: float             # CNY/h
    ef_gen: float            # tCO2/MWh
    load_peak: float         # MW local non-DC load peak
    ren_cap: float           # MW installed renewable
    ren_pv_share: float      # share of PV in installed renewable
    load_profile: np.ndarray = field(repr=False, default_factory=lambda: np.ones(HORIZON))


LOAD_SHAPE = np.array([
    0.62, 0.58, 0.55, 0.55, 0.58, 0.65, 0.75, 0.85,
    0.92, 0.95, 0.93, 0.90, 0.88, 0.90, 0.92, 0.95,
    1.00, 1.02, 1.00, 0.95, 0.88, 0.80, 0.72, 0.66,
])

PV_SHAPE = np.array([
    0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.05, 0.22,
    0.45, 0.66, 0.82, 0.93, 0.98, 0.95, 0.85, 0.68,
    0.46, 0.24, 0.08, 0.00, 0.00, 0.00, 0.00, 0.00,
])

WIND_SHAPE = np.array([
    0.62, 0.66, 0.70, 0.72, 0.70, 0.66, 0.60, 0.54,
    0.48, 0.44, 0.42, 0.41, 0.42, 0.45, 0.50, 0.55,
    0.62, 0.68, 0.72, 0.74, 0.72, 0.68, 0.66, 0.64,
])


def _mg(name, pgen, pbw, psl, pex, pch, pdis, eess, a_gen, b_gen, ef_gen,
        load_peak, ren_cap, pv_share, lshape_shift=0):
    k = SIZE_SCALE          # evaluated when MGS is built (below)
    return MGSpec(
        name=name, pgen_max=pgen * k, pbw_max=pbw * k, psl_max=psl * k,
        pex_max=pex * k, pch_max=pch * k, pdis_max=pdis * k, eess=eess * k,
        soc0=0.50, eta_ch=0.95, eta_dis=0.95, c_deg=3.0,
        gen_a=a_gen / k, gen_b=b_gen, gen_c=0.0,
        ef_gen=ef_gen, load_peak=load_peak * k * LOAD_SCALE, ren_cap=ren_cap * k,
        ren_pv_share=pv_share,
        load_profile=np.roll(LOAD_SHAPE, lshape_shift),
    )


# Relative system sizes are calibrated to the per-microgrid cost shares of the
# paper's Table 2 (MG1 : MG2 : MG3 : MG4 : MG5 = 1 : 1.80 : 2.46 : 3.20 : 2.12).
MG_REL = [0.50, 0.90, 1.23, 1.60, 1.06]
# Uniform scale of the whole test system.  The paper does not publish absolute
# sizes; this factor is calibrated so that the stand-alone / cooperative daily
# totals land on Table 2 (44,597.2 / 41,380.6 CNY).
SIZE_SCALE = 2.20
DC_SCALE = 1.50        # data centers are the dominant flexible load in the test system
LOAD_SCALE = 0.80      # local non-DC load share


MGS = [
    _mg("MG1", 0.55, 1.00, 0.150, 0.30, 0.25, 0.25, 0.90, 0.020, 470.0, 0.60, 0.275, 0.450, 0.90, 1),
    _mg("MG2", 0.90, 1.40, 0.200, 0.30, 0.35, 0.35, 1.30, 0.018, 700.0, 0.85, 0.495, 0.250, 0.60, 0),
    _mg("MG3", 0.70, 1.60, 0.250, 0.30, 0.45, 0.45, 1.60, 0.022, 520.0, 0.55, 0.550, 2.200, 0.90, -1),
    _mg("MG4", 0.25, 1.80, 0.300, 0.30, 0.55, 0.55, 2.00, 0.016, 760.0, 1.05, 0.880, 0.150, 0.50, 0),
    _mg("MG5", 0.70, 1.30, 0.200, 0.30, 0.40, 0.40, 1.40, 0.021, 560.0, 0.75, 0.583, 1.200, 0.85, 1),
]


@dataclass(frozen=True)
class DCSpec:
    name: str
    mg: int                  # index into MGS
    s_max: int               # max active servers  Eq. (41)
    s_min: int
    pue: float
    arr_int_peak: float      # req/h at shape peak
    arr_bat_peak: float      # req/h at shape peak
    int_share: float         # share of interactive workload in the mix
    int_shape_shift: int = 0


DC_INTERACTIVE_SHAPE = np.array([
    0.55, 0.50, 0.47, 0.45, 0.46, 0.50, 0.56, 0.64,
    0.72, 0.82, 0.90, 0.95, 0.92, 0.90, 0.92, 0.96,
    1.00, 1.00, 0.96, 0.90, 0.83, 0.74, 0.65, 0.60,
])

DC_BATCH_SHAPE = np.array([
    0.92, 0.95, 0.96, 0.95, 0.92, 0.86, 0.78, 0.70,
    0.64, 0.60, 0.58, 0.60, 0.64, 0.70, 0.76, 0.82,
    0.88, 0.92, 0.95, 0.97, 0.98, 0.97, 0.95, 0.93,
])

DCS = [
    DCSpec("DC1", 0, int(round(350 * SIZE_SCALE * DC_SCALE)), 52, 1.25, 1.55e6, 0.75e6, 0.62, 1),
    DCSpec("DC2", 1, int(round(630 * SIZE_SCALE * DC_SCALE)), 94, 1.35, 2.30e6, 1.10e6, 0.58, 0),
    DCSpec("DC3", 2, int(round(861 * SIZE_SCALE * DC_SCALE)), 129, 1.30, 1.75e6, 0.85e6, 0.65, -1),
    DCSpec("DC4", 3, int(round(1120 * SIZE_SCALE * DC_SCALE)), 168, 1.40, 2.85e6, 1.45e6, 0.70, 0),
    DCSpec("DC5", 4, int(round(742 * SIZE_SCALE * DC_SCALE)), 111, 1.28, 1.85e6, 0.90e6, 0.60, 1),
]

# Fixed server count used by Cases 1-6  [X] near the worst-case capacity need;
# calibrated so that SAC-based provisioning (Case 7) saves ~13% idle IT energy.
FIXED_SERVER_FRAC = 0.90    # fraction of s_max

# WAN capacity, GB/h between DC pairs  [X] Eq. (9); scales with the DC sizes.
WAN_CAP_GBH = np.array([
    [0.0, 780.0, 620.0, 700.0, 480.0],
    [780.0, 0.0, 760.0, 820.0, 560.0],
    [620.0, 760.0, 0.0, 900.0, 620.0],
    [700.0, 820.0, 900.0, 0.0, 760.0],
    [480.0, 560.0, 620.0, 760.0, 0.0],
], dtype=float) * SIZE_SCALE

# ---------------------------------------------------------------------------
# Uncertainty and Wasserstein-DRCC  [S] Section 4, Eq. (23)-(38)
# ---------------------------------------------------------------------------
N_TRAIN = 30                 # |N_t| samples per period
N_TEST = 300                 # out-of-sample samples
EPS_BAL = 0.10               # epsilon_bal
EPS_SLA = 0.10               # epsilon_sla
RHO = 0.020                  # Wasserstein radius (standardised coordinates)
RHO_GRID = [0.0, 0.005, 0.010, 0.020, 0.050, 0.100, 0.200]   # Fig. 13-14 sweep
SCREEN_DELTA = 0.02          # screening safety margin delta_i,t  Eq. (38)
N_SIGMA_CAP = 4.0            # sample-clipping in units of the nominal value

# Multi-source uncertainty generation  [X]
LOAD_SIGMA = 0.05            # relative std of non-DC load
REN_SIGMA = 0.15             # relative std of renewable availability
ARR_INT_SIGMA = 0.10         # relative std of interactive arrivals
ARR_BAT_SIGMA = 0.15         # relative std of batch arrivals
CORR_SPATIAL = 0.55          # cross-MG correlation of weather factors
CORR_WORKLOAD = 0.45         # cross-DC correlation of workload factors
AR_RHO = 0.65                # hourly autocorrelation of the multiplicative noise

# ---------------------------------------------------------------------------
# Proximal adaptive ADMM  [S] Section 6.2, Eq. (65)-(71)
# ---------------------------------------------------------------------------
ADMM_BETA0 = 5.0
ADMM_TAU_INC = 1.30
ADMM_TAU_DEC = 1.30
ADMM_MU_AD = 10.0
ADMM_ETA = 0.0               # proximal coefficient (disabled: raw-scale
                             # variables differ by ~1e6, see docs/03_method.md)
ADMM_MAX_ITER = 20
ADMM_BETA_DIAG = 5000.0      # penalty used for the warm-start diagnostic run
ADMM_TOL_PRI = 1.0e-3        # MW / req scale
ADMM_TOL_DUAL = 1.0e-3
ADMM_FEAS_TOL = 1.0e-4

# ---------------------------------------------------------------------------
# SAC day-ahead server provisioning  [S] Section 5, Eq. (49)-(57)
# ---------------------------------------------------------------------------
SAC_GAMMA = 0.99
SAC_LR = 3.0e-4
SAC_ALPHA_LR = 3.0e-4
SAC_BATCH = 64
SAC_BUFFER = 200_000
SAC_HIDDEN = 128
SAC_EPISODES = 1200
SAC_TRAIN_DAYS = 200         # simulated days in the replay distribution
SAC_START_STEPS = 500
SAC_TARGET_ENTROPY = -len(DCS)       # Htar = -|D|
SAC_TAU_TAR = 0.005
SAC_REWARD_ECON = 1.0
SAC_EPS0 = 1e-6
SAC_PHI_MAX = 1.0
SAC_HEADROOM = 0.12          # share of arrivals that must stay as service reserve
SAC_SAFE_MARGIN = 0.02       # safe projection of the learned schedule (docs/03)

# ---------------------------------------------------------------------------
# Case definitions  [T1] Table 1
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class CaseSpec:
    idx: int
    label: str
    carbon: bool
    spatial: bool
    temporal: bool
    uncertainty: str      # 'det' | 'sp' | 'drcc'
    provisioning: str     # 'fixed' | 'sac'


CASES = [
    CaseSpec(1, "Case 1", False, False, False, "det", "fixed"),
    CaseSpec(2, "Case 2", False, True, False, "det", "fixed"),
    CaseSpec(3, "Case 3", False, True, True, "det", "fixed"),
    CaseSpec(4, "Case 4", True, True, True, "det", "fixed"),
    CaseSpec(5, "Case 5", True, True, True, "sp", "fixed"),
    CaseSpec(6, "Case 6", True, True, True, "drcc", "fixed"),
    CaseSpec(7, "Case 7", True, True, True, "drcc", "sac"),
]

# ---------------------------------------------------------------------------
# Paper-reported reference values  (for the verification report; not model input)
# ---------------------------------------------------------------------------
PAPER = dict(
    cost_reduction_pct=32.3,
    carbon_reduction_pct=27.7,
    sla_reduction_pct=75.4,
    stand_alone_cost=44_597.2,
    cooperative_cost=41_380.6,
    coalition_saving=3_216.6,
    idle_it_reduction_pct=13.0,
    shapley={
        "MG1": dict(stand_alone=4212.37, cooperative=4083.72, saving=128.65),
        "MG2": dict(stand_alone=7588.95, cooperative=6695.68, saving=893.27),
        "MG3": dict(stand_alone=10376.30, cooperative=9289.36, saving=1086.94),
        "MG4": dict(stand_alone=13481.71, cooperative=12550.15, saving=931.56),
        "MG5": dict(stand_alone=8937.88, cooperative=8761.67, saving=176.21),
    },
)

# Deterministic seeds
SEED_DATA = 20261208
SEED_SAC = 20261209
SEED_SHAPLEY = 20261210

# Solver options
GUROBI_PARAMS = dict(
    OutputFlag=1,
    LogToConsole=0,
    Threads=8,
    Method=2,            # barrier for the QP core
    BarConvTol=1e-9,
    FeasibilityTol=1e-7,
    OptimalityTol=1e-7,
    NumericFocus=2,
)

# Directories
from pathlib import Path  # noqa: E402

PKG_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = PKG_DIR / "data"
RESULTS_DIR = PKG_DIR / "results"
FIGS_DIR = RESULTS_DIR / "figures"
TABLES_DIR = RESULTS_DIR / "tables"
RUNS_DIR = RESULTS_DIR / "runs"
LOGS_DIR = PKG_DIR / "logs"

